import os
os.environ["DATABASE_URL"] = "sqlite:///./test_restaurant_ai.db"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GROQ_API_KEY"] = ""
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"
os.environ["AGENT_MODE"] = "off"
os.environ["AI_FALLBACK_ENABLED"] = "true"
from decimal import Decimal
from fastapi.testclient import TestClient
from app.db import Base, engine, SessionLocal
from app.main import app
from app.seed import seed

Base.metadata.drop_all(bind=engine); Base.metadata.create_all(bind=engine); seed()
client=TestClient(app)

def _install_shop_client():
    """Dashboard calls send a shop token. Keep the suite on that same path."""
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
    assert login.status_code == 200, login.text
    token = login.json()["token"]
    original = client.request

    def request(method, url, **kwargs):
        headers = dict(kwargs.pop("headers", None) or {})
        anon = headers.pop("X-Anon", None) or headers.pop("x-anon", None)
        if not anon and "Authorization" not in headers and "authorization" not in headers:
            headers["Authorization"] = f"Bearer {token}"
        kwargs["headers"] = headers
        return original(method, url, **kwargs)

    client.request = request

_install_shop_client()

def test_health():
    r=client.get("/api/health"); assert r.status_code==200 and r.json()["status"]=="ok"

def test_menu_has_demo_items():
    data=client.get("/api/menu?restaurant_id=1").json(); assert len(data["items"])>=3

def test_order_billing_uses_database_prices():
    menu=client.get("/api/menu?restaurant_id=1").json(); item=next(i for i in menu["items"] if i["name"]=="Margherita Pizza")
    r=client.post("/api/orders",json={"restaurant_id":1,"customer_name":"Test","fulfillment":"pickup","lines":[{"item_id":item["id"],"quantity":2,"size":"Large","addons":["Extra cheese"]}]})
    assert r.status_code==200, r.text
    body=r.json(); assert Decimal(body["subtotal"])==Decimal("3860.00"); assert Decimal(body["total"])==Decimal("3860.00")

def test_reject_invalid_size():
    menu=client.get("/api/menu?restaurant_id=1").json(); item=next(i for i in menu["items"] if i["name"]=="Margherita Pizza")
    r=client.post("/api/orders",json={"restaurant_id":1,"fulfillment":"pickup","lines":[{"item_id":item["id"],"quantity":1,"size":"Giant","addons":[]}]})
    assert r.status_code==422

def test_order_status_transition():
    menu=client.get("/api/menu?restaurant_id=1").json(); item=menu["items"][0]
    r=client.post("/api/orders",json={"restaurant_id":1,"fulfillment":"pickup","lines":[{"item_id":item["id"],"quantity":1}]})
    oid=r.json()["id"]
    assert client.patch(f"/api/orders/{oid}/status?restaurant_id=1",json={"status":"confirmed"}).status_code==200
    assert client.patch(f"/api/orders/{oid}/status?restaurant_id=1",json={"status":"completed"}).status_code==409

def test_edit_menu_item():
    menu=client.get("/api/menu?restaurant_id=1").json()
    item=next(i for i in menu["items"] if i["name"]=="Garlic Bread")
    r=client.patch(f"/api/admin/menu/{item['id']}?restaurant_id=1",json={"price":375,"description":"Toasted, extra garlic"})
    assert r.status_code==200
    body=r.json()
    assert body["description"]=="Toasted, extra garlic"
    assert float(body["price"])==375

def test_chat_keeps_session_cart():
    key="cart-test-customer"
    first=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"2 garlic bread"})
    assert first.status_code==200
    assert "Garlic Bread" in first.json()["reply"]
    second=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"pickup"})
    assert "Garlic Bread" in second.json()["reply"]
    confirm=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"confirm"})
    assert confirm.status_code==200
    assert "RA-" in confirm.json()["reply"]

def test_pizza_sends_flavor_poll_then_size():
    key="pizza-poll-customer"
    ask=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"pizza"})
    assert ask.status_code==200
    poll=ask.json()["poll"]
    assert poll and poll["kind"]=="flavor"
    assert "Margherita Pizza" in poll["options"]
    assert "Chicken Tikka Pizza" in poll["options"]
    flavor=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Margherita Pizza"})
    size_poll=flavor.json()["poll"]
    assert size_poll and size_poll["kind"]=="size"
    assert "Large" in size_poll["options"]
    sized=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Large"})
    assert "Margherita Pizza" in sized.json()["reply"]
    more=sized.json()["poll"]
    assert more and more["kind"]=="more"
    yes=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Yes / Haan"})
    cats=yes.json()["poll"]
    assert cats and cats["kind"]=="category"
    assert "Pizza" in cats["options"]
    no_key="pizza-poll-no-more"
    ask2=client.post("/api/chat",json={"restaurant_id":1,"customer_key":no_key,"message":"pizza"})
    flavor2=client.post("/api/chat",json={"restaurant_id":1,"customer_key":no_key,"message":"Margherita Pizza"})
    sized2=client.post("/api/chat",json={"restaurant_id":1,"customer_key":no_key,"message":"Large"})
    assert sized2.json()["poll"]["kind"]=="more"
    declined=client.post("/api/chat",json={"restaurant_id":1,"customer_key":no_key,"message":"No / Nahi"})
    fulfill=declined.json()["poll"]
    assert fulfill and fulfill["kind"]=="fulfillment"
    assert "Delivery" in fulfill["options"]
    assert "Parcel" in fulfill["options"]
    parcel=client.post("/api/chat",json={"restaurant_id":1,"customer_key":no_key,"message":"Parcel"})
    confirm=parcel.json()["poll"]
    assert confirm and confirm["kind"]=="confirm"
    assert "Confirm" in confirm["options"]
    placed=client.post("/api/chat",json={"restaurant_id":1,"customer_key":no_key,"message":"Confirm"})
    assert "RA-" in placed.json()["reply"]

def test_delivery_asks_and_validates_mobile():
    key="delivery-phone-customer"
    client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"2 garlic bread"})
    client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"No / Nahi"})
    client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Delivery"})
    address=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"house 12 street 4 colony"})
    assert "03" in address.json()["reply"]
    assert address.json().get("poll") in (None, {})
    bad=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"0211234567"})
    assert "valid nahi" in bad.json()["reply"].lower() or "not valid" in bad.json()["reply"].lower()
    short=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"030012345"})
    assert "11" in short.json()["reply"]
    good=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"03001234567"})
    assert good.json()["poll"] and good.json()["poll"]["kind"]=="confirm"
    assert "03001234567" in good.json()["reply"]

def test_category_vote_asks_flavors_not_nearest_item():
    from app.cart import parse_order_request
    items=[
        {"id":1,"name":"Signature Special Pizza","tokens":["signature"],"sizes":{"Small":850,"Medium":1150},"category":"Signature Pizza"},
        {"id":2,"name":"American Pepperoni Pizza","tokens":["american","pepperoni"],"sizes":{"Small":850},"category":"Signature Pizza"},
        {"id":3,"name":"Chicken Crispy Pizza","tokens":["chicken","crispy"],"sizes":{"Small":850},"category":"Signature Pizza"},
    ]
    parsed=parse_order_request("Signature Pizza",items,[],[])
    assert not parsed["lines"]
    assert parsed["category_asks"]
    assert parsed["category_asks"][0]["category"]=="Signature Pizza"
    assert len(parsed["category_asks"][0]["items"])==3


def test_multi_item_order_does_not_become_a_deal():
    from app.cart import parse_order_request, item_tokens
    items=[
        {"id":1,"name":"Double Xtreme","tokens":item_tokens("Double Xtreme"),"sizes":{"Regular":550},"category":"Burgers"},
        {"id":2,"name":"Classic Sandwich","tokens":item_tokens("Classic Sandwich"),"sizes":{"Regular":700},"category":"Sandwiches"},
        {"id":3,"name":"Trio Wrap","tokens":item_tokens("Trio Wrap"),"sizes":{"Regular":900},"category":"Wraps"},
        {"id":4,"name":"Cold Drink","tokens":item_tokens("Cold Drink"),"sizes":{"Tin":130,"500ml":150,"1 Litre":230},"category":"Drinks"},
        {"id":5,"name":"Chicken Thunder Zinger","tokens":item_tokens("Chicken Thunder Zinger"),"sizes":{"Regular":420},"category":"Burgers"},
    ]
    deals=[{
        "id":9,"name":"Burger O'Clock","tokens":item_tokens("Burger O'Clock"),"price":1650,
        "description":"4 Thunder Zinger Burgers, 1 Litre drink","items_snapshot":[],
    }]
    parsed=parse_order_request(
        "1 double extreme burger 2 classic sandwich or 1 trio wrap or 1 liter coke",
        items,deals,[]
    )
    names=[next(i["name"] for i in items if i["id"]==line["item_id"]) if not line.get("is_deal") else line["name"] for line in parsed["lines"]]
    assert "Burger O'Clock" not in names
    assert "Double Xtreme" in names
    assert "Classic Sandwich" in names
    assert "Trio Wrap" in names
    assert "Cold Drink" in names
    sandwich=next(line for line in parsed["lines"] if line.get("item_id")==2)
    assert sandwich["quantity"]==2


def test_deal_only_by_name_or_exact_items():
    from app.cart import parse_order_request, item_tokens
    items=[
        {"id":5,"name":"Chicken Thunder Zinger","tokens":item_tokens("Chicken Thunder Zinger"),"sizes":{"Regular":420},"category":"Burgers"},
        {"id":4,"name":"Cold Drink","tokens":item_tokens("Cold Drink"),"sizes":{"Tin":130,"500ml":150,"1 Litre":230},"category":"Drinks"},
        {"id":1,"name":"Double Xtreme","tokens":item_tokens("Double Xtreme"),"sizes":{"Regular":550},"category":"Burgers"},
    ]
    deals=[{
        "id":9,"name":"Burger O'Clock","tokens":item_tokens("Burger O'Clock"),"price":1650,
        "description":"4 Thunder Zinger Burgers, 1 Litre drink","items_snapshot":[],
    }]
    by_name=parse_order_request("burger o clock",items,deals,[])
    assert len(by_name["lines"])==1 and by_name["lines"][0]["is_deal"]
    assert by_name["lines"][0]["name"]=="Burger O'Clock"
    exact=parse_order_request("4 thunder zinger burgers and 1 liter coke",items,deals,[])
    assert len(exact["lines"])==1 and exact["lines"][0]["is_deal"]
    assert exact["lines"][0]["name"]=="Burger O'Clock"
    partial=parse_order_request("4 thunder zinger burgers",items,deals,[])
    assert not any(line.get("is_deal") for line in partial["lines"])
    assert partial["lines"][0]["item_id"]==5
    assert partial["lines"][0]["quantity"]==4


def test_parse_ignores_typos_and_rejects_unknown():
    from app.cart import parse_order_request
    items=[
        {"id":1,"name":"Chicken Tikka Pizza","tokens":["chicken","tikka"],"sizes":{"Small":1050,"Large":2050},"category":"Pizza"},
        {"id":2,"name":"coke cola","tokens":["coke","cola"],"sizes":{"Small":100,"Medium":150,"Large":200},"category":"Sides & Drinks"},
    ]
    parsed=parse_order_request(
        "1 large pizza\n10 hot wings\n15 nuggets\n1.5 litre coke\nFrieties",
        items,[],[]
    )
    assert parsed["category_asks"] and parsed["category_asks"][0]["category"]=="Pizza"
    assert parsed["category_asks"][0]["size"]=="Large"
    coke=next(line for line in parsed["lines"] if line["item_id"]==2)
    assert coke["quantity"]==1
    assert not coke.get("size")
    unknown=" ".join(parsed["unknown"]).lower()
    assert "hot wings" in unknown
    assert "nuggets" in unknown
    assert "frieties" in unknown
    typo=parse_order_request("chiken tikka",items,[],[])
    assert typo["lines"] and typo["lines"][0]["item_id"]==1

def test_chat_unknown_unavailable_and_spelling():
    miss=client.post("/api/chat",json={"restaurant_id":1,"customer_key":"unknown-items-customer","message":"10 hot wings\n15 nuggets\nFrieties"})
    reply=miss.json()["reply"].lower()
    assert "hot wings" in reply
    assert "nuggets" in reply
    assert "menu mein nahi" in reply or "not on the menu" in reply
    assert miss.json().get("poll") in (None,{})

    typo=client.post("/api/chat",json={"restaurant_id":1,"customer_key":"typo-tikka-customer","message":"chiken tikka"})
    poll=typo.json()["poll"]
    assert poll and poll["kind"]=="size"

    mix=client.post("/api/chat",json={"restaurant_id":1,"customer_key":"mix-order-customer","message":"1 large pizza\n10 hot wings\n2 coke"})
    mix_body=mix.json()
    mix_reply=mix_body["reply"].lower()
    assert "hot wings" in mix_reply
    assert mix_body["poll"] and mix_body["poll"]["kind"]=="flavor"
    assert "coke cola (large)" not in mix_reply
    assert "2x coke" not in mix_reply

    menu=client.get("/api/menu?restaurant_id=1").json()
    sides=next(cat for cat in menu["categories"] if "Side" in cat["name"] or "Drink" in cat["name"])
    cola=client.post("/api/admin/menu?restaurant_id=1",json={"name":"Test Cola","description":"","price":100,"category_id":sides["id"],"sizes":{"Small":100,"Medium":150,"Large":200}}).json()
    sized=client.post("/api/chat",json={"restaurant_id":1,"customer_key":"no-size-leak-customer","message":"1 large pizza\n2 test cola\n10 hot wings"})
    sized_body=sized.json()
    assert sized_body["poll"]["kind"]=="flavor"
    assert "test cola (large)" not in sized_body["reply"].lower()
    picked=client.post("/api/chat",json={"restaurant_id":1,"customer_key":"no-size-leak-customer","message":"Margherita Pizza"})
    assert picked.json()["poll"]["kind"]=="size"
    assert "Test Cola" in picked.json()["poll"]["question"] or "test cola" in picked.json()["reply"].lower()
    client.delete(f"/api/admin/menu/{cola['id']}?restaurant_id=1")

    menu=client.get("/api/menu?restaurant_id=1").json()
    bread=next(item for item in menu["items"] if item["name"]=="Garlic Bread")
    client.delete(f"/api/admin/menu/{bread['id']}?restaurant_id=1")
    gone=client.post("/api/chat",json={"restaurant_id":1,"customer_key":"unavailable-item-customer","message":"2 garlic bread"})
    gone_reply=gone.json()["reply"].lower()
    assert "available nahi" in gone_reply or "unavailable" in gone_reply
    client.patch(f"/api/admin/menu/{bread['id']}?restaurant_id=1",json={"available":True})

def test_chat_menu_sends_photos():
    r = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": "menu-photo-customer", "message": "menu"})
    assert r.status_code == 200
    body = r.json()
    assert "menu" in body["reply"].lower()
    images = body.get("images") or []
    assert len(images) == 3
    assert all(img.get("path", "").endswith(".jpg") for img in images)
    assert any("pizzas" in img["path"] for img in images)
    assert any("deals" in img["path"] for img in images)
    assert any("bar" in img["path"] for img in images)


def _fave_catalog():
    from app.cart import item_tokens
    rows = [
        ("The Real Tikka Pizza", "Classic Pizza", {"Small": 600, "Medium": 1050, "Large": 1450}),
        ("Signature Special Pizza", "Signature Pizza", {"Small": 850, "Large": 1600}),
        ("American Pepperoni Pizza", "Signature Pizza", {"Small": 850, "Large": 1600}),
        ("Oreo Pleasure", "Shakes", {"Regular": 400}),
        ("Lotus Shake", "Shakes", {"Regular": 500}),
        ("Cappuccino", "Drinks", {"Regular": 200}),
        ("Frappuccino Cold Coffee", "Drinks", {"Regular": 500}),
        ("Karak Chai", "Drinks", {"Regular": 150}),
        ("Cold Drink", "Drinks", {"Tin": 130, "1 Litre": 230, "1.5 Litre": 280, "2.25 Litre": 360}),
        ("Kebab Sandwich", "Sandwiches", {"Regular": 750}),
        ("Classic Sandwich", "Sandwiches", {"Regular": 700}),
        ("Patty Burger", "Burgers", {"Regular": 290}),
        ("Double Xtreme", "Burgers", {"Regular": 550}),
        ("Chicken Thunder Zinger", "Burgers", {"Regular": 420}),
        ("Trio Wrap", "Wraps", {"Regular": 900}),
        ("Crispy Wrap", "Wraps", {"Regular": 550}),
        ("Plain Fries", "Fries & Chicken", {"Regular": 250, "Large": 500}),
        ("Jalapeno Fried Chicken", "Fries & Chicken", {"3 Pcs": 600}),
    ]
    return [
        {"id": index, "name": name, "tokens": item_tokens(name), "sizes": sizes, "category": category}
        for index, (name, category, sizes) in enumerate(rows, 1)
    ]


def _by_name(catalog, name):
    return next(row for row in catalog if row["name"] == name)


def test_please_does_not_match_oreo_pleasure():
    from app.cart import parse_order_request, detect_family_request
    catalog = _fave_catalog()
    parsed = parse_order_request("2 large pizza please", catalog, [], [])
    names = [next(i["name"] for i in catalog if i["id"] == line["item_id"]) for line in parsed["lines"]]
    assert "Oreo Pleasure" not in names
    assert not parsed["lines"]
    assert not parsed["unknown"]
    family = detect_family_request("2 large pizza please", catalog)
    assert family and "Classic Pizza" in family["categories"]
    assert "Signature Pizza" in family["categories"]


def test_oreo_shake_matches_oreo_pleasure_and_keeps_chai():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    oreo_id = _by_name(catalog, "Oreo Pleasure")["id"]
    chai_id = _by_name(catalog, "Karak Chai")["id"]
    for phrase in ("oreo shake", "oreo milkshake", "oreo"):
        parsed = parse_order_request(phrase, catalog, [], [])
        assert parsed["lines"] and parsed["lines"][0]["item_id"] == oreo_id, phrase
        assert not parsed["category_asks"]
    mixed = parse_order_request("2 oreo shake and 1 karak chai", catalog, [], [])
    ids = [line["item_id"] for line in mixed["lines"]]
    assert oreo_id in ids
    assert chai_id in ids
    assert next(line["quantity"] for line in mixed["lines"] if line["item_id"] == oreo_id) == 2


def test_frappuccino_does_not_become_cappuccino():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    frappe_id = _by_name(catalog, "Frappuccino Cold Coffee")["id"]
    cap_id = _by_name(catalog, "Cappuccino")["id"]
    parsed = parse_order_request("frappuccino", catalog, [], [])
    assert parsed["lines"] and parsed["lines"][0]["item_id"] == frappe_id
    cap = parse_order_request("cappuccino", catalog, [], [])
    assert cap["lines"] and cap["lines"][0]["item_id"] == cap_id
    typo = parse_order_request("capuccino", catalog, [], [])
    assert typo["lines"] and typo["lines"][0]["item_id"] == cap_id


def test_one_point_five_liter_coke_please():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    drink_id = _by_name(catalog, "Cold Drink")["id"]
    for phrase in ("1.5 liter coke please", "1.5L coke", "1.5 litre cola plz", "2.25 litre drink"):
        parsed = parse_order_request(phrase, catalog, [], [])
        assert parsed["lines"] and parsed["lines"][0]["item_id"] == drink_id, phrase
        assert not parsed["unknown"], phrase
    sized = parse_order_request("1.5 liter coke please", catalog, [], [])
    assert sized["lines"][0]["size"] == "1.5 Litre"


def test_chicken_tikka_prefers_live_real_tikka():
    from app.cart import parse_order_request, item_tokens
    catalog = _fave_catalog()
    live_id = _by_name(catalog, "The Real Tikka Pizza")["id"]
    unavailable = [{
        "id": 99,
        "name": "Chicken Tikka Pizza",
        "tokens": item_tokens("Chicken Tikka Pizza"),
        "sizes": {"Large": 2050},
        "category": "Pizza",
    }]
    for phrase in ("chiken tikka", "chicken tikka", "chicken tikka pizza"):
        parsed = parse_order_request(phrase, catalog, [], unavailable)
        assert parsed["lines"] and parsed["lines"][0]["item_id"] == live_id, phrase
        assert not parsed["unavailable"], phrase


def test_off_menu_chicken_karahi_is_unknown():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    for phrase in ("chicken karahi", "biryani", "sushi", "nihari", "haleem", "tikka boti"):
        parsed = parse_order_request(phrase, catalog, [], [])
        assert parsed["unknown"], phrase
        assert not parsed["category_asks"], phrase
        assert not parsed["lines"], phrase


def test_script_is_sanitized_in_unknown_notes():
    from app.cart import parse_order_request, format_item_notes
    catalog = _fave_catalog()
    parsed = parse_order_request("<script>alert(1)</script>", catalog, [], [])
    assert parsed["unknown"]
    notes = format_item_notes(parsed["unknown"], parsed["unavailable"])
    assert "<script>" not in notes
    assert "menu mein nahi" in notes or "not on the menu" in notes.lower()


def test_elongated_pizza_is_family_request():
    from app.cart import detect_family_request
    catalog = _fave_catalog()
    family = detect_family_request("PIZZAAA", catalog)
    assert family and family["family"] == "pizza"
    assert "Classic Pizza" in family["categories"]


def test_bare_sandwich_burger_wrap_fries_open_polls():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    kebab_id = _by_name(catalog, "Kebab Sandwich")["id"]
    patty_id = _by_name(catalog, "Patty Burger")["id"]
    sandwich = parse_order_request("sandwich", catalog, [], [])
    assert sandwich["category_asks"] and sandwich["category_asks"][0]["category"] == "Sandwiches"
    assert kebab_id not in [line.get("item_id") for line in sandwich["lines"]]
    burger = parse_order_request("burger burger 2", catalog, [], [])
    assert burger["category_asks"] and burger["category_asks"][0]["category"] == "Burgers"
    assert patty_id not in [line.get("item_id") for line in burger["lines"]]
    wrap = parse_order_request("wrap", catalog, [], [])
    assert wrap["category_asks"] and wrap["category_asks"][0]["category"] == "Wraps"
    fries = parse_order_request("fries", catalog, [], [])
    assert fries["category_asks"] and fries["category_asks"][0]["category"] == "Fries & Chicken"
    named = parse_order_request("classic sandwich", catalog, [], [])
    assert named["lines"] and named["lines"][0]["item_id"] == _by_name(catalog, "Classic Sandwich")["id"]
    xtreme = parse_order_request("double extreme burger", catalog, [], [])
    assert xtreme["lines"] and xtreme["lines"][0]["item_id"] == _by_name(catalog, "Double Xtreme")["id"]
    trio = parse_order_request("trio wrap", catalog, [], [])
    assert trio["lines"] and trio["lines"][0]["item_id"] == _by_name(catalog, "Trio Wrap")["id"]


def test_do_pizza_is_family_not_double_xtreme():
    from app.cart import parse_order_request, detect_family_request
    catalog = _fave_catalog()
    parsed = parse_order_request("do pizza", catalog, [], [])
    names = [next(i["name"] for i in catalog if i["id"] == line["item_id"]) for line in parsed["lines"]]
    assert "Double Xtreme" not in names
    family = detect_family_request("do pizza", catalog)
    assert family and family["family"] == "pizza"


def test_signature_pizza_do_is_category():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    parsed = parse_order_request("signature pizza do", catalog, [], [])
    assert not parsed["lines"]
    assert parsed["category_asks"] and parsed["category_asks"][0]["category"] == "Signature Pizza"


def test_pizza_fries_is_item_not_pizza_family():
    from app.cart import parse_order_request, item_tokens
    catalog = _fave_catalog() + [{
        "id": 80, "name": "Pizza Fries", "tokens": item_tokens("Pizza Fries"),
        "sizes": {"Regular": 450}, "category": "Fries & Chicken",
    }]
    parsed = parse_order_request("pizza fries", catalog, [], [])
    assert parsed["lines"] and parsed["lines"][0]["item_id"] == 80
    assert not parsed["category_asks"]


def test_tin_coke_matches_cold_drink():
    from app.cart import parse_order_request
    catalog = _fave_catalog()
    drink_id = _by_name(catalog, "Cold Drink")["id"]
    parsed = parse_order_request("tin coke", catalog, [], [])
    assert parsed["lines"] and parsed["lines"][0]["item_id"] == drink_id
    assert parsed["lines"][0]["size"] == "Tin"


def test_chat_script_not_reflected():
    body = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": "xss-customer", "message": "<script>alert(1)</script>"}).json()
    reply = body["reply"]
    assert "<script>" not in reply
    assert "menu mein nahi" in reply.lower() or "not on the menu" in reply.lower()


def test_thank_you_so_much_is_smalltalk():
    from app.cart import chat_smalltalk
    assert chat_smalltalk("THANK YOU SO MUCH") == "thanks"
    body = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": "thanks-extra-customer", "message": "THANK YOU SO MUCH"}).json()
    reply = body["reply"].lower()
    assert "menu mein nahi" not in reply and "not on the menu" not in reply
    assert "shukriya" in reply or "welcome" in reply


def test_waiting_and_thanks_are_not_menu_errors():
    key="wait-thanks-customer"
    client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"2 garlic bread"})
    client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"No / Nahi"})
    client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Parcel"})
    placed=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Confirm"})
    assert "RA-" in placed.json()["reply"]
    wait=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"waiting"})
    reply=wait.json()["reply"].lower()
    assert "menu mein nahi" not in reply and "not on the menu" not in reply
    assert "order" in reply
    thanks=client.post("/api/chat",json={"restaurant_id":1,"customer_key":key,"message":"Thanks"})
    thanks_reply=thanks.json()["reply"].lower()
    assert "shukriya" in thanks_reply or "welcome" in thanks_reply


def test_greeting_does_not_mention_order_without_asking():
    key = "greet-no-order-spoil"
    menu = client.get("/api/menu?restaurant_id=1").json()
    item = menu["items"][0]
    client.post(
        "/api/orders",
        json={
            "restaurant_id": 1,
            "customer_name": "Test",
            "customer_phone": key,
            "fulfillment": "pickup",
            "lines": [{"item_id": item["id"], "quantity": 1}],
        },
    )
    body = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Hi"}).json()
    reply = body["reply"]
    assert "RA-" not in reply
    assert "active" not in reply.lower()
    assert "menu" in reply.lower()


def test_whatsapp_confirm_sets_confirmed_after_print(monkeypatch):
    from app import main as main_mod

    monkeypatch.setattr(main_mod, "print_order_bill", lambda order, restaurant: (True, "Test Printer"))

    key = "confirm-print-status"
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "2 garlic bread"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "No / Nahi"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Parcel"})
    confirm = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Confirm"})
    assert "RA-" in confirm.json()["reply"]
    orders = client.get(f"/api/orders?restaurant_id=1").json()
    mine = [o for o in orders if o.get("customer_phone") == key or key in str(o.get("customer_phone", ""))]
    assert mine, "order not found"
    assert mine[0]["status"] == "confirmed"


def test_order_eta_question_is_status_not_menu():
    key = "order-eta-customer"
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "2 garlic bread"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "No / Nahi"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Parcel"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Confirm"})
    body = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Order ko kitna time h?"}).json()
    reply = body["reply"].lower()
    assert "menu mein nahi" not in reply and "not on the menu" not in reply
    assert "ra-" in reply
    assert "minute" in reply or "andaza" in reply or "estimate" in reply


def test_order_not_arrived_is_status_not_menu():
    key = "order-delay-customer"
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "2 garlic bread"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "No / Nahi"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Parcel"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Confirm"})
    body = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Order ni aya abhi"}).json()
    reply = body["reply"].lower()
    assert "menu mein nahi" not in reply and "not on the menu" not in reply
    assert "ra-" in reply or "order" in reply
    assert "kitchen" in reply or "confirm" in reply or "queue" in reply


def test_whatsapp_admin_requires_login():
    from app.auth import hash_code
    from app.models import Restaurant

    assert client.get("/api/admin/whatsapp/status?restaurant_id=1", headers={"X-Anon": "1"}).status_code == 401
    db = SessionLocal()
    shop = db.get(Restaurant, 1)
    shop.access_code_hash = hash_code("TEST-SHOP-CODE")
    db.commit()
    db.close()
    login = client.post("/api/auth/login", json={"code": "TEST-SHOP-CODE"})
    assert login.status_code == 200
    token = login.json()["token"]
    r = client.get(
        "/api/admin/whatsapp/status?restaurant_id=1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert "status" in body
    assert body["restaurant_id"] == 1
    assert client.get("/api/menu?restaurant_id=1", headers={"X-Anon": "1"}).status_code == 401
    assert client.get("/api/menu?restaurant_id=2").status_code == 403


def test_failed_print_says_pending(monkeypatch):
    from app import main as main_mod

    monkeypatch.setattr(main_mod, "print_order_bill", lambda order, restaurant: (False, ""))
    key = "confirm-print-failed"
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "2 garlic bread"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "No / Nahi"})
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Parcel"})
    confirm = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Confirm"})
    reply = confirm.json()["reply"].lower()
    assert "ra-" in reply
    assert "pending" in reply
    assert "confirm ho gaya" not in reply
    orders = client.get("/api/orders?restaurant_id=1").json()
    mine = [o for o in orders if key in str(o.get("customer_phone", ""))]
    assert mine and mine[0]["status"] == "pending"


def test_agent_json_parser():
    from app.agent import parse_agent_json, plan_from_dict

    raw = '{"reply": "Ji bilkul", "reply_only": true, "order_phrase": null}'
    data = parse_agent_json(raw)
    assert data
    plan = plan_from_dict(data)
    assert plan.reply_only
    assert plan.reply == "Ji bilkul"


def test_price_followup_during_poll_not_unknown():
    from app.cart import (
        try_customer_info_reply, parse_order_request, is_price_inquiry, empty_cart,
    )
    catalog = _fave_catalog()
    assert is_price_inquiry("Price bhe btao sath")
    parsed = parse_order_request("Price bhe btao sath", catalog, [], [])
    assert not parsed["unknown"]
    cart = empty_cart()
    cart["pending_poll"] = {
        "kind": "category",
        "options": ["Classic Pizza", "Signature Pizza", "Premium Pizza", "Ultimate Pizza"],
    }
    reply = try_customer_info_reply("Price bhe btao sath", cart, catalog, [], "PKR")
    assert reply
    assert "PKR" in reply
    assert "Classic Pizza" in reply
    assert "Not on the menu" not in reply


def test_messy_roman_urdu_multi_item_order():
    from app.cart import parse_order_request, item_tokens

    items = [
        {"id": 5, "name": "Chicken Thunder Zinger", "tokens": item_tokens("Chicken Thunder Zinger"), "sizes": {"Regular": 420}, "category": "Burgers"},
        {"id": 10, "name": "Crunchy Wrap", "tokens": item_tokens("Crunchy Wrap"), "sizes": {"Regular": 350}, "category": "Wraps"},
        {"id": 20, "name": "Plain Fries", "tokens": item_tokens("Plain Fries"), "sizes": {"Regular": 250, "Large": 500}, "category": "Fries"},
        {"id": 30, "name": "Cold Drink (1 Litre)", "tokens": item_tokens("Cold Drink 1 Litre"), "sizes": {}, "category": "Drinks", "price": 150},
    ]
    msg = "Ak thunder zinger burger ak crunchy wrap half plain fries or 1 liter coke"
    parsed = parse_order_request(msg, items, [], [])
    ids = {line["item_id"] for line in parsed["lines"]}
    assert ids == {5, 10, 20, 30}
    fries = next(line for line in parsed["lines"] if line["item_id"] == 20)
    assert fries["size"] == "Regular"


def test_thunder_zinger_kitny_roman_urdu_price():
    from app.cart import try_customer_info_reply, is_price_inquiry, empty_cart
    catalog = _fave_catalog()
    msg = "Thunder zinger burger kitny k ha?"
    assert is_price_inquiry(msg)
    reply = try_customer_info_reply(msg, empty_cart(), catalog, [], "PKR")
    assert reply
    assert "Thunder Zinger" in reply or "Chicken Thunder Zinger" in reply
    assert "420" in reply
    assert "menu par nahi" not in reply.lower()


def test_pizza_availability_lists_categories_with_prices():
    from app.cart import try_customer_info_reply, empty_cart
    catalog = _fave_catalog()
    reply = try_customer_info_reply("Pizza kon sa available han AP ka pas", empty_cart(), catalog, [], "PKR")
    assert reply
    assert "Classic Pizza" in reply or "Signature Pizza" in reply
    assert "PKR" in reply


def test_staff_reply_sends_on_whatsapp(monkeypatch):
    from app import main as main_mod

    sent = {}
    monkeypatch.setattr(
        main_mod,
        "gateway_send",
        lambda restaurant_id, to, message: sent.update(restaurant_id=restaurant_id, to=to, message=message),
    )
    key = "staff-reply-customer"
    client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "hi"})
    rows = client.get("/api/conversations?restaurant_id=1").json()
    convo = next(row for row in rows if row["customer_key"] == key)
    reply = client.post(
        f"/api/conversations/{convo['id']}/reply?restaurant_id=1",
        json={"message": "On the way"},
    )
    assert reply.status_code == 200
    assert sent == {"restaurant_id": 1, "to": key, "message": "On the way"}


def test_kya_hal_is_not_a_missing_dish():
    body = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": "hal-customer", "message": "Kya hal h"}).json()
    assert "menu par nahi" not in body["reply"].lower()
    assert "not on our menu" not in body["reply"].lower()


def test_agent_answers_in_its_own_words(monkeypatch):
    from app.agent import AgentPlan
    from app import main as main_mod

    monkeypatch.setattr(main_mod, "agent_mode_enabled", lambda: True)

    async def fake_turn(user_text, **kwargs):
        low = user_text.lower()
        if "price" in low:
            return AgentPlan(reply="Garlic bread 375 ka hai. Kar doon?", reply_only=True)
        if "ya kr" in low:
            return AgentPlan(reply="Theek hai, ek Garlic Bread add kar diya.", order_phrase="1 Garlic Bread")
        if "999" in low:
            return AgentPlan(reply="Garlic bread 999 ka hai.", reply_only=True)
        return AgentPlan(reply="Salam, kya chahiye?", reply_only=True)

    monkeypatch.setattr(main_mod, "run_agent_turn", fake_turn)
    key = "agent-flex-customer"
    hi = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Hi"}).json()
    assert hi["reply"] == "Salam, kya chahiye?"
    price = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "garlic bread ki price kya h"}).json()
    assert price["reply"] == "Garlic bread 375 ka hai. Kar doon?"
    assert "poll ab bhi" not in price["reply"].lower()
    follow = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Ya kr do ak"}).json()
    assert follow["reply"] == "Theek hai, ek Garlic Bread add kar diya."
    assert "menu par nahi" not in follow["reply"].lower()
    wrong = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key + "-price", "message": "garlic bread ki price 999"}).json()
    assert "375" in wrong["reply"]
    assert "999" not in wrong["reply"]


def test_ya_kr_do_orders_the_item_just_priced():
    key = "offer-accept-customer"
    price = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "garlic bread ki price kya h"})
    assert "garlic" in price.json()["reply"].lower()
    follow = client.post("/api/chat", json={"restaurant_id": 1, "customer_key": key, "message": "Ya kr do ak"})
    reply = follow.json()["reply"].lower()
    assert "menu par nahi" not in reply
    assert "garlic" in reply


def test_shop_changes_portal_passkey():
    blocked = client.patch(
        "/api/admin/restaurant?restaurant_id=1",
        json={"access_code": "SHOULD-NOT-SET"},
    )
    assert blocked.status_code == 400

    wrong = client.post(
        "/api/admin/restaurant/passkey?restaurant_id=1",
        json={"current_code": "not-the-code", "new_code": "NEW-SHOP-CODE"},
    )
    assert wrong.status_code == 400

    changed = client.post(
        "/api/admin/restaurant/passkey?restaurant_id=1",
        json={"current_code": "TEST-SHOP-CODE", "new_code": "NEW-SHOP-CODE"},
    )
    assert changed.status_code == 200

    old = client.post("/api/auth/login", json={"code": "TEST-SHOP-CODE"}, headers={"X-Anon": "1"})
    assert old.status_code == 401
    fresh = client.post("/api/auth/login", json={"code": "NEW-SHOP-CODE"}, headers={"X-Anon": "1"})
    assert fresh.status_code == 200
    assert fresh.json()["role"] == "shop"

    restored = client.post(
        "/api/admin/restaurant/passkey?restaurant_id=1",
        json={"current_code": "NEW-SHOP-CODE", "new_code": "TEST-SHOP-CODE"},
    )
    assert restored.status_code == 200


def test_shop_can_add_a_category():
    created = client.post("/api/admin/categories?restaurant_id=1", json={"name": "  Wraps  "})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["name"] == "Wraps"
    menu = client.get("/api/menu?restaurant_id=1").json()
    assert any(row["id"] == body["id"] and row["name"] == "Wraps" for row in menu["categories"])
    duplicate = client.post("/api/admin/categories?restaurant_id=1", json={"name": "wraps"})
    assert duplicate.status_code == 400
    item = client.post(
        "/api/admin/menu?restaurant_id=1",
        json={"name": "Chicken Wrap", "description": "", "price": 450, "category_id": body["id"]},
    )
    assert item.status_code == 200, item.text
    assert item.json()["category"] == "Wraps"
    client.delete(f"/api/admin/menu/{item.json()['id']}?restaurant_id=1")


def test_new_restaurant_does_not_inherit_demo_menu_photos():
    from app.models import Restaurant
    from app.photos import menu_images_for, seed_legacy_photos, sanitize_restaurant_menu_photos
    from app.auth import hash_code

    db = SessionLocal()
    try:
        shop = Restaurant(
            name="Isolated Shop",
            slug="isolated-shop-test",
            access_code_hash=hash_code("ISO-SHOP"),
            is_demo=False,
            menu_photos=[
                {"file": "menu-pizzas.jpg", "caption": "stolen demo"},
                {"file": "menu-deals.jpg", "caption": "stolen demo"},
            ],
        )
        db.add(shop)
        db.commit()
        db.refresh(shop)
        assert shop.id != 1
        seed_legacy_photos(shop)
        assert sanitize_restaurant_menu_photos(shop)
        db.commit()
        db.refresh(shop)
        assert not (shop.menu_photos or [])
        assert menu_images_for(shop, "full") == []
    finally:
        row = db.query(Restaurant).filter_by(slug="isolated-shop-test").first()
        if row:
            db.delete(row)
            db.commit()
        db.close()


def test_chat_menu_without_photos_uses_db_text_for_shop(tmp_path, monkeypatch):
    import json
    from app import gateway_credentials
    from app.models import Restaurant
    from app.auth import hash_code

    db = SessionLocal()
    try:
        shop = Restaurant(
            name="Text Menu Shop",
            slug="text-menu-shop",
            access_code_hash=hash_code("TEXT-MENU"),
            is_demo=False,
            menu_photos=[{"file": "menu-bar.jpg", "caption": "bad"}],
        )
        db.add(shop)
        db.commit()
        db.refresh(shop)
        rid = shop.id
    finally:
        db.close()

    token = "in_" + "A" * 43
    store = tmp_path / "credentials.json"
    store.write_text(json.dumps({
        "control": None, "tenants": {str(rid): {"token": token, "expires_at": 4_000_000_000}},
    }), encoding="utf-8")
    if os.name != "nt":
        store.chmod(0o600)
    monkeypatch.setenv("GATEWAY_CREDENTIALS_FILE", str(store))
    verify_directory = gateway_credentials.verify_store_directory
    monkeypatch.setattr(gateway_credentials, "verify_store_directory", lambda directory:
                        None if directory == store.parent else verify_directory(directory))
    r = client.post(
        "/api/chat",
        json={"restaurant_id": rid, "customer_key": "923001234567", "message": "menu"},
        headers={"X-Gateway-Tenant-Token": token, "X-Anon": "1"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert "images" not in body or not body.get("images")
    assert "Text Menu Shop" in body["reply"]

    db = SessionLocal()
    try:
        row = db.get(Restaurant, rid)
        if row:
            db.delete(row)
            db.commit()
    finally:
        db.close()


def test_shop_token_cannot_read_other_restaurant_menu():
    from app.models import Restaurant
    from app.auth import hash_code

    db = SessionLocal()
    try:
        other = Restaurant(
            name="Other Token Shop",
            slug="other-token-shop",
            access_code_hash=hash_code("OTHER-TOK"),
            is_demo=False,
            menu_photos=[],
        )
        db.add(other)
        db.commit()
        db.refresh(other)
        other_id = other.id
    finally:
        db.close()

    login = client.post("/api/auth/login", json={"code": "OTHER-TOK"}, headers={"X-Anon": "1"})
    assert login.status_code == 200
    token = login.json()["token"]
    blocked = client.get(
        "/api/menu?restaurant_id=1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert blocked.status_code == 403

    db = SessionLocal()
    try:
        row = db.get(Restaurant, other_id)
        if row:
            db.delete(row)
            db.commit()
    finally:
        db.close()
