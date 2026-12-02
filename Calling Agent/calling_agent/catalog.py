"""Domain objects populated from the Restaurant AI Platform voice API."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

_BEVERAGE_WORDS = ("drink", "beverage", "shake", "smoothie", "soda", "juice", "tea", "coffee", "water")


def is_beverage_category(category: str) -> bool:
    lowered = category.casefold()
    return any(word in lowered for word in _BEVERAGE_WORDS)


@dataclass(frozen=True)
class MenuItem:
    id: str
    name: str
    aliases: tuple[str, ...]
    category: str
    price: Decimal | None = None
    sizes: dict[str, Decimal] = field(default_factory=dict)
    available: bool = True
    addons: tuple[tuple[str, Decimal], ...] = ()
    kind: str = "item"
    description: str = ""
    size_labels: dict[str, str] = field(default_factory=dict)

    def price_for(self, size: str | None) -> Decimal | None:
        if self.sizes:
            if size is None:
                return None
            return self.sizes.get(size.casefold())
        return self.price


@dataclass(frozen=True)
class Restaurant:
    id: str
    name: str
    numbers: tuple[str, ...]
    accepting_orders: bool
    delivery_fee: Decimal
    items: tuple[MenuItem, ...]
    categories: tuple[str, ...] = ()
    currency: str = "PKR"
    address: str = ""
    closed_reason: str = "The restaurant is not accepting orders right now."

    def item(self, item_id: str) -> MenuItem | None:
        return next((candidate for candidate in self.items if candidate.id == item_id), None)

    def foods(self) -> tuple[MenuItem, ...]:
        return tuple(item for item in self.items if item.available and not is_beverage_category(item.category))

    def drinks(self) -> tuple[MenuItem, ...]:
        return tuple(item for item in self.items if item.available and is_beverage_category(item.category))


def normalize_number(number: str) -> str:
    digits = "".join(character for character in number if character.isdigit())
    if digits.startswith("0") and len(digits) >= 10:
        return "92" + digits[1:]
    return digits
