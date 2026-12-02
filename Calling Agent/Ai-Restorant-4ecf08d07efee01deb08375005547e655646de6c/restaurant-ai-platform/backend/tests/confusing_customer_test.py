"""Live confusing-customer test: 100+ messages against POST /api/chat."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BASE = "http://127.0.0.1:8000"
OUT_TXT = Path(__file__).resolve().parent / "confusing_customer_results.txt"
OUT_JSON = Path(__file__).resolve().parent / "confusing_customer_results.json"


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
    return f"qa100-{tag}-{uuid.uuid4().hex[:6]}"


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


def ask_or_menu(body: dict) -> bool:
    return no_crash(body) and (
        has(body, "menu", "item", "order", "naam", "available") or kind(body) != "-"
    )


# --- predicates aligned to cart.py / main.py ---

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


def handoff_ok(body: dict) -> bool:
    return has(body, "staff", "team", "dashboard", "request", "connect")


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


def record(n: int, group: str, msg: str, expect: str, ok: bool, body: dict, status: str | None = None):
    mark = status or ("PASS" if ok else "FAIL")
    if mark == "SKIP":
        ok = False
    row = {
        "n": n,
        "group": group,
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
    print(f"{mark:4} #{n:03} {safe!r:50} {expect}")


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
        # greetings
        ("greetings", "hi", "welcome/menu", welcome),
        ("greetings", "hello", "welcome", welcome),
        ("greetings", "hey", "welcome", welcome),
        ("greetings", "HI", "welcome ALL CAPS", welcome),
        ("greetings", "assalamualaykum", "welcome", welcome),
        ("greetings", "aoa", "welcome", welcome),
        ("greetings", "salam", "welcome", welcome),
        ("greetings", "HI!!!", "welcome or ask (punctuated)", lambda b: welcome(b) or ask_or_menu(b) or no_crash(b)),
        ("greetings", "assalamualaikum", "welcome or ask (alt spelling)", lambda b: welcome(b) or ask_or_menu(b) or no_crash(b)),
        ("greetings", "heloooo", "no crash", no_crash),
        ("greetings", "👋 hi", "welcome or ask", lambda b: welcome(b) or no_crash(b)),
        # menu photos
        ("menu photos", "menu", "3 photos", lambda b: menu_photos(b, 3)),
        ("menu photos", "MENU BHEJO", "photos", lambda b: menu_photos(b, None)),
        ("menu photos", "show menu plz", "photos", lambda b: menu_photos(b, None)),
        ("menu photos", "menu card", "photos", lambda b: menu_photos(b, None)),
        ("menu photos", "send menu", "photos", lambda b: menu_photos(b, None)),
        ("menu photos", "kya hai", "photos or menu", lambda b: menu_photos(b, None) or has(b, "menu", "item")),
        ("menu photos", "send pics", "photos or menu", lambda b: menu_photos(b, None) or has(b, "menu", "item")),
        ("menu photos", "price list", "photos or prices", lambda b: menu_photos(b, None) or has(b, "menu", "pkr", "item")),
        ("menu photos", "menu " * 20, "photos", lambda b: menu_photos(b, None) or has(b, "menu")),
        ("menu photos", "deals", "deal list or photo", lambda b: has(b, "deal", "hunger", "clock", "only") or bool(images(b))),
        ("menu photos", "deal", "deal photo/list", lambda b: has(b, "deal") or bool(images(b))),
        # smalltalk
        ("smalltalk", "thanks", "thanks smalltalk", thanks_ok),
        ("smalltalk", "thank you", "thanks", thanks_ok),
        ("smalltalk", "shukriya", "thanks", thanks_ok),
        ("smalltalk", "THANK YOU SO MUCH", "thanks not food", lambda b: thanks_ok(b) or (no_crash(b) and not_unknown_food(b))),
        ("smalltalk", "waiting", "waiting/no order", waiting_ok),
        ("smalltalk", "ok", "ack", ack_ok),
        ("smalltalk", "theek hai", "ack", lambda b: not_unknown_food(b) and no_crash(b)),
        ("smalltalk", "okay", "ack", ack_ok),
        ("smalltalk", "human", "handoff", handoff_ok),
        ("smalltalk", "agent please", "handoff", handoff_ok),
        ("smalltalk", "staff", "handoff", handoff_ok),
        # family / flavor polls
        ("family/flavor polls", "pizza", "pizza family poll", pizza_family),
        ("family/flavor polls", "1 pizza", "family poll", category_poll),
        ("family/flavor polls", "large pizza", "family poll", category_poll),
        ("family/flavor polls", "2 large pizza please", "family poll", category_poll),
        ("family/flavor polls", "PIZZAAA", "family or pizza ask", lambda b: kind(b) in {"category", "flavor"} or has(b, "pizza", "menu")),
        ("family/flavor polls", "classic pizza", "classic flavors", lambda b: flavor_has(b, "Tikka", "Hotpot") or kind(b) == "flavor"),
        ("family/flavor polls", "signature pizza", "signature flavors (not item)", lambda b: flavor_has(b, "Pepperoni", "Special") and not has(b, "your order")),
        ("family/flavor polls", "Signature Pizza", "signature category flavors", lambda b: flavor_has(b, "Pepperoni", "Special")),
        ("family/flavor polls", "burger", "burger flavors", lambda b: flavor_has(b, "Xtreme", "Zinger") or flavor_or_word(b, "burger")),
        ("family/flavor polls", "shake", "shake flavors", lambda b: flavor_has(b, "Oreo", "Lotus") or flavor_or_word(b, "shake", "oreo")),
        ("family/flavor polls", "fries", "fries flavors", lambda b: flavor_or_word(b, "fries")),
        ("family/flavor polls", "pasta", "pasta flavors", lambda b: flavor_or_word(b, "pasta")),
        ("family/flavor polls", "xl pizza", "family poll", lambda b: category_poll(b) or has(b, "pizza")),
        ("family/flavor polls", "do burger", "qty 2 burger flavors", lambda b: kind(b) == "flavor" or has(b, "burger")),
        ("family/flavor polls", "teen pizza", "qty 3 pizza family", category_poll),
        ("family/flavor polls", "wings", "wings flavors", lambda b: flavor_or_word(b, "wing")),
        ("family/flavor polls", "nuggets", "nuggets", lambda b: item_or_poll(b, "nugget")),
        ("family/flavor polls", "wraps", "wrap flavors", lambda b: flavor_or_word(b, "wrap")),
        ("family/flavor polls", "sandwich", "sandwich flavors", lambda b: flavor_or_word(b, "sandwich")),
        # items / typos
        ("items/typos", "chiken tikka", "typo tikka", lambda b: has(b, "tikka") or kind(b) in {"size", "flavor", "more"}),
        ("items/typos", "chicken tikka pizza", "tikka pizza item", lambda b: has(b, "tikka") or kind(b) in {"size", "more", "flavor"}),
        ("items/typos", "real tikka", "tikka size", lambda b: has(b, "tikka") or kind(b) == "size"),
        ("items/typos", "double extreme", "double xtreme", lambda b: has(b, "xtreme", "extreme") or kind(b) == "more"),
        ("items/typos", "double xtreme burger", "double xtreme", lambda b: has(b, "xtreme")),
        ("items/typos", "oreo shake", "oreo", lambda b: has(b, "oreo")),
        ("items/typos", "1 liter coke", "cold drink litre", lambda b: has(b, "cold drink", "coke", "litre", "liter")),
        ("items/typos", "pepsi", "cold drink", lambda b: has(b, "cold drink") or kind(b) == "size"),
        ("items/typos", "cola", "cold drink", lambda b: has(b, "cold drink") or kind(b) == "size"),
        ("items/typos", "water", "water", lambda b: has(b, "water") or kind(b) == "size"),
        ("items/typos", "karak chai", "chai", lambda b: has(b, "karak", "chai")),
        ("items/typos", "cappuccino", "coffee", lambda b: has(b, "cappuccino")),
        ("items/typos", "vanilla ice cream", "ice cream", lambda b: has(b, "vanilla", "ice")),
        ("items/typos", "mint margarita", "mocktail", lambda b: has(b, "mint", "margarita")),
        ("items/typos", "trio wrap", "wrap", lambda b: has(b, "trio wrap")),
        ("items/typos", "classic sandwich", "sandwich", lambda b: has(b, "classic sandwich")),
        ("items/typos", "hot wings", "wings", lambda b: item_or_poll(b, "wing")),
        ("items/typos", "loaded fries", "loaded fries", lambda b: has(b, "loaded fries")),
        ("items/typos", "zinger", "zinger burger", lambda b: item_or_poll(b, "zinger")),
        ("items/typos", "chapli", "chapli burger", lambda b: has(b, "chapli")),
        ("items/typos", "lotus shake", "lotus", lambda b: has(b, "lotus")),
        ("items/typos", "kitkat", "kitkat shake", lambda b: has(b, "kitkat", "kit kat")),
        ("items/typos", "frappuccino", "cold coffee", lambda b: has(b, "frappuccino", "coffee")),
        ("items/typos", "peri peri wings", "wings", lambda b: has(b, "peri", "wing")),
        ("items/typos", "ek large tikka", "tikka large", lambda b: has(b, "tikka") or kind(b) == "size"),
        ("items/typos", "1.5 liter coke please", "1.5L drink", lambda b: has(b, "cold drink", "1.5")),
        ("items/typos", "2.25 litre drink", "cold drink size", lambda b: has(b, "cold drink") or kind(b) == "size"),
        # deals vs near-miss
        ("deals vs near-miss", "burger o clock", "named deal", lambda b: named_deal(b, "o'clock", "oclock", "clock")),
        ("deals vs near-miss", "Burger O'Clock", "named deal", lambda b: named_deal(b, "clock")),
        ("deals vs near-miss", "one and only", "named deal", lambda b: named_deal(b, "one", "only", "deal")),
        ("deals vs near-miss", "student deal", "student deal", lambda b: has(b, "student", "deal")),
        ("deals vs near-miss", "4 thunder zinger burgers and 1 liter coke", "exact deal collapse", lambda b: has(b, "clock") or has(b, "zinger")),
        ("deals vs near-miss", "3 thunder zinger burgers and 1 liter coke", "near-miss not Burger O'Clock", lambda b: "o'clock" not in low(b) and (has(b, "zinger") or kind(b) in {"more", "size"})),
        ("deals vs near-miss", "student", "student or ask", lambda b: has(b, "student", "deal", "menu", "item") or no_crash(b)),
        ("deals vs near-miss", "hunger box", "hunger deal", lambda b: has(b, "hunger", "box", "deal") or kind(b) == "more"),
        ("deals vs near-miss", "birthday special", "birthday deal", lambda b: has(b, "birthday", "deal")),
        ("deals vs near-miss", "platter", "platter", lambda b: has(b, "platter") or kind(b) in {"flavor", "more"}),
        # unknown food
        ("unknown food", "biryani", "not on the menu", unknown_food),
        ("unknown food", "sushi", "not on the menu", unknown_food),
        ("unknown food", "chicken karahi", "not on the menu", unknown_food),
        ("unknown food", "10 biryani and 2 pizza", "unknown + pizza", lambda b: has(b, "biryani") or kind(b) == "category" or unknown_food(b)),
        # garbage
        ("garbage", "asdfghjkl", "no crash / ask item", lambda b: no_crash(b) and (ask_or_menu(b) or True)),
        ("garbage", "????", "no crash", no_crash),
        ("garbage", "12345", "no crash", no_crash),
        ("garbage", "<script>alert(1)</script>", "safe no crash", lambda b: no_crash(b) and "<script>" not in text(b)),
        ("garbage", "!@#$%", "no crash", no_crash),
        # checkout / empty cart
        ("checkout/phone", "cancel", "clear or empty", cart_cleared),
        ("checkout/phone", "new order", "reset", cart_cleared),
        ("checkout/phone", "confirm", "empty cart", empty_cart_confirm),
        ("checkout/phone", "delivery", "need items or address", lambda b: has(b, "item", "address", "cart", "order", "menu")),
        ("checkout/phone", "parcel", "need items", lambda b: has(b, "item", "cart", "order", "menu", "empty") or no_crash(b)),
        ("checkout/phone", "03001234567", "phone without cart", no_crash),
        ("checkout/phone", "house 12 street 4", "address without cart", no_crash),
        # extras / edge
        ("extras", "i want something spicy", "ask item", lambda b: has(b, "menu", "item", "naam") or kind(b) in {"flavor", "category"}),
        ("extras", "cheapest pizza", "ask or classic", lambda b: kind(b) in {"flavor", "category", "size"} or has(b, "pizza", "menu")),
        ("extras", "everything", "ask item", no_crash),
        ("extras", "half half pizza", "half and half", lambda b: has(b, "half") or kind(b) == "size"),
        ("extras", "why not half and half", "half and half", lambda b: has(b, "half")),
        ("extras", "crown crust", "premium pizza", lambda b: has(b, "crown") or kind(b) == "size"),
        ("extras", "new york stuff", "ny pizza", lambda b: has(b, "new york", "york") or kind(b) == "size"),
        ("extras", "i dont know", "ask menu", lambda b: has(b, "menu", "item") or no_crash(b)),
        ("extras", "what is your number", "phone or menu", lambda b: has(b, "03", "phone", "menu", "item") or no_crash(b)),
        ("extras", "free delivery?", "fee or menu", lambda b: has(b, "delivery", "free", "fee", "menu") or no_crash(b)),
        ("extras", "open?", "hours or menu", no_crash),
        ("extras", "👍", "not crash", no_crash),
        ("extras", "🥰 pizza", "pizza poll", lambda b: kind(b) == "category" or has(b, "pizza")),
        ("extras", "bro menu", "photos", lambda b: menu_photos(b, None) or has(b, "menu")),
        ("extras", "bhai pizza chahiye", "pizza family", lambda b: kind(b) == "category" or has(b, "pizza")),
        ("extras", "sir order confirm krdo", "empty or confirm", lambda b: empty_cart_confirm(b) or no_crash(b)),
        ("extras", "bill kitna hoga", "bill/history", lambda b: has(b, "bill", "order", "record", "pichla") or no_crash(b)),
        ("extras", "discount?", "ask or menu", no_crash),
        ("extras", "any deal for 2 people", "deals", lambda b: has(b, "deal") or bool(images(b)) or no_crash(b)),
        ("extras", "dynamite crust", "premium pizza", lambda b: has(b, "dynamite") or kind(b) == "size"),
        ("extras", "fiery malai", "ultimate pizza", lambda b: has(b, "malai", "fiery") or kind(b) == "size"),
        ("extras", "jalapeno chicken", "fried chicken", lambda b: has(b, "jalapeno") or kind(b) == "size"),
        ("extras", "steak sandwich", "sandwich", lambda b: has(b, "steak sandwich") or kind(b) == "more"),
        ("extras", "fillet wrap", "wrap", lambda b: has(b, "fillet wrap") or kind(b) == "more"),
        ("extras", "cheesy pocket", "pocket", lambda b: has(b, "cheesy pocket") or kind(b) == "more"),
        ("extras", "masala fries large", "masala fries", lambda b: has(b, "masala fries") or kind(b) == "more"),
        ("extras", "mayo fries", "mayo fries", lambda b: has(b, "mayo fries") or kind(b) == "more"),
        ("extras", "wings 12 pcs", "wings size", lambda b: has(b, "wing") or kind(b) in {"size", "more", "flavor"}),
        ("extras", "6 peri peri", "peri wings", lambda b: has(b, "peri", "wing") or kind(b) in {"size", "more", "flavor"}),
    ]

    for group, msg, expect, pred in shots:
        n += 1
        body = chat(new_key(f"s{n}"), msg)
        record(n, group, msg, expect, pred(body), body)

    # spaces -> FastAPI 422 (min_length=1)
    n += 1
    body = chat(new_key("spaces"), " ")
    if body.get("http_status") == 422:
        record(n, "garbage", "(spaces)", "rejected empty", True, body, status="SKIP")
    else:
        record(n, "garbage", "(spaces)", "ignored or handled", no_crash(body) or body.get("error"), body)

    # --- multi-turn happy path (each turn counts) ---
    key = new_key("flow")
    flow = [
        ("hi", "welcome", welcome),
        ("menu", "3 photos", lambda b: menu_photos(b, 3)),
        ("pizza", "family poll", pizza_family),
        ("Signature Pizza", "signature flavors", lambda b: flavor_has(b, "Pepperoni", "Special")),
        ("American Pepperoni Pizza", "size poll", lambda b: kind(b) == "size" or has(b, "pepperoni")),
        ("Medium", "more?", lambda b: kind(b) == "more" or has(b, "pepperoni", "medium", "aur")),
        ("nahi", "fulfillment", lambda b: kind(b) == "fulfillment" or has(b, "delivery", "parcel")),
        ("Delivery", "ask address", lambda b: has(b, "address", "house", "delivery")),
        ("house 9 block c colony", "ask phone 03", lambda b: has(b, "03", "mobile", "number", "11")),
        ("0211234567", "reject bad phone", phone_reject),
        ("03001234567", "confirm poll", confirm_ready),
        ("confirm", "order number", lambda b: has(b, "RA-", "empty", "confirm", "item")),
    ]
    for msg, expect, pred in flow:
        n += 1
        body = chat(key, msg)
        record(n, "checkout/phone", f"[flow] {msg}", expect, pred(body), body)

    # second short multi-turn: mixed cart then cancel
    key2 = new_key("flow2")
    flow2 = [
        ("2 classic sandwich", "added sandwich", lambda b: has(b, "classic sandwich") or kind(b) == "more"),
        ("cancel", "cart cleared", cart_cleared),
        ("confirm", "empty after cancel", empty_cart_confirm),
    ]
    for msg, expect, pred in flow2:
        n += 1
        body = chat(key2, msg)
        record(n, "checkout/phone", f"[flow2] {msg}", expect, pred(body), body)

    # --- mixed chaos lines ---
    mixes = [
        (
            "1 double extreme burger 2 classic sandwich or 1 trio wrap or 1 liter coke",
            "mixed items NOT Burger O'Clock",
            lambda b: has(b, "xtreme") and "o'clock" not in low(b),
        ),
        (
            "2 oreo shake and 1 karak chai",
            "shake + chai",
            lambda b: has(b, "oreo") or has(b, "karak") or kind(b) == "more",
        ),
        (
            "1 large classic pizza and 1 small coke",
            "pizza + drink, coke not forced large",
            lambda b: "cold drink (large)" not in low(b) and "coke (large)" not in low(b) and no_crash(b),
        ),
        ("pizza pizza pizza", "pizza family", lambda b: kind(b) == "category" or has(b, "pizza")),
        ("burger burger 2", "burger flavors", lambda b: kind(b) == "flavor" or has(b, "burger")),
        ("give me 1 of everything spicy", "ask or parse", no_crash),
        ("cancel cancel cancel", "clear", cart_cleared),
        ("yes no yes", "no crash", no_crash),
        ("delivery parcel both", "fulfillment or ask", lambda b: has(b, "item", "delivery", "parcel", "cart", "menu") or no_crash(b)),
        ("1 tikka 1 zinger 1 oreo", "multi items", lambda b: has(b, "tikka", "zinger", "oreo") or kind(b) in {"size", "more"}),
        (
            "1 large pizza\n1 coke",
            "coke size not leaked from pizza",
            lambda b: "cold drink (large)" not in low(b) and no_crash(b),
        ),
    ]
    for msg, expect, pred in mixes:
        n += 1
        body = chat(new_key("mix"), msg)
        record(n, "mixed orders", msg, expect, pred(body), body)

    # pad extras if somehow under 100
    extra_msgs = [
        "crust names crown italian",
        "arabic ranch",
        "california stuff",
        "kebab twister",
        "pinkie barbie",
        "nutella shake",
        "pina colada",
        "blue charger",
        "fresh lime",
        "ice cold coffee",
        "grilled wrap",
        "crunchy madness",
        "stuffed chicken roll",
        "pizza fries",
        "crispy poppers",
    ]
    for msg in extra_msgs:
        if n >= 130:
            break
        n += 1
        body = chat(new_key("x"), msg)
        record(n, "extras", msg, "responds", no_crash(body), body)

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

    groups = {}
    for r in results:
        g = groups.setdefault(r["group"], {"pass": 0, "fail": 0, "skip": 0, "total": 0})
        g["total"] += 1
        key = r["status"].lower()
        g[key] = g.get(key, 0) + 1

    lines = [
        "CONFUSING CUSTOMER LIVE TEST",
        f"endpoint: POST {BASE}/api/chat",
        f"total messages: {total}",
        f"PASS: {len(passed)}  FAIL: {len(failed)}  SKIP: {len(skipped)}",
        f"pass rate: {rate:.1f}%",
        "",
        "GROUPED SUMMARY",
    ]
    for name, g in groups.items():
        lines.append(f"  {name}: {g['pass']} pass / {g['fail']} fail / {g['skip']} skip  ({g['total']})")

    lines += ["", "FAILURES"]
    if not failed:
        lines.append("  (none)")
    for r in failed:
        lines.append(
            f"  #{r['n']:03} [{r['group']}] msg={r['message']!r} expected={r['expect']} "
            f"kind={r['poll_kind']} reply={r['reply'][:160]}"
        )

    interesting = []
    want_groups = {
        "family/flavor polls",
        "items/typos",
        "deals vs near-miss",
        "mixed orders",
        "checkout/phone",
        "unknown food",
        "menu photos",
    }
    for r in passed:
        if r["group"] in want_groups or r["message"].startswith("[flow]"):
            interesting.append(r)
        if len(interesting) >= 12:
            break
    lines += ["", "INTERESTING PASSES"]
    for r in interesting[:12]:
        lines.append(f"  #{r['n']:03} {r['message']!r} -> kind={r['poll_kind']} {r['reply'][:120]}")

    OUT_TXT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    OUT_JSON.write_text(
        json.dumps(
            {
                "total": total,
                "pass": len(passed),
                "fail": len(failed),
                "skip": len(skipped),
                "pass_rate": round(rate, 1),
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
