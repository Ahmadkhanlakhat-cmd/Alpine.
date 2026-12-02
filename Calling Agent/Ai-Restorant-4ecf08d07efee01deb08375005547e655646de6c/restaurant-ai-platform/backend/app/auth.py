import hashlib
import hmac
import time
from fastapi import Depends, Header, HTTPException, Query

from .config import settings
from .gateway_credentials import CredentialStoreError, active_token, credential_path, read_store, valid_token

TOKEN_TTL = 60 * 60 * 24 * 14
TOKEN_CLOCK_SKEW = 60


def normalize_code(code: str) -> str:
    return " ".join((code or "").strip().split())


def hash_code(code: str) -> str:
    raw = f"{settings.auth_secret}:{normalize_code(code).upper()}"
    return hashlib.sha256(raw.encode()).hexdigest()


def codes_match(code: str, stored_hash: str | None) -> bool:
    if not stored_hash:
        return False
    return hmac.compare_digest(hash_code(code), stored_hash)


def make_token(role: str, restaurant_id: int | None) -> str:
    rid = restaurant_id if restaurant_id is not None else 0
    issued = int(time.time())
    payload = f"{role}:{rid}:{issued}"
    sig = hmac.new(settings.auth_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{payload}:{sig}"


def parse_token(token: str | None) -> dict:
    if not token:
        raise HTTPException(401, "Sign in with an access code")
    parts = token.split(":")
    if len(parts) != 4:
        raise HTTPException(401, "Session expired. Sign in again.")
    role, rid, issued, sig = parts
    payload = f"{role}:{rid}:{issued}"
    expected = hmac.new(settings.auth_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    if not sig.isascii() or not hmac.compare_digest(sig, expected):
        raise HTTPException(401, "Session expired. Sign in again.")
    try:
        age = int(time.time()) - int(issued)
        restaurant_id = int(rid)
    except ValueError as exc:
        raise HTTPException(401, "Session expired. Sign in again.") from exc
    if not -TOKEN_CLOCK_SKEW <= age <= TOKEN_TTL:
        raise HTTPException(401, "Session expired. Sign in again.")
    if role == "shop" and restaurant_id > 0:
        return {"role": role, "restaurant_id": restaurant_id}
    if role == "super" and restaurant_id == 0:
        return {"role": role, "restaurant_id": None}
    raise HTTPException(401, "Invalid dashboard session")


def read_session(authorization: str | None = Header(default=None)) -> dict:
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    return parse_token(token)


def _gateway_tenant(token: str, tenants: dict | None = None) -> int | None:
    if not valid_token(token, "in"):
        return None
    if tenants is None:
        try:
            tenants = read_store(credential_path())["tenants"]
        except CredentialStoreError:
            return None
    for tenant_id, entry in tenants.items():
        expected = active_token(entry)
        if expected and hmac.compare_digest(token, expected):
            return int(tenant_id)
    return None


def require_gateway_session_lookup(
    x_gateway_control_token: list[str] | None = Header(default=None),
    x_gateway_tenant_token: list[str] | None = Header(default=None),
    authorization: str | None = Header(default=None),
    x_gateway_secret: str | None = Header(default=None),
) -> int:
    if (authorization is None and x_gateway_secret is None
            and x_gateway_control_token and len(x_gateway_control_token) == 1
            and x_gateway_tenant_token and len(x_gateway_tenant_token) == 1):
        token = x_gateway_control_token[0]
        if valid_token(token, "ctl"):
            try:
                store = read_store(credential_path())
            except CredentialStoreError:
                raise HTTPException(401, "Invalid gateway credentials") from None
            control = active_token(store["control"])
            if control and hmac.compare_digest(control, token):
                tenant_id = _gateway_tenant(x_gateway_tenant_token[0], store["tenants"])
                if tenant_id is not None:
                    return tenant_id
    raise HTTPException(401, "Invalid gateway credentials")


def assert_shop_restaurant(session: dict, restaurant_id: int) -> None:
    resolve_restaurant_id(session, restaurant_id)


def require_shop(restaurant_id: int | None = Query(default=None), session: dict = Depends(read_session)) -> dict:
    # AI status also uses this guard and needs no tenant when called by super-admin.
    if restaurant_id is not None or session.get("role") != "super":
        resolve_restaurant_id(session, restaurant_id)
    return session


def resolve_restaurant_id(session: dict, requested_id: int | None) -> int:
    role = session.get("role")
    own_id = session.get("restaurant_id")
    if role == "shop" and type(own_id) is int and own_id > 0:
        if requested_id is None or requested_id == own_id:
            return own_id
    elif role == "super" and own_id is None:
        if requested_id is None or requested_id < 1:
            raise HTTPException(422, "A positive restaurant_id is required")
        return requested_id
    raise HTTPException(403, "Not allowed for this shop")


def require_restaurant_id(
    restaurant_id: int | None = Query(default=None),
    session: dict = Depends(read_session),
) -> int:
    return resolve_restaurant_id(session, restaurant_id)


def require_whatsapp_shop_id(
    restaurant_id: int | None = Query(default=None),
    session: dict = Depends(read_session),
) -> int:
    if session.get("role") != "shop":
        raise HTTPException(403, "Only this shop can connect or disconnect WhatsApp")
    return resolve_restaurant_id(session, restaurant_id)


def read_chat_principal(
    authorization: str | None = Header(default=None),
    x_gateway_tenant_token: list[str] | None = Header(default=None),
    x_gateway_secret: str | None = Header(default=None),
    x_gateway_control_token: str | None = Header(default=None),
) -> dict:
    if any(value is not None for value in (x_gateway_tenant_token, x_gateway_secret, x_gateway_control_token)):
        if authorization is not None:
            raise HTTPException(400, "Use one chat authentication method")
        if (x_gateway_tenant_token is not None and len(x_gateway_tenant_token) == 1
                and x_gateway_secret is None and x_gateway_control_token is None):
            tenant_id = _gateway_tenant(x_gateway_tenant_token[0])
            if tenant_id is not None:
                return {"role": "gateway", "restaurant_id": tenant_id}
        raise HTTPException(401, "Invalid gateway credentials")
    return read_session(authorization)


def resolve_chat_restaurant_id(session: dict, requested_id: int | None) -> int:
    if session.get("role") == "gateway":
        if requested_id is None or requested_id < 1:
            raise HTTPException(422, "A positive restaurant_id is required")
        if requested_id != session["restaurant_id"]:
            raise HTTPException(403, "Not allowed for this shop")
        return session["restaurant_id"]
    return resolve_restaurant_id(session, requested_id)


def optional_session(authorization: str | None = Header(default=None)) -> dict | None:
    if not authorization:
        return None
    try:
        return read_session(authorization)
    except HTTPException:
        return None
