"""Phase 3J — Pakistani Roman Urdu stress scenarios against live :8000 API."""
from __future__ import annotations

import json
import os
import re
import sys
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]


def load_env(name: str) -> str:
    path = ROOT / ".env"
    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip()
    return ""


BASE = os.getenv("STRESS_BASE_URL", "http://127.0.0.1:8000")
RESTAURANT_ID = 1

SCENARIOS = [
    (
        1,
        "Ak thunder zinger burger ak crunchy wrap half plain fries or 1 liter coke",
        [],
    ),
    (
        2,
        "Bhai 2 zinger laga do aik mayonise k baghair or dosra extra cheese k sath",
        [],
    ),
    (
        3,
        "3 burger 2 fries 1 coke jaldi bhej dena",
        [],
    ),
    (
        4,
        "Aik large pizza or 2 small burger add krdo",
        [],
    ),
    (
        5,
        "yar 2 krispy burger chahiye aur aik wrap b",
        [],
    ),
    (
        6,
        "1 zinger 1 chicken burger 2 cold drink aur fries adhi kr dena",
        [],
    ),
    (
        7,
        "Do burger laga do nahi teen krdo",
        [],
    ),
    (
        8,
        "aik family deal aur sath 2 extra fries deal wali fries remove krdo",
        [],
    ),
    (
        9,
        "mujhe wo wala burger chahiye jo kal order kia tha",
        [
            ("1 Thunder Zinger", "phase3j-9-setup"),
            ("Large", None),
            ("Yes / Haan", None),
            ("Parcel", None),
            ("Confirm", None),
        ],
    ),
    (
        10,
        "2 burger ak spicy ak normal aur coke 1.5 liter",
        [],
    ),
    (
        11,
        "fries full nahi half rakhna aur burger double kar do",
        [],
    ),
    (
        12,
        "bhai 1 zngr 2 crnchy wrap 3 friz or 1 litr coke",
        [],
    ),
    (
        13,
        "aik zinger no sauce, aik normal, dono alag pack krna",
        [],
    ),
    (
        14,
        "2 pizza add kro aik cancel kro aur 3 burger rehne do",
        [],
    ),
    (
        15,
        "pehle 2 burger thay ab 4 kar do aur drink remove",
        [
            ("2 Thunder Zinger", "phase3j-15-setup"),
        ],
    ),
    (
        16,
        "aik burger or adhi fries or 500ml coke",
        [],
    ),
    (
        17,
        "2 burger chahye lekin aik ka order cancel ni karna sirf dosray se cheese remove karni hai",
        [
            ("2 Thunder Zinger", "phase3j-17-setup"),
        ],
    ),
    (
        18,
        "same order repeat krdo but drink change krke 1 liter wali krdo",
        [
            (
                "1 Thunder Zinger",
                "phase3j-18-setup",
            ),
            ("No / Nahi", None),
            ("Parcel", None),
            ("Confirm", None),
        ],
    ),
]


def cart_lines_summary(cart: dict) -> list[dict]:
    out = []
    for line in cart.get("lines") or []:
        out.append(
            {
                "qty": line.get("quantity"),
                "name": line.get("name"),
                "size": line.get("size"),
                "is_deal": line.get("is_deal"),
                "item_id": line.get("item_id"),
                "deal_id": line.get("deal_id"),
            }
        )
    return out


def run():
    gateway_secret = load_env("GATEWAY_SECRET") or "local-gateway-secret-change-me"
    super_code = load_env("SUPER_ACCESS_CODE") or "SUPER-ADMIN"
    chat_headers = {"X-Gateway-Secret": gateway_secret, "Content-Type": "application/json"}

    with httpx.Client(base_url=BASE, timeout=90.0) as client:
        login = client.post("/api/auth/login", json={"code": super_code})
        login.raise_for_status()
        token = login.json()["token"]
        admin_headers = {"Authorization": f"Bearer {token}"}

        seen_order_numbers: set[str] = {
            o.get("order_number")
            for o in client.get(
                f"/api/orders?restaurant_id={RESTAURANT_ID}", headers=admin_headers
            ).json()
            if o.get("order_number")
        }

        results = []
        for num, message, prelude in SCENARIOS:
            key = prelude[0][1] if prelude and prelude[0][1] else f"phase3j-{num}-{uuid.uuid4().hex[:8]}"
            transcript = []
            for step in prelude:
                msg = step[0]
                body = {
                    "restaurant_id": RESTAURANT_ID,
                    "customer_key": key,
                    "message": msg,
                }
                r = client.post("/api/chat", json=body, headers=chat_headers)
                data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {
                    "raw": r.text
                }
                transcript.append(
                    {
                        "setup_message": msg,
                        "status": r.status_code,
                        "reply_preview": (data.get("reply") or str(data))[:400],
                        "poll_kind": (data.get("poll") or {}).get("kind"),
                        "poll_options": (data.get("poll") or {}).get("options"),
                    }
                )

            body = {
                "restaurant_id": RESTAURANT_ID,
                "customer_key": key,
                "message": message,
            }
            r = client.post("/api/chat", json=body, headers=chat_headers)
            data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {
                "raw": r.text
            }

            convos = client.get(
                f"/api/conversations?restaurant_id={RESTAURANT_ID}", headers=admin_headers
            ).json()
            convo = next((c for c in convos if c.get("customer_key") == key), None)
            cart = (convo or {}).get("cart") or {}
            convo_id = (convo or {}).get("id")

            # DB: conversation row + any new orders for this customer_key
            orders_after = client.get(
                f"/api/orders?restaurant_id={RESTAURANT_ID}", headers=admin_headers
            ).json()
            new_orders = []
            for o in orders_after:
                onum = o.get("order_number")
                if not onum or onum in seen_order_numbers:
                    continue
                if (o.get("customer_phone") or "") != key and (o.get("whatsapp_key") or "") != key:
                    continue
                new_orders.append(o)
                seen_order_numbers.add(onum)

            results.append(
                {
                    "scenario": num,
                    "customer_key": key,
                    "message": message,
                    "prelude_transcript": transcript,
                    "http_status": r.status_code,
                    "reply": data.get("reply"),
                    "poll": data.get("poll"),
                    "handoff": data.get("handoff"),
                    "conversation_id": convo_id,
                    "cart_lines": cart_lines_summary(cart),
                    "cart_meta": {
                        "fulfillment": cart.get("fulfillment"),
                        "address": cart.get("address"),
                        "phone": cart.get("phone"),
                        "pending_poll": cart.get("pending_poll"),
                        "pending_item": cart.get("pending_item"),
                        "last_offered": cart.get("last_offered"),
                    },
                    "orders_created_this_scenario": [
                        {
                            "order_number": o.get("order_number"),
                            "status": o.get("status"),
                            "items": o.get("items"),
                            "total": o.get("total"),
                        }
                        for o in new_orders
                    ],
                }
            )
        out_path = ROOT / "backend" / "tests" / "phase3j_stress_results.json"
        out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Wrote {out_path}")
        print(f"Scenarios: {len(results)}")


if __name__ == "__main__":
    run()