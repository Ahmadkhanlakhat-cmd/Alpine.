"""Authoritative order book for this agent.

The calling agent does not keep a second menu or price list. Orders are
created only here, and a repeated idempotency key returns the original
result instead of a second order.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4


class OrderError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class OrderLine:
    item_id: str
    name: str
    size: str | None
    quantity: int
    unit_price: Decimal
    addons: list[str] = field(default_factory=list)
    kind: str = "item"
    description: str = ""

    @property
    def total(self) -> Decimal:
        return (self.unit_price * self.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class Order:
    id: str
    restaurant_id: str
    restaurant_name: str
    lines: list[OrderLine]
    fulfillment: str
    address: str | None
    delivery_fee: Decimal
    total: Decimal
    idempotency_key: str
    channel: str = "phone"
    platform_id: int | None = None


@dataclass
class _StoredResult:
    order: Order | None
    error: OrderError | None


@dataclass
class OrderBook:
    """In-process stand-in for the shared order API."""

    orders: dict[str, Order] = field(default_factory=dict)
    by_key: dict[str, _StoredResult] = field(default_factory=dict)
    fail_next: bool = False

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
        existing = self.by_key.get(idempotency_key)
        if existing is not None:
            if existing.error is not None:
                raise OrderError(existing.error.code, existing.error.message)
            assert existing.order is not None
            return existing.order

        if self.fail_next:
            self.fail_next = False
            error = OrderError("temporary_failure", "The order service could not accept the order.")
            # A transient failure did not create an order; allow a safe retry
            # with the same key. Successful submissions remain idempotent.
            raise error

        if not lines:
            raise OrderError("missing_details", "The order has no items.")
        if fulfillment not in {"delivery", "pickup"}:
            raise OrderError("missing_details", "Delivery or pickup is required.")
        if fulfillment == "delivery" and not (address or "").strip():
            raise OrderError("missing_details", "A delivery address is required.")

        item_total = sum((line.total for line in lines), Decimal("0.00"))
        fee = delivery_fee if fulfillment == "delivery" else Decimal("0.00")
        total = (item_total + fee).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        order = Order(
            id=f"ord_{1001 + len(self.orders)}",
            restaurant_id=restaurant_id,
            restaurant_name=restaurant_name,
            lines=list(lines),
            fulfillment=fulfillment,
            address=address.strip() if address else None,
            delivery_fee=fee,
            total=total,
            idempotency_key=idempotency_key,
        )
        self.orders[order.id] = order
        self.by_key[idempotency_key] = _StoredResult(order=order, error=None)
        return order

    def get(self, restaurant_id: str, order_id: str) -> Order | None:
        order = self.orders.get(order_id)
        if order is None or order.restaurant_id != restaurant_id:
            return None
        return order
