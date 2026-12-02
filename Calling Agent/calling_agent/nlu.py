"""Rule-based understanding for restaurant phone orders.

This keeps item names, quantities, and prices tied to the restaurant menu.
Ambiguous requests stay unresolved so the agent can ask instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from calling_agent.catalog import MenuItem, Restaurant
from calling_agent.urdu import urdu_menu_name

SIZE_WORDS = {
    "چھوٹا": "small",
    "چھوٹی": "small",
    "درمیانہ": "medium",
    "بڑا": "large",
    "بڑی": "large",
    "آدھا": "half",
    "پورا": "full",
    "وڈا": "large",
    "وڈی": "large",
    "small": "small",
    "chota": "small",
    "chhota": "small",
    "medium": "medium",
    "regular": "medium",
    "darmiyana": "medium",
    "large": "large",
    "bara": "large",
    "barha": "large",
    "bada": "large",
    "half": "half",
    "aadha": "half",
    "adha": "half",
    "full": "full",
    "poora": "full",
    "pura": "full",
    "xl": "xl",
    "extra large": "xl",
    "regular": "regular",
    "reg": "regular",
    "standard": "regular",
    "regular cup": "regular cup",
    "large cup": "large cup",
    "6 pcs": "6 pcs",
    "6 pc": "6 pcs",
    "six pcs": "6 pcs",
    "six pieces": "6 pcs",
    "12 pcs": "12 pcs",
    "12 pc": "12 pcs",
    "twelve pcs": "12 pcs",
    "twelve pieces": "12 pcs",
    "3 pcs": "3 pcs",
    "3 pc": "3 pcs",
    "three pcs": "3 pcs",
    "three pieces": "3 pcs",
    "9 pcs": "9 pcs",
    "9 pc": "9 pcs",
    "nine pcs": "9 pcs",
    "nine pieces": "9 pcs",
    "tin": "tin",
    "500ml": "500ml",
    "500 ml": "500ml",
    "1 litre": "1 litre",
    "1 liter": "1 litre",
    "one litre": "1 litre",
    "one liter": "1 litre",
    "1.5 litre": "1.5 litre",
    "1.5 liter": "1.5 litre",
    "1.5l": "1.5 litre",
    "2.25 litre": "2.25 litre",
    "2.25 liter": "2.25 litre",
    "1 5 litre": "1.5 litre",
    "1 5 liter": "1.5 litre",
    "1 5l": "1.5 litre",
    "2 25 litre": "2.25 litre",
    "2 25 liter": "2.25 litre",
}

QTY_WORDS = {
    "اک": 1,
    "۱": 1,
    "ایک": 1,
    "۲": 2,
    "دو": 2,
    "۳": 3,
    "تین": 3,
    "۴": 4,
    "چار": 4,
    "۵": 5,
    "پانچ": 5,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "aik": 1,
    "ek": 1,
    "ik": 1,
    "do": 2,
    "teen": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
}

YES_PHRASES = {
    "yes",
    "yeah",
    "yep",
    "correct",
    "right",
    "confirm",
    "confirmed",
    "ok",
    "okay",
    "sure",
    "han",
    "haan",
    "ji",
    "jee",
    "sahi",
    "bilkul",
    "theek",
    "theek hai",
    "haan ji",
    "ji haan",
    "yes please",
    "yes that is correct",
    "yes thats correct",
    "yes that's correct",
    "that is correct",
    "thats correct",
    "that's correct",
    "ji haan theek hai",
}

NO_PHRASES = {
    "no",
    "nope",
    "nah",
    "nahi",
    "nahin",
    "nai",
    "galat",
    "wrong",
    "change",
    "change it",
}

ROMAN_MARKERS = (
    "assalam",
    "alaikum",
    "mujhe",
    "chahein",
    "chahye",
    "chahiye",
    "karna",
    "karni",
    "kar dein",
    "kar do",
    "kardo",
    "theek",
    "haan",
    "nahi",
    "zaroor",
    "batayein",
    "batao",
    "pani",
    "paani",
    "ghar",
)

PUNJABI_ROMAN_MARKERS = ("tusi", "tuhanu", "kihra", "kehri", "vich", "chahida", "karna ae", "punjabi")
PUNJABI_SCRIPT_MARKERS = ("تسی", "تہاڈا", "تہانوں", "کیہڑا", "کیہڑی", "چاہیدا", "وچ")


@dataclass
class ItemMention:
    item: MenuItem
    size: str | None = None
    quantity: int = 1


@dataclass
class Parsed:
    items: list[ItemMention] = field(default_factory=list)
    addons: list[str] = field(default_factory=list)
    size_only: str | None = None
    qty_only: int | None = None
    fulfillment: str | None = None
    address: str | None = None
    yes: bool = False
    no: bool = False
    cancel: bool = False
    menu: bool = False
    decline_drinks: bool = False
    unspecified_drink_qty: int | None = None
    correction_size: str | None = None
    correction_qty: int | None = None
    ambiguous_category: str | None = None
    unavailable_name: str | None = None
    unknown_item: bool = False
    menu_category: str | None = None
    menu_more: bool = False


def normalize(text: str) -> str:
    lowered = text.strip().lower().replace("’", "'")
    lowered = lowered.replace("assalam o alaikum", "assalam")
    lowered = lowered.replace("assalamu alaikum", "assalam")
    lowered = lowered.replace("wa alaikum", "assalam")
    lowered = re.sub(r"[^\w\s\u0600-\u06ff'+-]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def detect_language(text: str, previous: str = "en") -> str:
    normalized = normalize(text)
    if any(marker in normalized for marker in PUNJABI_ROMAN_MARKERS):
        return "pa"
    if any(marker in normalized for marker in PUNJABI_SCRIPT_MARKERS):
        return "pa"
    if any("\u0600" <= ch <= "\u06ff" for ch in text):
        return previous if previous in {"ur", "pa"} else "ur"
    if any(marker in normalized for marker in ROMAN_MARKERS):
        return "roman"
    if len(normalized.split()) <= 2:
        return previous or "en"
    return "en"


def select_language(text: str) -> str | None:
    """Recognize a caller's explicit choice for the agent's reply language."""
    normalized = normalize(text)
    words = set(normalized.split())
    if "punjabi" in words or "پنجابی" in normalized:
        return "pa"
    if "roman" in words and "urdu" in words or "رومن اردو" in normalized:
        return "roman"
    if "urdu" in words or "اردو" in normalized:
        return "ur"
    if "english" in words or "انگریزی" in normalized:
        return "en"
    return None


def _contains_alias(text: str, alias: str) -> bool:
    pattern = r"(?<!\w)" + re.escape(alias) + r"(?!\w)"
    return re.search(pattern, text) is not None


def _nearest_size(text: str, start: int, end: int | None = None, item: MenuItem | None = None) -> str | None:
    before = text[max(0, start - 40):start]
    after = text[end or start:min(len(text), (end or start) + 40)]
    found_before = []
    found_after = []
    for word, size in SIZE_WORDS.items():
        pattern = r"(?<!\w)" + re.escape(word) + r"(?!\w)"
        found_before.extend((match.end(), len(word), size) for match in re.finditer(pattern, before))
        found_after.extend((match.start(), len(word), size) for match in re.finditer(pattern, after))
    if item:
        for key in item.sizes:
            for alias in {key, item.size_labels.get(key, "")}:
                alias = normalize(alias)
                if not alias:
                    continue
                pattern = r"(?<!\w)" + re.escape(alias) + r"(?!\w)"
                found_before.extend((match.end(), len(alias), key) for match in re.finditer(pattern, before))
                found_after.extend((match.start(), len(alias), key) for match in re.finditer(pattern, after))
    if found_after:
        return min(found_after, key=lambda match: (match[0], -match[1]))[2]
    if found_before:
        return max(found_before, key=lambda match: (match[0], match[1]))[2]
    return None


def _size_family(value: str) -> str | None:
    normalized = normalize(value)
    exact = SIZE_WORDS.get(normalized)
    if exact:
        return exact
    families = {SIZE_WORDS[word] for word in normalized.split() if word in SIZE_WORDS}
    return next(iter(families)) if len(families) == 1 else None


def resolve_menu_size(item: MenuItem, requested: str | None) -> str | None:
    """Map a spoken size synonym or menu label to the platform's exact size key."""
    if not requested or not item.sizes:
        return requested
    target = normalize(requested)
    for key, label in item.size_labels.items():
        if target in {normalize(key), normalize(label)}:
            return key
    for key in item.sizes:
        if target == normalize(key):
            return key
    target_family = _size_family(requested)
    if target_family:
        for key in item.sizes:
            label = item.size_labels.get(key, key)
            if _size_family(label) == target_family or _size_family(key) == target_family:
                return key
    return requested


def _nearest_qty(text: str, start: int, end: int | None = None) -> int | None:
    before = text[max(0, start - 24):start]
    after = text[end or start:min(len(text), (end or start) + 24)]
    window = before + " " + after
    found = None
    for match in re.finditer(r"(?<!\w)(\d+|one|two|three|four|five|aik|ek|ik|do|teen|char|chaar|paanch|panch|ایک|اک|دو|تین|چار|پانچ)(?!\w)", window):
        word = match.group(1)
        if word == "do" and re.search(r"\bdo you\b", text):
            continue
        if word.isdigit():
            after_word = window[match.end():]
            before_word = window[:match.start()]
            if re.match(r"\s*(?:pcs?|pieces?|ml|millilit(?:er|re)s?)\b", after_word):
                continue
            if re.match(r"\s+\d{1,2}\s*(?:litre|liter|l)\b", after_word):
                continue
            if re.search(r"\d{1,2}\s+$", before_word) and re.match(r"\s*(?:litre|liter|l)\b", after_word):
                continue
            quantity = int(word)
            if not 1 <= quantity <= 50:
                continue
            found = quantity
        elif word in QTY_WORDS:
            found = QTY_WORDS[word]
    return found


def _fulfillment(text: str) -> str | None:
    if re.search(r"\b(pick ?up|take ?away|takeaway|self pickup|khud|پک اپ|خود لے|آ کے لے جاواں)", text):
        return "pickup"
    if re.search(r"\b(delivery|deliver|home delivery|ghar|ڈیلیوری|ڈلیوری|گھر پر|گھر پہنچا|گھر بھیج)", text):
        return "delivery"
    if "ڈلیوری" in text or "ڈیلیوری" in text:
        return "delivery"
    return None


def _explicit_address(raw: str, normalized: str) -> str | None:
    match = re.search(
        r"(?:address is|address:|my address is|deliver to|pata|pata hai|ghar ka pata)\s+(.+)",
        normalized,
    )
    if not match:
        return None
    start = match.start(1)
    return raw.strip()[-len(normalized[start:].strip()) :].strip(" .") or match.group(1).strip()


def parse_utterance(raw: str, restaurant: Restaurant, expecting: str | None = None) -> Parsed:
    text = normalize(raw)
    parsed = Parsed()
    if not text:
        return parsed

    if re.search(r"\b(cancel order|cancel|rehne do|rehny do|mansookh)\b", text) or "منسوخ" in raw:
        if not re.search(r"\b(remove|hata|hatao)\b", text):
            parsed.cancel = True

    parsed.menu = bool(
        re.search(r"\b(menu|price list|prices|what do you have|kya milta|kya hai menu)\b", text)
        or "مینو" in raw
    )
    parsed.menu_more = text in {"more", "next", "aur", "mazeed", "مزید", "اور سنائیں", "اگلا صفحہ"}
    category_aliases = {
        "pizza": "pizza", "pizzas": "pizza", "classic pizza": "Classic Pizza",
        "signature pizza": "Signature Pizza", "premium pizza": "Premium Pizza",
        "ultimate pizza": "Ultimate Pizza", "pasta": "Pasta", "burger": "Burgers",
        "burgers": "Burgers", "sandwich": "Sandwiches", "sandwiches": "Sandwiches",
        "wrap": "Wraps", "wraps": "Wraps", "wings": "Wings & Rolls", "wings rolls": "Wings & Rolls", "rolls": "Wings & Rolls",
        "fries": "Fries & Chicken", "chicken": "Fries & Chicken", "shake": "Shakes",
        "shakes": "Shakes", "drink": "Drinks", "drinks": "Drinks", "beverages": "Drinks",
        "deal": "Deals", "deals": "Deals", "آفر": "Deals", "ڈیل": "Deals",
        "پیزا": "pizza", "پاستا": "Pasta", "برگر": "Burgers", "سینڈوچ": "Sandwiches",
        "ریپ": "Wraps", "ونگز": "Wings & Rolls", "فرائز": "Fries & Chicken",
        "شیک": "Shakes", "مشروب": "Drinks", "ڈرنک": "Drinks",
    }
    for category in restaurant.categories:
        category_aliases.setdefault(normalize(urdu_menu_name(category)), category)
        lowered_category = normalize(category)
        if "drink" in lowered_category or "beverage" in lowered_category:
            for alias in ("drink", "drinks", "beverage", "beverages", "cold drinks", "soft drinks", "مشروب", "مشروبات", "ڈرنک"):
                category_aliases[alias] = category
        if "burger" in lowered_category:
            category_aliases["burger"] = category
            category_aliases["برگر"] = category
        if "sandwich" in lowered_category:
            category_aliases["sandwich"] = category
            category_aliases["سینڈوچ"] = category
        if "wrap" in lowered_category:
            category_aliases["wrap"] = category
            category_aliases["ریپ"] = category
        if "pasta" in lowered_category:
            category_aliases["پاستا"] = category
        if "deal" in lowered_category or "offer" in lowered_category:
            category_aliases["deal"] = category
            category_aliases["deals"] = category
            category_aliases["ڈیل"] = category
            category_aliases["آفر"] = category
    stripped = text.strip()
    if stripped in category_aliases:
        parsed.menu = True
        parsed.menu_category = category_aliases[stripped]
    elif stripped in {normalize(category) for category in restaurant.categories}:
        parsed.menu = True
        parsed.menu_category = next(category for category in restaurant.categories if normalize(category) == stripped)
    elif parsed.menu:
        for alias in sorted(category_aliases, key=len, reverse=True):
            if re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text):
                parsed.menu_category = category_aliases[alias]
                break
        if parsed.menu_category is None:
            for category in sorted(restaurant.categories, key=len, reverse=True):
                normalized_category = normalize(category)
                if normalized_category and re.search(r"(?<!\w)" + re.escape(normalized_category) + r"(?!\w)", text):
                    parsed.menu_category = category
                    break
    parsed.fulfillment = _fulfillment(text)
    parsed.address = _explicit_address(raw, text)

    for item in restaurant.items:
        for addon_name, _price in item.addons:
            if _contains_alias(text, addon_name.lower()):
                if addon_name not in parsed.addons:
                    parsed.addons.append(addon_name)

    size_pattern = "|".join(re.escape(size) for size in sorted(SIZE_WORDS, key=len, reverse=True))
    correction_size = re.search(
        rf"\b(?:make it|make that|change to|change it to|kar do|kardo)\b(?:\s+\w+){{0,3}}\s+({size_pattern})\b",
        text,
    )
    if correction_size:
        parsed.correction_size = SIZE_WORDS[correction_size.group(1)]
    elif re.search(rf"\b({size_pattern})\b", text) and re.search(r"\b(instead|not|no|nahi)\b", text):
        size_match = re.search(rf"\b({size_pattern})\b", text)
        if size_match:
            parsed.correction_size = SIZE_WORDS[size_match.group(1)]

    correction_qty = re.search(
        r"\b(?:make that|make it|change that to|change it to)\s+(one|two|three|four|five|\d+)\b",
        text,
    )
    if correction_qty:
        parsed.correction_qty = QTY_WORDS[correction_qty.group(1)]

    if re.search(r"\b(no drinks|no drink|without drinks|sirf itna|koi drink nahi|drink nahi|کوئی ڈرنک نہیں|ڈرنک نہیں|نئیں چاہیدا|نئیں چاہیدی)", text):
        parsed.decline_drinks = True
    if expecting == "drink" and text in NO_PHRASES:
        parsed.decline_drinks = True
        parsed.no = True

    bare_yes = text in YES_PHRASES or text in {"ہاں", "جی", "جی ہاں", "ٹھیک ہے", "بالکل", "صحیح", "ہاں جی"}
    bare_no = text in NO_PHRASES or text in {"نہیں", "نہ", "نئیں"}
    parsed.yes = bare_yes and parsed.correction_size is None and parsed.correction_qty is None
    parsed.no = (bare_no or parsed.no) and parsed.correction_size is None and parsed.correction_qty is None

    mentions: list[tuple[int, int, MenuItem]] = []
    for item in restaurant.items:
        for alias in sorted(item.aliases, key=len, reverse=True):
            match = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text)
            if match:
                mentions.append((match.start(), match.end(), item))
                break
    mentions.sort(key=lambda row: (row[0], -(row[1] - row[0])))
    chosen: list[tuple[int, int, MenuItem]] = []
    for start, end, item in mentions:
        if any(not (end <= have_start or start >= have_end) for have_start, have_end, _ in chosen):
            continue
        chosen.append((start, end, item))

    for start, end, item in chosen:
        if not item.available:
            parsed.unavailable_name = item.name
            continue
        parsed.items.append(
            ItemMention(
                item=item,
                size=resolve_menu_size(item, _nearest_size(text, start, end, item)),
                quantity=_nearest_qty(text, start, end) or 1,
            )
        )

    if not parsed.items and not parsed.unavailable_name:
        if re.search(r"\bpizzas?\b", text) and any(item.category == "pizza" for item in restaurant.items):
            parsed.ambiguous_category = "pizza"
        elif re.search(r"\bbiryanis?\b", text) and any(item.category == "biryani" for item in restaurant.items):
            parsed.ambiguous_category = "biryani"

    drink_phrase = re.search(
        r"(?<!\w)(\d+|one|two|three|four|five|aik|ek|do|teen|چار|تین|دو|ایک|[۱۲۳۴۵])\s+(?:drinks?|shakes?|ڈرنک|ڈرنکس|شیک|مشروبات)(?!\w)",
        text,
    )
    if drink_phrase and not any(mention.item.category.casefold() in {"drink", "drinks", "shake", "shakes"} for mention in parsed.items):
        raw_quantity = drink_phrase.group(1)
        parsed.unspecified_drink_qty = int(raw_quantity) if raw_quantity.isdigit() else QTY_WORDS.get(raw_quantity)

    if (
        not parsed.items
        and parsed.unspecified_drink_qty is None
        and parsed.correction_size is None
        and parsed.correction_qty is None
        and not parsed.menu
        and not parsed.cancel
        and parsed.fulfillment is None
        and parsed.address is None
        and not parsed.yes
        and not parsed.no
        and not parsed.ambiguous_category
        and not parsed.unavailable_name
    ):
        size_match = re.fullmatch(rf"({size_pattern})", text)
        qty_match = re.fullmatch(r"(\d+|one|two|three|four|five|aik|ek|do|teen|char|paanch|ایک|اک|دو|تین|چار|پانچ|[۱۲۳۴۵])", text)
        if size_match:
            parsed.size_only = SIZE_WORDS[size_match.group(1)]
        elif qty_match:
            parsed.qty_only = QTY_WORDS[qty_match.group(1)]
        elif expecting == "address":
            parsed.address = raw.strip(" .")
        elif expecting in {None, "item", "free", "correction"} and len(text.split()) <= 6:
            parsed.unknown_item = True

    return parsed
