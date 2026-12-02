"""Live Gemini agent check. Not collected by pytest (no test_ name)."""
import os

os.environ["DATABASE_URL"] = "sqlite:///./gemini_live_check.db"

from fastapi.testclient import TestClient

from app.db import Base, engine
from app.main import app, print_order_bill
from app.seed import seed
from app import main as main_mod
from app.auth import make_token

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
seed()
main_mod.print_order_bill = lambda order, restaurant: (True, "Test Printer")
assert print_order_bill  # keep the import used so the patch target stays obvious

client = TestClient(app)
HEADERS = {"Authorization": f"Bearer {make_token('shop', 1)}"}


def chat(key: str, message: str) -> dict:
    response = client.post(
        "/api/chat",
        json={"restaurant_id": 1, "customer_key": key, "message": message},
        headers=HEADERS,
    )
    body = response.json() if response.content else {}
    body["_status"] = response.status_code
    return body


def reply_of(body: dict) -> str:
    return (body.get("reply") or "").lower()


def ok(body: dict) -> bool:
    return body.get("_status") == 200 and bool((body.get("reply") or "").strip())


def not_unknown(body: dict) -> bool:
    text = reply_of(body)
    return ok(body) and "menu mein nahi" not in text and "not on the menu" not in text


def mentions(body: dict, *words: str) -> bool:
    text = reply_of(body)
    return ok(body) and any(word.lower() in text for word in words)


def poll_is(body: dict, kind: str) -> bool:
    poll = body.get("poll") or {}
    return ok(body) and poll.get("kind") == kind


def has_order(body: dict) -> bool:
    return ok(body) and "ra-" in reply_of(body)


CASES = [
    ("greet-1", "hi", lambda b: mentions(b, "hello", "welcome", "menu")),
    ("greet-1", "salam", lambda b: mentions(b, "alaikum", "welcome", "menu")),
    ("greet-1", "thank you so much", not_unknown),
    ("greet-2", "assalamualaikum", lambda b: mentions(b, "alaikum", "welcome", "menu")),
    ("greet-2", "shukriya", not_unknown),
    ("greet-3", "hello", lambda b: mentions(b, "hello", "welcome", "menu")),
    ("greet-3", "aoa", lambda b: mentions(b, "alaikum", "welcome", "menu")),
    ("menu-1", "menu", lambda b: mentions(b, "menu")),
    ("menu-1", "MENU BHEJO", lambda b: mentions(b, "menu")),
    ("menu-2", "show menu plz", lambda b: mentions(b, "menu")),
    ("menu-2", "deals", lambda b: ok(b)),
    ("menu-3", "kya available hai", lambda b: ok(b)),
    ("menu-3", "price of garlic bread", lambda b: mentions(b, "garlic", "350", "bread")),
    ("price-1", "chicken tikka kitne ka hai", lambda b: mentions(b, "tikka", "1050", "pizza")),
    ("price-1", "margherita price", lambda b: mentions(b, "margherita", "850", "pizza")),
    ("order-bread", "2 garlic bread", lambda b: mentions(b, "garlic")),
    ("order-bread", "No / Nahi", lambda b: poll_is(b, "fulfillment") or mentions(b, "parcel", "delivery")),
    ("order-bread", "Parcel", lambda b: poll_is(b, "confirm") or mentions(b, "confirm", "total", "garlic")),
    ("order-bread", "Confirm", has_order),
    ("order-pizza", "pizza", lambda b: poll_is(b, "flavor") or mentions(b, "pizza", "margherita")),
    ("order-pizza", "Margherita Pizza", lambda b: poll_is(b, "size") or mentions(b, "large", "margherita")),
    ("order-pizza", "Large", lambda b: mentions(b, "margherita")),
    ("order-pizza", "No / Nahi", lambda b: poll_is(b, "fulfillment") or mentions(b, "parcel", "delivery")),
    ("order-pizza", "Parcel", lambda b: poll_is(b, "confirm") or mentions(b, "confirm", "total")),
    ("order-pizza", "Confirm", has_order),
    ("typo-1", "chiken tikka", lambda b: mentions(b, "tikka")),
    ("typo-2", "do garlic bread", lambda b: mentions(b, "garlic")),
    ("typo-3", "ek large margherita", lambda b: mentions(b, "margherita")),
    ("typo-4", "3 garlic bread", lambda b: mentions(b, "garlic")),
    ("unknown-1", "chicken karahi", lambda b: mentions(b, "nahi", "not on the menu", "menu", "available")),
    ("unknown-2", "burger", lambda b: mentions(b, "nahi", "not on the menu", "menu", "available")),
    ("unknown-3", "fries", lambda b: mentions(b, "nahi", "not on the menu", "menu", "available")),
    ("unknown-4", "biryani", lambda b: mentions(b, "nahi", "not on the menu", "menu", "available")),
    ("small-1", "thanks", not_unknown),
    ("small-2", "THANK YOU SO MUCH", not_unknown),
    ("small-3", "ok noted", lambda b: ok(b)),
    ("staff-1", "human", lambda b: mentions(b, "staff", "team", "insan", "wait")),
    ("wait-1", "waiting", lambda b: ok(b)),
    ("status-1", "order status", lambda b: mentions(b, "order", "menu")),
    ("mix-1", "2 garlic bread and 1 soft drink", lambda b: mentions(b, "garlic", "drink")),
    ("mix-2", "1 large margherita and garlic bread", lambda b: mentions(b, "margherita", "garlic")),
    ("deliver", "2 garlic bread", lambda b: mentions(b, "garlic")),
    ("deliver", "No / Nahi", lambda b: poll_is(b, "fulfillment") or mentions(b, "parcel", "delivery")),
    ("deliver", "Delivery", lambda b: mentions(b, "address", "gali", "street", "house")),
    ("deliver", "house 12 street 4 colony", lambda b: mentions(b, "03", "mobile", "number")),
    ("deliver", "03001234567", lambda b: poll_is(b, "confirm") or mentions(b, "confirm", "total", "03001234567")),
    ("deliver", "Confirm", has_order),
    ("again-1", "menu card", lambda b: mentions(b, "menu")),
    ("again-2", "send pics", lambda b: mentions(b, "menu", "photo")),
    ("again-3", "soft drink price", lambda b: mentions(b, "drink", "150", "soft")),
    ("again-4", "I want 1 soft drink", lambda b: mentions(b, "drink", "soft")),
    ("again-5", "cancel", lambda b: mentions(b, "clear", "cart", "menu", "item")),
    ("again-6", "hey", lambda b: mentions(b, "hello", "welcome", "menu")),
    ("again-7", "slam", lambda b: mentions(b, "alaikum", "welcome", "menu")),
    ("again-8", "garlic bread price please", lambda b: mentions(b, "garlic", "350")),
    ("again-9", "teen garlic bread", lambda b: mentions(b, "garlic")),
]


def main() -> None:
    print(f"model={settings.gemini_model} key_set={bool(settings.gemini_api_key)} agent={settings.agent_mode}")
    print(f"messages={len(CASES)}")
    failed = []
    for index, (key, message, check) in enumerate(CASES, start=1):
        body = chat(key, message)
        passed = False
        try:
            passed = bool(check(body))
        except Exception as exc:
            failed.append((index, key, message, f"check error {type(exc).__name__}"))
            print(f"FAIL {index:03d} {message!r} check error")
            continue
        if passed:
            print(f"PASS {index:03d} {message!r}")
        else:
            snippet = (body.get("reply") or "")[:180].replace("\n", " | ")
            poll = (body.get("poll") or {}).get("kind")
            failed.append((index, key, message, f"status={body.get('_status')} poll={poll} reply={snippet}"))
            print(f"FAIL {index:03d} {message!r} poll={poll} reply={snippet}")
    print(f"RESULT pass={len(CASES) - len(failed)} fail={len(failed)} total={len(CASES)}")
    for index, key, message, detail in failed:
        print(f"  #{index} [{key}] {message!r} {detail}")


if __name__ == "__main__":
    main()
