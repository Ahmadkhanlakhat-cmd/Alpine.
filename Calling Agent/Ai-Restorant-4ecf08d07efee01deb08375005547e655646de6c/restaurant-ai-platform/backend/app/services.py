from decimal import Decimal, ROUND_HALF_UP
from .ai_provider import run_turn

CENT = Decimal("0.01")
VALID_TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "pending_confirmation": {"confirmed", "cancelled"},
    "confirmed": {"cancelled"},
    "cancelled": set(),
    # legacy rows from older builds — staff can only confirm or cancel
    "preparing": {"confirmed", "cancelled"},
    "ready": {"confirmed", "cancelled"},
    "out_for_delivery": {"confirmed", "cancelled"},
    "completed": set(),
}

def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def delivery_fee_for(restaurant, fulfillment: str) -> Decimal:
    if fulfillment != "delivery":
        return Decimal("0.00")
    fee = restaurant.delivery_fee
    if fee is None:
        fee = Decimal("250")
    return money(Decimal(str(fee)))

def calculate_line(item, quantity: int, size: str | None, addons: list[str]):
    sizes = item.sizes or {}
    if size and size not in sizes:
        raise ValueError(f"Size '{size}' is not available for {item.name}")
    unit = Decimal(str(sizes[size])) if size else Decimal(str(item.price))
    addon_catalog = {str(a.get("name")): Decimal(str(a.get("price", 0))) for a in (item.addons or [])}
    unknown = set(addons) - set(addon_catalog)
    if unknown:
        raise ValueError(f"Unavailable add-on(s) for {item.name}: {', '.join(sorted(unknown))}")
    addon_total = sum((addon_catalog[a] for a in addons), Decimal("0"))
    line_total = money((unit + addon_total) * quantity)
    return {"item_id": item.id, "name": item.name, "quantity": quantity, "size": size, "addons": addons, "unit_price": str(money(unit)), "addons_unit_total": str(money(addon_total)), "line_total": str(line_total)}, line_total

def _menu_context_lines(cached_items: list, cached_deals: list, currency: str, limit: int = 45) -> str:
    lines = []
    for item in (cached_items or [])[:limit]:
        name = item.get("name") or ""
        cat = item.get("category") or ""
        sizes = item.get("sizes") or {}
        if sizes:
            bits = ", ".join(f"{k} {currency}{v}" for k, v in list(sizes.items())[:4])
            lines.append(f"- {name} ({cat}): {bits}")
        else:
            lines.append(f"- {name} ({cat}): {currency}{item.get('price', '')}")
    for deal in (cached_deals or [])[:6]:
        lines.append(f"- DEAL {deal.get('name')}: {currency}{deal.get('price', '')}")
    return "\n".join(lines)


async def menu_aware_chat(
    user_text: str,
    restaurant_name: str,
    currency: str,
    cached_items: list,
    cached_deals: list,
    cart: dict,
    history: list,
) -> str | None:
    pending = (cart or {}).get("pending_poll") or {}
    pending_note = ""
    if pending.get("options"):
        pending_note = (
            f"Waiting poll ({pending.get('kind')}): {', '.join(str(o) for o in pending.get('options', [])[:8])}. "
            "Customer can tap poll OR type item name."
        )
    recent = []
    for msg in (history or [])[-8:]:
        role = msg.get("role") or "user"
        content = (msg.get("content") or "")[:160]
        recent.append(f"{role}: {content}")
    menu_blob = _menu_context_lines(cached_items, cached_deals, currency)
    prompt = (
        f"Restaurant: {restaurant_name}. Currency: {currency}.\n"
        f"MENU (only use these prices, never invent):\n{menu_blob}\n"
        f"{pending_note}\n"
        f"Recent chat:\n" + "\n".join(recent) + "\n"
        f"Customer message: {user_text}\n\n"
        "Reply like a friendly human staff on WhatsApp. Use Roman Urdu and/or English. "
        "2-4 short lines max. If they ask prices or what's available, list relevant items with prices. "
        "If they want to order, tell them to type the item name or tap the poll. "
        "If something is not on the menu, say so kindly and suggest similar items from the menu. "
        "Do not use markdown headers or bullet symbols like #."
    )
    return await ask_ollama(prompt)


async def ask_ollama_chat(
    *,
    system: str,
    user: str,
    temperature: float = 0.4,
    json_mode: bool = False,
) -> str | None:
    turn = await run_turn(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        json_mode=json_mode,
        temperature=temperature,
    )
    return turn.text if turn else None


async def ask_ollama(prompt: str) -> str | None:
    return await ask_ollama_chat(
        system=(
            "You are a concise restaurant assistant on WhatsApp. "
            "Respond in brief, natural Roman Urdu or English. "
            "Quantities: ak/ek=1, do=2, teen=3, chaar=4, paanch=5. "
            "Never invent menu prices."
        ),
        user=prompt,
        temperature=0.4,
    )
