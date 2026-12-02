"""Edge-case customer messages — agent + fallbacks should not reply with rigid rule failures."""
import os
import re
import uuid

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_agent_edge.db")
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"
os.environ["AGENT_MODE"] = "off"
os.environ["AI_FALLBACK_ENABLED"] = "true"

import pytest
from fastapi.testclient import TestClient

from app.db import Base, engine, SessionLocal
from app.main import app
from app.seed import seed

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)
seed()

client = TestClient(app)


def _auth_client():
    from app.auth import hash_code
    from app.models import Restaurant

    db = SessionLocal()
    try:
        shop = db.get(Restaurant, 1)
        shop.access_code_hash = hash_code("TEST-SHOP-CODE")
        db.commit()
    finally:
        db.close()
    login = client.post("/api/auth/login", json={"code": "TEST-SHOP-CODE"})
    token = login.json()["token"]
    original = client.request

    def request(method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        if "Authorization" not in headers:
            headers["Authorization"] = f"Bearer {token}"
        kwargs["headers"] = headers
        return original(method, url, **kwargs)

    client.request = request


_auth_client()

BAD_UNKNOWN = re.compile(
    r"not on the menu:\s*(price|bhe|btao|sath|kon|available|muga|kya|kitne)",
    re.I,
)
BAD_FULL_PHRASE = re.compile(r"yeh menu mein nahi / not on the menu: price", re.I)


def chat(message: str, customer_key: str | None = None) -> dict:
    key = customer_key or f"edge-{uuid.uuid4().hex[:10]}"
    r = client.post(
        "/api/chat",
        json={"restaurant_id": 1, "customer_key": key, "message": message},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("reply"), f"empty reply for {message!r}"
    return body


def chat_thread(messages: list[str]) -> list[dict]:
    key = f"thread-{uuid.uuid4().hex[:10]}"
    out = []
    for msg in messages:
        out.append(chat(msg, key))
    return out


# (label, message or thread, assert_fn)
CASES = [
    ("price_with_poll_context", ["pizza", "Price bhe btao sath"], lambda replies: (
        "PKR" in replies[-1]["reply"] or "600" in replies[-1]["reply"] or "rate" in replies[-1]["reply"].lower()
    ) and not BAD_FULL_PHRASE.search(replies[-1]["reply"])),
    ("pizza_availability_roman_urdu", "Pizza kon sa available han AP ka pas", lambda r: (
        "pizza" in r["reply"].lower() and not BAD_UNKNOWN.search(r["reply"])
    )),
    ("budget_suggestion", "mujhe 1500 ke andar kuch acha suggest kro", lambda r: len(r["reply"]) > 20),
    ("nonsense_name", "muga muneeb chahiye", lambda r: "Not on the menu: muga muneeb chahiye" not in r["reply"]),
    (
        "dual_price_ask",
        "Margherita Pizza aur Chicken Tikka Pizza dono ka rate btao",
        lambda r: (
            not BAD_UNKNOWN.search(r["reply"])
            and "PKR" in r["reply"]
            and "Margherita" in r["reply"]
            and "Tikka" in r["reply"]
        ),
    ),
    ("emoji_pizza", "🍕 konsi best hai yaar?", lambda r: "🍕" not in r["reply"] or len(r["reply"]) > 10),
    ("random_keyboard", "asdfghjkl qwerty", lambda r: len(r["reply"]) > 8),
    ("compare_items", "tikka pizza vs pepperoni ka farq aur price?", lambda r: not BAD_UNKNOWN.search(r["reply"])),
    ("delivery_time_area", "gulberg me delivery kitni der me hoti hai", lambda r: len(r["reply"]) > 15),
    ("discount_ask", "bhai koi discount code hai?", lambda r: len(r["reply"]) > 10),
    ("xss_pizza", "<script>alert(1)</script> pizza", lambda r: "<script>" not in r["reply"]),
    ("order_eta_urdu", "mera order abhi tak ni aya bhai kitna wait", lambda r: "order" in r["reply"].lower()),
    ("hindi_biryani", "ek plate biryani dena", lambda r: len(r["reply"]) > 10),
    ("english_casual", "yo can i get like 2 zinger burgers and whats the total", lambda r: len(r["reply"]) > 15),
    ("small_signature_price", "Kitne ki hai small signature pizza plzzzzz", lambda r: (
        "850" in r["reply"] or "PKR" in r["reply"] or "Signature" in r["reply"]
    )),
    ("restaurant_phone", "restaurant ka number kya hai call karna hai", lambda r: len(r["reply"]) > 10),
    ("clear_cart", "cancel sab kuch new order karna hai", lambda r: "cart" in r["reply"].lower() or "clear" in r["reply"].lower() or "menu" in r["reply"].lower()),
    ("halal_question", "kya sab halal hai?", lambda r: len(r["reply"]) > 8),
    ("kids_menu", "bachon ke liye kya acha hai", lambda r: len(r["reply"]) > 10),
    ("only_emoji", "🍔🥤", lambda r: len(r["reply"]) > 8),
    (
        "burger_rate_after_pizza_poll",
        ["pizza", "Or burgers ka Kya rate h"],
        lambda replies: (
            "Margherita" not in replies[-1]["reply"]
            and "burger" in replies[-1]["reply"].lower()
        ),
    ),
    (
        "tikka_pizza_specific_price",
        "Tikka pizza ki price Kya h",
        lambda r: (
            "tikka" in r["reply"].lower()
            and "PKR" in r["reply"]
            and r["reply"].count("Bonfire") < 2
        ),
    ),
]


@pytest.mark.parametrize("label,message,check", [
    (label, msg, check) for label, msg, check in CASES if isinstance(msg, str)
])
def test_agent_edge_single_message(label, message, check):
    body = chat(message)
    assert check(body), f"[{label}] failed:\n{body['reply'][:500]}"


@pytest.mark.parametrize("label,thread,check", [
    (label, msg, check) for label, msg, check in CASES if isinstance(msg, list)
])
def test_agent_edge_thread(label, thread, check):
    replies = chat_thread(thread)
    assert check(replies), f"[{label}] failed:\n{replies[-1]['reply'][:500]}"
