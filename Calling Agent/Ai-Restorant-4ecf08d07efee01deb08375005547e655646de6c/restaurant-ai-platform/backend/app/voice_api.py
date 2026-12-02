"""Authenticated, phone-number-scoped API for the standalone Calling Agent."""

from __future__ import annotations

import hmac
import re
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .config import settings
from .db import get_db
from .models import Category, Deal, MenuItem, Order, Restaurant
from .services import calculate_line, delivery_fee_for, money

router = APIRouter(prefix="/api/internal/voice", tags=["calling-agent"])


class VoiceOrderLine(BaseModel):
    kind: Literal["item", "deal"]
    item_id: int = Field(gt=0, strict=True)
    expected_name: str = Field(min_length=1, max_length=160)
    expected_description: str = Field(default="", max_length=2000)
    quantity: int = Field(ge=1, le=50, strict=True)
    size: str | None = Field(default=None, max_length=32)
    addons: list[str] = Field(default_factory=list, max_length=10)


class VoiceOrderRequest(BaseModel):
    called_number: str = Field(min_length=5, max_length=32)
    idempotency_key: str = Field(min_length=8, max_length=96)
    customer_name: str = Field(default="Phone Customer", max_length=120)
    customer_phone: str = Field(default="", max_length=40)
    fulfillment: Literal["pickup", "delivery"]
    address: str = Field(default="", max_length=500)
    lines: list[VoiceOrderLine] = Field(min_length=1, max_length=30)
    expected_total: Decimal = Field(ge=0)


def require_voice_agent(
    x_voice_agent_key: str | None = Header(default=None, alias="X-Voice-Agent-Key"),
) -> None:
    expected = settings.voice_agent_api_key
    if not expected:
        raise HTTPException(503, "Calling Agent integration is not configured")
    if not x_voice_agent_key or not hmac.compare_digest(x_voice_agent_key, expected):
        raise HTTPException(401, "Calling Agent authentication failed")


def _normalized_number(value: str) -> str:
    digits = "".join(character for character in value if character.isdigit())
    if digits.startswith("0") and len(digits) >= 10:
        return "92" + digits[1:]
    return digits


def _restaurant_numbers(value: str | None) -> list[str]:
    if not value:
        return []
    numbers = []
    for part in re.split(r"[,;/|]", value):
        cleaned = part.strip()
        if _normalized_number(cleaned) and _normalized_number(cleaned) not in {
            _normalized_number(existing) for existing in numbers
        }:
            numbers.append(cleaned)
    return numbers


def _resolve_restaurant(db: Session, called_number: str) -> Restaurant:
    wanted = _normalized_number(called_number)
    if not wanted:
        raise HTTPException(422, "A valid restaurant phone number is required")
    matches = [
        restaurant for restaurant in db.query(Restaurant).order_by(Restaurant.id).all()
        if wanted in {_normalized_number(number) for number in _restaurant_numbers(restaurant.phone)}
    ]
    if not matches:
        raise HTTPException(404, "No restaurant is configured for this called number")
    if len(matches) > 1:
        raise HTTPException(409, "This phone number is assigned to multiple restaurants. Fix the restaurant phone mapping before taking calls.")
    return matches[0]


def _order_payload(order: Order) -> dict:
    return {
        "id": order.id,
        "order_number": order.order_number,
        "restaurant_id": order.restaurant_id,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "source": order.source,
        "fulfillment": order.fulfillment,
        "address": order.address,
        "status": order.status,
        "items": order.items_snapshot or [],
        "subtotal": str(order.subtotal),
        "delivery_fee": str(order.delivery_fee),
        "tax": str(order.tax),
        "total": str(order.total),
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }


@router.get("/restaurants", include_in_schema=False, dependencies=[Depends(require_voice_agent)])
def voice_restaurants(db: Session = Depends(get_db)) -> list[dict]:
    rows = []
    for restaurant in db.query(Restaurant).order_by(Restaurant.id).all():
        phone_numbers = _restaurant_numbers(restaurant.phone)
        if not phone_numbers:
            continue
        rows.append({
            "id": restaurant.id,
            "name": restaurant.name,
            "phone_numbers": phone_numbers,
            "currency": restaurant.currency or "PKR",
        })
    return rows


@router.get("/menu", include_in_schema=False, dependencies=[Depends(require_voice_agent)])
def voice_menu(
    called_number: str = Query(min_length=5, max_length=32),
    db: Session = Depends(get_db),
) -> dict:
    restaurant = _resolve_restaurant(db, called_number)
    items = (
        db.query(MenuItem)
        .options(joinedload(MenuItem.category))
        .join(Category, MenuItem.category_id == Category.id)
        .filter(MenuItem.restaurant_id == restaurant.id)
        .order_by(Category.sort_order, MenuItem.id)
        .all()
    )
    deals = (
        db.query(Deal)
        .filter(Deal.restaurant_id == restaurant.id)
        .order_by(Deal.id)
        .all()
    )
    available_items = [item for item in items if item.available]
    available_deals = [deal for deal in deals if deal.available]
    if not available_items and not available_deals:
        raise HTTPException(409, "This restaurant has no available menu items or deals. Add a menu in the platform before taking calls.")
    category_names = []
    seen = set()
    for item in available_items:
        category = item.category.name if item.category else "Other"
        if category not in seen:
            seen.add(category)
            category_names.append(category)
    if available_deals and "Deals" not in seen:
        category_names.append("Deals")

    item_rows = []
    for item in items:
        item_rows.append({
            "id": item.id,
            "kind": "item",
            "name": item.name,
            "description": item.description or "",
            "category": item.category.name if item.category else "Other",
            "price": str(item.price),
            "sizes": item.sizes or {},
            "addons": item.addons or [],
            "available": bool(item.available),
        })
    for deal in deals:
        item_rows.append({
            "id": deal.id,
            "kind": "deal",
            "name": deal.name,
            "description": deal.description or "",
            "category": "Deals",
            "price": str(deal.price),
            "sizes": {},
            "addons": [],
            "available": bool(deal.available),
        })
    return {
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "phone_numbers": _restaurant_numbers(restaurant.phone),
            "address": restaurant.address or "",
            "currency": restaurant.currency or "PKR",
            "delivery_fee": str(restaurant.delivery_fee or 0),
        },
        "categories": category_names,
        "items": item_rows,
    }


@router.post("/orders", include_in_schema=False, dependencies=[Depends(require_voice_agent)])
def create_voice_order(payload: VoiceOrderRequest, db: Session = Depends(get_db)) -> dict:
    restaurant = _resolve_restaurant(db, payload.called_number)
    prior = db.query(Order).filter_by(idempotency_key=payload.idempotency_key).first()
    if prior:
        if prior.restaurant_id != restaurant.id:
            raise HTTPException(409, "This call was already used for a different restaurant")
        return _order_payload(prior)
    if payload.fulfillment == "delivery" and not payload.address.strip():
        raise HTTPException(422, "Delivery address is required")

    snapshots = []
    subtotal = Decimal("0.00")
    for line in payload.lines:
        if line.kind == "item":
            item = db.query(MenuItem).filter_by(
                id=line.item_id, restaurant_id=restaurant.id, available=True,
            ).first()
            if not item:
                raise HTTPException(422, "A requested menu item is no longer available")
            if item.name != line.expected_name or (item.description or "") != line.expected_description:
                raise HTTPException(409, "A menu item changed during the call. Read the current menu and confirm the order again.")
            requested_size = line.size
            sizes = item.sizes or {}
            if sizes and requested_size:
                canonical_size = next((name for name in sizes if name.casefold() == requested_size.casefold()), None)
                if canonical_size is None:
                    raise HTTPException(422, f"Size '{requested_size}' is no longer available for {item.name}")
                requested_size = canonical_size
            elif sizes and not requested_size:
                raise HTTPException(422, f"Choose an available size for {item.name}")
            elif not sizes and requested_size:
                raise HTTPException(422, f"{item.name} does not have size options")
            addon_catalog = {str(addon.get("name", "")).casefold(): str(addon.get("name", "")) for addon in (item.addons or [])}
            canonical_addons = []
            for addon in line.addons:
                canonical = addon_catalog.get(addon.casefold())
                if not canonical:
                    raise HTTPException(422, f"An add-on is no longer available for {item.name}")
                if canonical not in canonical_addons:
                    canonical_addons.append(canonical)
            try:
                snapshot, line_total = calculate_line(item, line.quantity, requested_size, canonical_addons)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            snapshots.append(snapshot)
            subtotal += line_total
        else:
            deal = db.query(Deal).filter_by(
                id=line.item_id, restaurant_id=restaurant.id, available=True,
            ).first()
            if not deal:
                raise HTTPException(422, "A requested deal is no longer available")
            if deal.name != line.expected_name or (deal.description or "") != line.expected_description:
                raise HTTPException(409, "A deal changed during the call. Read the current menu and confirm the order again.")
            if line.size or line.addons:
                raise HTTPException(422, f"Deal '{deal.name}' does not accept size or add-on changes")
            unit_price = money(Decimal(str(deal.price)))
            line_total = money(unit_price * line.quantity)
            snapshots.append({
                "deal_id": deal.id,
                "name": deal.name,
                "description": deal.description or "",
                "quantity": line.quantity,
                "size": None,
                "addons": [],
                "unit_price": str(unit_price),
                "addons_unit_total": "0.00",
                "line_total": str(line_total),
            })
            subtotal += line_total

    subtotal = money(subtotal)
    fee = delivery_fee_for(restaurant, payload.fulfillment)
    total = money(subtotal + fee)
    if money(payload.expected_total) != total:
        raise HTTPException(409, "Menu prices or delivery fee changed during the call. The updated total must be read back and confirmed before placing this order.")

    order = Order(
        restaurant_id=restaurant.id,
        order_number="RA-" + uuid.uuid4().hex[:8].upper(),
        customer_name=payload.customer_name.strip() or "Phone Customer",
        customer_phone=payload.customer_phone.strip(),
        source="phone",
        idempotency_key=payload.idempotency_key,
        fulfillment=payload.fulfillment,
        address=payload.address.strip() or "Parcel / Pickup",
        status="pending",
        items_snapshot=snapshots,
        subtotal=subtotal,
        delivery_fee=fee,
        total=total,
    )
    db.add(order)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        prior = db.query(Order).filter_by(idempotency_key=payload.idempotency_key).first()
        if prior and prior.restaurant_id == restaurant.id:
            return _order_payload(prior)
        raise
    db.refresh(order)
    return _order_payload(order)
