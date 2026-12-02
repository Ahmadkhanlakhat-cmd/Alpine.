"""Service-to-service client for the existing Restaurant AI Platform API."""

from __future__ import annotations

import os
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import httpx

from calling_agent.catalog import MenuItem, Restaurant, normalize_number
from calling_agent.orders import Order, OrderError, OrderLine
from calling_agent.urdu import urdu_menu_name

PLATFORM_ROOT = (
    Path(__file__).resolve().parents[1]
    / "Ai-Restorant-4ecf08d07efee01deb08375005547e655646de6c"
    / "restaurant-ai-platform"
)


class PlatformAPIError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _shared_key() -> str:
    value = (os.getenv("VOICE_AGENT_API_KEY") or "").strip()
    if value:
        return value
    env_file = PLATFORM_ROOT / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, content = line.split("=", 1)
            if name.strip() == "VOICE_AGENT_API_KEY":
                return content.strip().strip("\"'").strip()
    except OSError:
        pass
    return ""


class PlatformClient:
    def __init__(self) -> None:
        self.base_url = (os.getenv("CALLING_AGENT_PLATFORM_URL") or "http://127.0.0.1:8000").rstrip("/")

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        api_key = _shared_key()
        if not api_key:
            raise PlatformAPIError(
                503,
                "Set VOICE_AGENT_API_KEY in the restaurant platform .env file, then restart both apps.",
            )
        headers = dict(kwargs.pop("headers", {}) or {})
        headers["X-Voice-Agent-Key"] = api_key
        try:
            response = httpx.request(
                method, f"{self.base_url}{path}", headers=headers, timeout=httpx.Timeout(8.0), **kwargs,
            )
        except httpx.RequestError as exc:
            raise PlatformAPIError(503, "Restaurant platform is unavailable. Start its backend on port 8000.") from exc
        try:
            body = response.json()
        except ValueError:
            body = {}
        if not response.is_success:
            detail = body.get("detail") if isinstance(body, dict) else None
            if isinstance(detail, list):
                detail = "; ".join(str(row.get("msg", row)) if isinstance(row, dict) else str(row) for row in detail)
            raise PlatformAPIError(response.status_code, str(detail or "Restaurant platform request failed"))
        return body

    def restaurants(self) -> list[dict[str, Any]]:
        rows = self._request("GET", "/api/internal/voice/restaurants")
        destinations = []
        for restaurant in rows:
            for number in restaurant.get("phone_numbers", []):
                destinations.append({
                    "id": str(restaurant["id"]),
                    "name": restaurant["name"],
                    "called_number": number,
                })
        return destinations

    def health(self) -> dict[str, Any]:
        """Report the shared platform connection without ever exposing its key."""
        try:
            destinations = self.restaurants()
        except PlatformAPIError as exc:
            return {"status": "unavailable", "detail": exc.message}
        return {"status": "connected", "restaurant_destinations": len(destinations)}

    def load_restaurant(self, called_number: str) -> Restaurant | None:
        payload = self._request(
            "GET", "/api/internal/voice/menu", params={"called_number": called_number},
        )
        data = payload.get("restaurant") or {}
        menu_rows = list(payload.get("items") or [])
        token_counts: dict[str, int] = {}
        for row in menu_rows:
            for token in _tokens(row.get("name", "")):
                token_counts[token] = token_counts.get(token, 0) + 1

        items = []
        for row in menu_rows:
            kind = row.get("kind", "item")
            name = str(row.get("name") or "")
            aliases = {name.casefold(), name.casefold().replace("&", "and"), urdu_menu_name(name).casefold()}
            aliases.update(token for token in _tokens(name) if len(token) >= 4 and token_counts.get(token) == 1)
            sizes: dict[str, Decimal] = {}
            size_labels: dict[str, str] = {}
            for label, amount in (row.get("sizes") or {}).items():
                key = _normalize_size(label)
                sizes[key] = _money(amount)
                size_labels[key] = str(label)
            addons = tuple(
                (str(addon.get("name", "")), _money(addon.get("price", 0)))
                for addon in (row.get("addons") or []) if addon.get("name")
            )
            items.append(MenuItem(
                id=f"{kind}:{row['id']}",
                name=name,
                aliases=tuple(sorted(aliases, key=len, reverse=True)),
                category=str(row.get("category") or "Other"),
                price=_money(row.get("price", 0)),
                sizes=sizes,
                available=bool(row.get("available", True)),
                addons=addons,
                kind=kind,
                description=str(row.get("description") or ""),
                size_labels=size_labels,
            ))

        numbers = tuple(str(number) for number in data.get("phone_numbers", []) if number)
        requested = normalize_number(called_number)
        if not any(normalize_number(number) == requested for number in numbers):
            raise PlatformAPIError(403, "The platform did not resolve this call to the requested restaurant number.")
        return Restaurant(
            id=str(data["id"]),
            name=str(data.get("name") or "Restaurant"),
            numbers=numbers,
            accepting_orders=True,
            delivery_fee=_money(data.get("delivery_fee", 0)),
            items=tuple(items),
            categories=tuple(str(category) for category in payload.get("categories", [])),
            currency=str(data.get("currency") or "PKR"),
            address=str(data.get("address") or ""),
        )

    def create_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/internal/voice/orders", json=payload)


def _tokens(value: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def _normalize_size(value: str) -> str:
    value = " ".join(str(value).casefold().split())
    value = re.sub(r"\s+", " ", value)
    return value


def _money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _money_text(value: Any) -> str:
    return format(_money(value), ".2f")


class PlatformOrderBook:
    """Send confirmed orders to the platform; it owns final prices and order state."""

    def __init__(self, client: PlatformClient) -> None:
        self.client = client

    def create(
        self,
        *,
        restaurant_id: str,
        restaurant_name: str,
        lines: list[OrderLine],
        fulfillment: str,
        address: str | None,
        delivery_fee: Decimal,
        idempotency_key: str,
        called_number: str | None = None,
    ) -> Order:
        if not called_number:
            raise OrderError("missing_restaurant", "The called restaurant number is missing.")
        expected_total = sum((line.total for line in lines), Decimal("0.00"))
        if fulfillment == "delivery":
            expected_total += delivery_fee
        expected_total = _money(expected_total)
        payload = {
            "called_number": called_number,
            "idempotency_key": idempotency_key,
            "customer_name": "Voice Customer",
            "customer_phone": "",
            "fulfillment": fulfillment,
            "address": address or "",
            "expected_total": _money_text(expected_total),
            "lines": [
                {
                    "kind": line.kind,
                    "item_id": int(line.item_id.split(":", 1)[1]),
                    "expected_name": line.name,
                    "expected_description": line.description,
                    "quantity": line.quantity,
                    "size": line.size,
                    "addons": line.addons,
                }
                for line in lines
            ],
        }
        try:
            saved = self.client.create_order(payload)
        except PlatformAPIError as exc:
            code = "menu_changed" if exc.status_code == 409 else "platform_error"
            raise OrderError(code, exc.message) from exc
        return Order(
            id=str(saved["order_number"]),
            restaurant_id=str(saved["restaurant_id"] or restaurant_id),
            restaurant_name=restaurant_name,
            lines=list(lines),
            fulfillment=fulfillment,
            address=address,
            delivery_fee=_money(saved.get("delivery_fee", 0)),
            total=_money(saved.get("total", expected_total)),
            idempotency_key=idempotency_key,
            platform_id=int(saved["id"]),
        )
