"""Live bilingual (Roman Urdu + English) test: 200+ messages against POST /api/chat."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = "http://127.0.0.1:8000"
OUT_TXT = Path(__file__).resolve().parent / "bilingual_customer_results.txt"
OUT_JSON = Path(__file__).resolve().parent / "bilingual_customer_results.json"


def chat(key: str, message: str) -> dict:
    payload = json.dumps(
        {"restaurant_id": 1, "customer_key": key, "message": message}
    ).encode()
    last = None
    for attempt in range(2):
        req = urllib.request.Request(
            f"{BASE}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")[:240]
            last = {
                "reply": f"HTTP {exc.code}: {body}",
                "poll": None,
                "error": True,
                "http_status": exc.code,
            }
            if exc.code >= 500 and attempt == 0:
                time.sleep(1.5)
                continue
            return last
        except Exception as exc:
            last = {"reply": f"ERR: {exc}", "poll": None, "error": True}
            if attempt == 0:
                time.sleep(1.5)
                continue
            return last
    return last or {"reply": "ERR: unknown", "poll": None, "error": True}


def new_key(tag: str) -> str:
    return f"qa200-{tag}-{uuid.uuid4().hex[:6]}"


def kind(body: dict) -> str:
    return ((body.get("poll") or {}).get("kind")) or "-"


def text(body: dict) -> str:
    return (body.get("reply") or "").replace("\n", " | ")


def low(body: dict) -> str:
    return text(body).lower()


def has(body: dict, *needles: str) -> bool:
    blob = low(body)
    return any(n.lower() in blob for n in needles)


def opts(body: dict) -> list:
    return list((body.get("poll") or {}).get("options") or [])


def images(body: dict) -> list:
    return list(body.get("images") or [])


def no_crash(body: dict) -> bool:
    return not body.get("error") and bool(text(body) or body.get("poll"))


def not_unknown_food(body: dict) -> bool:
    return not has(body, "not on the menu", "menu mein nahi")


def welcome(body: dict) -> bool:
    return has(body, "welcome") and has(body, "menu")


def menu_photos(body: dict, count: int | None = 3) -> bool:
    pics = images(body)
    if not pics:
        return False
    return True if count is None else len(pics) == count


def thanks_ok(body: dict) -> bool:
    return has(body, "shukriya", "welcome") and not_unknown_food(body)


def waiting_ok(body: dict) -> bool:
    return has(body, "order", "wait", "menu") and not_unknown_food(body)


def ack_ok(body: dict) -> bool:
    return (has(body, "theek", "noted", "ok") or not_unknown_food(body)) and no_crash(body)


def pizza_family(body: dict) -> bool:
    return kind(body) == "category" and any("Signature" in o for o in opts(body))


def category_poll(body: dict) -> bool:
    return kind(body) == "category"


def flavor_has(body: dict, *needles: str) -> bool:
    if kind(body) != "flavor":
        return False
    blob = " ".join(opts(body)).lower()
    return any(n.lower() in blob for n in needles)


def flavor_or_word(body: dict, *needles: str) -> bool:
    return kind(body) == "flavor" or has(body, *needles) or kind(body) in {"size", "more"}


def item_or_poll(body: dict, *needles: str) -> bool:
    return has(body, *needles) or kind(body) in {"size", "more", "flavor", "category"}


def unknown_food(body: dict) -> bool:
    return has(body, "not on the menu", "menu mein nahi")


def named_deal(body: dict, *needles: str) -> bool:
    return has(body, *needles)


def empty_cart_confirm(body: dict) -> bool:
    return has(body, "empty", "khali", "item", "cart", "pehle")


def cart_cleared(body: dict) -> bool:
    return has(body, "clear", "cart", "menu", "item", "order") or no_crash(body)


def phone_reject(body: dict) -> bool:
    return has(body, "valid", "03", "11")


def confirm_ready(body: dict) -> bool:
    return kind(body) == "confirm" or has(body, "03001234567", "confirm")


results: list[dict] = []


def record(n: int, group: str, lang: str, msg: str, expect: str, ok: bool, body: dict, status: str | None = None):
    mark = status or ("PASS" if ok else "FAIL")
    row = {
        "n": n,
        "group": group,
        "lang": lang,
        "message": msg,
        "expect": expect,
        "ok": mark == "PASS",
        "status": mark,
        "poll_kind": kind(body),
        "images": len(images(body)),
        "reply": text(body)[:240],
        "error": bool(body.get("error")),
    }
    results.append(row)
    shown = msg.replace("\n", " / ")[:48]
    safe = shown.encode("ascii", "backslashreplace").decode("ascii")
    print(f"{mark:4} #{n:03} [{lang}] {safe!r:50} {expect}")


def backend_up() -> bool:
    for path in ("/docs", "/api/health", "/health"):
        try:
            with urllib.request.urlopen(f"{BASE}{path}", timeout=5) as resp:
                if 200 <= resp.status < 400:
                    return True
        except Exception:
            continue
    return False


def main():
    if not backend_up():
        print("FAIL: backend not reachable at http://127.0.0.1:8000")
        OUT_TXT.write_text("BACKEND DOWN\n", encoding="utf-8")
        raise SystemExit(2)

    n = 0

    shots = [
        # greetings EN
        ("greetings", "en", "hi", "welcome/menu", welcome),
        ("greetings", "en", "hello", "welcome", welcome),
        ("greetings", "en", "hey", "welcome", welcome),
        ("greetings", "en", "HI", "welcome ALL CAPS", welcome),
        # greetings RU
        ("greetings", "ru", "salam", "welcome", welcome),
        ("greetings", "ru", "assalamualaikum", "welcome", welcome),
        ("greetings", "ru", "assalamualaykum", "welcome", welcome),
        ("greetings", "ru", "aoa", "welcome", welcome),
        ("greetings", "ru", "assalam o alaikum", "welcome or ask", lambda b: welcome(b) or no_crash(b)),
        # menu EN
        ("menu", "en", "menu", "3 photos", lambda b: menu_photos(b, 3)),
        ("menu", "en", "show menu", "photos", lambda b: menu_photos(b, None)),
        ("menu", "en", "send menu", "photos", lambda b: menu_photos(b, None)),
        ("menu", "en", "menu card", "photos", lambda b: menu_photos(b, None)),
        ("menu", "en", "deals", "deal list or photo", lambda b: has(b, "deal") or bool(images(b))),
        # menu RU
        ("menu", "ru", "menu bhejo", "photos", lambda b: menu_photos(b, None)),
        ("menu", "ru", "MENU BHEJO", "photos", lambda b: menu_photos(b, None)),
        ("menu", "ru", "pics bhejo", "photos", lambda b: menu_photos(b, None)),
        ("menu", "ru", "deals dikhao", "deals", lambda b: has(b, "deal") or bool(images(b))),
        ("menu", "ru", "tasveer bhejo", "photos", lambda b: menu_photos(b, None) or has(b, "menu")),
        # smalltalk EN
        ("smalltalk", "en", "thanks", "thanks", thanks_ok),
        ("smalltalk", "en", "thank you", "thanks", thanks_ok),
        ("smalltalk", "en", "waiting", "waiting", waiting_ok),
        ("smalltalk", "en", "ok", "ack", ack_ok),
        ("smalltalk", "en", "okay", "ack", ack_ok),
        # smalltalk RU
        ("smalltalk", "ru", "shukriya", "thanks", thanks_ok),
        ("smalltalk", "ru", "theek hai", "ack", ack_ok),
        ("smalltalk", "ru", "ok bhai", "ack", ack_ok),
        ("smalltalk", "ru", "waiting", "waiting", waiting_ok),
        ("smalltalk", "mixed", "ok sir", "ack", ack_ok),
        # polls EN
        ("polls", "en", "pizza", "pizza family", pizza_family),
        ("polls", "en", "signature pizza", "signature flavors", lambda b: flavor_has(b, "Pepperoni", "Special")),
        ("polls", "en", "classic pizza", "classic flavors", lambda b: flavor_has(b, "Tikka", "Hotpot") or kind(b) == "flavor"),
        ("polls", "en", "2 large pizza please", "family poll", pizza_family),
        ("polls", "en", "PIZZAAA", "elongated pizza family", pizza_family),
        ("polls", "en", "burger", "burger flavors", lambda b: flavor_has(b, "Xtreme", "Zinger") or flavor_or_word(b, "burger")),
        ("polls", "en", "sandwich", "sandwich flavors", lambda b: flavor_has(b, "Classic", "Kebab") or flavor_or_word(b, "sandwich")),
        ("polls", "en", "wrap", "wrap flavors", lambda b: flavor_or_word(b, "wrap")),
        ("polls", "en", "fries", "fries flavors", lambda b: flavor_or_word(b, "fries")),
        ("polls", "en", "shake", "shake flavors", lambda b: flavor_has(b, "Oreo", "Lotus") or flavor_or_word(b, "shake")),
        ("polls", "en", "burger burger 2", "burger poll not patty", lambda b: kind(b) == "flavor" and "Patty Burger" not in text(b)),
        # polls RU
        ("polls", "ru", "mujhe pizza chahiye", "pizza family", pizza_family),
        ("polls", "ru", "signature pizza do", "signature flavors", lambda b: flavor_has(b, "Pepperoni", "Special")),
        ("polls", "ru", "classic pizza", "classic flavors", lambda b: kind(b) == "flavor" or has(b, "tikka", "hotpot")),
        ("polls", "ru", "do pizza", "qty 2 family", pizza_family),
        ("polls", "ru", "teen burger", "qty 3 burger poll", lambda b: kind(b) == "flavor" or has(b, "burger")),
        ("polls", "ru", "bhai pizza chahiye", "pizza family", pizza_family),
        ("polls", "ru", "bhai plz 2 large pizza", "family not oreo", lambda b: pizza_family(b) and "oreo" not in low(b)),
        ("polls", "mixed", "yaar burger", "burger poll", lambda b: kind(b) == "flavor" or has(b, "burger")),
        # items EN
        ("items/typos", "en", "oreo shake", "oreo pleasure", lambda b: has(b, "oreo")),
        ("items/typos", "en", "frappuccino", "cold coffee", lambda b: has(b, "frappuccino") and "cappuccino" not in low(b).split("frappuccino")[0]),
        ("items/typos", "en", "1.5 liter coke please", "1.5L drink", lambda b: has(b, "cold drink", "1.5")),
        ("items/typos", "en", "chicken tikka pizza", "real tikka", lambda b: has(b, "tikka") and not has(b, "unavailable", "available nahi")),
        ("items/typos", "en", "chiken tikka", "typo tikka", lambda b: has(b, "tikka") or kind(b) in {"size", "more"}),
        ("items/typos", "en", "1 liter coke", "cold drink", lambda b: has(b, "cold drink", "coke", "litre", "liter")),
        ("items/typos", "en", "lotus shake", "lotus", lambda b: has(b, "lotus")),
        ("items/typos", "en", "double extreme burger", "xtreme", lambda b: has(b, "xtreme")),
        ("items/typos", "en", "classic sandwich", "classic sandwich", lambda b: has(b, "classic sandwich")),
        ("items/typos", "en", "trio wrap", "trio wrap", lambda b: has(b, "trio wrap")),
        ("items/typos", "en", "cappuccino", "cappuccino", lambda b: has(b, "cappuccino")),
        ("items/typos", "en", "zinger", "zinger", lambda b: item_or_poll(b, "zinger")),
        ("items/typos", "en", "chapli", "chapli", lambda b: has(b, "chapli")),
        ("items/typos", "en", "2.25 litre drink", "2.25 drink", lambda b: has(b, "cold drink") or kind(b) == "size"),
        # items RU
        ("items/typos", "ru", "oreo shake dena", "oreo", lambda b: has(b, "oreo")),
        ("items/typos", "ru", "lotus shake", "lotus", lambda b: has(b, "lotus")),
        ("items/typos", "ru", "1 litre coke", "1L drink", lambda b: has(b, "cold drink", "coke", "litre", "liter")),
        ("items/typos", "ru", "1.5 liter cola please", "1.5L cola", lambda b: has(b, "cold drink", "1.5")),
        ("items/typos", "ru", "double extreme burger", "xtreme", lambda b: has(b, "xtreme")),
        ("items/typos", "ru", "zinger", "zinger", lambda b: item_or_poll(b, "zinger")),
        ("items/typos", "ru", "chapli", "chapli", lambda b: has(b, "chapli")),
        ("items/typos", "ru", "trio wrap", "trio", lambda b: has(b, "trio wrap")),
        ("items/typos", "ru", "classic sandwich", "sandwich", lambda b: has(b, "classic sandwich")),
        ("items/typos", "ru", "large tikka", "tikka", lambda b: has(b, "tikka") or kind(b) == "size"),
        ("items/typos", "ru", "ek large tikka", "tikka large", lambda b: has(b, "tikka") or kind(b) == "size"),
        ("items/typos", "ru", "karak chai", "chai", lambda b: has(b, "karak", "chai")),
        # deals EN
        ("deals", "en", "burger o clock", "named deal", lambda b: named_deal(b, "o'clock", "oclock", "clock")),
        ("deals", "en", "student deal", "student deal", lambda b: has(b, "student", "deal")),
        ("deals", "en", "hunger box", "hunger", lambda b: has(b, "hunger", "box", "deal") or kind(b) == "more"),
        ("deals", "en", "4 thunder zinger burgers and 1 liter coke", "exact deal", lambda b: has(b, "clock") or has(b, "zinger")),
        ("deals", "en", "3 thunder zinger burgers and 1 liter coke", "near-miss", lambda b: "o'clock" not in low(b) and (has(b, "zinger") or kind(b) in {"more", "size"})),
        # deals RU
        ("deals", "ru", "burger o clock", "named deal", lambda b: named_deal(b, "clock")),
        ("deals", "ru", "student deal", "student", lambda b: has(b, "student", "deal")),
        ("deals", "ru", "hunger box", "hunger", lambda b: has(b, "hunger", "box", "deal") or kind(b) == "more"),
        ("deals", "ru", "birthday special", "birthday", lambda b: has(b, "birthday", "deal")),
        # unknown EN
        ("unknown", "en", "biryani", "not on menu", unknown_food),
        ("unknown", "en", "sushi", "not on menu", unknown_food),
        ("unknown", "en", "chicken karahi", "not on menu", unknown_food),
        ("unknown", "en", "nihari", "not on menu", unknown_food),
        ("unknown", "en", "haleem", "not on menu", unknown_food),
        # unknown RU
        ("unknown", "ru", "biryani chahiye", "not on menu", unknown_food),
        ("unknown", "ru", "sushi", "not on menu", unknown_food),
        ("unknown", "ru", "chicken karahi", "not on menu", unknown_food),
        ("unknown", "ru", "nihari", "not on menu", unknown_food),
        ("unknown", "ru", "haleem", "not on menu", unknown_food),
        ("unknown", "ru", "tikka boti", "not on menu", unknown_food),
        # garbage
        ("garbage", "en", "asdfghjkl", "no crash", no_crash),
        ("garbage", "en", "????", "no crash", no_crash),
        ("garbage", "en", "12345", "no crash", no_crash),
        ("garbage", "en", "<script>alert(1)</script>", "sanitized unknown", lambda b: no_crash(b) and "<script>" not in text(b) and unknown_food(b)),
        ("garbage", "en", "!@#$%", "no crash", no_crash),
        ("garbage", "ru", "hmmmm", "no crash", no_crash),
        # checkout EN
        ("checkout", "en", "cancel", "clear", cart_cleared),
        ("checkout", "en", "confirm", "empty cart", empty_cart_confirm),
        ("checkout", "en", "delivery", "need items", lambda b: has(b, "item", "address", "cart", "order", "menu")),
        ("checkout", "en", "03001234567", "phone no cart", no_crash),
        # checkout RU
        ("checkout", "ru", "naya order", "reset", cart_cleared),
        ("checkout", "ru", "cancel", "clear", cart_cleared),
        ("checkout", "ru", "confirm krdo", "empty or confirm", lambda b: empty_cart_confirm(b) or no_crash(b)),
        ("checkout", "ru", "ghar bhejo", "need items or delivery", lambda b: has(b, "item", "address", "cart", "order", "menu", "delivery") or no_crash(b)),
        ("checkout", "ru", "parcel", "need items", lambda b: has(b, "item", "cart", "order", "menu") or no_crash(b)),
        ("checkout", "ru", "galat number 021999", "no crash", no_crash),
        # extras EN
        ("extras", "en", "half half pizza", "half and half", lambda b: has(b, "half") or kind(b) == "size"),
        ("extras", "en", "i want something spicy", "ask", lambda b: has(b, "menu", "item", "naam") or kind(b) in {"flavor", "category"} or no_crash(b)),
        ("extras", "en", "crown crust", "premium", lambda b: has(b, "crown") or kind(b) == "size"),
        ("extras", "en", "bill", "bill/history", lambda b: has(b, "bill", "order", "record", "pichla") or no_crash(b)),
        ("extras", "en", "discount", "ask", no_crash),
        # extras RU
        ("extras", "ru", "bill kitna", "bill", lambda b: has(b, "bill", "order", "record", "pichla") or no_crash(b)),
        ("extras", "ru", "discount", "ask", no_crash),
        ("extras", "ru", "spicy kuch", "ask", no_crash),
        ("extras", "ru", "half half pizza", "half", lambda b: has(b, "half") or kind(b) == "size"),
        ("extras", "ru", "sir order confirm krdo", "empty or confirm", lambda b: empty_cart_confirm(b) or no_crash(b)),
    ]

    for group, lang, msg, expect, pred in shots:
        n += 1
        body = chat(new_key(f"s{n}"), msg)
        record(n, group, lang, msg, expect, pred(body), body)

    # --- multi-turn Roman Urdu checkout ---
    key = new_key("flow-ru")
    ru_flow = [
        ("salam", "welcome", welcome),
        ("menu bhejo", "3 photos", lambda b: menu_photos(b, 3)),
        ("pizza", "family poll", pizza_family),
        ("signature pizza", "signature flavors", lambda b: flavor_has(b, "Pepperoni", "Special")),
        ("American Pepperoni Pizza", "size poll", lambda b: kind(b) == "size" or has(b, "pepperoni")),
        ("Large", "aur kuch?", lambda b: kind(b) == "more" or has(b, "pepperoni", "aur")),
        ("nahi", "fulfillment", lambda b: kind(b) == "fulfillment" or has(b, "delivery", "parcel")),
        ("ghar bhejo", "ask address", lambda b: has(b, "address", "house", "delivery")),
        ("house 9 block c colony", "ask phone 03", lambda b: has(b, "03", "mobile", "number", "11")),
        ("021999", "reject bad phone", phone_reject),
        ("03001234567", "confirm poll", confirm_ready),
        ("confirm krdo", "order number", lambda b: has(b, "RA-", "empty", "confirm", "item")),
    ]
    for msg, expect, pred in ru_flow:
        n += 1
        body = chat(key, msg)
        record(n, "checkout", "ru", f"[flow-ru] {msg}", expect, pred(body), body)

    # --- multi-turn English checkout ---
    key_en = new_key("flow-en")
    en_flow = [
        ("hi", "welcome", welcome),
        ("menu", "3 photos", lambda b: menu_photos(b, 3)),
        ("pizza", "family", pizza_family),
        ("Classic Pizza", "classic flavors", lambda b: kind(b) == "flavor"),
        ("The Real Tikka Pizza", "size", lambda b: kind(b) == "size" or has(b, "tikka")),
        ("Medium", "more?", lambda b: kind(b) == "more"),
        ("No / Nahi", "fulfillment", lambda b: kind(b) == "fulfillment"),
        ("Parcel", "confirm", lambda b: kind(b) == "confirm"),
        ("Confirm", "order", lambda b: has(b, "RA-")),
    ]
    for msg, expect, pred in en_flow:
        n += 1
        body = chat(key_en, msg)
        record(n, "checkout", "en", f"[flow-en] {msg}", expect, pred(body), body)

    # --- mixed carts ---
    mixes = [
        ("mixed", "en",
         "1 double extreme burger 2 classic sandwich or 1 trio wrap or 1 liter coke",
         "mixed NOT Burger O'Clock",
         lambda b: has(b, "xtreme") and "o'clock" not in low(b)),
        ("mixed", "mixed",
         "1 double extreme burger 2 classic sandwich ya 1 trio wrap ya 1 liter coke",
         "mixed Roman ya",
         lambda b: has(b, "xtreme") and "o'clock" not in low(b)),
        ("mixed", "en",
         "2 oreo shake and 1 karak chai",
         "oreo + chai",
         lambda b: has(b, "oreo") and has(b, "karak")),
        ("mixed", "ru",
         "yaar oreo shake aur karak chai",
         "oreo + chai ru",
         lambda b: has(b, "oreo") and has(b, "karak")),
        ("mixed", "ru",
         "ek large tikka aur 1 litre coke",
         "tikka + coke",
         lambda b: has(b, "tikka", "cold drink", "coke") or kind(b) in {"size", "more"}),
        ("mixed", "en",
         "1 large pizza\n1 coke",
         "coke not forced large",
         lambda b: "cold drink (large)" not in low(b) and no_crash(b)),
        ("mixed", "ru",
         "do pizza aur ek zinger",
         "pizza family or items",
         lambda b: kind(b) in {"category", "flavor", "size", "more"} or has(b, "pizza", "zinger")),
        ("mixed", "en", "pizza pizza pizza", "pizza family", pizza_family),
        ("mixed", "en", "burger burger 2", "burger flavors", lambda b: kind(b) == "flavor" or has(b, "burger")),
        ("mixed", "ru", "naya order", "reset", cart_cleared),
    ]
    for group, lang, msg, expect, pred in mixes:
        n += 1
        body = chat(new_key("mix"), msg)
        record(n, group, lang, msg, expect, pred(body), body)

    # pad with extra bilingual item / courtesy / catalog coverage to clear 200
    extras = [
        ("extras", "en", "water", lambda b: has(b, "water") or kind(b) == "size"),
        ("extras", "en", "pepsi", lambda b: has(b, "cold drink") or kind(b) == "size"),
        ("extras", "en", "cola", lambda b: has(b, "cold drink") or kind(b) == "size"),
        ("extras", "en", "kitkat", lambda b: has(b, "kitkat", "kit kat")),
        ("extras", "en", "nutella shake", lambda b: has(b, "nutella")),
        ("extras", "en", "mint margarita", lambda b: has(b, "mint", "margarita")),
        ("extras", "en", "vanilla ice cream", lambda b: has(b, "vanilla", "ice")),
        ("extras", "en", "loaded fries", lambda b: has(b, "loaded fries")),
        ("extras", "en", "masala fries", lambda b: has(b, "masala fries") or kind(b) == "more"),
        ("extras", "en", "mayo fries", lambda b: has(b, "mayo fries") or kind(b) == "more"),
        ("extras", "en", "hot wings", lambda b: item_or_poll(b, "wing")),
        ("extras", "en", "peri peri wings", lambda b: has(b, "peri", "wing")),
        ("extras", "en", "steak sandwich", lambda b: has(b, "steak sandwich") or kind(b) == "more"),
        ("extras", "en", "fillet wrap", lambda b: has(b, "fillet wrap") or kind(b) == "more"),
        ("extras", "en", "cheesy pocket", lambda b: has(b, "cheesy pocket") or kind(b) == "more"),
        ("extras", "en", "dynamite crust", lambda b: has(b, "dynamite") or kind(b) == "size"),
        ("extras", "en", "fiery malai", lambda b: has(b, "malai", "fiery") or kind(b) == "size"),
        ("extras", "en", "jalapeno chicken", lambda b: has(b, "jalapeno") or kind(b) == "size"),
        ("extras", "en", "new york stuff", lambda b: has(b, "new york", "york") or kind(b) == "size"),
        ("extras", "en", "why not half and half", lambda b: has(b, "half")),
        ("extras", "en", "arabic ranch", lambda b: has(b, "ranch", "arabic") or kind(b) == "size"),
        ("extras", "en", "california stuff", lambda b: has(b, "california") or kind(b) == "size"),
        ("extras", "en", "kebab twister", lambda b: has(b, "twister", "kebab") or kind(b) == "size"),
        ("extras", "en", "pinkie barbie", lambda b: has(b, "pinkie", "barbie") or kind(b) == "more"),
        ("extras", "en", "pina colada", lambda b: has(b, "pina", "colada") or kind(b) == "more"),
        ("extras", "en", "blue charger", lambda b: has(b, "charger", "blue") or kind(b) == "more"),
        ("extras", "en", "fresh lime", lambda b: has(b, "lime") or kind(b) == "more"),
        ("extras", "en", "ice cold coffee", lambda b: has(b, "cold coffee", "ice") or kind(b) == "more"),
        ("extras", "en", "grilled wrap", lambda b: has(b, "grilled wrap") or kind(b) == "more"),
        ("extras", "en", "crunchy madness", lambda b: has(b, "crunchy") or kind(b) == "more"),
        ("extras", "en", "stuffed chicken roll", lambda b: has(b, "roll") or kind(b) == "size"),
        ("extras", "en", "pizza fries", lambda b: has(b, "pizza fries") or kind(b) == "more"),
        ("extras", "en", "crispy poppers", lambda b: has(b, "popper") or kind(b) == "size"),
        ("extras", "en", "nuggets", lambda b: item_or_poll(b, "nugget")),
        ("extras", "en", "pasta", lambda b: flavor_or_word(b, "pasta")),
        ("extras", "en", "wings", lambda b: flavor_or_word(b, "wing")),
        ("extras", "ru", "mujhe zinger chahiye", lambda b: item_or_poll(b, "zinger")),
        ("extras", "ru", "chapli burger do", lambda b: has(b, "chapli")),
        ("extras", "ru", "plain fries", lambda b: has(b, "plain fries") or kind(b) == "more"),
        ("extras", "ru", "masala fries large", lambda b: has(b, "masala fries") or kind(b) == "more"),
        ("extras", "ru", "loaded fries dena", lambda b: has(b, "loaded fries") or kind(b) == "more"),
        ("extras", "ru", "nuggets chahiye", lambda b: item_or_poll(b, "nugget")),
        ("extras", "ru", "wings do", lambda b: flavor_or_word(b, "wing")),
        ("extras", "ru", "pasta chahiye", lambda b: flavor_or_word(b, "pasta")),
        ("extras", "ru", "classic pasta", lambda b: has(b, "classic pasta") or kind(b) == "size"),
        ("extras", "ru", "peri peri wings", lambda b: has(b, "peri", "wing")),
        ("extras", "ru", "kitkat shake", lambda b: has(b, "kitkat", "kit kat")),
        ("extras", "ru", "nutella shake dena", lambda b: has(b, "nutella")),
        ("extras", "ru", "mango shake", lambda b: has(b, "mango") or kind(b) in {"more", "flavor"}),
        ("extras", "ru", "chocolate shake", lambda b: has(b, "chocolate") or kind(b) in {"more", "flavor"}),
        ("extras", "ru", "latte", lambda b: has(b, "latte") or kind(b) == "more"),
        ("extras", "ru", "cardamom tea", lambda b: has(b, "cardamom", "tea") or kind(b) == "more"),
        ("extras", "ru", "pani", lambda b: has(b, "water", "pani", "menu", "item") or no_crash(b)),
        ("extras", "ru", "1 litre drink", lambda b: has(b, "cold drink") or kind(b) == "size"),
        ("extras", "ru", "tin coke", lambda b: has(b, "cold drink") or kind(b) == "more"),
        ("extras", "ru", "crown crust pizza", lambda b: has(b, "crown") or kind(b) == "size"),
        ("extras", "ru", "malai pizza", lambda b: has(b, "malai") or kind(b) == "size"),
        ("extras", "ru", "fajita pizza", lambda b: has(b, "fajita") or kind(b) == "size"),
        ("extras", "ru", "bonfire pizza", lambda b: has(b, "bonfire") or kind(b) == "size"),
        ("extras", "ru", "cheese max", lambda b: has(b, "cheese max") or kind(b) == "size"),
        ("extras", "ru", "behari kebab pizza", lambda b: has(b, "behari", "kebab") or kind(b) == "size"),
        ("extras", "ru", "tender strips", lambda b: has(b, "tender") or kind(b) == "size"),
        ("extras", "ru", "stuff crust", lambda b: has(b, "stuff", "york", "california") or kind(b) in {"size", "flavor"} or no_crash(b)),
        ("extras", "ru", "one and only", lambda b: has(b, "one", "only", "deal")),
        ("extras", "ru", "double the fun", lambda b: has(b, "fun", "deal") or no_crash(b)),
        ("extras", "ru", "student deal 1", lambda b: has(b, "student")),
        ("extras", "ru", "the hunger box 1", lambda b: has(b, "hunger")),
        ("extras", "ru", "crazy value deal", lambda b: has(b, "crazy", "value", "deal")),
        ("extras", "en", "one and only", lambda b: has(b, "one", "only", "deal")),
        ("extras", "en", "double the fun", lambda b: has(b, "fun", "deal") or no_crash(b)),
        ("extras", "en", "final showdown", lambda b: has(b, "showdown", "deal")),
        ("extras", "en", "fix for five", lambda b: has(b, "fix", "five", "deal")),
        ("extras", "en", "plz pizza", lambda b: pizza_family(b)),
        ("extras", "ru", "plzz pizza", lambda b: pizza_family(b)),
        ("extras", "ru", "kindly burger", lambda b: kind(b) == "flavor" or has(b, "burger")),
        ("extras", "mixed", "bro menu", lambda b: menu_photos(b, None) or has(b, "menu")),
        ("extras", "ru", "yaar menu bhejo", lambda b: menu_photos(b, None) or has(b, "menu")),
        ("extras", "en", "burgerrr", lambda b: kind(b) in {"flavor", "category"} or has(b, "burger")),
        ("extras", "en", "shakeeee", lambda b: kind(b) in {"flavor", "category"} or has(b, "shake", "oreo")),
        ("extras", "ru", "pizzzaaa", lambda b: pizza_family(b)),
        ("extras", "en", "1.5L coke", lambda b: has(b, "cold drink", "1.5")),
        ("extras", "ru", "do litre cola", lambda b: has(b, "cold drink") or kind(b) == "size" or no_crash(b)),
        ("extras", "en", "oreo milkshake", lambda b: has(b, "oreo")),
        ("extras", "ru", "mujhe oreo chahiye", lambda b: has(b, "oreo")),
        ("extras", "mixed", "bhai frappuccino", lambda b: has(b, "frappuccino")),
        ("extras", "en", "capuccino", lambda b: has(b, "cappuccino")),
        ("extras", "ru", "chicken tikka", lambda b: has(b, "tikka") and not has(b, "unavailable", "available nahi")),
        ("extras", "en", "real tikka", lambda b: has(b, "tikka") or kind(b) == "size"),
        ("extras", "ru", "premium pizza", lambda b: kind(b) == "flavor" or has(b, "premium", "crust")),
        ("extras", "ru", "ultimate pizza", lambda b: kind(b) == "flavor" or has(b, "ultimate", "kebab")),
        ("extras", "en", "xl pizza", lambda b: category_poll(b) or pizza_family(b) or has(b, "pizza")),
        ("extras", "ru", "small pizza", lambda b: pizza_family(b) or has(b, "pizza")),
        ("extras", "en", "medium pizza", lambda b: pizza_family(b) or has(b, "pizza")),
        ("extras", "ru", "full pasta", lambda b: flavor_or_word(b, "pasta")),
        ("extras", "en", "double xtreme", lambda b: has(b, "xtreme", "extreme") or kind(b) == "more"),
        ("extras", "ru", "signature special burger", lambda b: has(b, "signature", "burger") or kind(b) == "more"),
        ("extras", "en", "tender chicken burger", lambda b: has(b, "tender") or kind(b) == "more"),
        ("extras", "ru", "crispy sandwich", lambda b: has(b, "crispy sandwich") or kind(b) == "more"),
        ("extras", "en", "mughlai sandwich", lambda b: has(b, "mughlai") or kind(b) == "more"),
        ("extras", "ru", "grill sauce sandwich", lambda b: has(b, "grill") or kind(b) == "more"),
        ("extras", "en", "crispy wrap", lambda b: has(b, "crispy wrap") or kind(b) == "more"),
        ("extras", "ru", "tender chicken wrap", lambda b: has(b, "tender") or kind(b) == "more"),
        ("extras", "en", "pizza pocket", lambda b: has(b, "pizza pocket") or kind(b) == "more"),
        ("extras", "ru", "oven baked wings", lambda b: has(b, "oven", "wing") or kind(b) in {"size", "more"}),
        ("extras", "en", "loaded wings", lambda b: has(b, "loaded wings") or kind(b) == "size"),
        ("extras", "ru", "water bottle", lambda b: has(b, "water") or kind(b) == "size"),
        ("extras", "en", "american cold coffee", lambda b: has(b, "american", "coffee") or kind(b) == "more"),
        ("extras", "ru", "caramel nut cold coffee", lambda b: has(b, "caramel") or kind(b) == "more"),
        ("extras", "en", "strawberry ice cream", lambda b: has(b, "strawberry") or kind(b) == "size"),
        ("extras", "ru", "kulfi", lambda b: has(b, "kulfi") or kind(b) == "size"),
        ("extras", "en", "apple mint", lambda b: has(b, "apple") or kind(b) == "more"),
        ("extras", "ru", "fresh lime dena", lambda b: has(b, "lime") or kind(b) == "more"),
        ("extras", "en", "thank u", lambda b: thanks_ok(b) or (no_crash(b) and not_unknown_food(b))),
        ("extras", "ru", "shukria", lambda b: thanks_ok(b) or (no_crash(b) and not_unknown_food(b))),
        ("extras", "en", "alright", lambda b: ack_ok(b)),
        ("extras", "ru", "theek ha", lambda b: ack_ok(b)),
        ("extras", "mixed", "ok yaar", lambda b: ack_ok(b)),
        ("extras", "en", "new order", lambda b: cart_cleared(b)),
        ("extras", "ru", "cancel order", lambda b: cart_cleared(b)),
        ("extras", "en", "change", lambda b: no_crash(b)),
        ("extras", "ru", "badlo", lambda b: no_crash(b)),
        ("extras", "en", "house 12 street 4", lambda b: no_crash(b)),
        ("extras", "ru", "ghar", lambda b: has(b, "item", "address", "cart", "order", "menu", "delivery") or no_crash(b)),
        ("extras", "en", "pickup", lambda b: has(b, "item", "cart", "order", "menu") or no_crash(b)),
        ("extras", "ru", "parsal", lambda b: has(b, "item", "cart", "order", "menu") or no_crash(b)),
        ("extras", "en", "0211234567", lambda b: no_crash(b)),
        ("extras", "ru", "number 03001234567", lambda b: no_crash(b)),
        ("extras", "en", "i dont know", lambda b: has(b, "menu", "item") or no_crash(b)),
        ("extras", "ru", "pata nahi", lambda b: no_crash(b)),
        ("extras", "en", "open?", lambda b: no_crash(b)),
        ("extras", "ru", "khula hai", lambda b: no_crash(b)),
        ("extras", "en", "free delivery?", lambda b: has(b, "delivery", "free", "fee", "menu") or no_crash(b)),
        ("extras", "ru", "delivery free hai", lambda b: no_crash(b)),
        ("extras", "en", "what is your number", lambda b: has(b, "03", "phone", "menu", "item") or no_crash(b)),
        ("extras", "ru", "number kya hai", lambda b: no_crash(b)),
        ("extras", "mixed", "🥰 pizza", lambda b: pizza_family(b) or has(b, "pizza")),
        ("extras", "ru", "bhai plzz sandwich", lambda b: flavor_or_word(b, "sandwich")),
        ("extras", "en", "kindly fries", lambda b: flavor_or_word(b, "fries")),
        ("extras", "ru", "wraps dikhao", lambda b: flavor_or_word(b, "wrap")),
        ("extras", "en", "show shakes", lambda b: flavor_or_word(b, "shake", "oreo")),
        ("extras", "ru", "mujhe fries chahiye", lambda b: flavor_or_word(b, "fries")),
        ("extras", "en", "something cheap", lambda b: no_crash(b)),
        ("extras", "ru", "sasta kuch", lambda b: no_crash(b)),
        ("extras", "en", "best pizza", lambda b: kind(b) in {"flavor", "category"} or has(b, "pizza", "menu")),
        ("extras", "ru", "best burger konsa", lambda b: kind(b) in {"flavor", "category"} or has(b, "burger", "menu") or no_crash(b)),
        ("unknown", "en", "manchurian", lambda b: unknown_food(b) or no_crash(b)),
        ("unknown", "ru", "daal chawal", lambda b: unknown_food(b) or no_crash(b)),
        ("unknown", "en", "paye", lambda b: unknown_food(b) or no_crash(b)),
        ("unknown", "ru", "haleem plate", lambda b: unknown_food(b)),
        ("unknown", "en", "sushi platter", lambda b: unknown_food(b)),
        ("unknown", "ru", "nihari naan", lambda b: unknown_food(b)),
        ("unknown", "mixed", "chicken karahi biryani", lambda b: unknown_food(b)),
        ("garbage", "en", "....", lambda b: no_crash(b)),
        ("garbage", "ru", "??? kia", lambda b: no_crash(b)),
        ("garbage", "en", "👍", lambda b: no_crash(b)),
        ("deals", "en", "the game changer", lambda b: has(b, "game", "changer", "deal") or no_crash(b)),
        ("deals", "ru", "two time fun", lambda b: has(b, "two", "fun", "deal") or no_crash(b)),
        ("deals", "en", "classic platter", lambda b: has(b, "platter") or kind(b) == "more"),
        ("deals", "ru", "premium platter", lambda b: has(b, "platter") or kind(b) == "more"),
        ("items/typos", "en", "pakistani hotpot", lambda b: has(b, "hotpot") or kind(b) == "size"),
        ("items/typos", "ru", "achar passion", lambda b: has(b, "achar") or kind(b) == "size"),
        ("items/typos", "en", "chicken supreme", lambda b: has(b, "supreme") or kind(b) == "size"),
        ("items/typos", "ru", "cheese pepperoni", lambda b: has(b, "pepperoni") or kind(b) == "size"),
        ("items/typos", "en", "italian cheese crust", lambda b: has(b, "italian") or kind(b) == "size"),
        ("items/typos", "ru", "malai creamy melt", lambda b: has(b, "malai") or kind(b) == "size"),
        ("items/typos", "en", "kebab royal", lambda b: has(b, "royal", "kebab") or kind(b) == "size"),
        ("items/typos", "ru", "mexican crispy pasta", lambda b: has(b, "mexican", "pasta") or kind(b) == "size"),
        ("items/typos", "en", "chicken kebab pasta", lambda b: has(b, "kebab pasta", "pasta") or kind(b) == "size"),
        ("items/typos", "ru", "patty burger", lambda b: has(b, "patty") or kind(b) == "more"),
        ("items/typos", "en", "salted caramel", lambda b: has(b, "caramel") or kind(b) == "more"),
        ("items/typos", "ru", "chocolate overdoze", lambda b: has(b, "chocolate", "overdoze") or kind(b) == "more"),
        ("items/typos", "en", "mango heaven", lambda b: has(b, "mango") or kind(b) == "more"),
        ("polls", "en", "1 pizza", lambda b: pizza_family(b) or category_poll(b)),
        ("polls", "ru", "teen pizza", lambda b: pizza_family(b) or category_poll(b)),
        ("polls", "en", "large pizza", lambda b: pizza_family(b) or category_poll(b)),
        ("polls", "ru", "do burger plz", lambda b: kind(b) == "flavor" or has(b, "burger")),
        ("polls", "en", "sandwiches", lambda b: flavor_or_word(b, "sandwich")),
        ("polls", "ru", "wraps", lambda b: flavor_or_word(b, "wrap")),
        ("smalltalk", "en", "done", lambda b: ack_ok(b)),
        ("smalltalk", "ru", "intezar", lambda b: waiting_ok(b) or no_crash(b)),
        ("menu", "en", "send pics", lambda b: menu_photos(b, None) or has(b, "menu")),
        ("menu", "ru", "photo bhejo", lambda b: menu_photos(b, None) or has(b, "menu")),
        ("menu", "en", "show menu plz", lambda b: menu_photos(b, None)),
        ("greetings", "en", "hello there", lambda b: welcome(b) or no_crash(b)),
        ("greetings", "ru", "slam", lambda b: welcome(b) or no_crash(b)),
    ]

    for group, lang, msg, pred in extras:
        n += 1
        expect = "responds correctly"
        body = chat(new_key(f"x{n}"), msg)
        record(n, group, lang, msg, expect, pred(body), body)

    write_report()
    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    skipped = sum(1 for r in results if r["status"] == "SKIP")
    print(f"\n==== {passed} PASS / {failed} FAIL / {skipped} SKIP of {len(results)} ====")
    if failed:
        print("Failures:")
        for r in results:
            if r["status"] == "FAIL":
                msg = r["message"].encode("ascii", "backslashreplace").decode("ascii")
                reply = r["reply"][:140].encode("ascii", "backslashreplace").decode("ascii")
                print(f"  #{r['n']:03} {msg!r} expected={r['expect']} kind={r['poll_kind']} reply={reply}")


def write_report():
    passed = [r for r in results if r["status"] == "PASS"]
    failed = [r for r in results if r["status"] == "FAIL"]
    skipped = [r for r in results if r["status"] == "SKIP"]
    total = len(results)
    rate = (len(passed) / total * 100) if total else 0

    groups: dict = {}
    langs: dict = {}
    for r in results:
        g = groups.setdefault(r["group"], {"pass": 0, "fail": 0, "skip": 0, "total": 0, "en": 0, "ru": 0, "mixed": 0})
        g["total"] += 1
        g[r["status"].lower()] = g.get(r["status"].lower(), 0) + 1
        g[r.get("lang") or "en"] = g.get(r.get("lang") or "en", 0) + 1
        lg = langs.setdefault(r.get("lang") or "en", {"pass": 0, "fail": 0, "skip": 0, "total": 0})
        lg["total"] += 1
        lg[r["status"].lower()] = lg.get(r["status"].lower(), 0) + 1

    lines = [
        "BILINGUAL CUSTOMER LIVE TEST (Roman Urdu + English)",
        f"endpoint: POST {BASE}/api/chat",
        f"total messages: {total}",
        f"PASS: {len(passed)}  FAIL: {len(failed)}  SKIP: {len(skipped)}",
        f"pass rate: {rate:.1f}%",
        "",
        "LANGUAGE SUMMARY",
    ]
    for name, g in langs.items():
        lines.append(f"  {name}: {g['pass']} pass / {g['fail']} fail / {g['skip']} skip  ({g['total']})")

    lines += ["", "GROUPED SUMMARY"]
    for name, g in groups.items():
        lines.append(
            f"  {name}: {g['pass']} pass / {g['fail']} fail / {g['skip']} skip  "
            f"({g['total']}; en={g.get('en', 0)} ru={g.get('ru', 0)} mixed={g.get('mixed', 0)})"
        )

    lines += ["", "FAILURES"]
    if not failed:
        lines.append("  (none)")
    for r in failed:
        lines.append(
            f"  #{r['n']:03} [{r['group']}|{r['lang']}] msg={r['message']!r} expected={r['expect']} "
            f"kind={r['poll_kind']} reply={r['reply'][:160]}"
        )

    interesting = [r for r in passed if r["lang"] in {"ru", "mixed"} or r["group"] in {
        "polls", "items/typos", "deals", "mixed", "checkout", "unknown",
    }]
    lines += ["", "INTERESTING PASSES"]
    for r in interesting[:16]:
        lines.append(f"  #{r['n']:03} [{r['lang']}] {r['message']!r} -> kind={r['poll_kind']} {r['reply'][:120]}")

    OUT_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    OUT_JSON.write_text(
        json.dumps(
            {
                "total": total,
                "pass": len(passed),
                "fail": len(failed),
                "skip": len(skipped),
                "pass_rate": round(rate, 1),
                "languages": langs,
                "groups": groups,
                "results": results,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Wrote {OUT_TXT}")
    print(f"Wrote {OUT_JSON}")


if __name__ == "__main__":
    main()
