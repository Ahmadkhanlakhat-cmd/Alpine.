from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def ensure_schema():
    """Add prototype columns to an already-created database without Alembic."""
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    with engine.begin() as conn:
        if "restaurants" in tables:
            cols = {c["name"] for c in insp.get_columns("restaurants")}
            if "delivery_fee" not in cols:
                conn.execute(text("ALTER TABLE restaurants ADD COLUMN delivery_fee NUMERIC(12, 2) DEFAULT 250"))
            if "access_code_hash" not in cols:
                conn.execute(text("ALTER TABLE restaurants ADD COLUMN access_code_hash VARCHAR(64) DEFAULT ''"))
            if "menu_photos" not in cols:
                conn.execute(text("ALTER TABLE restaurants ADD COLUMN menu_photos JSON"))
            if "whatsapp_status" not in cols:
                conn.execute(text("ALTER TABLE restaurants ADD COLUMN whatsapp_status VARCHAR(32) DEFAULT 'disconnected'"))
            if "whatsapp_phone" not in cols:
                conn.execute(text("ALTER TABLE restaurants ADD COLUMN whatsapp_phone VARCHAR(40) DEFAULT ''"))
            if "whatsapp_jid" not in cols:
                conn.execute(text("ALTER TABLE restaurants ADD COLUMN whatsapp_jid VARCHAR(120) DEFAULT ''"))
        if "conversations" in tables:
            cols = {c["name"] for c in insp.get_columns("conversations")}
            if "cart" not in cols:
                conn.execute(text("ALTER TABLE conversations ADD COLUMN cart JSON"))
        if "orders" in tables:
            cols = {c["name"] for c in insp.get_columns("orders")}
            if "whatsapp_key" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN whatsapp_key VARCHAR(120) DEFAULT ''"))
            if "source" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN source VARCHAR(20) DEFAULT 'whatsapp'"))
            if "idempotency_key" not in cols:
                conn.execute(text("ALTER TABLE orders ADD COLUMN idempotency_key VARCHAR(120)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_orders_idempotency_key ON orders (idempotency_key)"))
