from datetime import datetime, timezone
from decimal import Decimal
from email.message import Message
import logging
from pathlib import Path
from urllib.parse import unquote, urlsplit
import hmac, json, uuid, re, os, subprocess, tempfile, threading
from fastapi import FastAPI, Depends, HTTPException, Request, Query, UploadFile, File, Form, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session, joinedload, attributes
from sqlalchemy import select
from starlette.types import Receive, Scope, Send
from .config import settings
from .db import Base, engine, get_db, ensure_schema
from .models import Restaurant, Category, MenuItem, Deal, Order, Conversation
from .schemas import (
    ChatRequest, OrderCreate, StatusUpdate, MenuItemWrite, MenuItemUpdate,
    DealCreate, RestaurantUpdate, ConversationReply, HandoffUpdate,
    AccessLogin, RestaurantCreate, PhotoCaption, PasskeyChange, CategoryCreate,
)
from .auth import (
    hash_code, codes_match, make_token, read_session, optional_session, normalize_code,
    require_shop, read_chat_principal, require_restaurant_id,
    require_whatsapp_shop_id, resolve_chat_restaurant_id, resolve_restaurant_id, require_gateway_session_lookup,
)
from .gateway_client import GatewayError, gateway_status, gateway_connect, gateway_disconnect, gateway_resume, gateway_reset, gateway_retire, gateway_send
from .photos import (
    seed_legacy_photos, list_photo_payload, menu_images_for, menu_photos_missing_hint,
    sanitize_restaurant_menu_photos, save_upload, remove_photo, registered_photo_path, UnsafePhotoPath,
    verify_media_root,
)
from .services import calculate_line, delivery_fee_for, money, VALID_TRANSITIONS, ask_ollama, menu_aware_chat
from .agent import align_price_reply, agent_mode_enabled, run_agent_turn
from .ai_provider import ai_unavailable, health_snapshot
from .cart import (
    item_tokens, parse_order_request, merge_cart, empty_cart,
    detect_category_request, flavor_poll, size_poll, apply_pending_size,
    resolve_poll_choice, poll_text, fulfillment_poll, confirm_poll,
    more_poll, category_poll, more_choice, menu_categories,
    is_valid_pk_mobile, looks_like_phone_attempt, format_item_notes,
    empty_parse, chat_smalltalk, order_status_inquiry, detect_family_request, family_poll,
    try_customer_info_reply, is_info_only_message, is_offer_accept, resolve_info_menu_focus,
    looks_like_wellbeing, looks_like_multi_item_order, parse_order_phrases_from_agent,
)
from .fifth_avenue_menu import menu_image_payload  # legacy helper kept for tests
from .voice_api import router as voice_agent_router

Base.metadata.create_all(bind=engine)
ensure_schema()

_SCHEME_PREFIX = re.compile(r"[^/:]+:")


def _redacted_media_target(scope: Scope) -> tuple[str, bytes] | None:
    path = scope["path"]
    raw_path, separator, raw_query = (scope.get("raw_path") or b"").partition(b"?")
    if not (scope.get("query_string") or raw_query):
        return None

    if separator and "?" in path:
        path = unquote(raw_path)

    root_path = scope.get("root_path", "").rstrip("/")
    prefix = ""
    route_path = path
    if root_path and path.startswith(root_path):
        suffix = path[len(root_path):]
        # h11 prepends root_path even when the target begins with a scheme.
        if suffix.startswith("/") or _SCHEME_PREFIX.match(suffix):
            prefix, route_path = root_path, suffix

    if not route_path.startswith("/"):
        try:
            raw_target = raw_path.removeprefix(prefix.encode())
            target = raw_target.decode("ascii") if raw_target else route_path
            absolute = urlsplit(target)
            # HTTP(S) requires an authority. Other schemes can carry a path without one.
            needs_host = absolute.scheme in {"http", "https"} or bool(absolute.netloc)
            if (not absolute.scheme or (needs_host and not absolute.hostname)
                    or re.search(r"[\x00-\x20\x7f\\#]|%(?![0-9a-fA-F]{2})", target)):
                return prefix + "/", prefix.encode() + b"/"
            # Accessing port validates it, including non-numeric and out-of-range values.
            _ = absolute.port
        except ValueError:
            # An unparseable absolute target cannot safely be classified as non-media.
            return prefix + "/", prefix.encode() + b"/"
        route_path = unquote(absolute.path)
        path = prefix + route_path
        raw_path = prefix.encode() + absolute.path.encode("utf-8")

    if route_path == "/media" or route_path.startswith("/media/"):
        return path, raw_path
    return None


class MediaQueryBoundary(FastAPI):
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            target = _redacted_media_target(scope)
            if target is not None:
                # Mutate the server's scope before sending anything it can log.
                scope["path"], raw_path = target
                scope["query_string"] = b""
                if scope.get("raw_path") is not None:
                    scope["raw_path"] = raw_path
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    response = JSONResponse(
                        {"detail": "Media URLs do not accept query parameters"}, status_code=400,
                    )
                    await response(scope, receive, send)
                return
        await super().__call__(scope, receive, send)


app = MediaQueryBoundary(title=settings.app_name, version="0.2.0", description="Local restaurant order prototype")
app.include_router(voice_agent_router)
logger = logging.getLogger(__name__)


@app.exception_handler(GatewayError)
async def whatsapp_gateway_error(_request: Request, exc: GatewayError) -> JSONResponse:
    if exc.args == ("transport",):
        return JSONResponse(status_code=503, content={"detail": "WhatsApp gateway unavailable"})
    detail = (
        "WhatsApp gateway returned an invalid restaurant ID"
        if exc.args == ("tenant_mismatch",)
        else "WhatsApp gateway returned an invalid response"
    )
    return JSONResponse(status_code=502, content={"detail": detail})

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

MENU_CACHE = {}
DEALS_CACHE = {}
UNAVAILABLE_CACHE = {}


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def restaurant_payload(r: Restaurant):
    return {
        "id": r.id,
        "name": r.name,
        "slug": r.slug,
        "currency": r.currency,
        "phone": r.phone,
        "address": r.address,
        "delivery_fee": str(r.delivery_fee if r.delivery_fee is not None else Decimal("250.00")),
        "is_demo": r.is_demo,
        "has_access_code": bool(getattr(r, "access_code_hash", "")),
        "photo_count": len(getattr(r, "menu_photos", None) or []),
        "whatsapp_status": getattr(r, "whatsapp_status", "") or "disconnected",
        "whatsapp_phone": getattr(r, "whatsapp_phone", "") or "",
    }


def verify_whatsapp_response(restaurant_id: int, status: dict) -> None:
    response_id = status.get("restaurant_id") if isinstance(status, dict) else None
    if type(response_id) is not int or response_id != restaurant_id:
        raise GatewayError("tenant_mismatch")


def sync_whatsapp_fields(restaurant: Restaurant, status: dict) -> None:
    verify_whatsapp_response(restaurant.id, status)
    restaurant.whatsapp_status = str(status.get("status") or "disconnected")
    restaurant.whatsapp_phone = str(status.get("phone") or "")
    restaurant.whatsapp_jid = str(status.get("whatsapp_jid") or "")


def public_whatsapp_result(status: dict) -> dict:
    if not status.get("error"):
        return status
    # A diagnostic can accompany a valid status, such as delayed pairing.
    return {
        **status,
        "qr_data_url": "",
        "phone": "",
        "whatsapp_jid": "",
        "post_scan": False,
        "error": "WhatsApp gateway reported a session issue",
    }


def item_payload(i: MenuItem):
    return {
        "id": i.id,
        "name": i.name,
        "description": i.description,
        "price": str(i.price),
        "sizes": i.sizes or {},
        "addons": i.addons or [],
        "category": i.category.name if i.category else "Other",
        "category_id": i.category_id,
        "available": i.available,
    }


def deal_payload(d: Deal):
    return {
        "id": d.id,
        "name": d.name,
        "description": d.description,
        "price": str(d.price),
        "items_snapshot": d.items_snapshot,
        "available": d.available,
    }


def serialize_order(o):
    return {
        "id": o.id,
        "order_number": o.order_number,
        "restaurant_id": o.restaurant_id,
        "customer_name": o.customer_name,
        "customer_phone": o.customer_phone,
        "whatsapp_key": getattr(o, "whatsapp_key", "") or "",
        "source": getattr(o, "source", "whatsapp") or "whatsapp",
        "fulfillment": o.fulfillment,
        "address": o.address,
        "status": o.status,
        "items": o.items_snapshot,
        "subtotal": str(o.subtotal),
        "delivery_fee": str(o.delivery_fee),
        "tax": str(o.tax),
        "total": str(o.total),
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }


def serialize_convo(c: Conversation):
    return {
        "id": c.id,
        "customer_key": c.customer_key,
        "handoff": c.handoff,
        "messages": c.messages or [],
        "cart": c.cart or empty_cart(),
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def load_menu_cache():
    db = next(get_db())
    try:
        restaurants = db.query(Restaurant).all()
        for r in restaurants:
            items = db.query(MenuItem).options(joinedload(MenuItem.category)).filter_by(restaurant_id=r.id).all()
            def cache_row(i):
                return {
                    "id": i.id,
                    "name": i.name,
                    "price": float(i.price),
                    "sizes": i.sizes or {},
                    "tokens": item_tokens(i.name),
                    "category": i.category.name if i.category else "Other",
                    "available": i.available,
                }
            MENU_CACHE[r.id] = [cache_row(i) for i in items if i.available]
            UNAVAILABLE_CACHE[r.id] = [cache_row(i) for i in items if not i.available]
            deals = db.query(Deal).filter_by(restaurant_id=r.id, available=True).all()
            DEALS_CACHE[r.id] = [
                {
                    "id": d.id,
                    "name": d.name,
                    "description": d.description,
                    "price": float(d.price),
                    "items_snapshot": d.items_snapshot,
                    "tokens": item_tokens(d.name),
                }
                for d in deals
            ]
    finally:
        db.close()


def bootstrap_access():
    db = next(get_db())
    try:
        restaurants = db.query(Restaurant).all()
        for restaurant in restaurants:
            if restaurant.id == 1:
                seed_legacy_photos(restaurant)
            attributes.flag_modified(restaurant, "menu_photos")
        db.commit()
    finally:
        db.close()


def refresh_whatsapp_sessions_from_gateway(db: Session) -> None:
    """Sync DB whatsapp fields after gateway restart (gateway restores sessions on its own)."""
    for restaurant in db.query(Restaurant).all():
        try:
            status = gateway_status(restaurant.id)
            sync_whatsapp_fields(restaurant, status)
        except GatewayError as exc:
            logger.warning("WhatsApp session refresh skipped for restaurant %s (%s)", restaurant.id, exc)
    db.commit()


@app.on_event("startup")
def startup():
    verify_media_root()
    bootstrap_access()
    load_menu_cache()
    db = next(get_db())
    try:
        refresh_whatsapp_sessions_from_gateway(db)
    finally:
        db.close()


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(select(1))
    except Exception as exc:
        raise HTTPException(503, "Database unavailable") from exc
    return {"status": "ok", "database": "ok", "demo_mode": settings.demo_mode, "whatsapp_enabled": settings.whatsapp_enabled}


@app.post("/api/auth/login")
def login(payload: AccessLogin, db: Session = Depends(get_db)):
    code = payload.code.strip()
    if codes_match(code, hash_code(settings.super_access_code)) or normalize_super(code):
        return {
            "token": make_token("super", None),
            "role": "super",
            "restaurant": None,
        }
    for restaurant in db.query(Restaurant).order_by(Restaurant.id).all():
        if codes_match(code, getattr(restaurant, "access_code_hash", "")):
            return {
                "token": make_token("shop", restaurant.id),
                "role": "shop",
                "restaurant": restaurant_payload(restaurant),
            }
    raise HTTPException(401, "That access code is not valid")


def normalize_super(code: str) -> bool:
    from .auth import normalize_code
    return normalize_code(code).upper() == normalize_code(settings.super_access_code).upper()


@app.get("/api/auth/me")
def auth_me(session: dict = Depends(read_session), db: Session = Depends(get_db)):
    if session["role"] == "super":
        return {"role": "super", "restaurant": None}
    restaurant = db.get(Restaurant, session["restaurant_id"])
    if restaurant is None or not restaurant.access_code_hash:
        raise HTTPException(401, "Restaurant access is unavailable. Sign in again.")
    return {"role": "shop", "restaurant": restaurant_payload(restaurant)}


@app.get("/api/restaurants")
def restaurants(session: dict = Depends(read_session), db: Session = Depends(get_db)):
    if session["role"] != "super":
        raise HTTPException(403, "Super admin only")
    return [restaurant_payload(r) for r in db.query(Restaurant).order_by(Restaurant.id).all()]


@app.post("/api/admin/restaurants")
def create_restaurant(payload: RestaurantCreate, session: dict = Depends(read_session), db: Session = Depends(get_db)):
    if session["role"] != "super":
        raise HTTPException(403, "Super admin only")
    slug = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")[:80] or f"shop-{uuid.uuid4().hex[:6]}"
    if db.query(Restaurant).filter_by(slug=slug).first():
        slug = f"{slug}-{uuid.uuid4().hex[:4]}"
    restaurant = Restaurant(
        name=payload.name.strip(),
        slug=slug,
        phone=payload.phone.strip(),
        address=payload.address.strip(),
        delivery_fee=Decimal(str(payload.delivery_fee or 0)),
        is_demo=False,
        access_code_hash=hash_code(payload.access_code),
        menu_photos=[],
    )
    db.add(restaurant)
    db.flush()
    db.add(Category(restaurant_id=restaurant.id, name="Menu", sort_order=1))
    db.commit()
    db.refresh(restaurant)
    load_menu_cache()
    return restaurant_payload(restaurant)


@app.delete("/api/admin/restaurants/{restaurant_id}")
def delete_restaurant(restaurant_id: int, session: dict = Depends(read_session), db: Session = Depends(get_db)):
    if session["role"] != "super":
        raise HTTPException(403, "Super admin only")
    restaurants = db.query(Restaurant).order_by(Restaurant.id).with_for_update().all()
    restaurant = next((row for row in restaurants if row.id == restaurant_id), None)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    if len(restaurants) <= 1:
        raise HTTPException(400, "Keep at least one restaurant")
    result = gateway_retire(restaurant_id)
    verify_whatsapp_response(restaurant_id, result)
    if result.get("status") != "retired":
        raise GatewayError("invalid_response")
    db.delete(restaurant)
    db.commit()
    load_menu_cache()
    return {"status": "ok"}


@app.get("/api/internal/gateway/session-eligibility")
def gateway_session_eligibility(
    restaurant_id: int = Depends(require_gateway_session_lookup), db: Session = Depends(get_db),
):
    return {"restaurant_id": restaurant_id, "eligible": db.get(Restaurant, restaurant_id) is not None}


@app.get("/api/admin/whatsapp/status")
def whatsapp_status_route(
    restaurant_id: int = Depends(require_restaurant_id),
    session: dict = Depends(read_session),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    status = gateway_status(restaurant_id)
    verify_whatsapp_response(restaurant_id, status)
    status = public_whatsapp_result(status)
    return {
        "restaurant_id": restaurant_id,
        "status": status.get("status") or "offline",
        "qr_data_url": (status.get("qr_data_url") or "") if session["role"] == "shop" else "",
        "phone": status.get("phone") or "",
        "whatsapp_jid": status.get("whatsapp_jid") or "",
        "post_scan": bool(status.get("post_scan")),
        "error": status.get("error") or "",
    }


@app.post("/api/admin/whatsapp/resume")
def whatsapp_resume_route(
    restaurant_id: int = Depends(require_whatsapp_shop_id),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    result = gateway_resume(restaurant_id)
    sync_whatsapp_fields(restaurant, result)
    db.commit()
    result = public_whatsapp_result(result)
    return {
        "restaurant_id": restaurant_id,
        "status": result.get("status") or "reconnecting",
        "qr_data_url": result.get("qr_data_url") or "",
        "phone": result.get("phone") or "",
        "error": result.get("error") or "",
    }


@app.post("/api/admin/whatsapp/connect")
def whatsapp_connect_route(
    restaurant_id: int = Depends(require_whatsapp_shop_id),
    force: bool = False,
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    result = gateway_connect(restaurant_id, force=force) if force else gateway_resume(restaurant_id)
    sync_whatsapp_fields(restaurant, result)
    db.commit()
    result = public_whatsapp_result(result)
    return {
        "restaurant_id": restaurant_id,
        "status": result.get("status") or ("pairing" if force else "reconnecting"),
        "qr_data_url": result.get("qr_data_url") or "",
        "phone": result.get("phone") or "",
        "error": result.get("error") or "",
    }


@app.post("/api/admin/whatsapp/reset")
def whatsapp_reset_route(
    restaurant_id: int = Depends(require_whatsapp_shop_id),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    result = gateway_reset(restaurant_id)
    sync_whatsapp_fields(restaurant, result)
    db.commit()
    result = public_whatsapp_result(result)
    return {
        "restaurant_id": restaurant_id,
        "status": result.get("status") or "disconnected",
        "qr_data_url": "",
        "phone": "",
        "error": result.get("error") or "",
    }


@app.post("/api/admin/whatsapp/disconnect")
def whatsapp_disconnect_route(
    restaurant_id: int = Depends(require_whatsapp_shop_id),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    result = gateway_disconnect(restaurant_id)
    sync_whatsapp_fields(restaurant, result)
    db.commit()
    result = public_whatsapp_result(result)
    return {
        "restaurant_id": restaurant_id,
        "status": result.get("status") or "disconnected",
        "phone": "",
        "error": result.get("error") or "",
    }


@app.get("/api/admin/photos")
def list_photos(restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    return {"photos": list_photo_payload(restaurant)}


@app.post("/api/admin/photos")
async def upload_photo(
    restaurant_id: int = Depends(require_restaurant_id),
    caption: str = Form(default=""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    # The multipart parser may strip absolute Windows paths from the parsed filename.
    disposition = Message()
    disposition["Content-Disposition"] = file.headers.get("content-disposition", "")
    if any(char in disposition.get_filename("") for char in "/\\:"):
        raise HTTPException(400, "Invalid photo filename")
    data = await file.read(8_000_001)
    if len(data) > 8_000_000:
        raise HTTPException(400, "Image is too large (max 8 MB)")
    try:
        saved = save_upload(restaurant, file.filename or "menu.jpg", data, caption)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    attributes.flag_modified(restaurant, "menu_photos")
    db.commit()
    return saved


@app.patch("/api/admin/photos/{filename}")
def rename_photo(filename: str, payload: PhotoCaption, restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    try:
        registered_photo_path(restaurant, filename)
    except (FileNotFoundError, UnsafePhotoPath):
        raise HTTPException(404, "Photo not found") from None
    photos = list(restaurant.menu_photos or [])
    for row in photos:
        if isinstance(row, dict) and row.get("file") == filename:
            row["caption"] = payload.caption.strip()
    restaurant.menu_photos = photos
    attributes.flag_modified(restaurant, "menu_photos")
    db.commit()
    return {"photos": list_photo_payload(restaurant)}


@app.delete("/api/admin/photos/{filename}")
def delete_photo(filename: str, restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    try:
        remove_photo(restaurant, filename)
    except (FileNotFoundError, UnsafePhotoPath):
        raise HTTPException(404, "Photo not found") from None
    attributes.flag_modified(restaurant, "menu_photos")
    db.commit()
    return {"photos": list_photo_payload(restaurant)}


@app.patch("/api/admin/restaurant")
def update_restaurant(payload: RestaurantUpdate, restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db), _session: dict = Depends(read_session)):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    if payload.name is not None:
        restaurant.name = payload.name.strip() or restaurant.name
    if payload.phone is not None:
        restaurant.phone = payload.phone.strip()
    if payload.address is not None:
        restaurant.address = payload.address.strip()
    if payload.delivery_fee is not None:
        restaurant.delivery_fee = money(Decimal(str(payload.delivery_fee)))
    if payload.access_code:
        if _session.get("role") != "super":
            raise HTTPException(400, "Enter the current passkey to change it")
        restaurant.access_code_hash = hash_code(payload.access_code)
    db.commit()
    db.refresh(restaurant)
    return restaurant_payload(restaurant)


@app.post("/api/admin/restaurant/passkey")
def change_restaurant_passkey(
    payload: PasskeyChange,
    restaurant_id: int = Depends(require_restaurant_id),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    if not codes_match(payload.current_code, getattr(restaurant, "access_code_hash", "")):
        raise HTTPException(400, "Current passkey is wrong")
    if normalize_code(payload.current_code).upper() == normalize_code(payload.new_code).upper():
        raise HTTPException(400, "Choose a different passkey")
    restaurant.access_code_hash = hash_code(payload.new_code)
    db.commit()
    return {"ok": True}


@app.get("/api/admin/ai-status")
def ai_status(_session: dict = Depends(require_shop)):
    return health_snapshot()


@app.get("/api/menu")
def menu(restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    rows = (
        db.query(MenuItem)
        .options(joinedload(MenuItem.category))
        .filter(MenuItem.restaurant_id == restaurant_id, MenuItem.available.is_(True))
        .all()
    )
    deals_rows = db.query(Deal).filter_by(restaurant_id=restaurant_id, available=True).all()
    categories = db.query(Category).filter_by(restaurant_id=restaurant_id).order_by(Category.sort_order, Category.id).all()
    return {
        "restaurant": restaurant_payload(restaurant),
        "categories": [{"id": c.id, "name": c.name} for c in categories],
        "items": [item_payload(i) for i in rows],
        "deals": [deal_payload(d) for d in deals_rows],
    }


@app.post("/api/admin/categories")
def add_category(restaurant_id: int, payload: CategoryCreate, db: Session = Depends(get_db), _session: dict = Depends(require_shop)):
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    name = " ".join(payload.name.split())
    if not name:
        raise HTTPException(400, "Enter a category name")
    existing = db.query(Category).filter_by(restaurant_id=restaurant_id).all()
    if any(row.name.lower() == name.lower() for row in existing):
        raise HTTPException(400, "That category already exists")
    sort_order = max((row.sort_order or 0 for row in existing), default=0) + 1
    category = Category(restaurant_id=restaurant_id, name=name, sort_order=sort_order)
    db.add(category)
    db.commit()
    db.refresh(category)
    return {"id": category.id, "name": category.name}


def _category_for_shop(db: Session, restaurant_id: int, category_id: int) -> Category:
    category = db.query(Category).filter_by(id=category_id, restaurant_id=restaurant_id).first()
    if not category:
        raise HTTPException(400, "Choose a category from this restaurant")
    return category


@app.post("/api/admin/menu")
def add_menu_item(restaurant_id: int, payload: MenuItemWrite, db: Session = Depends(get_db), _session: dict = Depends(require_shop)):
    _category_for_shop(db, restaurant_id, payload.category_id)
    item = MenuItem(
        restaurant_id=restaurant_id,
        name=payload.name,
        description=payload.description,
        price=payload.price,
        category_id=payload.category_id,
        sizes=payload.sizes,
        available=payload.available,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    load_menu_cache()
    return item_payload(item)


@app.patch("/api/admin/menu/{item_id}")
def update_menu_item(item_id: int, restaurant_id: int, payload: MenuItemUpdate, db: Session = Depends(get_db), _session: dict = Depends(require_shop)):
    item = db.query(MenuItem).filter_by(id=item_id, restaurant_id=restaurant_id).first()
    if not item:
        raise HTTPException(404, "Item not found")
    if payload.name is not None:
        item.name = payload.name.strip() or item.name
    if payload.description is not None:
        item.description = payload.description
    if payload.price is not None:
        item.price = payload.price
    if payload.category_id is not None:
        _category_for_shop(db, restaurant_id, payload.category_id)
        item.category_id = payload.category_id
    if payload.sizes is not None:
        item.sizes = payload.sizes
    if payload.available is not None:
        item.available = payload.available
    db.commit()
    db.refresh(item)
    load_menu_cache()
    return item_payload(item)


@app.delete("/api/admin/menu/{item_id}")
def delete_menu_item(item_id: int, restaurant_id: int, db: Session = Depends(get_db), _session: dict = Depends(require_shop)):
    item = db.query(MenuItem).filter_by(id=item_id, restaurant_id=restaurant_id).first()
    if not item:
        raise HTTPException(404, "Item not found")
    item.available = False
    db.commit()
    load_menu_cache()
    return {"status": "success", "message": "Menu item disabled successfully!"}


@app.post("/api/admin/deals")
def create_deal(restaurant_id: int, payload: DealCreate, db: Session = Depends(get_db), _session: dict = Depends(require_shop)):
    deal = Deal(
        restaurant_id=restaurant_id,
        name=payload.name,
        description=payload.description,
        price=payload.price,
        items_snapshot=payload.items_snapshot,
        available=True,
    )
    db.add(deal)
    db.commit()
    db.refresh(deal)
    load_menu_cache()
    return deal_payload(deal)


@app.delete("/api/admin/deals/{deal_id}")
def delete_deal(deal_id: int, restaurant_id: int, db: Session = Depends(get_db), _session: dict = Depends(require_shop)):
    deal = db.query(Deal).filter_by(id=deal_id, restaurant_id=restaurant_id).first()
    if not deal:
        raise HTTPException(404, "Deal not found")
    deal.available = False
    db.commit()
    load_menu_cache()
    return {"status": "success", "message": "Deal disabled successfully!"}


@app.get("/api/orders")
def orders(restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    return [serialize_order(o) for o in db.query(Order).filter_by(restaurant_id=restaurant_id).order_by(Order.created_at.desc()).limit(200).all()]


@app.post("/api/orders")
def create_order(payload: OrderCreate, db: Session = Depends(get_db), session: dict = Depends(read_session)):
    restaurant_id = resolve_restaurant_id(session, payload.restaurant_id)
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    if payload.fulfillment not in {"pickup", "delivery"}:
        raise HTTPException(422, "fulfillment must be pickup or delivery")
    if payload.fulfillment == "delivery" and not payload.address.strip():
        raise HTTPException(422, "Delivery address is required")
    snapshots = []
    subtotal = Decimal("0.00")
    for line in payload.lines:
        item = db.query(MenuItem).filter_by(id=line.item_id, restaurant_id=restaurant_id, available=True).first()
        if not item:
            raise HTTPException(422, f"Menu item {line.item_id} is unavailable")
        try:
            snap, total = calculate_line(item, line.quantity, line.size, line.addons)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        snapshots.append(snap)
        subtotal += total
    subtotal = money(subtotal)
    fee = delivery_fee_for(restaurant, payload.fulfillment)
    total = money(subtotal + fee)
    order = Order(
        restaurant_id=restaurant.id,
        order_number="RA-" + uuid.uuid4().hex[:8].upper(),
        customer_name=payload.customer_name.strip() or "Customer",
        customer_phone=payload.customer_phone,
        source="api",
        fulfillment=payload.fulfillment,
        address=payload.address,
        status="pending",
        items_snapshot=snapshots,
        subtotal=subtotal,
        delivery_fee=fee,
        total=total,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return serialize_order(order)


@app.patch("/api/orders/{order_id}/status")
def update_status(order_id: int, payload: StatusUpdate, restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    order = db.query(Order).filter_by(id=order_id, restaurant_id=restaurant_id).first()
    if not order:
        raise HTTPException(404, "Order not found")
    if payload.status not in VALID_TRANSITIONS:
        raise HTTPException(422, "Unknown order status")
    if payload.status not in VALID_TRANSITIONS.get(order.status, set()):
        raise HTTPException(409, "Invalid status transition")
    order.status = payload.status
    order.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(order)
    return serialize_order(order)


def format_order_bill(order: Order, restaurant: Restaurant | None) -> str:
    name = (restaurant.name if restaurant else "Kitchen Board") or "Kitchen Board"
    currency = (restaurant.currency if restaurant else "PKR") or "PKR"
    when = order.created_at.strftime("%d %b %Y %I:%M %p") if order.created_at else ""
    kind = "Parcel / Pickup" if order.fulfillment == "pickup" else "Delivery"
    lines = [
        name,
        (restaurant.address if restaurant else "") or "",
        (restaurant.phone if restaurant else "") or "",
        "-" * 32,
        f"BILL  {order.order_number}",
        when,
        f"{order.customer_name}  {order.customer_phone or ''}".strip(),
        f"{kind}  {order.address or ''}".strip(),
        "-" * 32,
    ]
    for item in order.items_snapshot or []:
        label = f"{item.get('quantity', 1)}x {item.get('name') or 'Item'}"
        size = item.get("size")
        if size:
            label += f" ({size})"
        amount = f"{currency} {item.get('line_total') or item.get('price') or ''}"
        lines.append(f"{label[:22]:<22} {amount}")
    lines.extend([
        "-" * 32,
        f"{'Subtotal':<22} {currency} {order.subtotal}",
        f"{'Delivery':<22} {currency} {order.delivery_fee}",
        f"{'TOTAL':<22} {currency} {order.total}",
        "-" * 32,
        "Thank you / Shukriya",
        "",
    ])
    return "\n".join(line for line in lines if line is not None)


def attached_printer_name() -> str:
    if settings.bill_printer_name:
        return settings.bill_printer_name
    script = (
        "$skip='PDF|XPS|Fax|OneNote|Microsoft Print to PDF';"
        "$all=Get-CimInstance Win32_Printer | Where-Object { $_.Name -notmatch $skip };"
        "$pick=$all | Where-Object { $_.Default } | Select-Object -First 1;"
        "if(-not $pick){ $pick=$all | Select-Object -First 1 };"
        "if($pick){ $pick.Name }"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True, text=True, timeout=12
    )
    name = (result.stdout or "").strip()
    if not name:
        raise RuntimeError("No attached printer found. Set a real printer as default in Windows.")
    return name


def print_order_bill(order: Order, restaurant: Restaurant | None) -> tuple[bool, str]:
    try:
        printer = attached_printer_name()
        bill = format_order_bill(order, restaurant)
        handle, path = tempfile.mkstemp(prefix=f"{order.order_number}-", suffix=".txt")
        os.close(handle)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(bill)
        command = (
            f"$p={json.dumps(path)}; $n={json.dumps(printer)}; "
            "Get-Content -Raw -Encoding UTF8 $p | Out-Printer -Name $n"
        )
        sent = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True, text=True, timeout=20
        )
        try:
            os.remove(path)
        except OSError:
            pass
        if sent.returncode != 0:
            raise RuntimeError((sent.stderr or sent.stdout or "Print failed").strip())
        return True, printer
    except Exception as exc:
        print("Silent bill print failed:", exc)
        return False, ""


def order_status_reply(order: Order | None, restaurant: Restaurant) -> str:
    if not order:
        return (
            "Is number par koi recent order nahi mila. Naya order ke liye 'menu' likhein. / "
            "No recent order on this chat. Type menu to order."
        )
    num = order.order_number
    status = (order.status or "").replace("_", " ")
    if order.status in {"pending", "pending_confirmation"}:
        body = (
            f"Aapka order *{num}* abhi *pending* hai — kitchen jald confirm karegi. / "
            f"Your order is pending on the kitchen board."
        )
    elif order.status == "confirmed":
        body = (
            f"Aapka order *{num}* *confirm* ho chuka hai — kitchen ne receive kar liya. / "
            f"Your order is confirmed."
        )
    else:
        body = f"Aapka order *{num}* — status: *{status}*."
    if order.status in {"pending", "pending_confirmation", "confirmed"}:
        eta = (
            "Andaza: delivery 35–50 minute, parcel/pickup 20–30 minute (rush par thora zyada). / "
            "Estimate: delivery 35–50 min, pickup 20–30 min."
        )
        if order.fulfillment == "pickup":
            eta = "Andaza: 20–30 minute ready. / Estimate: ready in about 20–30 minutes."
        body += f"\n\n{eta}"
    items = ", ".join(f"{s.get('quantity', 1)}x {s.get('name')}" for s in (order.items_snapshot or [])[:6])
    if items:
        body += f"\n• Items: {items}"
    body += f"\n• *Total: {restaurant.currency} {order.total}*"
    return body


def finalize_whatsapp_order(
    db: Session,
    convo: Conversation,
    restaurant: Restaurant,
    cart: dict,
    payload: ChatRequest,
    snapshots: list,
    subtotal,
    fee,
    total_bill,
) -> Order:
    """Save the order as pending. Printing runs after this returns."""
    active_phone = cart.get("phone") if is_valid_pk_mobile(cart.get("phone")) else None
    new_order = Order(
        restaurant_id=restaurant.id,
        order_number="RA-" + uuid.uuid4().hex[:8].upper(),
        customer_name="WhatsApp Customer" if payload.customer_key != "dashboard-demo-customer" else "Dashboard Demo",
        customer_phone=active_phone or payload.customer_key,
        whatsapp_key=payload.customer_key,
        source="whatsapp",
        fulfillment=cart.get("fulfillment"),
        address=cart.get("address") or "Parcel / Pickup",
        status="pending",
        items_snapshot=snapshots,
        subtotal=subtotal,
        delivery_fee=fee,
        total=total_bill,
    )
    db.add(new_order)
    convo.cart = empty_cart()
    convo.messages = []
    db.commit()
    db.refresh(new_order)
    return new_order


PRINT_WAIT_SECONDS = 8


def print_and_confirm_order(order_id: int) -> tuple[bool, str]:
    """Print on a side thread so a slow printer does not hold the chat request open."""
    from .db import SessionLocal
    db = SessionLocal()
    try:
        order = db.get(Order, order_id)
        if not order:
            return False, ""
        restaurant = db.get(Restaurant, order.restaurant_id)
        printed, printer = print_order_bill(order, restaurant)
        if printed and order.status in {"pending", "pending_confirmation"}:
            order.status = "confirmed"
            order.updated_at = datetime.now(timezone.utc)
            db.commit()
        return printed, printer
    finally:
        db.close()


def await_order_print(order_id: int) -> tuple[bool, str]:
    box: dict = {}

    def run():
        box["result"] = print_and_confirm_order(order_id)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(PRINT_WAIT_SECONDS)
    if "result" in box:
        return box["result"]
    return False, ""


def deliver_customer_text(restaurant_id: int, customer_key: str, message: str) -> None:
    key = (customer_key or "").strip()
    if not key or key == "dashboard-demo-customer" or key.startswith("dashboard-"):
        return
    try:
        gateway_send(restaurant_id, key, message)
    except Exception as exc:
        print("WhatsApp delivery skipped:", exc)


def latest_order_for_customer(db: Session, restaurant_id: int, customer_key: str):
    rows = db.query(Order).filter_by(restaurant_id=restaurant_id).order_by(Order.created_at.desc()).limit(40).all()
    key = (customer_key or "").strip()
    for order in rows:
        if key and key in {(order.customer_phone or "").strip(), (getattr(order, "whatsapp_key", "") or "").strip()}:
            return order
    return None


def short_menu_reply(restaurant: Restaurant, db: Session) -> str:
    items = db.query(MenuItem).options(joinedload(MenuItem.category)).filter_by(restaurant_id=restaurant.id, available=True).all()
    deals = db.query(Deal).filter_by(restaurant_id=restaurant.id, available=True).all()
    if not items and not deals:
        return (
            f"*{restaurant.name}* — is shop ka menu database mein abhi khali hai. "
            "Dashboard se apne items aur deals add karein.\n\n"
            f"This shop's menu is empty in the database — add items in the dashboard."
        )
    grouped: dict[str, list] = {}
    for item in items:
        grouped.setdefault(item.category.name if item.category else "Other", []).append(item)

    parts = [f"Welcome to {restaurant.name}!"]
    for category, rows in grouped.items():
        sample = rows[:3]
        lines = []
        for item in sample:
            if item.sizes:
                size_bits = " · ".join(f"{label} {restaurant.currency} {price}" for label, price in item.sizes.items())
                lines.append(f"• {item.name} — {size_bits}")
            else:
                lines.append(f"• {item.name} — {restaurant.currency} {item.price}")
        extra = f" (+{len(rows) - 3} more)" if len(rows) > 3 else ""
        parts.append(f"\n*{category}*{extra}\n" + "\n".join(lines))

    if deals:
        deal_lines = "\n".join([f"• *{d.name}*: {restaurant.currency} {d.price}" for d in deals[:4]])
        parts.append(f"\n*Deals*\n{deal_lines}")

    parts.append("\nItem ka naam likhein, jaise “1 large margherita”.")
    return "\n".join(parts).strip()


def prepare_menu_customer_reply(
    restaurant: Restaurant,
    db: Session,
    *,
    kind: str = "full",
    lead: str = "",
) -> tuple[str, list | None]:
    """Photos only from this restaurant's folder; otherwise a text menu from this restaurant's DB rows."""
    if not (restaurant.menu_photos or []):
        seed_legacy_photos(restaurant)
        if restaurant.menu_photos:
            attributes.flag_modified(restaurant, "menu_photos")
            db.flush()
    if sanitize_restaurant_menu_photos(restaurant):
        attributes.flag_modified(restaurant, "menu_photos")
        db.flush()
    images = menu_images_for(restaurant, kind)
    if images:
        intro = (lead or "").strip() or (
            f"*{restaurant.name}* — yeh hamara menu hai. Item ya deal ka naam likhein. / "
            "Here is our menu — type an item or deal name."
        )
        return intro, images
    body = short_menu_reply(restaurant, db)
    if (lead or "").strip():
        body = f"{lead.strip()}\n\n{body}"
    if "Photo menu not uploaded" not in body:
        body = f"{body}{menu_photos_missing_hint(restaurant)}"
    return body.strip(), None


def summarize_cart(cart: dict, restaurant: Restaurant, db: Session):
    snapshots = []
    summary = []
    subtotal = Decimal("0.00")
    for line in cart.get("lines") or []:
        if line.get("is_deal"):
            line_total = Decimal(str(line["price"])) * line["quantity"]
            snapshots.append({"name": line["name"], "quantity": line["quantity"], "price": str(line["price"]), "size": "Deal"})
            subtotal += line_total
            summary.append(f"• {line['quantity']}x {line['name']} (Deal)")
        else:
            item_obj = db.get(MenuItem, line["item_id"])
            if not item_obj or not item_obj.available:
                continue
            snap, line_total = calculate_line(item_obj, line["quantity"], line.get("size"), [])
            snapshots.append(snap)
            subtotal += line_total
            summary.append(f"• {snap['quantity']}x {snap['name']} ({snap.get('size') or 'Standard'})")
    fulfillment = cart.get("fulfillment")
    fee = delivery_fee_for(restaurant, fulfillment or "pickup")
    return snapshots, summary, money(subtotal), fee, money(subtotal + fee)


def cached_item(cached_items, item_id):
    return next((i for i in cached_items if i.get("id") == item_id), None)


def apply_pending_qty(lines, cart):
    qty = (cart or {}).get("pending_qty")
    if not lines or not qty or qty <= 1:
        return lines
    adjusted = []
    for line in lines:
        copy = dict(line)
        if copy.get("quantity", 1) == 1:
            copy["quantity"] = qty
        adjusted.append(copy)
    cart["pending_qty"] = None
    return adjusted


def apply_category_hints(lines, cart, cached_items):
    category = (cart or {}).get("pending_category")
    if not category or not lines:
        return lines
    size = cart.get("pending_category_size")
    qty = cart.get("pending_category_qty")
    used = False
    adjusted = []
    for line in lines:
        copy = dict(line)
        item = cached_item(cached_items, copy.get("item_id"))
        item_cat = ((item or {}).get("category") or "").strip().lower()
        if item and item_cat == str(category).strip().lower():
            if qty and (copy.get("quantity") or 1) == 1:
                copy["quantity"] = qty
            if size and not copy.get("size"):
                for label in (item.get("sizes") or {}):
                    if str(label).lower() == str(size).lower():
                        copy["size"] = label
                        break
            used = True
        adjusted.append(copy)
    if used:
        cart["pending_category"] = None
        cart["pending_category_size"] = None
        cart["pending_category_qty"] = None
        cart["pending_qty"] = None
        cart["pending_size"] = None
    return adjusted


def with_notes(notes: str, text: str) -> str:
    if notes:
        return f"{notes}\n\n{text}"
    return text


def split_size_needed(lines, cached_items):
    ready, waiting = [], []
    for line in lines:
        if line.get("is_deal") or line.get("size"):
            ready.append(line)
            continue
        item = cached_item(cached_items, line.get("item_id"))
        if item and len(item.get("sizes") or {}) > 1:
            waiting.append((line, item))
        else:
            ready.append(line)
    return ready, waiting


def save_turn(convo, history, user_text, reply, cart, poll=None, images=None):
    provider = ""
    model = ""
    if isinstance(cart, dict):
        provider = str(cart.pop("_agent_provider", "") or "")
        model = str(cart.pop("_agent_model", "") or "")
    assistant = {"role": "assistant", "content": reply, "at": now_iso()}
    if provider:
        assistant["provider"] = provider
    if model:
        assistant["model"] = model
    if poll:
        assistant["poll"] = poll
    if images:
        assistant["images"] = [img.get("caption") or img.get("path") for img in images]
    history.extend([
        {"role": "user", "content": user_text, "at": now_iso()},
        assistant,
    ])
    convo.messages = history[-80:]
    convo.cart = cart or empty_cart()
    attributes.flag_modified(convo, "cart")
    attributes.flag_modified(convo, "messages")
    convo.updated_at = datetime.now(timezone.utc)
    payload = {
        "reply": reply,
        "poll": poll,
        "handoff": convo.handoff,
        "messages": convo.messages,
        "conversation_id": convo.id,
    }
    if images:
        payload["images"] = images
    return payload


def return_poll(convo, history, user_text, reply, cart, poll, db):
    prefix = (cart or {}).pop("_agent_prefix", "") or ""
    if prefix and prefix not in (reply or ""):
        reply = f"{prefix}\n\n{reply}".strip()
    cart["pending_poll"] = {
        "kind": poll["kind"],
        "options": poll["options"],
        "category": poll.get("category"),
    }
    payload_out = save_turn(convo, history, user_text, reply, cart, poll)
    db.commit()
    return payload_out


@app.post("/api/chat")
async def chat(payload: ChatRequest, db: Session = Depends(get_db), session: dict = Depends(read_chat_principal)):
    restaurant_id = resolve_chat_restaurant_id(session, payload.restaurant_id)
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    if sanitize_restaurant_menu_photos(restaurant):
        attributes.flag_modified(restaurant, "menu_photos")
        db.commit()
        db.refresh(restaurant)

    convo = db.query(Conversation).filter_by(restaurant_id=restaurant.id, customer_key=payload.customer_key).first()
    if not convo:
        convo = Conversation(restaurant_id=restaurant.id, customer_key=payload.customer_key, messages=[], handoff=False, cart=empty_cart())
        db.add(convo)
        db.flush()

    cart = convo.cart or empty_cart()
    reply = ""
    agent_reply_prefix = ""
    user_text = payload.message
    pending_kind = ((cart.get("pending_poll") or {}).get("kind"))
    choice = resolve_poll_choice(user_text, cart)
    if choice:
        user_text = choice
        cart["pending_poll"] = None
    raw_low = (payload.message or "").lower().strip()
    checkout_control = raw_low in {
        "no", "no / nahi", "nahi", "nahin", "na",
        "yes", "yes / haan", "haan", "han",
        "parcel", "delivery", "pickup", "confirm",
    } or raw_low.startswith("confirm")
    plan = None
    agent_natural = ""
    low = user_text.lower().strip()
    is_greeting = low in {
        "hi", "hello", "hey", "assalamualaykum", "assalamu alaykum", "assalamualaikum",
        "assalam o alaikum", "assalam o alaykum", "aoa", "slam", "salam",
    }
    history = list(convo.messages or [])
    if is_greeting:
        recent_order = latest_order_for_customer(db, restaurant.id, payload.customer_key)
        cart_has_lines = bool((cart or {}).get("lines"))
        order_still_open = recent_order and recent_order.status in {"pending", "pending_confirmation"}
        if not cart_has_lines and not order_still_open:
            convo.messages = []
            cart = empty_cart()
            convo.cart = cart
            attributes.flag_modified(convo, "cart")
            attributes.flag_modified(convo, "messages")
            db.commit()
            history = []

    if convo.handoff:
        reply = "Aap ki guftagu humari team ke sath connect kar di gayi hai. Barae karam wait karein."
    else:
        if not MENU_CACHE.get(restaurant.id):
            load_menu_cache()
        cached_items = MENU_CACHE.get(restaurant.id, [])
        cached_deals = DEALS_CACHE.get(restaurant.id, [])
        if agent_mode_enabled() and not choice and not (checkout_control and cart.get("lines")):
            last = latest_order_for_customer(db, restaurant.id, payload.customer_key)
            last_order = None
            if last:
                last_order = {
                    "order_number": last.order_number,
                    "status": last.status,
                    "fulfillment": last.fulfillment,
                    "total": str(last.total),
                    "items": [
                        f"{row.get('quantity')}x {row.get('name')}"
                        for row in (last.items_snapshot or [])[:8]
                    ],
                }
            plan = await run_agent_turn(
                payload.message,
                restaurant_name=restaurant.name,
                currency=restaurant.currency,
                delivery_fee=str(restaurant.delivery_fee if restaurant.delivery_fee is not None else "0"),
                cached_items=cached_items,
                cached_deals=cached_deals,
                cart=cart,
                history=history,
                last_order=last_order,
            )
        if plan:
            if plan.handoff:
                convo.handoff = True
            if plan.clear_cart:
                cart = empty_cart()
                convo.cart = cart
            if plan.provider:
                cart["_agent_provider"] = plan.provider
                cart["_agent_model"] = plan.model
            if plan.fulfillment or plan.address or plan.phone:
                cart = merge_cart(cart, [], plan.fulfillment, plan.address, plan.phone, False)
                convo.cart = cart
            if plan.show_menu:
                reply, images = prepare_menu_customer_reply(
                    restaurant, db, kind="full", lead=(plan.reply or "").strip()
                )
                payload_out = save_turn(convo, history, payload.message, reply, cart, images=images)
                db.commit()
                return payload_out
            if plan.show_deals:
                reply, images = prepare_menu_customer_reply(
                    restaurant, db, kind="deals", lead=(plan.reply or "").strip()
                )
                payload_out = save_turn(convo, history, payload.message, reply, cart, images=images)
                db.commit()
                return payload_out
            if plan.handoff:
                reply = plan.reply or "Theek hai, staff ko bhej diya. Woh yahin reply karenge."
                payload_out = save_turn(convo, history, payload.message, reply, cart)
                db.commit()
                return payload_out
            messy_order = looks_like_multi_item_order(payload.message)
            if plan.reply_only and not plan.order_phrase and not plan.order_phrases and not plan.confirm:
                if not messy_order:
                    focus = resolve_info_menu_focus(payload.message, cached_items)
                    focused = (focus or {}).get("items") or []
                    if len(focused) == 1:
                        cart["last_offered"] = {
                            "id": focused[0].get("id"),
                            "name": focused[0].get("name"),
                            "sizes": focused[0].get("sizes") or {},
                        }
                    reply = align_price_reply(payload.message, plan.reply, cached_items, restaurant.currency)
                    payload_out = save_turn(convo, history, payload.message, reply, cart)
                    db.commit()
                    return payload_out
            if plan.confirm and not plan.order_phrase and not plan.order_phrases:
                user_text = "confirm"
                low = "confirm"
                agent_reply_prefix = (plan.reply or "").strip()
            elif plan.order_phrases or plan.order_phrase:
                agent_natural = (plan.reply or "").strip()
                agent_reply_prefix = agent_natural
                if agent_reply_prefix:
                    cart["_agent_prefix"] = agent_reply_prefix
                    convo.cart = cart
                if plan.order_phrases:
                    user_text = "\n".join(parse_order_phrases_from_agent(None, plan.order_phrases))
                elif messy_order:
                    user_text = payload.message
                else:
                    user_text = plan.order_phrase or payload.message
                low = user_text.lower().strip()
                cart["pending_poll"] = None
                pending_kind = None
            elif plan.reply and not messy_order:
                reply = align_price_reply(payload.message, plan.reply, cached_items, restaurant.currency)
                payload_out = save_turn(convo, history, payload.message, reply, cart)
                db.commit()
                return payload_out

        is_order_inquiry = any(w in low for w in ("previous order", "pichla order", "my order", "order status", "bill", "history"))

        if not plan and order_status_inquiry(user_text):
            last_order = latest_order_for_customer(db, restaurant.id, payload.customer_key)
            reply = order_status_reply(last_order, restaurant)
        elif not plan and any(k in low for k in ("human", "agent", "staff", "representative", "insan")):
            convo.handoff = True
            reply = "Aap ki request note kar li gayi hai. Dashboard par staff ko dikh raha hai."
        elif not plan and is_order_inquiry:
            last_order = db.query(Order).filter_by(restaurant_id=restaurant.id, customer_phone=payload.customer_key).order_by(Order.created_at.desc()).first()
            if last_order:
                items_desc = ", ".join([f"{s['quantity']}x {s['name']}" for s in last_order.items_snapshot])
                reply = (
                    f"Aapka pichla order *{last_order.order_number}* yeh hai:\n"
                    f"• Items: {items_desc}\n• Status: {last_order.status.capitalize()}\n"
                    f"• *Kul Bill: {restaurant.currency} {last_order.total}*"
                )
            else:
                reply = "Aapka koi pichla order record nahi mila."
        elif not plan and is_greeting:
            salam = low in {
                "salam", "slam", "aoa", "assalamualaykum", "assalamu alaykum", "assalamualaikum",
                "assalam o alaikum", "assalam o alaykum",
            }
            greet = "Wa alaikum assalam!" if salam else "Hello!"
            reply = (
                f"{greet} Welcome to {restaurant.name}! Menu dekhne ke liye 'menu' likhein, "
                "ya item ka naam bhejein. / Type menu to see photos, or send an item name."
            )
        elif not plan and any(k in low for k in (
            "menu", "menu bhej", "menu bhejo", "send menu", "show menu", "menu card",
            "kya hai", "pics", "photos", "tasveer", "pic bhej", "pics bhejo",
        )):
            reply, images = prepare_menu_customer_reply(restaurant, db, kind="full")
            payload_out = save_turn(convo, history, user_text, reply, cart, images=images)
            db.commit()
            return payload_out
        elif not plan and re.fullmatch(r"(deals?|deals dikhao|show deals|deal list|deal dikhao)", low):
            reply, images = prepare_menu_customer_reply(restaurant, db, kind="deals")
            payload_out = save_turn(convo, history, user_text, reply, cart, images=images)
            db.commit()
            return payload_out
        elif not plan and chat_smalltalk(user_text):
            talk = chat_smalltalk(user_text)
            last_order = latest_order_for_customer(db, restaurant.id, payload.customer_key)
            if talk == "thanks":
                reply = (
                    "Shukriya! Hum WhatsApp par update bhej denge jab order ready hoga. / "
                    "You're welcome. We'll message you here when the order is ready."
                )
            elif talk == "waiting":
                if not last_order:
                    reply = "Abhi koi active order nahi mila. Item likhein ya 'menu' bhejein. / No active order found. Send an item or type menu."
                elif last_order.status in {"pending", "pending_confirmation"}:
                    reply = f"Aapka order *{last_order.order_number}* pending hai — kitchen jald confirm karegi. / Your order is pending."
                elif last_order.status == "confirmed":
                    reply = f"Aapka order *{last_order.order_number}* confirm ho chuka hai. / Your order is confirmed."
                else:
                    reply = f"Aapka last order *{last_order.order_number}* — {last_order.status.replace('_', ' ')}."
            else:
                reply = "Theek hai. / Noted."
        else:
            if not plan:
                if is_offer_accept(payload.message) and (cart.get("last_offered") or {}).get("name"):
                    user_text = f"1 {cart['last_offered']['name']}"
                    low = user_text.lower().strip()
                    cart["pending_poll"] = None
                    pending_kind = None
                info_early = try_customer_info_reply(
                    user_text, cart, cached_items, cached_deals, restaurant.currency
                )
                if info_early:
                    focus = resolve_info_menu_focus(payload.message, cached_items)
                    focused = (focus or {}).get("items") or []
                    if len(focused) == 1:
                        cart["last_offered"] = {
                            "id": focused[0].get("id"),
                            "name": focused[0].get("name"),
                            "sizes": focused[0].get("sizes") or {},
                        }
                    reply = info_early
                    payload_out = save_turn(convo, history, payload.message, reply, cart)
                    db.commit()
                    return payload_out

            answered_more = pending_kind == "more" and more_choice(user_text)
            if pending_kind == "more" and answered_more == "yes":
                categories = menu_categories(cached_items)
                if len(categories) >= 2:
                    poll = category_poll(cached_items)
                    return return_poll(convo, history, user_text, poll_text(poll), cart, poll, db)
                if categories:
                    user_text = categories[0]
                    low = user_text.lower().strip()
                else:
                    cart["more_done"] = True
                    answered_more = "no"
            parsed = empty_parse()
            if pending_kind == "more" and answered_more == "no":
                cart["more_done"] = True
            else:
                parsed = parse_order_request(
                    user_text, cached_items, cached_deals, UNAVAILABLE_CACHE.get(restaurant.id, [])
                )
            notes = format_item_notes(parsed["unknown"], parsed["unavailable"])
            if "<" in notes or ">" in notes:
                notes = re.sub(r"<[^>]*>", "", notes)
            new_lines = parsed["lines"]
            fulfillment, address, phone, reset = parsed["fulfillment"], parsed["address"], parsed["phone"], parsed["reset"]
            if not new_lines:
                new_lines = apply_pending_size(user_text, cart)

            family = detect_family_request(user_text, cached_items) if not new_lines else None
            if family:
                asked = parsed["category_asks"][0] if parsed["category_asks"] else {}
                cart["pending_category_size"] = asked.get("size")
                cart["pending_qty"] = asked.get("quantity") or 1
                poll = family_poll(family)
                return return_poll(convo, history, user_text, notes or poll["question"], cart, poll, db)

            category_ask = parsed["category_asks"][0] if parsed["category_asks"] else None
            if not new_lines and not category_ask and not fulfillment and not address and not phone and not reset:
                if not parsed["unknown"] and not parsed["unavailable"]:
                    category_ask = detect_category_request(user_text, cached_items)

            if category_ask:
                cart["pending_category"] = category_ask["category"]
                cart["pending_category_qty"] = category_ask.get("quantity") or 1
                cart["pending_category_size"] = category_ask.get("size")
                cart["pending_qty"] = category_ask.get("quantity") or 1
                if category_ask.get("size"):
                    cart["pending_size"] = category_ask["size"]
                if len(category_ask["items"]) == 1:
                    only = category_ask["items"][0]
                    new_lines = new_lines + [{
                        "is_deal": False,
                        "item_id": only["id"],
                        "quantity": category_ask.get("quantity") or 1,
                        "size": category_ask.get("size"),
                    }]
                    category_ask = None

            new_lines = apply_category_hints(new_lines, cart, cached_items)
            if not cart.get("pending_category"):
                new_lines = apply_pending_qty(new_lines, cart)
            if cart.get("held_lines") and new_lines and not category_ask:
                new_lines = new_lines + list(cart.get("held_lines") or [])
                cart["held_lines"] = None
            ready_lines, waiting_sizes = split_size_needed(new_lines, cached_items)
            if category_ask and len(category_ask["items"]) > 1:
                if waiting_sizes:
                    cart["held_lines"] = [line for line, _item in waiting_sizes]
                if ready_lines:
                    cart = merge_cart(cart, ready_lines, fulfillment, address, phone, reset)
                    convo.cart = cart
                poll = flavor_poll(category_ask["category"], category_ask["items"])
                return return_poll(convo, history, user_text, notes or poll["question"], cart, poll, db)

            waiting_for_phone = cart.get("fulfillment") == "delivery" and cart.get("lines") and not is_valid_pk_mobile(cart.get("phone"))
            if (
                not new_lines and not fulfillment and not address and not phone and not reset
                and (parsed["unknown"] or parsed["unavailable"])
                and not (waiting_for_phone and looks_like_phone_attempt(user_text))
            ):
                info_mid = try_customer_info_reply(
                    user_text, cart, cached_items, cached_deals, restaurant.currency
                )
                ai = None
                if not info_mid and not looks_like_wellbeing(payload.message):
                    ai = await menu_aware_chat(
                        user_text,
                        restaurant.name,
                        restaurant.currency,
                        cached_items,
                        cached_deals,
                        cart,
                        history,
                    )
                if info_mid:
                    reply = info_mid
                elif agent_natural:
                    reply = agent_natural
                elif ai:
                    reply = ai.strip()
                elif looks_like_wellbeing(payload.message):
                    reply = (
                        "Alhamdulillah theek hon, aap sunain. Kya order karun? / "
                        "I'm good, thanks. What would you like to order?"
                    )
                elif notes and re.search(r"[\d<]|\n", payload.message or ""):
                    reply = notes
                elif notes or ai_unavailable():
                    reply = (
                        "Mujhe yeh menu par nahi mila. Pizza, burger, ya deal ka naam likh dein. / "
                        "I couldn't match that to the menu. Send an item or deal name."
                        if notes
                        else
                        "Maazrat, assistant is waqt reply nahi kar pa raha. "
                        "Thori dair baad dobara likhein, ya item ka naam seedha bhej dein. / "
                        "Sorry, the assistant is briefly unavailable. Please try again shortly, or send the item name."
                    )
                else:
                    names = ", ".join(i["name"] for i in cached_items[:8])
                    if parsed["unknown"]:
                        reply = notes or (
                            "Yeh hamare menu par nahi hai, lekin hum pizzas, burgers, drinks aur deals serve karte hain. "
                            f"'menu' likhein ya koi item choose karein (jaise {names.split(',')[0]}). / "
                            "That's not on our menu — type menu or pick an item from our list."
                        )
                    else:
                        reply = with_notes(
                            notes,
                            f"Available: {names}. Item ka naam likhein, ya 'menu' bhejein. / Type an available item, or send menu.",
                        )
                payload_out = save_turn(convo, history, user_text, reply, cart)
                db.commit()
                return payload_out
            if waiting_sizes and not ready_lines:
                line, item = waiting_sizes[0]
                cart["pending_item"] = {
                    "item_id": item["id"],
                    "quantity": line.get("quantity") or 1,
                    "sizes": item.get("sizes") or {},
                    "name": item["name"],
                }
                poll = size_poll(item)
                return return_poll(convo, history, user_text, notes or poll["question"], cart, poll, db)

            if waiting_sizes:
                line, item = waiting_sizes[0]
                cart["pending_item"] = {
                    "item_id": item["id"],
                    "quantity": line.get("quantity") or 1,
                    "sizes": item.get("sizes") or {},
                    "name": item["name"],
                }

            if any(line.get("size") for line in ready_lines):
                cart["pending_item"] = None

            if ready_lines:
                cart["more_done"] = False
            cart = merge_cart(cart, ready_lines, fulfillment, address, phone, reset)
            if pending_kind == "more" and answered_more == "no":
                cart["more_done"] = True
            convo.cart = cart
            poll_confirm = pending_kind == "confirm" and low.startswith("confirm")
            is_confirmation = poll_confirm or any(
                re.search(r"\b" + pat + r"\b", low)
                for pat in ("confirm", "confirm krdo", "krdo", "bhej do", "sahi ha", "theek ha", "kardo", "kar do")
            )
            active_phone = cart.get("phone") if is_valid_pk_mobile(cart.get("phone")) else None
            needs_delivery_phone = cart.get("fulfillment") == "delivery" and not active_phone
            phone_prompt = (
                "Delivery ke liye mobile number likhein. 11 digits, 03 se shuru "
                "(example: 03001234567). / Send your mobile number. It must be 11 digits and start with 03."
            )
            phone_invalid = (
                "Yeh number valid nahi. 11 digits honi chahiye aur 03 se start. Example: 03001234567. / "
                "That number is not valid. It must be 11 digits and start with 03."
            )

            if reset and not cart.get("lines"):
                cart["pending_item"] = None
                cart["pending_qty"] = None
                reply = "Cart clear ho gaya. Naya item likhein, ya 'menu' bhejein. / Cart cleared. Send a new item or type menu."
            elif low in {"change", "change order", "badlo", "badal"}:
                reply = "Theek hai. Naya item likhein, ya cancel se cart clear karein. / Send a new item, or type cancel to clear the cart."
            elif is_confirmation:
                if not cart.get("lines"):
                    reply = "Cart khali hai. Pehle item ka naam likhein. / Cart is empty. Send an item name first."
                elif not cart.get("fulfillment"):
                    poll = fulfillment_poll()
                    return return_poll(convo, history, user_text, poll_text(poll), cart, poll, db)
                elif cart.get("fulfillment") == "delivery" and not cart.get("address"):
                    reply = "Delivery ke liye apna address likhein (house / street / colony). / Please send your delivery address."
                elif needs_delivery_phone:
                    reply = phone_invalid if looks_like_phone_attempt(user_text) else phone_prompt
                else:
                    try:
                        snapshots, summary, subtotal, fee, total_bill = summarize_cart(cart, restaurant, db)
                        if not snapshots:
                            reply = "Cart ke items available nahi. 'menu' likh kar dobara try karein. / Those items are unavailable. Type menu and try again."
                        else:
                            new_order = finalize_whatsapp_order(
                                db, convo, restaurant, cart, payload, snapshots, subtotal, fee, total_bill
                            )
                            printed, printer = await_order_print(new_order.id)
                            if printed:
                                print(f"Printed {new_order.order_number} on {printer}")
                            items_desc = ", ".join([f"{s['quantity']}x {s['name']}" for s in snapshots])
                            fulfillment_label = "Parcel" if new_order.fulfillment == "pickup" else "Delivery"
                            if printed:
                                reply = (
                                    f"Order confirm ho gaya / Order confirmed: *{new_order.order_number}*\n\n"
                                    f"• Items: {items_desc}\n"
                                    f"• Type: {fulfillment_label} ({new_order.address})\n"
                                    f"• Mobile: {new_order.customer_phone}\n"
                                    f"• *Kul Bill / Total: {restaurant.currency} {total_bill}*\n\nShukriya! / Thank you!"
                                )
                            else:
                                reply = (
                                    f"Order receive ho gaya / Order received: *{new_order.order_number}*\n\n"
                                    f"• Items: {items_desc}\n"
                                    f"• Type: {fulfillment_label} ({new_order.address})\n"
                                    f"• Mobile: {new_order.customer_phone}\n"
                                    f"• *Kul Bill / Total: {restaurant.currency} {total_bill}*\n\n"
                                    "Kitchen board par pending hai. / It is pending on the kitchen board."
                                )
                            return {"reply": reply, "poll": None, "handoff": convo.handoff, "messages": [], "conversation_id": convo.id}
                    except Exception as exc:
                        print("Order error:", exc)
                        reply = "Order process karne mein masla hua. Dobara koshish karein. / Could not place the order. Please try again."
            elif cart.get("lines"):
                snapshots, summary, subtotal, fee, total_bill = summarize_cart(cart, restaurant, db)
                items_summary = "\n".join(summary)
                if waiting_sizes:
                    poll = size_poll(waiting_sizes[0][1])
                    canned = with_notes(notes, f"Aapka order / Your order:\n{items_summary}\n\n{poll['question']}")
                    reply = (agent_reply_prefix or "").strip() or canned
                    return return_poll(convo, history, user_text, reply, cart, poll, db)
                if not cart.get("more_done"):
                    poll = more_poll()
                    canned = with_notes(notes, f"Aapka order / Your order:\n{items_summary}\n\n{poll['question']}")
                    reply = (agent_reply_prefix or "").strip() or canned
                    return return_poll(convo, history, user_text, reply, cart, poll, db)
                if not cart.get("fulfillment"):
                    poll = fulfillment_poll()
                    reply = with_notes(notes, f"Aapka order / Your order:\n{items_summary}\n\n{poll['question']}")
                    return return_poll(convo, history, user_text, reply, cart, poll, db)
                if cart.get("fulfillment") == "delivery" and not cart.get("address"):
                    reply = with_notes(notes, f"Aapka order / Your order:\n{items_summary}\n\nDelivery address likhein (house / street / colony). / Please send your delivery address.")
                elif needs_delivery_phone:
                    extra = phone_invalid if looks_like_phone_attempt(user_text) else phone_prompt
                    reply = with_notes(notes, f"Aapka order / Your order:\n{items_summary}\n\n{extra}")
                else:
                    fulfillment_label = "Parcel" if cart.get("fulfillment") == "pickup" else "Delivery"
                    reply = with_notes(notes, (
                        f"Aapka order / Your order:\n\n{items_summary}\n\n"
                        f"• Type: {fulfillment_label}\n"
                        f"• Mobile: {active_phone}\n"
                        f"• Delivery Fee: {restaurant.currency} {fee}\n"
                        f"• *Kul Bill / Total: {restaurant.currency} {total_bill}*"
                    ))
                    poll = confirm_poll()
                    return return_poll(convo, history, user_text, reply, cart, poll, db)
            elif notes:
                ai = await menu_aware_chat(
                    user_text,
                    restaurant.name,
                    restaurant.currency,
                    cached_items,
                    cached_deals,
                    cart,
                    history,
                )
                if ai:
                    reply = ai.strip()
                else:
                    names = ", ".join(i["name"] for i in cached_items[:8])
                    reply = with_notes(
                        notes,
                        f"Available: {names}. Item ka naam likhein, ya 'menu' bhejein. / Type an available item, or send menu."
                    )
            else:
                ai = await menu_aware_chat(
                    user_text,
                    restaurant.name,
                    restaurant.currency,
                    cached_items,
                    cached_deals,
                    cart,
                    history,
                )
                reply = ai or "Aap kya order karna chahte hain? 'menu' likhein. / What would you like to order? Type menu."

    if agent_reply_prefix and reply and agent_reply_prefix not in reply:
        reply = f"{agent_reply_prefix}\n\n{reply}".strip()
    payload_out = save_turn(convo, history, payload.message if agent_reply_prefix else user_text, reply, cart)
    db.commit()
    return payload_out


@app.get("/api/conversations")
def conversations(restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    rows = db.query(Conversation).filter_by(restaurant_id=restaurant_id).order_by(Conversation.updated_at.desc()).all()
    return [serialize_convo(c) for c in rows]


@app.post("/api/conversations/{convo_id}/reply")
def staff_reply(convo_id: int, payload: ConversationReply, restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    convo = db.query(Conversation).filter_by(id=convo_id, restaurant_id=restaurant_id).first()
    if not convo:
        raise HTTPException(404, "Conversation not found")
    messages = list(convo.messages or [])
    messages.append({"role": "assistant", "content": payload.message, "at": now_iso(), "staff": True})
    convo.messages = messages[-80:]
    convo.updated_at = datetime.now(timezone.utc)
    db.commit()
    deliver_customer_text(restaurant_id, convo.customer_key, payload.message)
    return serialize_convo(convo)


@app.patch("/api/conversations/{convo_id}/handoff")
def set_handoff(convo_id: int, payload: HandoffUpdate, restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    convo = db.query(Conversation).filter_by(id=convo_id, restaurant_id=restaurant_id).first()
    if not convo:
        raise HTTPException(404, "Conversation not found")
    convo.handoff = payload.handoff
    messages = list(convo.messages or [])
    note = "Staff ne baat sambhal li hai." if payload.handoff else "Bot wapas active hai. Order continue karein."
    messages.append({"role": "assistant", "content": note, "at": now_iso(), "staff": True})
    convo.messages = messages[-80:]
    convo.updated_at = datetime.now(timezone.utc)
    db.commit()
    deliver_customer_text(restaurant_id, convo.customer_key, note)
    return serialize_convo(convo)


@app.get("/api/reports/summary")
def summary(restaurant_id: int = Depends(require_restaurant_id), db: Session = Depends(get_db)):
    rows = db.query(Order).filter_by(restaurant_id=restaurant_id).all()
    rest = db.get(Restaurant, restaurant_id)
    currency_val = rest.currency if rest else "PKR"
    active_count = sum(o.status in {"pending", "pending_confirmation"} for o in rows)
    completed_count = sum(o.status == "confirmed" for o in rows)
    gross_val = money(sum((Decimal(str(o.total)) for o in rows if o.status != "cancelled"), Decimal("0.00")))
    return {
        "orders": len(rows),
        "active_orders": active_count,
        "completed_orders": completed_count,
        "gross_order_value": str(gross_val),
        "currency": currency_val,
        "demo_mode": settings.demo_mode,
    }


@app.get("/webhooks/whatsapp")
def verify_whatsapp(mode: str = Query(default="", alias="hub.mode"), token: str = Query(default="", alias="hub.verify_token"), challenge: str = Query(default="", alias="hub.challenge")):
    if not settings.whatsapp_enabled:
        raise HTTPException(503, "WhatsApp disabled")
    if mode == "subscribe" and hmac.compare_digest(token, settings.whatsapp_verify_token):
        return int(challenge) if challenge.isdigit() else challenge
    raise HTTPException(403, "Verification failed")


@app.post("/webhooks/whatsapp")
async def receive_whatsapp(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    if not settings.whatsapp_enabled:
        raise HTTPException(503, "WhatsApp disabled")
    json.loads(raw or b"{}")
    return {"status": "accepted"}


@app.get("/media/{restaurant_id}/{filename}")
def media_file(
    restaurant_id: int,
    filename: str,
    session: dict = Depends(read_session),
    db: Session = Depends(get_db),
):
    tenant_id = resolve_restaurant_id(session, restaurant_id)
    restaurant = db.get(Restaurant, tenant_id)
    if restaurant is None:
        raise HTTPException(404, "Photo not found")
    try:
        path = registered_photo_path(restaurant, filename)
        if not path.is_file():
            raise FileNotFoundError
    except (FileNotFoundError, UnsafePhotoPath):
        raise HTTPException(404, "Photo not found") from None
    headers = {
        "Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    return FileResponse(path, headers=headers)
