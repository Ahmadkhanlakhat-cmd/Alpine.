from decimal import Decimal
from .db import Base, engine, SessionLocal
from .models import Restaurant, Category, MenuItem, Order

def seed():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        restaurant = db.query(Restaurant).filter_by(slug="demo-pizza").first()
        if not restaurant:
            restaurant = Restaurant(name="Demo Pizza Kitchen", slug="demo-pizza", currency="PKR", phone="+92 300 0000000", address="Demo address, Pakistan", is_demo=True)
            db.add(restaurant); db.flush()
            pizza = Category(restaurant_id=restaurant.id, name="Pizza", sort_order=1)
            sides = Category(restaurant_id=restaurant.id, name="Sides & Drinks", sort_order=2)
            db.add_all([pizza, sides]); db.flush()
            db.add_all([
                MenuItem(restaurant_id=restaurant.id, category_id=pizza.id, name="Margherita Pizza", description="Classic cheese and tomato", price=Decimal("850.00"), sizes={"Small": 850, "Medium": 1250, "Large": 1750}, addons=[{"name":"Extra cheese","price":180},{"name":"Olives","price":100}], available=True),
                MenuItem(restaurant_id=restaurant.id, category_id=pizza.id, name="Chicken Tikka Pizza", description="Chicken tikka, cheese and sauce", price=Decimal("1050.00"), sizes={"Small": 1050, "Medium": 1500, "Large": 2050}, addons=[{"name":"Extra cheese","price":180},{"name":"Olives","price":100}], available=True),
                MenuItem(restaurant_id=restaurant.id, category_id=sides.id, name="Soft Drink", description="Chilled soft drink", price=Decimal("150.00"), sizes={}, addons=[], available=True),
                MenuItem(restaurant_id=restaurant.id, category_id=sides.id, name="Garlic Bread", description="Toasted garlic bread", price=Decimal("350.00"), sizes={}, addons=[], available=True),
            ])
            db.commit()
        print(f"Demo data ready. Restaurant ID: {restaurant.id} ({restaurant.name})")
    finally: db.close()
if __name__ == "__main__": seed()
