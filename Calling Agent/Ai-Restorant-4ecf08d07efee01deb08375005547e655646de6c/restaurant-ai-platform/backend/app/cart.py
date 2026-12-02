import re

NUM_MAP = {
    r"\b(ak|ek|aik|one)\b": "1",
    r"\b(do|two)\b": "2",
    r"\b(teen|three)\b": "3",
    r"\b(chaar|char|four)\b": "4",
    r"\b(paanch|panch|five)\b": "5",
}

EMPTY_CART = {"lines": [], "fulfillment": None, "address": None, "phone": None}

COURTESY_WORDS = {
    "please", "plz", "plzz", "plzzz", "pls", "kindly", "thanks", "thank",
    "thankyou", "thnx", "thx", "bhai", "bro", "sir", "ji", "yaar", "yar",
    "dear", "janab", "janaab", "boss", "dude", "mate", "dearly",
}

SIZE_WORDS = {
    "tin", "can", "bottle", "cup", "cups", "ml", "500ml",
}

STOP_TOKENS = {
    "pizza", "drink", "small", "medium", "large", "regular", "standard",
    "deal", "family", "special", "litre", "liter", "ltr", "pcs", "pc",
    "piece", "pieces", "the", "with", "and", "aur",
    *COURTESY_WORDS,
    *SIZE_WORDS,
}

META_PHRASES = {
    "confirm", "change", "change order", "badlo", "badal", "menu", "menu bhej",
    "cancel", "reset", "new order", "clear cart", "cancel order",
}

THANKS_PHRASES = {
    "thanks", "thank you", "thankyou", "thnx", "thx", "shukriya", "shukria",
    "thanks you", "thank u", "thank",
}
WAIT_PHRASES = {
    "waiting", "wait", "i am waiting", "im waiting", "waiting for order",
    "intezar", "intezaar", "wait kar raha", "wait kar rahi",
}

ORDER_STATUS_PATTERNS = (
    r"order\s*(ni|nahi|not)\s*(aya|aaya|aaye|mila|received|delivered|aaya abhi)",
    r"order\s*(ni|nahi)\s*aya",
    r"(mera|my)\s*order\s*(kahan|where|status|update|kab|when)",
    r"order\s*(kahan|where|status|update|track)",
    r"(kab|when)\s*(aaye|aega|aayega|deliver|milega|receive)",
    r"order\s*(late|delay|delayed)",
    r"abhi\s*tak\s*(order|kuch)\s*(ni|nahi|not)",
    r"order\s*ni\s*aya",
    r"order\s*nahi\s*aaya",
    r"delivery\s*(ni|nahi|not)\s*(hui|hui abhi|aayi|received)",
    r"rider\s*(kahan|where)",
    r"order\s*(ko|ka|ke|ki)?\s*(kitna|kitni)\s*(time|der|wait|lag)",
    r"(kitna|kitni)\s*(time|der|wait|lag)\s*(lagega|lagi|hai|h|ho|hoga)",
    r"(kitna|kitni)\s*(time|der).*(order|delivery)",
    r"how\s*long.*(order|delivery)",
    r"(kab|when)\s*tak",
    r"\beta\b",
)
ACK_PHRASES = {"ok", "okay", "ok sir", "theek", "theek hai", "theek ha", "alright", "done"}

ALIAS_GROUPS = [
    {"coke", "cola", "coca", "pepsi", "soft drink", "softdrink", "cold drink", "colddrink", "drink", "drinks"},
    {"fries", "frieties", "friees", "fry", "french fries"},
    {"nuggets", "nugget", "nugets"},
    {"wings", "wing", "hotwings"},
    {"burger", "burgers"},
    {"wrap", "wraps"},
    {"tikka", "chicken tikka"},
    {"zinger", "thunder zinger"},
    {"shake", "shakes", "milkshake"},
    {"xtreme", "extreme", "double xtreme", "double extreme"},
    {"sandwich", "sandwiches"},
    {"oreo", "oreo shake", "oreo milkshake", "oreo milk shake", "oreo pleasure"},
    {"cappuccino", "capuccino", "capuchino"},
]

CATEGORY_FAMILIES = {
    "pizza": ["Classic Pizza", "Signature Pizza", "Premium Pizza", "Ultimate Pizza"],
}

GENERIC_TYPE_WORDS = {
    "burger", "burgers", "pizza", "pizzas", "drink", "drinks",
    "wrap", "wraps", "sandwich", "sandwiches",
    "fries", "fry", "frieties", "shake", "shakes", "milkshake",
}

OFF_MENU_MARKERS = {
    "karahi", "biryani", "biryani", "sushi", "nihari", "haleem", "pulao",
    "korma", "qorma", "handi", "saag", "paye", "paya", "boti", "kebab curry",
    "tikka boti", "daal", "dal", "nihari", "kofta", "manchurian",
}

ITEM_SYNONYMS = {
    "oreo": "oreo pleasure",
    "oreo shake": "oreo pleasure",
    "oreo milkshake": "oreo pleasure",
    "oreo milk shake": "oreo pleasure",
    "chicken tikka": "the real tikka pizza",
    "chicken tikka pizza": "the real tikka pizza",
    "chiken tikka": "the real tikka pizza",
    "chiken tikka pizza": "the real tikka pizza",
    "zngr": "chicken thunder zinger",
    "zinger": "chicken thunder zinger",
    "thunder zinger": "chicken thunder zinger",
    "thunder zinger burger": "chicken thunder zinger",
    "crunchy wrap": "crunchy madness",
    "crnchy wrap": "crunchy madness",
    "crispy wrap": "crispy wrap",
    "plain fries": "plain fries",
    "friz": "plain fries",
    "fries": "plain fries",
    "coke": "cold drink",
    "cola": "cold drink",
    "pepsi": "cold drink",
    "soft drink": "cold drink",
}

FAMILY_WORD_RE = {
    "pizza": re.compile(r"\bpizz+a+s*\b", re.I),
    "burger": re.compile(r"\bburg+e?r+s*\b", re.I),
    "shake": re.compile(r"\bshak+e*s*\b", re.I),
    "sandwich": re.compile(r"\bsandw+i+ch+e*s*\b", re.I),
    "wrap": re.compile(r"\bwrap+s*\b", re.I),
    "fries": re.compile(r"\bfri+e+s*\b", re.I),
}

VOLUME_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:l|ltr|litre|liter)\b", re.I)
ML_VOLUME_RE = re.compile(r"\d+(?:\.\d+)?\s*ml\b", re.I)
QTY_RE = re.compile(r"^\s*(\d+)\s*(?:x\s*)?", re.I)
VERB_PHRASE_GUARDS = (
    (re.compile(r"\bkar\s+do\b", re.I), "__VERB_KARDO__"),
    (re.compile(r"\bkr\s+do\b", re.I), "__VERB_KRDO__"),
    (re.compile(r"\blaga\s+do\b", re.I), "__VERB_LAGADO__"),
    (re.compile(r"\bbhej\s+do\b", re.I), "__VERB_BHEJDO__"),
    (re.compile(r"\bkr\s+dena\b", re.I), "__VERB_KRDENA__"),
)
HTML_TAG_RE = re.compile(r"<[^>]*>")


def empty_cart():
    return {"lines": [], "fulfillment": None, "address": None, "phone": None}


def item_tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(t) > 2 and t not in STOP_TOKENS]


def normalize_numbers(text: str) -> str:
    out = (text or "").lower()
    guards: list[tuple[str, str]] = []
    for pattern, token in VERB_PHRASE_GUARDS:
        out, n = pattern.subn(token, out)
        if n:
            guards.append((token, pattern.pattern.replace(r"\b", "").replace(r"\s+", " ")))
    for pattern, replacement in NUM_MAP.items():
        out = re.sub(pattern, replacement, out)
    for token, _ in guards:
        if token == "__VERB_KARDO__":
            out = out.replace(token, "kar do")
        elif token == "__VERB_KRDO__":
            out = out.replace(token, "kr do")
        elif token == "__VERB_LAGADO__":
            out = out.replace(token, "laga do")
        elif token == "__VERB_BHEJDO__":
            out = out.replace(token, "bhej do")
        elif token == "__VERB_KRDENA__":
            out = out.replace(token, "kr dena")
    return out


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def tokens_close(a: str, b: str) -> bool:
    a, b = a.lower(), b.lower()
    if not a or not b:
        return False
    if a == b:
        return True
    if min(len(a), len(b)) >= 3 and (a.startswith(b) or b.startswith(a)):
        return True
    if a[0] != b[0]:
        return False
    limit = 1
    return abs(len(a) - len(b)) <= limit and _edit_distance(a, b) <= limit


def sanitize_user_fragment(text: str) -> str:
    cleaned = HTML_TAG_RE.sub(" ", text or "")
    cleaned = cleaned.replace("<", " ").replace(">", " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def strip_courtesy(text: str) -> str:
    out = sanitize_user_fragment(text)
    if not out:
        return ""
    pattern = r"\b(" + "|".join(re.escape(word) for word in sorted(COURTESY_WORDS, key=len, reverse=True)) + r")\b"
    out = re.sub(pattern, " ", out, flags=re.I)
    return re.sub(r"\s+", " ", out).strip()


def is_generic_type_phrase(phrase: str) -> bool:
    cleaned = strip_courtesy(phrase or "")
    cleaned = VOLUME_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\b(small|medium|large|xl|half|full|regular|standard)\b", " ", cleaned, flags=re.I)
    raw = re.findall(r"[a-z0-9]+", cleaned.lower())
    type_hits = {word for word in raw if word in GENERIC_TYPE_WORDS}
    if len(type_hits) >= 2:
        return False
    words = phrase_tokens(cleaned)
    return bool(words) and all(word in GENERIC_TYPE_WORDS for word in words)


def is_off_menu_dish(phrase: str) -> bool:
    blob = strip_courtesy(phrase or "").lower()
    if any(marker in blob for marker in OFF_MENU_MARKERS if " " in marker):
        return True
    words = phrase_tokens(blob)
    return any(word in OFF_MENU_MARKERS for word in words)


def synonym_target_for(phrase: str) -> str | None:
    cleaned = strip_courtesy(re.sub(r"^\s*\d+(?:\.\d+)?\s*(?:x\s*)?", "", phrase or "", flags=re.I))
    low = re.sub(r"\s+", " ", cleaned.lower()).strip()
    if low in ITEM_SYNONYMS:
        return ITEM_SYNONYMS[low]
    for key, target in sorted(ITEM_SYNONYMS.items(), key=lambda row: len(row[0]), reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", low):
            return target
    words = phrase_tokens(low)
    for key, target in ITEM_SYNONYMS.items():
        key_words = [token for token in re.findall(r"[a-z0-9]+", key) if len(token) > 1]
        if key_words and all(any(tokens_close(token, word) for word in words) for token in key_words):
            return target
    return None


def family_word_in(text: str, family: str) -> bool:
    pattern = FAMILY_WORD_RE.get(family)
    if pattern and pattern.search(text or ""):
        return True
    return bool(re.search(rf"\b{re.escape(family)}s?\b", text or "", flags=re.I))


def _qty_near(text: str, needle: str) -> int:
    key = (needle or "").split()[0]
    if not key:
        return 1
    cleaned = VOLUME_RE.sub(" ", text)
    match = re.search(r"(\d+)\s*(?:x\s*)?(?:[a-z]+\s*){0,3}" + re.escape(key), cleaned)
    return int(match.group(1)) if match else 1


def phrase_qty(text: str) -> int:
    raw = text or ""
    if ML_VOLUME_RE.search(raw) or re.search(r"\b\d+\s*ml\b", raw, flags=re.I):
        return 1
    if VOLUME_RE.search(raw):
        return 1
    cleaned = ML_VOLUME_RE.sub(" ", raw.lower())
    cleaned = VOLUME_RE.sub(" ", cleaned)
    match = QTY_RE.match(cleaned)
    return int(match.group(1)) if match else 1


def display_phrase(phrase: str) -> str:
    cleaned = sanitize_user_fragment(phrase)
    cleaned = strip_courtesy(cleaned)
    cleaned = re.sub(r"^\s*\d+(?:\.\d+)?\s*(?:x\s*)?", "", cleaned or "", flags=re.I).strip()
    return cleaned or sanitize_user_fragment(phrase) or "that"


def split_qty_chunks(part: str) -> list[str]:
    text = (part or "").strip()
    if not text:
        return []
    bits = re.split(
        r"(?<=[A-Za-z])\s+(?=\d+(?!\.\d)\s+(?!(?:l|ltr|litre|liter|ml)\b))",
        text,
        flags=re.I,
    )
    return [bit.strip(" -–") for bit in bits if bit.strip(" -–")]


def split_packed_qty_segments(part: str) -> list[str]:
    """Roman Urdu messy orders: '1 burger 1 wrap half fries' without aur/and between items."""
    text = (part or "").strip()
    if not text:
        return []
    normalized = normalize_numbers(text)
    lead = re.compile(
        r"(?:(?<=^)|(?<=\s))(?:\d+(?!\s*(?:\.\d+)?\s*(?:l|ltr|litre|liter)\b)|ak|ek|aik|one)\s+",
        re.I,
    )
    starts = [0]
    for match in lead.finditer(normalized):
        if match.start() > 0:
            starts.append(match.start())
    half = re.compile(r"(?<=\S)\s+(?=half\s+(?:plain\s+)?fri+e+s*\b)", re.I)
    for match in half.finditer(normalized):
        if match.start() > 0 and match.start() not in starts:
            starts.append(match.start())
    starts = sorted(set(starts))
    if len(starts) <= 1:
        return [text]
    segments = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(normalized)
        seg = normalized[start:end].strip(" -–,")
        if seg:
            segments.append(seg)
    return segments


def _split_order_list_piece(part: str) -> list[str]:
    piece = (part or "").strip()
    if not piece:
        return []
    out = []
    for chunk in split_packed_qty_segments(piece):
        out.extend(split_qty_chunks(chunk))
    return out or [piece]


def split_order_phrases(message: str) -> list[str]:
    text = (message or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[•]+", "\n", text)
    # Roman Urdu often uses "or" like "aur" (and). Do not split on bare "or" — item lists use qty segments instead.
    parts = re.split(
        r"[\n,;]+|(?:\s+aur\s+)|(?:\s+and\s+)|(?:\s+ya\s+)",
        text,
        flags=re.I,
    )
    chunks = []
    for part in parts:
        chunks.extend(_split_order_list_piece(part))
    return chunks


def looks_like_multi_item_order(message: str) -> bool:
    return len(split_order_phrases(message)) >= 2


def parse_order_phrases_from_agent(plan_phrase: str | None, plan_phrases: list | None) -> list[str]:
    raw = []
    for row in plan_phrases or []:
        text = str(row or "").strip()
        if text:
            raw.append(text)
    one = (plan_phrase or "").strip()
    if one:
        if ";" in one:
            raw.extend(p.strip() for p in one.split(";") if p.strip())
        elif "\n" in one:
            raw.extend(p.strip() for p in one.splitlines() if p.strip())
        else:
            raw.append(one)
    seen = set()
    out = []
    for phrase in raw:
        key = phrase.lower()
        if key in seen:
            continue
        seen.add(key)
        out.extend(split_order_phrases(phrase) or [phrase])
    return out


def phrase_tokens(text: str) -> list[str]:
    return [
        token for token in re.findall(r"[a-z0-9]+", text.lower())
        if token not in STOP_TOKENS and not token.isdigit() and len(token) > 1
    ]


def alias_overlap(left: str, right: str) -> bool:
    blob_l, blob_r = left.lower(), right.lower()
    for group in ALIAS_GROUPS:
        if any(tag in blob_l for tag in group) and any(tag in blob_r for tag in group):
            return True
    return False


def leftover_content_words(phrase: str, name: str) -> list[str]:
    words = phrase_tokens(strip_courtesy(phrase))
    skip = set(STOP_TOKENS) | set(COURTESY_WORDS)
    blob_name = (name or "").lower()
    blob_phrase = strip_courtesy(phrase or "").lower()
    for group in ALIAS_GROUPS:
        if any(tag in blob_phrase for tag in group) and any(tag in blob_name for tag in group):
            for tag in group:
                skip.update(re.findall(r"[a-z0-9]+", tag))
    skip.update(re.findall(r"[a-z0-9]+", blob_name))
    leftover = []
    for word in words:
        if word in GENERIC_TYPE_WORDS or len(word) <= 2:
            continue
        if word in skip or any(tokens_close(word, token) for token in skip if len(token) > 2):
            continue
        leftover.append(word)
    return leftover


def score_name_match(phrase: str, name: str, tokens: list[str], allow_alias: bool = True) -> int:
    low = strip_courtesy(phrase or "").lower()
    item = (name or "").lower()
    if not item or not low:
        return 0
    if VOLUME_RE.search(low) is None and is_generic_type_phrase(phrase):
        return 0
    if item in low:
        return 100
    target = synonym_target_for(phrase)
    if target and (target == item or target in item or item in target):
        return 100
    words = phrase_tokens(low)
    distinctive = [token for token in (tokens or item_tokens(name)) if len(token) >= 3]
    if allow_alias and alias_overlap(low, item) and not leftover_content_words(phrase, name):
        return 90
    if not words or not distinctive:
        return 0
    exact_hits = 0
    fuzzy_hits = 0
    for token in distinctive:
        matched = None
        for word in words:
            if token == word:
                matched = "exact"
                break
            if len(word) >= 3 and (token.startswith(word) or word.startswith(token)):
                matched = "exact"
                break
            if tokens_close(token, word):
                matched = "fuzzy"
        if matched == "exact":
            exact_hits += 1
        elif matched == "fuzzy":
            fuzzy_hits += 1
    hits = exact_hits + fuzzy_hits
    leftover = leftover_content_words(phrase, name)
    if leftover:
        if hits == len(distinctive) and exact_hits:
            return 80 + hits
        return 0
    if hits == len(distinctive):
        return 80 + hits
    if exact_hits and exact_hits == len(words) and all(len(word) >= 3 for word in words):
        return 70 + exact_hits
    if hits and hits / max(len(distinctive), 1) >= 0.7 and exact_hits:
        return 60 + hits
    return 0


def best_catalog_scored(phrase: str, catalog: list, allow_alias: bool = True) -> tuple[dict | None, int]:
    ranked = []
    for row in catalog or []:
        score = score_name_match(phrase, row.get("name") or "", row.get("tokens") or [], allow_alias=allow_alias)
        if score:
            ranked.append((score, len(row.get("name") or ""), row))
    if not ranked:
        return None, 0
    ranked.sort(key=lambda row: (row[0], -row[1]), reverse=True)
    return ranked[0][2], ranked[0][0]


def best_catalog_match(phrase: str, catalog: list) -> dict | None:
    row, _score = best_catalog_scored(phrase, catalog)
    return row


def compact_key(text: str) -> str:
    cleaned = re.sub(r"\band\b", "", (text or "").lower())
    return re.sub(r"[^a-z0-9]+", "", cleaned)


def match_deal_by_name(phrase: str, cached_deals: list) -> dict | None:
    """A deal name match only — never a loose word like 'burger'."""
    low = (phrase or "").lower().strip()
    if not low:
        return None
    compact = compact_key(low)
    best = None
    best_score = 0
    for deal in cached_deals or []:
        name = (deal.get("name") or "").strip()
        if not name:
            continue
        name_l = name.lower()
        name_compact = compact_key(name)
        if name_l in low or (len(name_compact) >= 6 and name_compact in compact):
            score = 100
        else:
            distinctive = [token for token in (deal.get("tokens") or item_tokens(name)) if len(token) >= 3]
            words = phrase_tokens(phrase)
            if len(distinctive) < 2:
                continue
            if not all(any(tokens_close(token, word) for word in words) for token in distinctive):
                continue
            if leftover_content_words(phrase, name):
                continue
            score = 95
        if score > best_score:
            best, best_score = deal, score
    return best


def parse_deal_products(deal: dict, cached_items: list) -> list[dict]:
    snap = deal.get("items_snapshot") or []
    usable = []
    for row in snap:
        if not isinstance(row, dict):
            continue
        if row.get("item_id"):
            usable.append(row)
        elif row.get("name") and row.get("quantity") and row.get("name") != deal.get("description"):
            usable.append(row)
    if usable:
        sources = usable
    else:
        text = deal.get("description") or " ".join(
            str(row.get("name") or "") for row in snap if isinstance(row, dict)
        )
        sources = [{"name": part} for part in split_order_phrases(text)]

    products = []
    for src in sources:
        if src.get("item_id"):
            products.append({
                "item_id": src["item_id"],
                "quantity": src.get("quantity") or 1,
                "size": src.get("size"),
            })
            continue
        phrase = str(src.get("name") or "").strip()
        if not phrase:
            continue
        item, score = best_catalog_scored(phrase, cached_items)
        if not item or score < 60:
            continue
        products.append({
            "item_id": item["id"],
            "quantity": src.get("quantity") or phrase_qty(normalize_numbers(phrase)),
            "size": src.get("size") or size_from_text(phrase, item.get("sizes") or {}),
        })
    return products


def collapse_lines_to_deal(lines: list, cached_deals: list, cached_items: list) -> list | None:
    item_lines = [line for line in lines or [] if not line.get("is_deal")]
    if not item_lines or any(line.get("is_deal") for line in (lines or [])):
        return None
    got = {}
    for line in item_lines:
        key = (line.get("item_id"), (line.get("size") or "").lower())
        got[key] = got.get(key, 0) + (line.get("quantity") or 1)
    for deal in cached_deals or []:
        need = {}
        products = parse_deal_products(deal, cached_items)
        if len(products) < 2:
            continue
        for product in products:
            key = (product.get("item_id"), (product.get("size") or "").lower())
            need[key] = need.get(key, 0) + (product.get("quantity") or 1)
        if got == need:
            return [{
                "is_deal": True,
                "deal_id": deal["id"],
                "name": deal["name"],
                "price": deal["price"],
                "quantity": 1,
                "items": deal.get("items_snapshot") or products,
            }]
    return None


def _word_in(text: str, word: str) -> bool:
    return bool(re.search(rf"\b{re.escape(word)}\b", text or "", flags=re.I))


def looks_like_cart_edit(message: str) -> bool:
    low = re.sub(r"\s+", " ", (message or "").lower()).strip()
    if not low:
        return False
    if re.search(r"\b(remove|hata|hat[aao]|nikal|delete)\b", low):
        return True
    if re.search(r"\b(repeat|same order|wahi order|pehle jaisa|order repeat)\b", low):
        return True
    if re.search(r"\bab\s+\d+\s+(kar|kr)\b", low):
        return True
    if re.search(r"\b\d+\s+burger.*\bnahi\b.*\bteen\b", low) or re.search(r"\bnahi\s+teen\s+kar", low):
        return True
    if re.search(r"\b(change|badlo|replace|swap)\b", low) and re.search(r"\b(drink|burger|fries|item)\b", low):
        return True
    if re.search(r"\border\s+cancel\s+ni\b", low) or re.search(r"\bcancel\s+ni\s+karna\b", low):
        return True
    return False


def looks_like_repeat_order(message: str) -> bool:
    low = re.sub(r"\s+", " ", (message or "").lower()).strip()
    return bool(
        re.search(
            r"\b(same order|order repeat|repeat order|wahi order|pehle jaisa order|same order repeat)\b",
            low,
        )
    )


def wants_cart_reset(message: str) -> bool:
    low = (message or "").lower()
    if re.search(r"\b(cancel\s+ni|nahi\s+cancel|cancel\s+nahi|order\s+cancel\s+ni)\b", low):
        return False
    return any(key in low for key in ("clear cart", "new order", "naya order", "reset", "cancel order"))


def order_status_inquiry(message: str) -> bool:
    if looks_like_cart_edit(message) or looks_like_repeat_order(message):
        return False
    low = re.sub(r"[^a-z0-9\s]", " ", (message or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    if not low:
        return False
    if _word_in(low, "waiting") or "intezar" in low or "intezaar" in low:
        return True
    if any(re.search(pat, low) for pat in ORDER_STATUS_PATTERNS):
        return True
    status_words = (
        "kahan", "where", "kab", "when", "late", "mila", "aya", "aaya",
        "kitna", "kitni", "time", "lag", "wait", "tak", "status", "track",
    )
    if _word_in(low, "order") and any(_word_in(low, w) for w in status_words):
        return True
    if _word_in(low, "delivery") and any(_word_in(low, w) for w in status_words):
        return True
    if (_word_in(low, "kitna") or _word_in(low, "kitni")) and any(_word_in(low, w) for w in ("time", "lag", "wait")):
        return True
    return False


def looks_like_wellbeing(message: str) -> bool:
    low = re.sub(r"[^a-z\s]", " ", (message or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    return any(
        phrase in low
        for phrase in (
            "kya hal", "kya haal", "kia hal", "kia haal", "kaise ho", "kesy ho",
            "kese ho", "kya scene", "how are you", "how r u", "how are u",
        )
    )


def is_offer_accept(message: str) -> bool:
    """Customer means the item just quoted: 'ya kr do ak', 'yehi', 'that one'."""
    low = re.sub(r"[^a-z\s]", " ", (message or "").lower())
    low = re.sub(r"\s+", " ", low).strip()
    if not low or len(low) > 60:
        return False
    if more_choice(low) or fulfillment_from_text(low):
        return False
    cues = (
        "kr do", "kar do", "krdo", "kardo", "ya kr", "ya kar",
        "yehi", "yahi", "wohi", "woh wala", "wo wala", "that one", "this one",
        "add this", "order this", "ye wala", "ya wala",
    )
    if any(cue in low for cue in cues):
        return True
    return low in {"ak", "ek", "yehi karo", "yahi karo", "ji kr do", "ji kar do"}


def chat_smalltalk(message: str) -> str | None:
    low = re.sub(r"[^a-z\s]", "", (message or "").lower()).strip()
    low = re.sub(r"\s+", " ", low)
    stripped = strip_courtesy(low)
    for candidate in (low, stripped):
        if not candidate:
            continue
        if candidate in THANKS_PHRASES or any(candidate == phrase or candidate.startswith(phrase + " ") for phrase in THANKS_PHRASES):
            return "thanks"
        if candidate in WAIT_PHRASES or any(candidate == phrase or candidate.startswith(phrase + " ") for phrase in WAIT_PHRASES):
            return "waiting"
        if candidate in ACK_PHRASES:
            return "ack"
    return None


def is_meta_phrase(phrase: str) -> bool:
    low = (phrase or "").lower().strip()
    if not low or low in META_PHRASES or chat_smalltalk(phrase):
        return True
    if more_choice(phrase) or fulfillment_from_text(phrase):
        return True
    if looks_like_phone_attempt(phrase) or normalize_pk_mobile(phrase):
        return True
    if re.search(r"\b(house|street|st#|colony|sector|block|phase|address)\b", low):
        return True
    return False


def _litre_amount(text: str) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:l|ltr|litre|liter)\b", (text or "").lower())
    return float(match.group(1)) if match else None


def size_from_text(text: str, sizes: dict) -> str | None:
    if not sizes:
        return None
    low = text.lower().strip()
    ml_match = re.search(r"(\d+(?:\.\d+)?)\s*ml\b", low)
    if ml_match:
        wanted_ml = ml_match.group(1)
        for label in sizes:
            if wanted_ml in str(label).lower().replace(" ", ""):
                return label
        for label in sizes:
            if str(label).lower().startswith(wanted_ml):
                return label
    for label in sizes:
        label_l = str(label).lower()
        if re.search(rf"\b{re.escape(label_l)}\b", low):
            return label
    wanted = _litre_amount(low)
    if wanted is not None:
        exact = None
        for label in sizes:
            amount = _litre_amount(str(label))
            if amount is not None and amount == wanted:
                exact = label
                break
        if exact:
            return exact
    if re.search(r"\bhalf\b", low) and "Regular" in sizes:
        return "Regular"
    for word, label in (("large", "Large"), ("medium", "Medium"), ("small", "Small")):
        if re.search(rf"\b{word}\b", low) and label in sizes:
            return label
    return None


def _size_from(text: str, sizes: dict) -> str | None:
    return size_from_text(text, sizes)


def empty_parse():
    return {
        "lines": [],
        "fulfillment": None,
        "address": None,
        "phone": None,
        "reset": False,
        "unknown": [],
        "unavailable": [],
        "category_asks": [],
    }


def format_item_notes(unknown: list[str], unavailable: list[str]) -> str:
    parts = []
    if unknown:
        labels = [sanitize_user_fragment(display_phrase(item)) or "that" for item in unknown]
        parts.append("Yeh menu mein nahi / Not on the menu: " + ", ".join(labels) + ".")
    if unavailable:
        labels = [sanitize_user_fragment(item) or "that" for item in unavailable]
        parts.append("Yeh ab available nahi / Currently unavailable: " + ", ".join(labels) + ".")
    return "\n".join(parts)


def parse_order_request(message: str, cached_items: list, cached_deals: list, unavailable_items: list | None = None):
    result = empty_parse()
    low = (message or "").lower().strip()
    if not low:
        return result
    if is_info_only_message(message):
        return result
    result["reset"] = any(key in low for key in ("cancel", "reset", "new order", "naya order", "clear cart", "cancel order"))
    result["fulfillment"] = fulfillment_from_text(low)
    result["phone"] = normalize_pk_mobile(message)
    addr_match = re.search(r"(?:house|h#|street|st#|colony|sector|block|phase|address)\s*[\w\s\d,-]+", normalize_numbers(low))
    if addr_match:
        result["address"] = addr_match.group(0).title()
        if not result["fulfillment"]:
            result["fulfillment"] = "delivery"
    if is_meta_phrase(message) and len(split_order_phrases(message)) <= 1:
        return result

    for phrase in split_order_phrases(message):
        if is_meta_phrase(phrase):
            continue
        raw_phrase = phrase
        phrase = normalize_numbers(strip_courtesy(phrase))
        if not phrase:
            if HTML_TAG_RE.search(raw_phrase or "") or "<" in (raw_phrase or ""):
                result["unknown"].append("that")
            continue
        if is_meta_phrase(phrase):
            continue
        qty = phrase_qty(normalize_numbers(phrase))
        if is_off_menu_dish(phrase):
            result["unknown"].append(display_phrase(phrase))
            continue
        category = named_category(phrase, cached_items)
        if category:
            category["size"] = size_from_text(phrase, {"Small": 1, "Medium": 1, "Large": 1, "XL": 1})
            result["category_asks"].append(category)
            continue
        deal = match_deal_by_name(phrase, cached_deals)
        if deal:
            result["lines"].append({
                "is_deal": True,
                "deal_id": deal["id"],
                "name": deal["name"],
                "price": deal["price"],
                "quantity": qty or _qty_near(phrase, deal.get("name") or ""),
                "items": deal.get("items_snapshot") or [],
            })
            continue
        if is_generic_type_phrase(phrase) and VOLUME_RE.search(phrase or "") is None:
            category = detect_category_request(phrase, cached_items)
            if category:
                category["size"] = size_from_text(phrase, {"Small": 1, "Medium": 1, "Large": 1, "XL": 1})
                result["category_asks"].append(category)
                continue
        item, item_score = best_catalog_scored(phrase, cached_items)
        if item and item_score >= 60:
            result["lines"].append({
                "is_deal": False,
                "item_id": item["id"],
                "quantity": qty,
                "size": size_from_text(phrase, item.get("sizes") or {}),
            })
            continue
        missing, missing_score = best_catalog_scored(phrase, unavailable_items or [])
        if missing and missing_score >= 80 and item_score < 60:
            result["unavailable"].append(missing.get("name") or display_phrase(phrase))
            continue
        category = detect_category_request(phrase, cached_items)
        if category:
            category["size"] = size_from_text(phrase, {"Small": 1, "Medium": 1, "Large": 1})
            result["category_asks"].append(category)
            continue
        if detect_family_request(phrase, cached_items):
            continue
        if phrase_tokens(phrase) or phrase_qty(phrase) > 1:
            result["unknown"].append(display_phrase(phrase))
    collapsed = collapse_lines_to_deal(result["lines"], cached_deals, cached_items)
    if collapsed:
        result["lines"] = collapsed
    return result


def parse_turn(message: str, cached_items: list, cached_deals: list):
    parsed = parse_order_request(message, cached_items, cached_deals)
    return parsed["lines"], parsed["fulfillment"], parsed["address"], parsed["phone"], parsed["reset"]


def merge_cart(cart: dict | None, lines, fulfillment, address, phone, reset: bool) -> dict:
    extra = {
        key: value for key, value in (cart or {}).items()
        if key not in {"lines", "fulfillment", "address", "phone"}
    }
    if reset or not cart:
        merged = empty_cart()
        if reset and not lines and not fulfillment and not address and not phone:
            return merged
    else:
        merged = {
            "lines": list(cart.get("lines") or []),
            "fulfillment": cart.get("fulfillment"),
            "address": cart.get("address"),
            "phone": cart.get("phone"),
            **extra,
        }

    for incoming in lines:
        replaced = False
        for index, existing in enumerate(merged["lines"]):
            same_deal = incoming.get("is_deal") and existing.get("deal_id") == incoming.get("deal_id")
            same_item = (
                not incoming.get("is_deal")
                and existing.get("item_id") == incoming.get("item_id")
                and existing.get("size") == incoming.get("size")
            )
            if same_deal or same_item:
                merged["lines"][index] = incoming
                replaced = True
                break
        if not replaced:
            merged["lines"].append(incoming)

    if fulfillment:
        merged["fulfillment"] = fulfillment
    if address:
        merged["address"] = address
    if phone:
        merged["phone"] = phone
    return merged


def named_category(message: str, cached_items: list) -> dict | None:
    """Exact category name, so 'Signature Pizza' is not the item Signature Special Pizza."""
    grouped: dict[str, list] = {}
    for item in cached_items or []:
        key = (item.get("category") or "").strip()
        if key:
            grouped.setdefault(key, []).append(item)
    if not grouped:
        return None
    low = normalize_numbers(strip_courtesy((message or "").lower().strip()))
    low = re.sub(r"^\s*\d+\s*(?:x\s*)?", "", low)
    low = re.sub(r"\s+\d+\s*$", "", low)
    low = re.sub(r"\b(small|medium|large|xl|half|full|regular)\b", "", low)
    low = re.sub(r"\s+", " ", low).strip()
    if not low:
        return None
    for category, items in grouped.items():
        aliases = {category.lower(), category.lower().rstrip("s")}
        if low in aliases:
            return {
                "category": category,
                "items": items,
                "quantity": phrase_qty(normalize_numbers(message)),
            }
    return None


def detect_family_request(message: str, cached_items: list) -> dict | None:
    """If they said a generic family like 'pizza', offer the family categories."""
    low = normalize_numbers(strip_courtesy((message or "").lower().strip()))
    if is_off_menu_dish(low):
        return None
    available = set(menu_categories(cached_items))
    for family, names in CATEGORY_FAMILIES.items():
        present = [name for name in names if name in available]
        if len(present) < 2:
            continue
        if not family_word_in(low, family):
            continue
        for name in present:
            specific = re.sub(rf"\b{re.escape(family)}s?\b", "", name.lower()).strip()
            if specific and re.search(rf"\b{re.escape(specific)}\b", low):
                return None
        leftover = leftover_content_words(low, family)
        if leftover and any(word in OFF_MENU_MARKERS for word in leftover):
            return None
        return {"family": family, "categories": present}
    return None


def family_poll(family: dict) -> dict:
    label = family.get("family") or "item"
    return {
        "kind": "category",
        "question": f"Kaunsi {label}? / Which {label}?",
        "options": family.get("categories") or [],
    }


def detect_category_request(message: str, cached_items: list) -> dict | None:
    """If they named a category but not a specific item, return the matching items."""
    norm = normalize_numbers(strip_courtesy((message or "").lower().strip()))
    if not cached_items or is_off_menu_dish(norm):
        return None

    grouped: dict[str, list] = {}
    for item in cached_items:
        key = (item.get("category") or "Other").strip()
        grouped.setdefault(key, []).append(item)

    words = phrase_tokens(norm)
    for category, items in grouped.items():
        aliases = {category.lower(), category.lower().rstrip("s")}
        for part in re.split(r"[&,/]| and ", category.lower()):
            part = part.strip()
            if part:
                aliases.add(part)
                aliases.add(part.rstrip("s"))
        alias_tokens = set()
        for alias in aliases:
            alias_tokens.update(re.findall(r"[a-z0-9]+", alias))
        matched = False
        for alias in aliases:
            if not alias or len(alias) < 3:
                continue
            if re.search(rf"\b{re.escape(alias)}\b", norm):
                matched = True
                break
            if any(family_word_in(word, alias.rstrip("s")) or tokens_close(alias, word) for word in words if len(word) > 2):
                matched = True
                break
        if not matched:
            continue
        leftover = [
            word for word in words
            if word not in GENERIC_TYPE_WORDS
            and word not in alias_tokens
            and not any(tokens_close(word, alias) for alias in alias_tokens if len(alias) > 2)
            and len(word) > 2
        ]
        if leftover:
            continue
        qty = phrase_qty(norm)
        return {"category": category, "items": items, "quantity": qty}
    return None


def normalize_pk_mobile(text: str) -> str | None:
    digits = re.sub(r"[^\d]", "", text or "")
    if digits.startswith("92") and len(digits) >= 12:
        digits = "0" + digits[2:]
    match = re.search(r"03\d{9}", digits)
    return match.group(0) if match else None


def looks_like_phone_attempt(text: str) -> bool:
    compact = re.sub(r"[\s\-()+]", "", text or "")
    return bool(re.fullmatch(r"\+?\d{6,15}", compact))


def is_valid_pk_mobile(text: str | None) -> bool:
    return bool(normalize_pk_mobile(text or ""))


def fulfillment_from_text(message: str) -> str | None:
    low = message.lower().strip()
    if any(w in low for w in ("parcel", "parsal", "pickup", "pick up", "dinein", "dine in", "takeaway", "take away")):
        return "pickup"
    if any(w in low for w in ("delivery", "deliver", "ghar", "home")):
        return "delivery"
    return None


def flavor_poll(category: str, items: list) -> dict:
    options = []
    seen = set()
    for item in items[:12]:
        label = (item.get("name") or "")[:80].strip()
        if label and label not in seen:
            seen.add(label)
            options.append(label)
    return {
        "kind": "flavor",
        "question": f"Kaunsi {category}? / Which {category}?",
        "options": options,
        "category": category,
    }


def size_poll(item: dict) -> dict:
    sizes = list((item.get("sizes") or {}).keys())[:12]
    name = item.get("name") or "item"
    return {
        "kind": "size",
        "question": f"{name} — kaunsa size? / Which size?",
        "options": sizes,
        "item_id": item.get("id"),
        "item_name": name,
    }


def menu_categories(cached_items: list) -> list[str]:
    seen = []
    for item in cached_items or []:
        key = (item.get("category") or "").strip()
        if key and key not in seen:
            seen.append(key)
    return seen[:12]


def more_poll() -> dict:
    return {
        "kind": "more",
        "question": "Aur kuch chahiye? / Anything else?",
        "options": ["Yes / Haan", "No / Nahi"],
    }


def category_poll(cached_items: list) -> dict:
    return {
        "kind": "category",
        "question": "Kya order karna hai? / What would you like?",
        "options": menu_categories(cached_items),
    }


def more_choice(message: str) -> str | None:
    low = message.lower().strip()
    if low.startswith("yes") or low in {"haan", "han", "ji", "haan ji"}:
        return "yes"
    if low.startswith("no") or low in {"nahi", "nahin", "na"}:
        return "no"
    return None


def fulfillment_poll() -> dict:
    return {
        "kind": "fulfillment",
        "question": "Delivery chahiye ya Parcel? / Delivery or Parcel?",
        "options": ["Delivery", "Parcel"],
    }


def confirm_poll() -> dict:
    return {
        "kind": "confirm",
        "question": "Order confirm karein? / Confirm this order?",
        "options": ["Confirm", "Change"],
    }


AVAILABILITY_HINTS = (
    "available", "availability", "kon sa", "kaun sa", "konsa", "kaunsa", "kya hai",
    "options", "choices", "list bhejo", "list bhej", "dikhao", "have you", "what do you",
    "ap ka pas", "aap ke paas", "ap ke pas", "pass kya", "menu mein kya",
)

INFO_STOP_WORDS = {
    "price", "rate", "cost", "kitne", "kitna", "kitni", "kitny", "btao", "batao", "bataye",
    "dikhao", "sath", "bhi", "bhe", "available", "kon", "kaun", "kya", "hai", "hain", "ha", "hy", "hn",
    "ap", "aap", "pas", "paas", "please", "plz", "ji", "bhai", "the", "and", "with", "daam", "qeemat",
}


def is_price_inquiry(message: str) -> bool:
    low = normalize_numbers(strip_courtesy((message or "").lower()))
    if not low:
        return False
    if re.search(r"\b(price|rate|cost|charges?|kitne|kitna|kitni|kitny|pricing|qimat|qeemat|daam)\b", low):
        return True
    if re.search(r"\b(kitny|kitne|kitna|kitni)\s*(k|ka|ke)\s*(ha|hai|hain|hy|hn)?\b", low):
        return True
    if re.search(r"\b(ki|ka|ke)\s+(price|rate|kitne|kitna|kitny)\b", low):
        return True
    if re.search(r"\b(btao|batao|bataye|dikhao|send|bhejo|bhej)\b", low) and re.search(
        r"\b(sath|bhi|bhe|price|rate|cost|kitne|kitna|kitny)\b", low
    ):
        return True
    return False


def is_availability_inquiry(message: str) -> bool:
    low = normalize_numbers(strip_courtesy((message or "").lower()))
    if not low:
        return False
    return any(h in low for h in AVAILABILITY_HINTS)


def is_info_only_message(message: str) -> bool:
    return is_price_inquiry(message) or is_availability_inquiry(message)


def format_items_price_list(items: list, currency: str, limit: int = 12) -> str:
    lines = []
    for item in (items or [])[:limit]:
        name = (item.get("name") or "").strip()
        if not name:
            continue
        sizes = item.get("sizes") or {}
        if sizes:
            size_bits = " · ".join(f"{label} {currency} {price}" for label, price in sizes.items())
            lines.append(f"• {name} — {size_bits}")
        else:
            lines.append(f"• {name} — {currency} {item.get('price', '')}")
    extra = len(items or []) - limit
    if extra > 0:
        lines.append(f"… aur {extra} options / … and {extra} more")
    return "\n".join(lines)


def _items_for_poll_options(options: list, cached_items: list) -> list:
    if not options:
        return []
    by_name = {(i.get("name") or "").strip().lower(): i for i in cached_items or []}
    by_category = {}
    for item in cached_items or []:
        cat = (item.get("category") or "").strip()
        by_category.setdefault(cat, []).append(item)
    picked = []
    seen = set()
    for opt in options:
        key = str(opt).strip()
        low = key.lower()
        if low in by_name and low not in seen:
            picked.append(by_name[low])
            seen.add(low)
            continue
        if key in by_category:
            for item in by_category[key]:
                il = (item.get("name") or "").lower()
                if il not in seen:
                    picked.append(item)
                    seen.add(il)
    return picked


def format_category_price_overview(categories: list, cached_items: list, currency: str) -> str:
    blocks = []
    for cat in categories or []:
        items = [i for i in cached_items or [] if (i.get("category") or "").strip() == cat]
        if not items:
            continue
        sample = format_items_price_list(items[:5], currency)
        blocks.append(f"*{cat}*\n{sample}")
    return "\n\n".join(blocks)


def _items_for_family_keyword(family: str, cached_items: list) -> list:
    out = []
    for item in cached_items or []:
        blob = f"{item.get('name') or ''} {item.get('category') or ''}".lower()
        if family in blob:
            out.append(item)
    return out


def _strip_followup_prefix(text: str) -> str:
    return re.sub(r"^(or|aur|and|phir|to|wr|w)\s+", "", (text or "").strip(), flags=re.I)


def _items_matching_name_tokens(low: str, cached_items: list) -> list:
    """Match items when user names something specific (e.g. tikka pizza, zinger)."""
    skip = INFO_STOP_WORDS | GENERIC_TYPE_WORDS | {"price", "rate", "kitne", "kitna", "kya", "h", "hai", "han"}
    tokens = [t for t in phrase_tokens(low) if t not in skip and len(t) > 2]
    if not tokens:
        return []
    scored = []
    for item in cached_items or []:
        name = (item.get("name") or "").lower()
        name_tokens = set(re.findall(r"[a-z0-9]+", name))
        hits = sum(1 for t in tokens if t in name or any(tokens_close(t, nt) for nt in name_tokens))
        if hits >= max(1, len(tokens) - 1):
            scored.append((hits, item))
    if not scored:
        return []
    scored.sort(key=lambda pair: pair[0], reverse=True)
    top = scored[0][0]
    return [item for hits, item in scored if hits == top][:8]


def _resolve_info_menu_focus_part(low: str, cached_items: list) -> dict | None:
    item, score = best_catalog_scored(low, cached_items)
    if item and score >= 52:
        return {"label": item.get("name") or "item", "items": [item]}

    specific = _items_matching_name_tokens(low, cached_items)
    if specific and len(specific) <= 6:
        return {"label": specific[0].get("name") or "item", "items": specific}

    for fam in ("burger", "sandwich", "wrap", "shake", "drink", "fries", "chicken"):
        if family_word_in(low, fam):
            items = _items_for_family_keyword(fam, cached_items)
            return {"label": fam, "items": items}

    if family_word_in(low, "pizza"):
        family = detect_family_request(low, cached_items)
        if family:
            cats = family.get("categories") or []
            out = []
            for cat in cats:
                out.extend(i for i in cached_items if (i.get("category") or "").strip() == cat)
            if out:
                return {"label": "pizza", "items": out}
        pizza_items = _items_for_family_keyword("pizza", cached_items)
        if pizza_items:
            return {"label": "pizza", "items": pizza_items}

    category = detect_category_request(low, cached_items)
    if category:
        return {"label": category.get("category") or "menu", "items": category.get("items") or []}

    return None


def resolve_info_menu_focus(message: str, cached_items: list) -> dict | None:
    """What menu items does this price/availability question refer to? (Ignores stale poll context.)"""
    if not is_info_only_message(message):
        return None
    low = _strip_followup_prefix(normalize_numbers(strip_courtesy((message or "").lower())))

    parts = [p.strip() for p in re.split(r"\s+(?:aur|and|,)\s+", low) if p.strip()]
    if len(parts) > 1:
        merged = []
        labels = []
        seen_ids = set()
        for part in parts:
            chunk = re.sub(r"\b(dono|dono ka|ka rate|rate btao|btao|kitne|kitna)\b", " ", part)
            chunk = re.sub(r"\s+", " ", chunk).strip()
            sub = _resolve_info_menu_focus_part(chunk, cached_items)
            if sub and sub.get("items"):
                labels.append(str(sub.get("label") or "item"))
                for row in sub["items"]:
                    rid = row.get("id") or row.get("name")
                    if rid not in seen_ids:
                        seen_ids.add(rid)
                        merged.append(row)
        if merged:
            return {"label": ", ".join(labels[:4]), "items": merged}

    return _resolve_info_menu_focus_part(low, cached_items)


def try_customer_info_reply(
    message: str,
    cart: dict,
    cached_items: list,
    cached_deals: list,
    currency: str,
) -> str | None:
    """Answer price / availability questions without treating them as mystery menu items."""
    if not is_info_only_message(message):
        return None

    focus = resolve_info_menu_focus(message, cached_items)
    pending = (cart or {}).get("pending_poll") or {}

    focused_items = (focus or {}).get("items") or []
    if is_availability_inquiry(message) and len(focused_items) != 1:
        family = detect_family_request(message, cached_items)
        if family:
            body = format_category_price_overview(family.get("categories") or [], cached_items, currency)
            if body:
                label = family.get("family") or "items"
                return (
                    f"Ji, hamare paas yeh {label} categories hain / We have these {label} options:\n\n"
                    f"{body}\n\nCategory ya pizza ka naam likhein. / Type a category or pizza name."
                )

    if focus is not None:
        items = focus.get("items") or []
        label = focus.get("label") or "item"
        if not items:
            return (
                f"Is waqt menu par {label} ki line upload nahi / we don't list {label} on this menu right now. "
                "'menu' likhein ya pizza, drinks, deals dekhein. / Type menu to see what we serve."
            )
        body = format_items_price_list(items, currency, limit=15)
        if body:
            if is_price_inquiry(message):
                return f"Ji, yeh rates hain / Here are the prices:\n\n{body}"
            return (
                f"Ji, yeh available hain / Here is what we have:\n\n{body}\n\n"
                "Order ke liye naam likhein. / Type the name to order."
            )

    options = pending.get("options") or []
    kind = pending.get("kind") or ""

    if options and kind in {"category", "flavor", "size"}:
        category_opts = [
            opt for opt in options
            if any((i.get("category") or "").strip() == opt for i in cached_items)
        ]
        if kind == "category" and category_opts:
            body = format_category_price_overview(category_opts, cached_items, currency)
        else:
            items = _items_for_poll_options(options, cached_items)
            body = format_items_price_list(items, currency)
        if body:
            tail = (
                "\n\nPoll se option tap karein, ya item ka naam likh dein. / "
                "Tap the poll option, or type the item name."
            )
            if is_price_inquiry(message):
                return f"Ji, yeh rates hain / Here are the prices:\n\n{body}{tail}"
            return f"Ji, yeh options available hain / Here is what we have:\n\n{body}{tail}"

    if is_price_inquiry(message):
        family = detect_family_request(message, cached_items)
        if family:
            body = format_category_price_overview(family.get("categories") or [], cached_items, currency)
            if body:
                label = family.get("family") or "items"
                return (
                    f"Ji, {label} ke rates / {label.title()} prices:\n\n"
                    f"{body}\n\nCategory ya pizza ka naam likhein. / Type a category or pizza name."
                )

    category = detect_category_request(message, cached_items)
    if category:
        body = format_items_price_list(category.get("items") or [], currency)
        if body:
            cat = category.get("category") or "Menu"
            if is_price_inquiry(message):
                return f"*{cat}* — rates / prices:\n\n{body}\n\nOrder ke liye naam likhein. / Type a name to order."
            return f"*{cat}* — available items:\n\n{body}\n\nJo chahiye us ka naam bhejein. / Send the item name to order."

    if is_price_inquiry(message):
        sample = format_items_price_list(cached_items[:10], currency)
        return (
            "Poora menu photos mein hai — 'menu' likhein. Kuch popular items:\n\n"
            f"{sample}\n\nKisi category ka naam likhein (jaise Signature Pizza). / Type menu for photos, or name a category."
        )
    return None


def resolve_poll_choice(message: str, cart: dict) -> str | None:
    if is_info_only_message(message):
        return None
    pending = (cart or {}).get("pending_poll") or {}
    options = pending.get("options") or []
    if not options:
        return None
    low = message.lower().strip()
    if low.isdigit():
        index = int(low) - 1
        if 0 <= index < len(options):
            return options[index]
    for option in options:
        if low == str(option).lower():
            return option
    for option in options:
        opt_low = str(option).lower()
        if low in opt_low or opt_low in low:
            return option
    words = {w for w in re.findall(r"[a-z0-9]+", low) if len(w) > 2 and w not in INFO_STOP_WORDS}
    for option in options:
        opt_words = set(re.findall(r"[a-z0-9]+", str(option).lower()))
        if words and words.issubset(opt_words):
            return option
        if len(words) == 1:
            only = next(iter(words))
            if any(tokens_close(only, ow) for ow in opt_words):
                return option
    return None


def poll_text(poll: dict) -> str:
    lines = [poll.get("question") or "Choose one / Ek option choose karein", ""]
    for index, option in enumerate(poll.get("options") or [], 1):
        lines.append(f"{index}. {option}")
    lines.append("\nPoll mein tap karein. / Tap a poll option.")
    return "\n".join(lines)


def apply_pending_size(message: str, cart: dict) -> list:
    pending = (cart or {}).get("pending_item") or {}
    if not pending.get("item_id"):
        return []
    size = size_from_text(message, pending.get("sizes") or {})
    if not size:
        return []
    return [{
        "is_deal": False,
        "item_id": pending["item_id"],
        "quantity": pending.get("quantity") or 1,
        "size": size,
    }]
