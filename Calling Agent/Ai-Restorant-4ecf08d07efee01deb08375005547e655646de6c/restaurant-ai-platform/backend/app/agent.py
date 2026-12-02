"""LLM-first restaurant agent: natural language understanding with menu-grounded actions."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .ai_provider import run_turn
from .config import settings


@dataclass
class AgentPlan:
    reply: str = ""
    reply_only: bool = False
    order_phrase: str | None = None
    order_phrases: list[str] = field(default_factory=list)
    confirm: bool = False
    show_menu: bool = False
    show_deals: bool = False
    handoff: bool = False
    clear_cart: bool = False
    fulfillment: str | None = None
    address: str | None = None
    phone: str | None = None
    provider: str = ""
    model: str = ""


AGENT_SYSTEM = """You are the WhatsApp cashier for this one restaurant. Understand Roman Urdu, Urdu, English, typos, and half sentences the way a person at the counter would.

Talk like a person. Match the customer's language. One to four short lines. No bilingual templates, no "not on our menu" unless they named something that really is not on the menu, and do not mention polls, buttons, or an old question unless they are answering that question.

You can see the menu, the current cart, and the recent chat. Use only those names and prices. Never invent an item, a price, or a delivery time.

You may call search_menu, get_item, list_deals, get_cart, get_previous_order, or delivery_info before answering. Those tools only read the database. They do not add items, change the cart, or place an order. Say what should happen in the JSON below. The kitchen system applies order_phrase once.

Return ONE JSON object only:
{
  "reply": "what the customer should read",
  "reply_only": true when nothing should be added to the cart,
  "order_phrase": null or one kitchen line (single item only),
  "order_phrases": null or a list such as ["1 Chicken Thunder Zinger", "1 Crunchy Wrap", "1 Regular Plain Fries", "1 Cold Drink 1 Litre"],
  "confirm": true only when they want to place the current cart,
  "show_menu": true when they want the menu photos,
  "show_deals": true when they want the deals photos,
  "handoff": true when they want a human,
  "clear_cart": true when they want the cart emptied,
  "fulfillment": null or "delivery" or "pickup",
  "address": null or the delivery address they gave,
  "phone": null or the mobile number they gave
}

How to judge the message:
- A greeting, thanks, or small talk only needs a human reply. Do not add anything. "THANK YOU SO MUCH" is thanks, not an item.
- "Bhai kuch acha suggest karo" asks for a suggestion from the real menu. Reply only.
- A price, deal contents, add-on, or availability question only needs a reply. Quote the matching database price. Do not add the item unless they asked you to.
- "ya kr do", "ak", "yehi", "woh large wala", "that one" means the item you just talked about. Set order_phrase to that exact menu name and quantity (ak/ek = 1, do = 2).
- "Kal wala pizza dobara bhej do" means order the same item again from the previous order, if it is still on the menu.
- If they change the subject while a question is open, answer the new subject. Do not treat their words as a dish.
- Messy mixed orders ("ak burger ak wrap fries or coke"): use order_phrases with one line per item using exact menu names. reply_only false. Do not send only the last item.
- order_phrase is only when they add a single new item. For several items in one message, use order_phrases instead.
- Set confirm only when they clearly want to place the current cart, not when they say "do that item".
- Complaints and requests for a person set handoff true.
- Match the customer's language: Roman Urdu, Urdu, English, or a mix. Sound like a person at the counter, not a command menu.
"""


READ_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_menu",
            "description": "Find menu items by words the customer used. Prices are from the database.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_item",
            "description": "Read one menu item, including sizes and add-ons. Does not add it to the cart.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_deals",
            "description": "Read current deals and their database prices.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_cart",
            "description": "Read the current cart. Does not change it.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_previous_order",
            "description": "Read the latest order for this customer. Does not create an order.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delivery_info",
            "description": "Read the delivery fee and the restaurant's stated time estimate.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def _clean_args(arguments: dict, allowed: set[str]) -> dict | None:
    if not isinstance(arguments, dict):
        return None
    if set(arguments) - allowed:
        return None
    return arguments


def _item_view(item: dict, currency: str) -> dict:
    addons = []
    for addon in item.get("addons") or []:
        if isinstance(addon, dict):
            addons.append({"name": addon.get("name") or "", "price": addon.get("price")})
    return {
        "name": item.get("name") or "",
        "category": item.get("category") or "",
        "price": item.get("price"),
        "sizes": item.get("sizes") or {},
        "addons": addons,
        "currency": currency,
    }


def make_tool_executor(
    cached_items: list,
    cached_deals: list,
    cart: dict,
    currency: str,
    delivery_fee: str,
    last_order: dict | None,
):
    """Read-only tools. Cart changes and orders stay in the normal checkout path."""

    def execute(name: str, arguments: dict) -> dict:
        if name == "search_menu":
            args = _clean_args(arguments, {"query"})
            if args is None or not str(args.get("query") or "").strip():
                return {"ok": False, "error": "query is required"}
            query = str(args["query"]).strip()[:80].lower()
            words = [word for word in re.findall(r"[a-z0-9]+", query) if len(word) > 1]
            matches = []
            for item in cached_items or []:
                hay = f"{item.get('name') or ''} {item.get('category') or ''}".lower()
                if words and all(word in hay for word in words[:4]):
                    matches.append(_item_view(item, currency))
                if len(matches) >= 8:
                    break
            return {"ok": True, "items": matches}
        if name == "get_item":
            args = _clean_args(arguments, {"name"})
            if args is None or not str(args.get("name") or "").strip():
                return {"ok": False, "error": "name is required"}
            wanted = str(args["name"]).strip().lower()
            for item in cached_items or []:
                if str(item.get("name") or "").strip().lower() == wanted:
                    return {"ok": True, "item": _item_view(item, currency)}
            return {"ok": False, "error": "item not on this menu"}
        if name == "list_deals":
            if _clean_args(arguments, set()) is None:
                return {"ok": False, "error": "no arguments"}
            deals = [
                {
                    "name": deal.get("name") or "",
                    "price": deal.get("price"),
                    "description": deal.get("description") or "",
                    "currency": currency,
                }
                for deal in (cached_deals or [])[:12]
            ]
            return {"ok": True, "deals": deals}
        if name == "get_cart":
            if _clean_args(arguments, set()) is None:
                return {"ok": False, "error": "no arguments"}
            return {"ok": True, "cart": _cart_summary(cart)}
        if name == "get_previous_order":
            if _clean_args(arguments, set()) is None:
                return {"ok": False, "error": "no arguments"}
            if not last_order:
                return {"ok": True, "found": False}
            return {"ok": True, "found": True, "order": last_order}
        if name == "delivery_info":
            if _clean_args(arguments, set()) is None:
                return {"ok": False, "error": "no arguments"}
            return {
                "ok": True,
                "currency": currency,
                "delivery_fee": delivery_fee,
                "delivery_estimate": "35-50 minutes",
                "pickup_estimate": "20-30 minutes",
                "note": "Quote these figures only. Do not promise a faster time.",
            }
        return {"ok": False, "error": "unknown tool"}

    return execute


def _cart_summary(cart: dict | None) -> dict:
    cart = cart or {}
    lines = []
    for line in cart.get("lines") or []:
        lines.append(
            {
                "qty": line.get("quantity") or 1,
                "item_id": line.get("item_id"),
                "deal_id": line.get("deal_id"),
                "size": line.get("size"),
                "name": line.get("name"),
            }
        )
    return {
        "lines": lines,
        "fulfillment": cart.get("fulfillment"),
        "address": cart.get("address"),
        "phone": cart.get("phone"),
        "pending_poll": cart.get("pending_poll"),
    }


def _menu_blob(cached_items: list, cached_deals: list, currency: str, limit: int = 100) -> list:
    rows = []
    for item in (cached_items or [])[:limit]:
        rows.append(
            {
                "name": item.get("name"),
                "category": item.get("category"),
                "price": item.get("price"),
                "sizes": item.get("sizes") or {},
            }
        )
    deals = [
        {"name": d.get("name"), "price": d.get("price")}
        for d in (cached_deals or [])[:12]
    ]
    return {"currency": currency, "items": rows, "deals": deals}


def parse_agent_json(raw: str | None) -> dict | None:
    if not raw:
        return None
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```\s*$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return None
        try:
            data = json.loads(match.group())
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


def plan_from_dict(data: dict) -> AgentPlan:
    ff = data.get("fulfillment")
    if ff not in (None, "delivery", "pickup"):
        ff = None
    return AgentPlan(
        reply=str(data.get("reply") or "").strip(),
        reply_only=bool(data.get("reply_only")),
        order_phrase=(str(data.get("order_phrase")).strip() if data.get("order_phrase") else None),
        order_phrases=[
            str(p).strip()
            for p in (data.get("order_phrases") or [])
            if p is not None and str(p).strip()
        ],
        confirm=bool(data.get("confirm")),
        show_menu=bool(data.get("show_menu")),
        show_deals=bool(data.get("show_deals")),
        handoff=bool(data.get("handoff")),
        clear_cart=bool(data.get("clear_cart")),
        fulfillment=ff,
        address=(str(data.get("address")).strip() if data.get("address") else None),
        phone=(str(data.get("phone")).strip() if data.get("phone") else None),
    )


def _price_tokens(item: dict) -> list[str]:
    raw = []
    if item.get("price") not in (None, ""):
        raw.append(item.get("price"))
    for value in (item.get("sizes") or {}).values():
        raw.append(value)
    tokens = []
    for value in raw:
        text = str(value).strip()
        if not text:
            continue
        tokens.append(text.split(".")[0])
    return tokens


def align_price_reply(message: str, reply: str, cached_items: list, currency: str) -> str:
    """Keep Gemini's wording when it used the real price. Otherwise send the database price."""
    from .cart import format_items_price_list, is_price_inquiry, resolve_info_menu_focus

    if not is_price_inquiry(message):
        return reply
    focus = resolve_info_menu_focus(message, cached_items)
    rows = (focus or {}).get("items") or []
    if not rows:
        return reply
    text = reply or ""
    if all(any(token and token in text for token in _price_tokens(item)) for item in rows[:6]):
        return text
    body = format_items_price_list(rows, currency, limit=8)
    return body or text


def agent_mode_enabled() -> bool:
    mode = (getattr(settings, "agent_mode", None) or "primary").lower()
    return mode in {"primary", "1", "true", "on", "llm_first"}


async def run_agent_turn(
    user_text: str,
    *,
    restaurant_name: str,
    currency: str,
    delivery_fee: str,
    cached_items: list,
    cached_deals: list,
    cart: dict,
    history: list,
    last_order: dict | None = None,
) -> AgentPlan | None:
    if not agent_mode_enabled():
        return None

    recent = []
    for msg in (history or [])[-10:]:
        role = msg.get("role") or "user"
        content = (msg.get("content") or "")[:200]
        recent.append(f"{role}: {content}")

    context = {
        "restaurant": restaurant_name,
        "currency": currency,
        "delivery_fee": delivery_fee,
        "menu": _menu_blob(cached_items, cached_deals, currency),
        "cart": _cart_summary(cart),
        "previous_order": last_order,
        "recent_chat": recent,
        "customer_message": user_text,
    }
    messages = [
        {"role": "system", "content": AGENT_SYSTEM},
        {
            "role": "user",
            "content": "Use the JSON context below. Read tools first if you need a fact, then return the JSON object only.\n\n"
            f"CONTEXT_JSON:\n{json.dumps(context, ensure_ascii=False)}\n",
        },
    ]
    execute = make_tool_executor(
        cached_items, cached_deals, cart, currency, delivery_fee, last_order
    )
    turn = await run_turn(
        messages,
        tools=READ_TOOLS,
        execute=execute,
        json_mode=True,
        temperature=0.35,
        accept=lambda text: parse_agent_json(text) is not None,
    )
    if turn is None:
        return None
    data = parse_agent_json(turn.text)
    if not data:
        return None
    plan = plan_from_dict(data)
    plan.provider = turn.provider
    plan.model = turn.model
    if not plan.reply and not plan.order_phrase and not plan.confirm and not plan.show_menu:
        return None
    return plan
