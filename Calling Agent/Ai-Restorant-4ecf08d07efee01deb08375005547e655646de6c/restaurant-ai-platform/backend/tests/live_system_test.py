"""Live /api/chat system test. Run against the running uvicorn on :8000."""
import json
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8000"


def chat(key: str, message: str) -> dict:
    req = urllib.request.Request(
        f"{BASE}/api/chat",
        data=json.dumps({"restaurant_id": 1, "customer_key": key, "message": message}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode())


def get(path: str):
    with urllib.request.urlopen(f"{BASE}{path}", timeout=20) as resp:
        return json.loads(resp.read().decode())


def new_key(tag: str) -> str:
    return f"qa-{tag}-{uuid.uuid4().hex[:8]}"


def poll_kind(body: dict) -> str | None:
    poll = body.get("poll") or {}
    return poll.get("kind")


def poll_options(body: dict) -> list:
    return list((body.get("poll") or {}).get("options") or [])


def reply(body: dict) -> str:
    return body.get("reply") or ""


results = []


def check(name: str, ok: bool, detail: str):
    results.append((name, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}: {detail}")


# --- A greeting + menu ---
key = new_key("greet")
hi = chat(key, "hi")
check(
    "A1 greeting",
    "menu" in reply(hi).lower() and "fifth avenue" in reply(hi).lower(),
    reply(hi)[:120],
)
menu = chat(key, "menu")
imgs = menu.get("images") or []
paths = " ".join(img.get("path", "") for img in imgs)
check(
    "A2 menu photos",
    len(imgs) == 3 and "pizzas" in paths and "deals" in paths and "bar" in paths,
    f"{len(imgs)} images",
)

# --- B pizza family → flavor → size → parcel → confirm ---
key = new_key("pizza")
p = chat(key, "pizza")
check(
    "B1 pizza family poll",
    poll_kind(p) == "category"
    and "Signature Pizza" in poll_options(p)
    and "Classic Pizza" in poll_options(p),
    f"{poll_kind(p)} {poll_options(p)}",
)
flav = chat(key, "Signature Pizza")
opts = poll_options(flav)
check(
    "B2 signature flavors",
    poll_kind(flav) == "flavor"
    and "Signature Special Pizza" in opts
    and "American Pepperoni Pizza" in opts
    and len(opts) >= 5,
    f"{poll_kind(flav)} {opts}",
)
sz = chat(key, "American Pepperoni Pizza")
check(
    "B3 size after flavor",
    poll_kind(sz) == "size" and "Medium" in poll_options(sz),
    f"{poll_kind(sz)} {poll_options(sz)}",
)
more = chat(key, "Medium")
check("B4 anything else", poll_kind(more) == "more", f"{poll_kind(more)}")
ful = chat(key, "No / Nahi")
check(
    "B5 fulfillment",
    poll_kind(ful) == "fulfillment" and "Parcel" in poll_options(ful),
    f"{poll_kind(ful)} {poll_options(ful)}",
)
cnf = chat(key, "Parcel")
check("B6 confirm poll", poll_kind(cnf) == "confirm", f"{poll_kind(cnf)}")
placed = chat(key, "Confirm")
ok_order = "RA-" in reply(placed)
check("B7 confirm order", ok_order, reply(placed)[:160])
pizza_order_no = None
if ok_order:
    pizza_order_no = reply(placed).split("RA-")[1][:8]
    pizza_order_no = "RA-" + pizza_order_no

# --- C mixed multi-item ---
key = new_key("mixed")
mix = chat(
    key,
    "1 double extreme burger 2 classic sandwich or 1 trio wrap or 1 liter coke",
)
text = reply(mix).lower()
check(
    "C1 mixed items not a deal",
    "burger o'clock" not in text
    and "o'clock" not in text
    and "double xtreme" in text
    and "classic sandwich" in text
    and "trio wrap" in text
    and ("cold drink" in text or "coke" in text or "litre" in text),
    reply(mix)[:220],
)

# --- D named deal ---
key = new_key("named-deal")
deal = chat(key, "Burger O'Clock")
check(
    "D1 named deal",
    "burger o'clock" in reply(deal).lower() or "o'clock" in reply(deal).lower(),
    reply(deal)[:180],
)

# --- E exact deal products vs near-miss ---
key = new_key("exact-deal")
exact = chat(key, "4 thunder zinger burgers and 1 liter coke")
check(
    "E1 exact deal products",
    "burger o'clock" in reply(exact).lower() or "o'clock" in reply(exact).lower(),
    reply(exact)[:180],
)
key = new_key("near-miss")
near = chat(key, "3 thunder zinger burgers and 1 liter coke")
check(
    "E2 near-miss stays items",
    "o'clock" not in reply(near).lower()
    and ("thunder zinger" in reply(near).lower() or "zinger" in reply(near).lower()),
    reply(near)[:180],
)

# --- F unknown + typo ---
key = new_key("unknown")
unk = chat(key, "10 biryani\n15 sushi")
check(
    "F1 unknown items",
    "menu mein nahi" in reply(unk).lower() or "not on the menu" in reply(unk).lower(),
    reply(unk)[:180],
)
key = new_key("typo")
typo = chat(key, "chiken tikka")
check(
    "F2 typo matches tikka",
    poll_kind(typo) == "size" or "tikka" in reply(typo).lower() or poll_kind(typo) == "flavor",
    f"{poll_kind(typo)} {reply(typo)[:120]}",
)

# --- G waiting / thanks after order ---
key = new_key("wait")
chat(key, "2 classic sandwich")
chat(key, "No / Nahi")
chat(key, "Parcel")
done = chat(key, "Confirm")
wait = chat(key, "waiting")
thanks = chat(key, "Thanks")
check(
    "G1 waiting after order",
    "menu mein nahi" not in reply(wait).lower() and "order" in reply(wait).lower(),
    reply(wait)[:160],
)
check(
    "G2 thanks",
    "shukriya" in reply(thanks).lower() or "welcome" in reply(thanks).lower(),
    reply(thanks)[:120],
)

# --- H delivery phone ---
key = new_key("delivery")
chat(key, "2 classic sandwich")
chat(key, "No / Nahi")
chat(key, "Delivery")
addr = chat(key, "house 12 street 4 colony")
check(
    "H1 ask phone",
    "03" in reply(addr) and poll_kind(addr) in (None, {}),
    reply(addr)[:160],
)
bad = chat(key, "0211234567")
check(
    "H2 reject landline",
    "valid nahi" in reply(bad).lower() or "not valid" in reply(bad).lower(),
    reply(bad)[:140],
)
short = chat(key, "030012345")
check("H3 reject short", "11" in reply(short), reply(short)[:140])
good = chat(key, "03001234567")
check(
    "H4 accept 03 mobile",
    poll_kind(good) == "confirm" and "03001234567" in reply(good),
    f"{poll_kind(good)} {reply(good)[:140]}",
)

# --- I cancel cart ---
key = new_key("cancel")
chat(key, "2 classic sandwich")
cleared = chat(key, "cancel")
check(
    "I1 cancel cart",
    "clear" in reply(cleared).lower() or "cart" in reply(cleared).lower(),
    reply(cleared)[:140],
)

# --- J category words ---
key = new_key("cats")
burg = chat(key, "burger")
check(
    "J1 burger category",
    poll_kind(burg) in {"flavor", "category"}
    or "burger" in reply(burg).lower(),
    f"{poll_kind(burg)} {poll_options(burg)[:6]} {reply(burg)[:80]}",
)
key = new_key("shake")
sh = chat(key, "shake")
check(
    "J2 shake category",
    poll_kind(sh) == "flavor" or "shake" in reply(sh).lower() or "oreo" in " ".join(poll_options(sh)).lower(),
    f"{poll_kind(sh)} {poll_options(sh)[:8]}",
)

# --- K size leak: large pizza + coke ---
key = new_key("noleak")
leak = chat(key, "1 large pizza\n1 coke")
leak_text = reply(leak).lower()
check(
    "K1 coke not forced large",
    "cold drink (large)" not in leak_text and "coke (large)" not in leak_text,
    reply(leak)[:200],
)

# --- L order exists ---
orders = get("/api/orders?restaurant_id=1")
check(
    "L1 orders API",
    isinstance(orders, list) and len(orders) >= 1,
    f"{len(orders) if isinstance(orders, list) else type(orders)} orders",
)
menu_data = get("/api/menu?restaurant_id=1")
check(
    "L2 fifth avenue menu",
    menu_data.get("restaurant", {}).get("name") == "Fifth Avenue Pizza Co"
    and len(menu_data.get("items") or []) >= 80
    and len(menu_data.get("deals") or []) >= 15,
    f"{menu_data.get('restaurant', {}).get('name')} items={len(menu_data.get('items') or [])} deals={len(menu_data.get('deals') or [])}",
)

passed = sum(1 for _n, ok, _d in results if ok)
failed = [name for name, ok, _d in results if not ok]
print(f"\n{passed}/{len(results)} passed")
if failed:
    print("Failed:", ", ".join(failed))
