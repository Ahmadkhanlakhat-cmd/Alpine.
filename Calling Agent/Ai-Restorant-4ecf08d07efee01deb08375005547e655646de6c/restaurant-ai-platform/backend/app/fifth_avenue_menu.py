import os
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

from .models import Restaurant, Category, MenuItem, Deal

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def _menu_image_dir() -> Path:
    configured = (os.getenv("MENU_IMAGE_DIR") or "").strip()
    if configured:
        return Path(configured).expanduser()
    return PROJECT_ROOT / "menu-images"


MENU_IMAGE_DIR = _menu_image_dir()

CLASSIC_SIZES = {"Small": 600, "Medium": 1050, "Large": 1450, "XL": 2100}
SIGNATURE_SIZES = {"Small": 850, "Medium": 1150, "Large": 1600, "XL": 2200}
PREMIUM_SIZES = {"Medium": 1200, "Large": 1650, "XL": 2300}
ULTIMATE_SIZES = {"Medium": 1300, "Large": 1760, "XL": 2400}
PASTA_SIZES = {"Half": 450, "Full": 800}
PASTA_PREMIUM_SIZES = {"Half": 500, "Full": 900}
FRIES_REG = {"Regular": 250, "Large": 500}
FRIES_MAYO = {"Regular": 300, "Large": 900}
FRIES_LOADED = {"Regular": 450, "Large": 900}
FRIES_PIZZA = {"Regular": 450, "Large": 800}
WINGS_OVEN = {"6 Pcs": 360, "12 Pcs": 650}
WINGS_HOT = {"6 Pcs": 400, "12 Pcs": 750}
CHICKEN_PCS = {"3 Pcs": 600, "6 Pcs": 1000, "9 Pcs": 2100}
NUGGETS = {"Regular": 250, "Large": 500}
FILLET_NUGGETS = {"Regular": 300, "Large": 600}
ICE_CREAM = {"Regular Cup": 240, "Large Cup": 320}
COLD_DRINK = {"Tin": 130, "500ml": 150, "1 Litre": 230, "1.5 Litre": 280, "2.25 Litre": 360}
WATER = {"500ml": 70, "1 Litre": 120}
BURGER_ADDONS = [{"name": "Extra Olive", "price": 50}, {"name": "Extra Mayo", "price": 50}]

CATEGORIES = [
    ("Classic Pizza", 1),
    ("Signature Pizza", 2),
    ("Premium Pizza", 3),
    ("Ultimate Pizza", 4),
    ("Pasta", 5),
    ("Burgers", 6),
    ("Sandwiches", 7),
    ("Wraps", 8),
    ("Wings & Rolls", 9),
    ("Fries & Chicken", 10),
    ("Shakes", 11),
    ("Drinks", 12),
]

ITEMS = [
    ("Classic Pizza", "Pakistani Hotpot", "Spicy Pakistani hotpot pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "The Real Tikka Pizza", "Chicken tikka pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "Fajita Sicilian Pizza", "Fajita Sicilian pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "Bonfire Pizza", "Bonfire pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "Chicken Supreme Pizza", "Chicken supreme pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "Achar Passion Pizza", "Achar passion pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "Cheese & Pepperoni Pizza", "Cheese and pepperoni pizza", CLASSIC_SIZES, []),
    ("Classic Pizza", "Cheese Max Pizza", "Extra cheese pizza", CLASSIC_SIZES, []),
    ("Signature Pizza", "Signature Special Pizza", "House signature pizza", SIGNATURE_SIZES, []),
    ("Signature Pizza", "American Pepperoni Pizza", "American pepperoni pizza", SIGNATURE_SIZES, []),
    ("Signature Pizza", "Chicken Crispy Pizza", "Crispy chicken pizza", SIGNATURE_SIZES, []),
    ("Signature Pizza", "Behari Super Kebab Pizza", "Behari kebab pizza", SIGNATURE_SIZES, []),
    ("Signature Pizza", "Peri Peri Slice", "Peri peri pizza slice", SIGNATURE_SIZES, []),
    ("Signature Pizza", "Tender Strips Pizza", "Tender strips pizza", SIGNATURE_SIZES, []),
    ("Signature Pizza", "Why Not Half & Half", "Two flavours, half and half", SIGNATURE_SIZES, []),
    ("Premium Pizza", "New York Stuff Crust Pizza", "New York stuffed crust", PREMIUM_SIZES, []),
    ("Premium Pizza", "Crown Crust Pizza", "Crown crust pizza", PREMIUM_SIZES, []),
    ("Premium Pizza", "Arabic Ranch Crust Pizza", "Arabic ranch stuffed crust", PREMIUM_SIZES, []),
    ("Premium Pizza", "Italian Cheese Crust Pizza", "Italian cheese crust", PREMIUM_SIZES, []),
    ("Premium Pizza", "Malai Creamy Melt Pizza", "Malai creamy melt", PREMIUM_SIZES, []),
    ("Premium Pizza", "Dynamite Crust Pizza", "Dynamite crust pizza", PREMIUM_SIZES, []),
    ("Ultimate Pizza", "California Stuff Crust Pizza", "California stuffed crust", ULTIMATE_SIZES, []),
    ("Ultimate Pizza", "Fiery Malai Chicken Pizza", "Fiery malai chicken", ULTIMATE_SIZES, []),
    ("Ultimate Pizza", "Kebab Twister Pizza", "Kebab twister pizza", ULTIMATE_SIZES, []),
    ("Ultimate Pizza", "Kebab Tonight Crust Pizza", "Kebab tonight stuffed crust", ULTIMATE_SIZES, []),
    ("Ultimate Pizza", "Kebab Royal Crust Pizza", "Kebab royal crust", ULTIMATE_SIZES, []),
    ("Pasta", "Classic Pasta", "Classic pasta", PASTA_SIZES, []),
    ("Pasta", "Mexican Crispy Pasta", "Mexican crispy pasta", PASTA_PREMIUM_SIZES, []),
    ("Pasta", "Chicken Kebab Pasta", "Chicken kebab pasta", PASTA_PREMIUM_SIZES, []),
    ("Burgers", "Signature Special Burger", "Signature burger", {"Regular": 550}, BURGER_ADDONS),
    ("Burgers", "Double Xtreme", "Double xtreme burger", {"Regular": 550}, BURGER_ADDONS),
    ("Burgers", "Chicken Thunder Zinger", "Thunder zinger burger", {"Regular": 420}, BURGER_ADDONS),
    ("Burgers", "Tender Chicken Burger", "Tender chicken burger", {"Regular": 350}, BURGER_ADDONS),
    ("Burgers", "Patty Burger", "Patty burger", {"Regular": 290}, BURGER_ADDONS),
    ("Burgers", "Chapli Burger", "Chapli burger", {"Regular": 290}, BURGER_ADDONS),
    ("Sandwiches", "Classic Sandwich", "Served with fries and dip", {"Regular": 700}, []),
    ("Sandwiches", "Kebab Sandwich", "Served with fries and dip", {"Regular": 750}, []),
    ("Sandwiches", "Crispy Sandwich", "Served with fries and dip", {"Regular": 750}, []),
    ("Sandwiches", "Mughlai Creamy Sandwich", "Served with fries and dip", {"Regular": 750}, []),
    ("Sandwiches", "Steak Sandwich", "Served with fries and dip", {"Regular": 800}, []),
    ("Sandwiches", "Grill Sauce Sandwich", "Served with fries and dip", {"Regular": 750}, []),
    ("Wraps", "Crispy Wrap", "Crispy wrap", {"Regular": 550}, []),
    ("Wraps", "Grilled Wrap", "Grilled wrap", {"Regular": 550}, []),
    ("Wraps", "Fillet Wrap", "Fillet wrap", {"Regular": 550}, []),
    ("Wraps", "Trio Wrap", "Trio wrap", {"Regular": 900}, []),
    ("Wraps", "Crunchy Madness", "Crunchy madness wrap", {"Regular": 550}, []),
    ("Wraps", "Tender Chicken Wrap", "Tender chicken wrap", {"Regular": 550}, []),
    ("Wraps", "Pizza Pocket", "Pizza pocket", {"Regular": 500}, []),
    ("Wraps", "Cheesy Pocket", "Cheesy pocket", {"Regular": 500}, []),
    ("Wings & Rolls", "Stuffed Chicken Roll", "4 pieces", {"4 Pcs": 450}, []),
    ("Wings & Rolls", "Stuffed Kebab Roll", "4 pieces", {"4 Pcs": 500}, []),
    ("Wings & Rolls", "Stuffed Crispy Roll", "4 pieces", {"4 Pcs": 500}, []),
    ("Wings & Rolls", "Tortilla Chicken Roll", "4 pieces", {"4 Pcs": 600}, []),
    ("Wings & Rolls", "Tortilla Crispy Roll", "4 pieces", {"4 Pcs": 650}, []),
    ("Wings & Rolls", "Oven Baked Wings", "Oven baked wings", WINGS_OVEN, []),
    ("Wings & Rolls", "Loaded Wings", "Loaded wings", WINGS_HOT, []),
    ("Wings & Rolls", "Peri Peri Hot Wings", "Peri peri hot wings", WINGS_HOT, []),
    ("Wings & Rolls", "Peri Peri Crispy Wings", "Peri peri crispy wings", WINGS_HOT, []),
    ("Fries & Chicken", "Plain Fries", "Plain fries", FRIES_REG, []),
    ("Fries & Chicken", "Masala Fries", "Masala fries", FRIES_REG, []),
    ("Fries & Chicken", "Mayo Fries", "Mayo fries", FRIES_MAYO, []),
    ("Fries & Chicken", "Loaded Fries", "Loaded fries", FRIES_LOADED, []),
    ("Fries & Chicken", "Pizza Fries", "Pizza fries", FRIES_PIZZA, []),
    ("Fries & Chicken", "Crispy Poppers", "Crispy poppers", NUGGETS, []),
    ("Fries & Chicken", "Nuggets", "Chicken nuggets", NUGGETS, []),
    ("Fries & Chicken", "Chicken Fillet Nuggets", "Fillet nuggets", FILLET_NUGGETS, []),
    ("Fries & Chicken", "Jalapeno Fried Chicken", "Served with fries and dip", CHICKEN_PCS, []),
    ("Fries & Chicken", "Pizza Fried Chicken", "Served with fries and dip", CHICKEN_PCS, []),
    ("Shakes", "Oreo Pleasure", "Oreo chocolate shake", {"Regular": 400}, []),
    ("Shakes", "Chocolate Overdoze", "Chocolate shake", {"Regular": 400}, []),
    ("Shakes", "Salted Caramel Praline Shake", "Salted caramel praline", {"Regular": 400}, []),
    ("Shakes", "Pinkie Barbie", "Strawberry pineapple shake", {"Regular": 400}, []),
    ("Shakes", "Mango Heaven", "Mango shake", {"Regular": 400}, []),
    ("Shakes", "Chocolate Brownie Shake", "Brownie shake", {"Regular": 450}, []),
    ("Shakes", "Nutella Shake", "Nutella and vanilla", {"Regular": 450}, []),
    ("Shakes", "Classic Pina Colada", "Pina colada shake", {"Regular": 450}, []),
    ("Shakes", "KitKat Shake", "KitKat shake", {"Regular": 450}, []),
    ("Shakes", "Lotus Shake", "Lotus biscuit shake", {"Regular": 500}, []),
    ("Drinks", "Cappuccino", "Hot cappuccino", {"Regular": 200}, []),
    ("Drinks", "Latte", "Hot latte", {"Regular": 200}, []),
    ("Drinks", "Cardamom Tea", "Cardamom tea", {"Regular": 150}, []),
    ("Drinks", "Karak Chai", "Karak chai", {"Regular": 150}, []),
    ("Drinks", "Vanilla Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Chocolate Chip Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Mango Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Kulfi Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Strawberry Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Pista Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Tutti Frutti Ice Cream", "2 scoops regular / 3 scoops large", ICE_CREAM, []),
    ("Drinks", "Mint Margarita", "Mint mocktail", {"Regular": 250}, []),
    ("Drinks", "Strawberry Bully", "Strawberry mocktail", {"Regular": 250}, []),
    ("Drinks", "Apple Mint", "Apple mint mocktail", {"Regular": 250}, []),
    ("Drinks", "Blue Charger", "Blue mocktail", {"Regular": 250}, []),
    ("Drinks", "Fresh Lime", "Fresh lime", {"Regular": 250}, []),
    ("Drinks", "Caramel Nut Cold Coffee", "Caramel nut cold coffee", {"Regular": 500}, []),
    ("Drinks", "Frappuccino Cold Coffee", "Frappuccino", {"Regular": 500}, []),
    ("Drinks", "Ice Cold Coffee", "Iced cold coffee", {"Regular": 500}, []),
    ("Drinks", "American Cold Coffee", "American cold coffee", {"Regular": 500}, []),
    ("Drinks", "Cold Drink", "Tin, 500ml, 1L, 1.5L, 2.25L", COLD_DRINK, []),
    ("Drinks", "Water", "Bottled water", WATER, []),
]

DEALS = [
    ("One & Only", "1 Classic Large Pizza, 1 Premium Large Pizza, 1 dip, 1 Litre drink", 2000),
    ("Double The Fun", "1 Ultimate Large Pizza, 1 Premium Large Pizza, 2 dips, 1.5 Litre drink", 3400),
    ("Three O' Treat", "3 Classic Large Pizzas, 1 Pasta, 2 dips, 2.25 Litre drink", 4300),
    ("Two Time Fun", "2 Classic Large Pizzas, 1 Premium Large Pizza, 1 dip, 1.5 Litre drink", 2900),
    ("Fix For Five", "1 Classic Large Pizza, 1 Pasta, 1 dip, 1.5 Litre drink", 2250),
    ("The Game Changer", "1 Premium XL Pizza, 6 half wings, 2 dips, 1.5 Litre drink", 3350),
    ("Two Is Better Than 1", "1 Signature Large Pizza, 2 Tender Chicken, 1 dip, 1.5 Litre drink", 3250),
    ("The Show Stopper", "1 Classic Medium Pizza, 1 Classic Half Pasta, 6 oven baked wings, 1 dip, 1 Litre drink", 2150),
    ("Final Showdown", "1 Classic Large Pizza, 1 Classic Full Pasta, 1 dip, 1.5 Litre drink", 2450),
    ("Student Deal 1", "1 Classic Small Pizza, 1 Classic Half Pasta, 500ml drink", 1000),
    ("Student Deal 2", "1 Classic Small Pizza, 2 Thunder Zinger Burgers, 500ml drink", 1350),
    ("Classic Platter", "4 stuffed rolls, 6 oven baked wings, dip, fries", 1000),
    ("Premium Platter", "4 tortilla rolls, 6 hot wings, dip, fries", 1050),
    ("The Hunger Box 1", "1 Classic Small Pizza, 3 hot wings, 1 Tender Chicken, 500ml drink", 1200),
    ("The Hunger Box 2", "2 Thunder Zinger Burgers, 3 hot wings, 4 dips, 500ml drink", 1600),
    ("Crazy Value Deal", "2 Thunder Zinger Burgers, 1 Signature XL Pizza, 1 Litre drink", 1550),
    ("Birthday Special", "Party value deal", 4500),
    ("Burger O'Clock", "4 Thunder Zinger Burgers, 1 Litre drink", 1650),
]


def menu_image_payload(kind: str = "full") -> list[dict]:
    pages = [
        ("menu-pizzas.jpg", "Fifth Avenue - pizzas, pasta, burgers, wraps"),
        ("menu-deals.jpg", "Fifth Avenue - deals, fries, platters, drinks"),
        ("menu-bar.jpg", "Fifth Avenue - shakes, coffee, ice cream, mocktails"),
    ]
    if kind == "deals":
        pages = [pages[1]]
    elif kind == "bar":
        pages = [pages[2]]
    elif kind == "pizzas":
        pages = [pages[0]]
    out = []
    for name, caption in pages:
        path = MENU_IMAGE_DIR / name
        if path.exists():
            out.append({"path": str(path), "caption": caption})
    return out


def _base_price(sizes: dict) -> Decimal:
    return Decimal(str(min(sizes.values()) if sizes else 0))


def apply_fifth_avenue_menu(db, restaurant_id: int = 1) -> dict:
    restaurant = db.get(Restaurant, restaurant_id)
    if not restaurant:
        raise ValueError(f"Restaurant {restaurant_id} not found")

    restaurant.name = "Fifth Avenue Pizza Co"
    restaurant.phone = "03041166717 / 03330066717"
    restaurant.address = "Near Commerce College, Railway Line Road, Faisal Town, Vehari"
    restaurant.delivery_fee = Decimal("0.00")

    cats = {}
    for name, sort_order in CATEGORIES:
        row = db.query(Category).filter_by(restaurant_id=restaurant.id, name=name).first()
        if not row:
            row = Category(restaurant_id=restaurant.id, name=name, sort_order=sort_order)
            db.add(row)
            db.flush()
        else:
            row.sort_order = sort_order
        cats[name] = row

    wanted_names = {name for _cat, name, _desc, _sizes, _addons in ITEMS}
    for item in db.query(MenuItem).filter_by(restaurant_id=restaurant.id).all():
        if item.name not in wanted_names:
            item.available = False

    for category_name, name, description, sizes, addons in ITEMS:
        row = db.query(MenuItem).filter_by(restaurant_id=restaurant.id, name=name).first()
        if not row:
            row = MenuItem(restaurant_id=restaurant.id, name=name)
            db.add(row)
        row.category_id = cats[category_name].id
        row.description = description
        row.price = _base_price(sizes)
        row.sizes = sizes
        row.addons = addons
        row.available = True

    wanted_deals = {name for name, _desc, _price in DEALS}
    for deal in db.query(Deal).filter_by(restaurant_id=restaurant.id).all():
        if deal.name not in wanted_deals:
            deal.available = False

    for name, description, price in DEALS:
        row = db.query(Deal).filter_by(restaurant_id=restaurant.id, name=name).first()
        if not row:
            row = Deal(restaurant_id=restaurant.id, name=name)
            db.add(row)
        row.description = description
        row.price = Decimal(str(price))
        row.items_snapshot = [{"name": description, "quantity": 1}]
        row.available = True

    db.commit()
    return {
        "restaurant": restaurant.name,
        "items": len(ITEMS),
        "deals": len(DEALS),
        "images": [p.name for p in MENU_IMAGE_DIR.glob("*.jpg")] if MENU_IMAGE_DIR.exists() else [],
    }


if __name__ == "__main__":
    from .db import SessionLocal

    db = SessionLocal()
    try:
        result = apply_fifth_avenue_menu(db, 1)
        print(f"Menu ready: {result}")
    finally:
        db.close()
