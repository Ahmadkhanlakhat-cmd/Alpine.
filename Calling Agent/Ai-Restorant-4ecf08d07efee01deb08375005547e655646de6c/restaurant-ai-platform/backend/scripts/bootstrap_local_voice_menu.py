"""Seed the included Fifth Avenue catalog into a brand-new local SQLite DB only."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings


def bootstrap() -> None:
    if not settings.database_url.startswith("sqlite:"):
        print("The configured database is not SQLite; leaving its restaurant data untouched.")
        return

    from app.db import Base, SessionLocal, engine, ensure_schema
    from app.fifth_avenue_menu import apply_fifth_avenue_menu
    from app.models import Restaurant
    from app.seed import seed

    Base.metadata.create_all(bind=engine)
    ensure_schema()

    db = SessionLocal()
    try:
        existing = db.query(Restaurant).order_by(Restaurant.id).first()
    finally:
        db.close()
    if existing:
        print("Local database already has a restaurant; keeping its menu unchanged.")
        return

    seed()
    db = SessionLocal()
    try:
        restaurant = db.query(Restaurant).filter_by(slug="demo-pizza").first()
        if restaurant is None:
            raise RuntimeError("The local seed did not create its initial restaurant.")
        result = apply_fifth_avenue_menu(db, restaurant.id)
        print(f"Prepared fresh local demo catalog: {result['restaurant']} ({result['items']} items, {result['deals']} deals).")
    finally:
        db.close()


if __name__ == "__main__":
    bootstrap()
