"""Voice-order conversation flow using the platform menu and order adapter.

Call state is temporary; menu, prices and submitted orders belong to the platform.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from calling_agent.catalog import MenuItem, Restaurant, is_beverage_category
from calling_agent.nlu import (
    ItemMention,
    Parsed,
    detect_language,
    normalize,
    parse_utterance,
    resolve_menu_size,
    select_language,
)
from calling_agent.orders import Order, OrderBook, OrderError, OrderLine
from calling_agent.urdu import urdu_menu_name, urdu_number


def _reply(session: "CallSession", english: str, roman: str, urdu: str) -> str:
    if session.language == "pa":
        return _punjabi_reply(english)
    return {"en": english, "roman": roman, "ur": urdu}.get(session.language, english)


URDU_SIZES = {
    "small": "چھوٹا", "medium": "درمیانہ", "large": "بڑا", "xl": "ایکس ایل",
    "regular": "ریگولر", "half": "آدھا", "full": "پورا", "regular cup": "ریگولر کپ",
    "large cup": "بڑا کپ", "6 pcs": "چھ عدد", "12 pcs": "بارہ عدد", "3 pcs": "تین عدد",
    "9 pcs": "نو عدد", "tin": "ٹن", "500ml": "پانچ سو ملی لیٹر", "1 litre": "ایک لیٹر",
    "1.5 litre": "ڈیڑھ لیٹر", "2.25 litre": "دو اعشاریہ پچیس لیٹر",
}
URDU_QUANTITIES = {1: "ایک", 2: "دو", 3: "تین", 4: "چار", 5: "پانچ"}
URDU_CATEGORIES = {
    "classic pizza": "کلاسک پیزا", "signature pizza": "سگنیچر پیزا",
    "premium pizza": "پریمیم پیزا", "ultimate pizza": "الٹیمیٹ پیزا",
    "pasta": "پاستا", "burgers": "برگر", "sandwiches": "سینڈوچ",
    "wraps": "ریپ", "wings & rolls": "ونگز اور رول", "fries & chicken": "فرائز اور چکن",
    "shakes": "شیک", "drinks": "مشروبات", "deals": "ڈیلز",
}
URDU_CURRENCIES = {
    "PKR": "روپے", "RS": "روپے", "USD": "امریکی ڈالر", "EUR": "یورو",
    "SAR": "سعودی ریال", "AED": "درہم", "INR": "روپے",
}
URDU_SUBUNITS = {
    "PKR": "پیسے", "RS": "پیسے", "INR": "پیسے", "USD": "سینٹ",
    "EUR": "سینٹ", "SAR": "حلالے", "AED": "فلس",
}
URDU_CURRENCY_SINGULAR = {"PKR": "روپیہ", "RS": "روپیہ", "INR": "روپیہ"}


def _money(value: Decimal | int | str) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _amount_text(value: Decimal | int | str) -> str:
    amount = _money(value)
    return f"{amount:,.2f}".rstrip("0").rstrip(".")


def _display_item(session: "CallSession", item: MenuItem) -> str:
    return urdu_menu_name(item.name) if session.language == "ur" else item.name


def _display_size(session: "CallSession", size: str | None, item: MenuItem | None = None) -> str:
    if not size:
        return ""
    label = item.size_labels.get(size.casefold(), size) if item else size
    return URDU_SIZES.get(size.casefold(), urdu_menu_name(label)) if session.language == "ur" else label


def _display_addon(session: "CallSession", addon: str) -> str:
    return urdu_menu_name(addon) if session.language == "ur" else addon


def _display_category(session: "CallSession", category: str) -> str:
    return URDU_CATEGORIES.get(category.casefold(), urdu_menu_name(category)) if session.language == "ur" else category


def _urdu_price(session: "CallSession", amount: Decimal | int | str) -> str:
    value = _money(amount)
    whole = int(value)
    fractional = int((value - whole) * 100)
    currency = session.restaurant.currency.upper().replace(".", "")
    major = URDU_CURRENCIES.get(currency, urdu_menu_name(session.restaurant.currency))
    if whole == 1:
        major = URDU_CURRENCY_SINGULAR.get(currency, major)
    if fractional and currency in URDU_SUBUNITS:
        whole_text = f"{urdu_number(whole)} {major} اور " if whole else ""
        return f"{whole_text}{urdu_number(fractional)} {URDU_SUBUNITS[currency]}"
    amount_text = urdu_number(whole)
    if fractional:
        amount_text += " اعشاریہ " + urdu_number(fractional)
    return f"{amount_text} {major}"


def _is_beverage(item: MenuItem) -> bool:
    return is_beverage_category(item.category)


def _punjabi_reply(english: str) -> str:
    if english.startswith("What ") and "would you like? You can also ask for the menu." in english:
        category = english.removeprefix("What ").split(" would you like?", 1)[0]
        return f"کیہڑا {category} چاہیدا اے؟ مینو وی سُن سکدے او۔"
    if english.startswith("I still need a valid size for "):
        item = english.removeprefix("I still need a valid size for ").split(". Which size", 1)[0]
        return f"{item} دا ٹھیک سائز دسو۔ کیہڑا سائز چاہیدا اے؟"
    if english.startswith("Welcome to "):
        name = english.removeprefix("Welcome to ").split(". Which language", 1)[0]
        return f"{name} وچ جی آیاں نوں! تسی کیہڑا آرڈر کرنا چاہو گے؟"
    if english.startswith("Which drink would you like? We have "):
        items = english.removeprefix("Which drink would you like? We have ").rstrip(".")
        return f"تہاڈے لئی کیہڑا ڈرنک لے آواں؟ ساڈے کول {items} نیں۔"
    if english.startswith("Would you like any extras for "):
        rest = english.removeprefix("Would you like any extras for ")
        item, _, addons = rest.partition("? We have ")
        return f"{item} دے نال کوئی اضافی چیز چاہیدی اے؟ ساڈے کول {addons.rstrip('.')} نیں۔"
    if english.startswith("What size "):
        item = english.removeprefix("What size ").removesuffix(" would you like?")
        return f"{item} دا کیہڑا سائز چاہیدا اے؟"
    if english.startswith("Please confirm: "):
        return "براہ کرم آرڈر دی تصدیق کرو: " + english.removeprefix("Please confirm: ").replace("Is that correct?", "کی ایہ ٹھیک اے؟")
    if english.startswith("Your order is confirmed."):
        return english.replace("Your order is confirmed.", "تہاڈا آرڈر پکا ہو گیا اے.").replace("Your order number is", "آرڈر نمبر").replace("The total is", "کل رقم").replace("Thank you!", "شکریہ!")
    if english.startswith("I'm sorry, your order was not placed."):
        return english.replace("I'm sorry, your order was not placed.", "معذرت، آرڈر نہیں ہو سکیا.").replace("Please try again or speak to the restaurant.", "دوبارہ کوشش کرو یا ریسٹورنٹ نال گل کرو.")
    if english.startswith("Sorry, ") and " is currently unavailable." in english:
        item = english.removeprefix("Sorry, ").split(" is currently unavailable.", 1)[0]
        return f"معذرت، {item} ہن دستیاب نئیں۔ ہور کی چاہیدا اے؟"
    if english.startswith("I couldn't match that to the menu."):
        return "ایہہ مینو وچ نئیں لبھیا۔ آئٹم دا ناں دسو یا مینو سنن لئی آکھو۔"
    if english.startswith("No problem. Let's start again."):
        return "چنگا، فیر شروع کردے آں۔ تسی کی آرڈر کرنا چاہو گے؟"
    translations = {
        "This call has ended. Please start a new call.": "ایہہ کال مک گئی اے۔ نئی کال شروع کرو۔",
        "I've cancelled this order. Thank you for calling.": "تہاڈا آرڈر منسوخ کر دتا اے۔ کال کرن دا شکریہ۔",
        "Please tell me which drink you'd like, or say no drinks.": "ڈرنک دا ناں دسو، یا آکھو کہ ڈرنک نئیں چاہیدا۔",
        "We don't have drinks on this menu. What would you like instead?": "ساڈے مینو وچ ڈرنک نئیں۔ ہور کی چاہیدا اے؟",
        "What would you like to order?": "تسی کی آرڈر کرنا چاہو گے؟",
        "Would you like to add any drinks?": "نال کوئی ڈرنک وی چاہیدی اے؟",
        "Is this for delivery or pickup?": "ڈیلیوری چاہیدی اے یا آپ لے کے جاؤ گے؟",
        "Please tell me your delivery address.": "ڈیلیوری دا پتہ دسو۔",
    }
    return translations.get(english, english)


@dataclass
class CartLine:
    item_id: str
    size: str | None
    quantity: int
    addons: list[str] = field(default_factory=list)
    addons_decided: bool = False


@dataclass
class CallSession:
    id: str
    restaurant: Restaurant
    called_number: str | None = None
    state: str = "item"
    lines: list[CartLine] = field(default_factory=list)
    fulfillment: str | None = None
    address: str | None = None
    drinks_decided: bool = False
    language: str = "en"
    language_locked: bool = True
    category: str | None = None
    last_reply: str = ""
    menu_category: str | None = None
    menu_offset: int = 0
    last_order: Order | None = None


class ConversationService:
    def __init__(self, order_book: OrderBook | None = None) -> None:
        self.sessions: dict[str, CallSession] = {}
        self.orders = order_book or OrderBook()

    def start(self, restaurant: Restaurant, called_number: str | None = None, language: str = "auto", category: str | None = None) -> tuple[CallSession, str]:
        session = CallSession(
            id=uuid4().hex,
            restaurant=restaurant,
            called_number=called_number or (restaurant.numbers[0] if restaurant.numbers else None),
            language="en",
            language_locked=True,
            category=self._canonical_category(restaurant, category),
        )
        self.sessions[session.id] = session
        if not restaurant.accepting_orders:
            session.state = "closed"
            reply = "The restaurant is not taking orders right now."
            session.last_reply = reply
            return session, reply
        session.state = "item"
        if session.category and not is_beverage_category(session.category):
            session.drinks_decided = True
        reply = self._opening(session)
        session.last_reply = reply
        return session, reply

    def turn(self, call_id: str, text: str) -> tuple[str, CallSession]:
        session = self.sessions.get(call_id)
        if session is None:
            raise KeyError("Call session not found")
        if session.state in {"closed", "submitted", "cancelled"}:
            session.language = "en"
            return ("This call has ended. Please start a new call.", session)

        session.language = "en"
        session.language_locked = True
        if session.state == "language":
            session.state = "item"
        if self._is_echo(session, text):
            return "I'm listening.", session
        chosen_category = self._requested_category(session, text)
        if chosen_category:
            session.category = chosen_category
            session.drinks_decided = not is_beverage_category(chosen_category)
            return self._finish(session, self._category_offer(session)), session

        parsed = parse_utterance(text, self._scoped(session), expecting=session.state)
        if parsed.cancel:
            session.state = "cancelled"
            return _reply(session, "I've cancelled this order. Thank you for calling.", "Order cancel kar diya. Call ka shukriya.", "آپ کا آرڈر منسوخ کر دیا ہے۔ کال کا شکریہ۔"), session
        if parsed.menu_more and session.menu_category:
            return self._menu(session, session.menu_category, next_page=True), session
        if parsed.menu:
            return self._menu(session, parsed.menu_category), session
        if parsed.ambiguous_category:
            return self._menu(session, parsed.ambiguous_category), session

        if session.state == "fixed_size":
            fixed_line = next((line for line in session.lines if line.size), None)
            if parsed.yes and fixed_line:
                fixed_line.size = None
                return self._advance(session), session
            if parsed.no and fixed_line:
                session.lines.remove(fixed_line)
                session.state = "item"
                return self._advance(session), session
            return _reply(
                session,
                "That item has a fixed size. Would you like it as listed?",
                "Is item ka size fixed hai. Kya ise isi tarah add kar doon?",
                "اس آئٹم کا سائز مقرر ہے۔ کیا اسے مینو کے مطابق شامل کر دوں؟",
            ), session

        if parsed.unavailable_name:
            unavailable = urdu_menu_name(parsed.unavailable_name) if session.language == "ur" else parsed.unavailable_name
            return self._finish(session, _reply(session, f"Sorry, {parsed.unavailable_name} is not available. What else?", f"{parsed.unavailable_name} available nahi. Aur kya?", f"معذرت، {unavailable} دستیاب نہیں۔ اور کیا؟")), session
        if parsed.unknown_item and not parsed.items and not parsed.fulfillment and not parsed.address:
            if session.category:
                names = ", ".join(self._sample_names(session))
                return self._finish(session, f"Not in {session.category}. Choose {names}."), session
            return self._finish(session, "That item is not on the menu. Say a category or an item name."), session

        if session.state == "confirm":
            has_edit = bool(parsed.items or parsed.correction_size or parsed.correction_qty)
            if parsed.yes and not has_edit:
                return self._submit(session), session
            if parsed.no and not has_edit:
                session.state = "item"
                session.lines.clear()
                session.fulfillment = None
                session.address = None
                session.drinks_decided = False
                return _reply(session, "No problem. Let's start again. What would you like to order?", "Koi baat nahi. Dobara shuru karte hain. Kya order karna chahein ge?", "کوئی بات نہیں۔ دوبارہ شروع کرتے ہیں۔ آپ کیا آرڈر کرنا چاہیں گے؟"), session
            self._apply_corrections(session, parsed)
            self._apply_items(session, parsed.items, parsed.addons)
            return self._advance(session), session

        if session.state == "addon" and session.lines:
            line = next((entry for entry in reversed(session.lines)
                         if (session.restaurant.item(entry.item_id) and session.restaurant.item(entry.item_id).addons)
                         and not entry.addons_decided), None)
            if line:
                item = session.restaurant.item(line.item_id)
                allowed = {name for name, _price in item.addons} if item else set()
                line.addons.extend(name for name in parsed.addons if name in allowed and name not in line.addons)
                line.addons_decided = True
                return self._advance(session), session

        pending_drink = next((line for line in reversed(session.lines) if line.item_id == "__drink_qty__"), None)
        if session.state == "drink_choice" and pending_drink:
            drink = next((mention for mention in parsed.items if _is_beverage(mention.item)), None)
            if drink:
                session.lines.remove(pending_drink)
                session.lines.append(CartLine(drink.item.id, None, pending_drink.quantity))
                session.drinks_decided = True
            elif parsed.decline_drinks:
                session.lines.remove(pending_drink)
                session.drinks_decided = True
            else:
                return _reply(session, "Please tell me which drink you'd like, or say no drinks.", "Drink ka naam batayein, ya keh dein ke drink nahi chahiye.", "ڈرنک کا نام بتائیں، یا کہیں کہ ڈرنک نہیں چاہیے۔"), session
        else:
            self._apply_corrections(session, parsed)
            self._apply_items(session, parsed.items, parsed.addons)
            if parsed.decline_drinks:
                session.drinks_decided = True
        if any(_is_beverage(mention.item) for mention in parsed.items):
            session.drinks_decided = True
        if parsed.unspecified_drink_qty:
            drinks = session.restaurant.drinks()
            if not drinks:
                return _reply(session, "We don't have drinks on this menu. What would you like instead?", "Is menu mein drinks nahi hain. Aap aur kya lena chahein ge?", "اس مینو میں ڈرنکس نہیں ہیں۔ آپ اس کے بجائے کیا لینا چاہیں گے؟"), session
            session.state = "drink_choice"
            session.lines.append(CartLine("__drink_qty__", None, parsed.unspecified_drink_qty))
            return _reply(session, "Which drink or shake would you like? You can say its name or ask for the drinks menu.", "Kaunsa drink ya shake chahiye? Naam batayein ya drinks menu kahein.", "کون سا ڈرنک یا شیک چاہیے؟ نام بتائیں یا مشروبات کا مینو سننے کو کہیں۔"), session

        if parsed.fulfillment:
            session.fulfillment = parsed.fulfillment
        if parsed.address:
            session.address = parsed.address
        elif session.state == "address" and text.strip():
            session.address = text.strip()

        return self._finish(session, self._ack(session, parsed) + self._advance(session)), session

    @staticmethod
    def _language_only(text: str) -> bool:
        if select_language(text) is None:
            return False
        words = set(normalize(text).split())
        allowed = {"english", "urdu", "roman", "punjabi", "in", "please", "speak", "language", "mein", "mai"}
        if words and words <= allowed:
            return True
        compact = normalize(text)
        return compact in {"اردو", "انگریزی", "رومن اردو", "پنجابی", "اردو میں", "انگریزی میں"}

    def _finish(self, session: CallSession, text: str) -> str:
        text = " ".join(text.split())
        if text == session.last_reply:
            text = "I'm listening."
        session.last_reply = text
        return text

    def _opening(self, session: CallSession) -> str:
        if session.category:
            return f"Welcome to {session.restaurant.name}. {self._category_offer(session)}"
        categories = ", ".join(session.restaurant.categories[:8])
        return f"Welcome to {session.restaurant.name}. Say a category. We have {categories}."

    def _category_offer(self, session: CallSession) -> str:
        names = ", ".join(self._sample_names(session))
        if not names:
            return f"Nothing is available in {session.category} right now. Say another category."
        return f"{session.category}: {names}. Which one?"

    def _sample_names(self, session: CallSession) -> list[str]:
        return [item.name for item in self._scoped(session).items if item.available][:3]

    @staticmethod
    def _canonical_category(restaurant: Restaurant, category: str | None) -> str | None:
        wanted = (category or "").strip().casefold()
        if not wanted or wanted == "all":
            return None
        for name in restaurant.categories:
            if name.casefold() == wanted or wanted in name.casefold():
                return name
        return None

    def _requested_category(self, session: CallSession, text: str) -> str | None:
        normalized = normalize(text)
        words = set(normalized.split())
        if not words or words & {"yes", "no", "large", "medium", "small", "pickup", "delivery"}:
            return None
        fillers = {"menu", "show", "only", "just", "the", "a", "please", "category", "items", "me"}
        for name in session.restaurant.categories:
            folded = name.casefold()
            cat_words = set(folded.split())
            if normalized in {folded, f"{folded} menu", f"show {folded}", f"{folded} please", f"only {folded}"}:
                return name
            if cat_words and cat_words <= words and words <= cat_words | fillers:
                return name
        return None

    @staticmethod
    def _is_echo(session: CallSession, text: str) -> bool:
        heard = [word for word in normalize(text).split() if len(word) > 1]
        said = [word for word in normalize(session.last_reply).split() if len(word) > 1]
        if len(heard) < 6 or len(said) < 6:
            return False
        said_set = set(said)
        heard_set = set(heard)
        covered = sum(word in heard_set for word in said) / len(said)
        same = sum(word in said_set for word in heard) / len(heard)
        return covered >= 0.65 and same >= 0.65

    def _scoped(self, session: CallSession) -> Restaurant:
        if not session.category:
            return session.restaurant
        items = tuple(item for item in session.restaurant.items if item.category.casefold() == session.category.casefold())
        return replace(session.restaurant, items=items, categories=(session.category,))

    def _ack(self, session: CallSession, parsed: Parsed) -> str:
        names = []
        for mention in parsed.items:
            if not mention.item.available:
                continue
            name = _display_item(session, mention.item)
            size = _display_size(session, mention.size, mention.item)
            quantity = URDU_QUANTITIES.get(mention.quantity, str(mention.quantity)) if session.language == "ur" else str(mention.quantity)
            spoken_quantity = "" if mention.quantity == 1 else f"{quantity} "
            names.append(f"{spoken_quantity}{size + ' ' if size else ''}{name}".strip())
        if not names:
            return ""
        return f"{' and '.join(names)}. "

    def _apply_items(self, session: CallSession, mentions: list[ItemMention], addons: list[str] | None = None) -> None:
        added: list[CartLine] = []
        for mention in mentions:
            item = mention.item
            if not item.available:
                continue
            line = CartLine(item.id, mention.size, mention.quantity)
            session.lines.append(line)
            added.append(line)
        for line in reversed(added):
            item = session.restaurant.item(line.item_id)
            if not item or not item.addons:
                continue
            allowed = {name for name, _price in item.addons}
            requested = [name for name in (addons or []) if name in allowed]
            if requested:
                line.addons.extend(requested)
                line.addons_decided = True
            break

    def _apply_corrections(self, session: CallSession, parsed: Parsed) -> None:
        if not session.lines:
            return
        line = session.lines[-1]
        if parsed.correction_size or parsed.size_only:
            requested = parsed.correction_size or parsed.size_only
            item = session.restaurant.item(line.item_id)
            line.size = resolve_menu_size(item, requested) if item and requested else requested
        if parsed.correction_qty or parsed.qty_only:
            line.quantity = parsed.correction_qty or parsed.qty_only or line.quantity
        elif parsed.size_only and line.size is None:
            line.size = parsed.size_only

    def _advance(self, session: CallSession) -> str:
        if not session.lines:
            session.state = "item"
            if session.category:
                return self._category_offer(session)
            categories = ", ".join(session.restaurant.categories[:6])
            return f"Say a category. We have {categories}."
        for line in session.lines:
            if line.item_id == "__drink_qty__":
                session.state = "drink_choice"
                return _reply(session, "Which drink or shake would you like? You can say its name or ask for the drinks menu.", "Kaunsa drink ya shake chahiye? Naam batayein ya drinks menu kahein.", "کون سا ڈرنک یا شیک چاہیے؟ نام بتائیں یا مشروبات کا مینو سننے کو کہیں۔")
            item = session.restaurant.item(line.item_id)
            if item and not item.sizes and line.size:
                session.state = "fixed_size"
                shown_item = _display_item(session, item)
                return _reply(
                    session,
                    f"{item.name} has one fixed size. Would you like it as listed?",
                    f"{item.name} ka size fixed hai. Kya isi tarah add kar doon?",
                    f"{shown_item} کا سائز مقرر ہے۔ کیا اسے مینو کے مطابق شامل کر دوں؟",
                )
            if item and item.sizes and (not line.size or line.size not in item.sizes):
                if len(item.sizes) == 1:
                    line.size = next(iter(item.sizes))
                else:
                    session.state = "size"
                    line.size = None
                    choices = "، ".join(_display_size(session, size, item) for size in item.sizes) if session.language == "ur" else ", ".join(item.size_labels.get(size, size) for size in item.sizes)
                    return _reply(session, f"Which size: {choices}?", f"Kaunsa size: {choices}?", f"کون سا سائز: {choices}؟")
            if item and item.addons and not line.addons_decided:
                session.state = "addon"
                return _reply(session, "Any extra?", "Koi extra chahiye?", "کوئی اضافی چیز چاہیے؟")
        if not session.drinks_decided:
            if session.restaurant.drinks():
                session.state = "drink"
                return _reply(session, "Any drink?", "Koi drink chahiye?", "کیا ڈرنک چاہیے؟")
            session.drinks_decided = True
        if session.fulfillment is None:
            session.state = "fulfillment"
            return _reply(session, "Delivery or pickup?", "Delivery ya pickup?", "ڈیلیوری یا پک اپ؟")
        if session.fulfillment == "delivery" and not session.address:
            session.state = "address"
            return _reply(session, "Please tell me your delivery address.", "Delivery ka address batayein.", "ڈیلیوری کا پتہ بتائیں۔")
        session.state = "confirm"
        summary, total = self._summary(session)
        return _reply(session, f"Please confirm: {summary}. Total is {session.restaurant.currency} {_amount_text(total)}. Is that correct?", f"Order confirm karein: {summary}. Kul raqam {_amount_text(total)} rupay hai. Kya theek hai?", f"آرڈر کی تصدیق کریں: {summary}۔ کل رقم {_urdu_price(session, total)} ہے۔ کیا یہ آرڈر درست ہے؟")

    @staticmethod
    def _menu(session: CallSession, category: str | None = None, *, next_page: bool = False) -> str:
        categories = session.restaurant.categories or tuple(dict.fromkeys(item.category for item in session.restaurant.items))
        if not category:
            session.menu_category = None
            session.menu_offset = 0
            if session.language == "ur":
                category_text = "، ".join(_display_category(session, name) for name in categories)
                return f"مینو کے زمرے: {category_text}۔ کس زمرے کا مینو سننا چاہیں گے؟"
            category_text = ", ".join(categories)
            return _reply(session, f"Our menu categories are: {category_text}. Which category would you like to hear?", f"Menu categories yeh hain: {category_text}. Kis category ka menu sunna hai?", "مینو میں یہ زمرے موجود ہیں۔ کس زمرے کا مینو سننا چاہیں گے؟")

        if category.casefold() == "pizza":
            pizza_categories = [name for name in categories if "pizza" in name.casefold()]
            if len(pizza_categories) > 1:
                session.menu_category = None
                session.menu_offset = 0
                if session.language == "ur":
                    names = "، ".join(_display_category(session, name) for name in pizza_categories)
                    return f"پیزا کی اقسام: {names}۔ ان میں سے کس قسم کا مینو سننا چاہیں گے؟"
                names = ", ".join(pizza_categories)
                return f"We have {names}. Which pizza category would you like to hear?"
            if pizza_categories:
                category = pizza_categories[0]

        selected = [name for name in categories if name.casefold() == category.casefold()]
        if not selected:
            selected = [name for name in categories if category.casefold() in name.casefold()]
        if not selected:
            return ConversationService._menu(session)
        if not next_page or session.menu_category not in {name for name in selected}:
            session.menu_category = selected[0]
            session.menu_offset = 0
        selected_names = {name.casefold() for name in selected}
        items = [item for item in session.restaurant.items if item.available and item.category.casefold() in selected_names]
        offset = session.menu_offset
        # Shorter Urdu speech turns are easier to understand and faster to synthesize.
        page_size = 3
        page = items[offset:offset + page_size]
        if not page and next_page:
            session.menu_offset = 0
            return _reply(session, "That was the last item in this category. You can name an item to order it.", "Is category mein aur items nahi. Order ke liye item ka naam batayein.", "اس زمرے کے مزید آئٹمز نہیں ہیں۔ آرڈر کے لیے آئٹم کا نام بتائیں۔")
        session.menu_offset = offset + len(page)
        entries = []
        for item in page:
            name = _display_item(session, item)
            if item.sizes:
                prices = "، ".join(_display_size(session, size, item) for size in item.sizes) if session.language == "ur" else ", ".join(item.size_labels.get(size, size) for size in item.sizes)
                content = f"{name}: {prices}"
            else:
                price = _urdu_price(session, item.price or 0) if session.language == "ur" else f"{session.restaurant.currency} {_amount_text(item.price or 0)}"
                content = f"{name}: {price}"
            entries.append(content)
        if not entries:
            return _reply(session, "There are no available items in that category right now.", "Is category mein filhal koi item available nahi.", "اس زمرے میں فی الحال کوئی آئٹم دستیاب نہیں۔")

        prefix = _display_category(session, selected[0]) if session.language == "ur" else selected[0]
        body = ("مینو: " if session.language == "ur" else f"{prefix} menu: ") + "؛ ".join(entries)
        has_more = session.menu_offset < len(items)
        if has_more:
            body += "۔ مزید آئٹمز سننے کے لیے 'مزید' کہیں۔" if session.language == "ur" else ". Say 'more' to continue."
        else:
            body += "۔ آرڈر کے لیے آئٹم کا نام بتائیں۔" if session.language == "ur" else ". Say an item name to order."
        return body

    def _summary(self, session: CallSession) -> tuple[str, Decimal]:
        parts: list[str] = []
        total = Decimal("0.00")
        for line in session.lines:
            item = session.restaurant.item(line.item_id)
            if item is None:
                continue
            price = item.price_for(line.size)
            if price is None:
                continue
            quantity = URDU_QUANTITIES.get(line.quantity, str(line.quantity)) if session.language == "ur" else str(line.quantity)
            size = _display_size(session, line.size, item)
            name = _display_item(session, item)
            label = f"{quantity} {size + ' ' if size else ''}{name}"
            if item.kind == "deal" and item.description:
                description = urdu_menu_name(item.description) if session.language == "ur" else item.description
                label += ("، " if session.language == "ur" else ": ") + description
            parts.append(label)
            line_base = price
            if line.addons:
                addon_prices = {name: addon_price for name, addon_price in item.addons}
                line_base += sum((addon_prices[name] for name in line.addons), Decimal("0.00"))
                addon_joiner = " اور " if session.language == "ur" else " and "
                addon_prefix = " کے ساتھ " if session.language == "ur" else " with "
                parts[-1] += addon_prefix + addon_joiner.join(_display_addon(session, addon) for addon in line.addons)
            total += _money(line_base * line.quantity)
        if session.fulfillment == "delivery":
            total += session.restaurant.delivery_fee
            parts.append(f"{session.address} پر ڈیلیوری" if session.language == "ur" else f"delivery to {session.address}")
        else:
            parts.append("پک اپ" if session.language == "ur" else "pickup")
        if session.language == "ur":
            return "، ".join(parts), _money(total)
        return ", ".join(parts), _money(total)

    def _submit(self, session: CallSession) -> str:
        order_lines: list[OrderLine] = []
        for line in session.lines:
            item = session.restaurant.item(line.item_id)
            if item is None:
                continue
            price = item.price_for(line.size)
            if price is None:
                session.state = "size"
                shown_item = _display_item(session, item)
                return _reply(session, f"I still need a valid size for {item.name}. Which size would you like?", f"{item.name} ka size batayein. Kaunsa size chahiye?", f"{shown_item} کا سائز بتائیں۔ کون سا سائز چاہیے؟")
            addon_prices = {name: addon_price for name, addon_price in item.addons}
            addon_total = sum(addon_prices[name] for name in line.addons)
            order_lines.append(OrderLine(
                item.id, item.name, line.size, line.quantity, price + addon_total,
                list(line.addons), kind=item.kind, description=item.description,
            ))
        try:
            order = self.orders.create(
                restaurant_id=session.restaurant.id,
                restaurant_name=session.restaurant.name,
                lines=order_lines,
                fulfillment=session.fulfillment or "",
                address=session.address,
                delivery_fee=session.restaurant.delivery_fee,
                idempotency_key=session.id,
                called_number=session.called_number,
            )
        except OrderError as exc:
            if exc.code == "menu_changed":
                return _reply(
                    session,
                    "The menu or delivery fee changed during the call, so I did not place the order. Please start a new call for the current total.",
                    "Menu ya delivery fee badal gayi hai, is liye order place nahi hua. Naya total maloom karne ke liye dobara call karein.",
                    "کال کے دوران مینو یا ڈیلیوری چارج بدل گیا، اس لیے آرڈر نہیں بھیجا گیا۔ نئی قیمت کی تصدیق کے لیے دوبارہ کال کریں۔",
                )
            return _reply(session, f"I'm sorry, your order was not placed. {exc.message} Please try again or speak to the restaurant.", f"Maazrat, order place nahi hua. {exc.message} Dobara koshish karein ya restaurant se baat karein.", "معذرت، آرڈر جمع نہیں ہو سکا۔ براہ کرم دوبارہ کوشش کریں یا ریسٹورنٹ سے رابطہ کریں۔")
        session.last_order = order
        session.state = "submitted"
        summary, _ = self._summary(session)
        return _reply(
            session,
            f"Your order is confirmed and sent to the restaurant: {summary}. The total is {session.restaurant.currency} {_amount_text(order.total)}. Your order number is {order.id}. Thank you!",
            f"Aap ka order restaurant ko bhej diya gaya hai. Order number {order.id}. Kul raqam {_amount_text(order.total)} rupay. Shukriya!",
            f"آپ کا آرڈر ریسٹورنٹ کو بھیج دیا گیا ہے۔ آرڈر نمبر {order.id} ہے۔ کل رقم {_urdu_price(session, order.total)} ہے۔ شکریہ!",
        )

