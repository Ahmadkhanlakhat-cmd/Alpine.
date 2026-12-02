"""Run this module on its own, with no inherited DATABASE_URL."""

import json
import os
import sys
from unittest.mock import Mock

import pytest

CONTROL_TOKEN = "ctl_" + "C" * 43
TENANT_TOKENS = {rid: "in_" + letter * 43 for rid, letter in [(1, "A"), (2, "B"), (99, "Z")]}


def gateway_headers(rid):
    return {"X-Gateway-Tenant-Token": TENANT_TOKENS[rid]}


def fixture_gateway_store(path):
    def entry(token):
        return {"token": token, "expires_at": 4_000_000_000}

    path.write_text(json.dumps({
        "control": entry(CONTROL_TOKEN),
        "tenants": {str(rid): entry(token) for rid, token in TENANT_TOKENS.items()},
    }), encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)


@pytest.fixture(scope="module")
def isolated_app(tmp_path_factory):
    if "DATABASE_URL" in os.environ:
        pytest.fail("Unset the inherited DATABASE_URL before running this module")
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        pytest.fail("Run this module alone before any application imports")

    import dotenv
    from fastapi.testclient import TestClient

    root = tmp_path_factory.mktemp("tenant-security")
    database_url = f"sqlite:///{(root / 'tenant-security.db').as_posix()}"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", database_url)
        patch.setenv("AUTH_SECRET", "fixture-only-auth-key")
        store_path = root / "credentials.json"
        fixture_gateway_store(store_path)
        patch.setenv("GATEWAY_CREDENTIALS_FILE", str(store_path))
        patch.setenv("SUPER_ACCESS_CODE", "fixture-only-super-code")
        for name in ("GROQ_API_KEY", "GEMINI_API_KEY", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET"):
            patch.delenv(name, raising=False)
        patch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)

        from app import config, gateway_credentials

        verify_credentials = gateway_credentials.verify_store_directory
        patch.setattr(gateway_credentials, "verify_store_directory", lambda directory:
                      None if directory.is_relative_to(root.parent) else verify_credentials(directory))

        assert config.settings.database_url == database_url
        from app import main, photos
        from app.db import engine

        media_root = root / "media"
        patch.setattr(photos, "MENU_IMAGE_DIR", media_root)
        for function in (
            "gateway_send", "gateway_status", "gateway_connect", "gateway_resume",
            "gateway_reset", "gateway_disconnect", "gateway_retire", "await_order_print",
            "print_order_bill", "run_agent_turn", "menu_aware_chat",
        ):
            patch.setattr(main, function, Mock(name=function))

        # Avoid application startup, which bootstraps demo media and syncs gateway status.
        client = TestClient(main.app)
        try:
            yield client, main, media_root
        finally:
            client.close()
            engine.dispose()


@pytest.fixture
def shop_data(isolated_app):
    from app.auth import hash_code, make_token
    from app.db import Base, SessionLocal
    from app.models import Category, Conversation, Deal, MenuItem, Order, Restaurant

    client, main, media = isolated_app
    with SessionLocal.begin() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        for rid in (1, 2):
            db.add(Restaurant(
                id=rid, name=f"Shop {rid}", slug=f"shop-{rid}",
                access_code_hash=hash_code("fixture-current"),
                menu_photos=[{"file": "menu.png", "caption": f"Photo {rid}"}],
            ))
            db.add(Category(id=rid, restaurant_id=rid, name=f"Category {rid}"))
            db.add(MenuItem(id=rid, restaurant_id=rid, category_id=rid, name=f"Item {rid}", price=rid))
            db.add(Deal(id=rid, restaurant_id=rid, name=f"Deal {rid}", price=rid))
            db.add(Order(id=rid, restaurant_id=rid, order_number=f"TEST-{rid}", total=rid))
            db.add(Conversation(
                id=rid, restaurant_id=rid, customer_key="fixture-customer",
                messages=[{"role": "user", "content": f"Shop {rid} message"}],
            ))
            directory = media / str(rid)
            directory.mkdir(parents=True, exist_ok=True)
            for file in directory.iterdir():
                file.unlink()
            (directory / "menu.png").write_bytes(f"shop {rid} fixture".encode())

    for value in vars(main).values():
        if isinstance(value, Mock):
            value.reset_mock()
    return client, main, media, make_token


ROUTES = [
    ("GET", "/api/admin/photos", {}),
    ("POST", "/api/admin/photos", {"files": {"file": ("upload.png", b"fixture")}}),
    ("PATCH", "/api/admin/photos/menu.png", {"json": {"caption": "Renamed"}}),
    ("DELETE", "/api/admin/photos/menu.png", {}),
    ("PATCH", "/api/admin/restaurant", {"json": {"name": "Updated"}}),
    ("POST", "/api/admin/restaurant/passkey", {
        "json": {"current_code": "fixture-current", "new_code": "fixture-new"},
    }),
    ("GET", "/api/menu", {}),
    ("GET", "/api/orders", {}),
    ("PATCH", "/api/orders/{id}/status", {"json": {"status": "confirmed"}}),
    ("GET", "/api/conversations", {}),
    ("POST", "/api/conversations/{id}/reply", {"json": {"message": "Staff reply"}}),
    ("PATCH", "/api/conversations/{id}/handoff", {"json": {"handoff": True}}),
    ("GET", "/api/reports/summary", {}),
]


def snapshot(media, restaurant_id):
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Category, Conversation, Deal, MenuItem, Order, Restaurant

    rows = {}
    with SessionLocal() as db:
        for model in (Restaurant, Category, Conversation, Deal, MenuItem, Order):
            table = model.__table__
            tenant_column = table.c.id if model is Restaurant else table.c.restaurant_id
            query = select(table).where(tenant_column == restaurant_id).order_by(table.c.id)
            rows[table.name] = db.execute(query).all()
    files = {
        path.relative_to(media): path.read_bytes()
        for path in (media / str(restaurant_id)).rglob("*") if path.is_file()
    }
    return rows, files


def headers(make_token, role="shop", tenant=2):
    return {"Authorization": f"Bearer {make_token(role, tenant)}"}


def assert_no_external_calls(main):
    for value in vars(main).values():
        if isinstance(value, Mock):
            value.assert_not_called()


@pytest.mark.parametrize(("method", "path", "options"), ROUTES)
@pytest.mark.parametrize("target", ["omitted", "matching", "foreign", "super-omitted"])
def test_restaurant_scope(shop_data, method, path, options, target):
    client, main, media, make_token = shop_data
    before_one = snapshot(media, 1)
    before_two = snapshot(media, 2)
    request_headers = headers(make_token)
    params = {}
    resource_id = 2
    if target == "matching":
        params["restaurant_id"] = 2
    elif target == "foreign":
        params["restaurant_id"] = 1
        resource_id = 1
    elif target == "super-omitted":
        request_headers = headers(make_token, "super", None)

    response = client.request(
        method, path.format(id=resource_id), headers=request_headers, params=params, **options,
    )
    assert snapshot(media, 1) == before_one
    if target in {"foreign", "super-omitted"}:
        assert response.status_code == (403 if target == "foreign" else 422)
        assert snapshot(media, 2) == before_two
        assert_no_external_calls(main)
        return

    assert response.status_code == 200, response.text
    result = response.json()
    if method == "GET":
        assert snapshot(media, 2) == before_two
        if path == "/api/admin/photos":
            assert result["photos"][0]["caption"] == "Photo 2"
        elif path == "/api/menu":
            assert result["restaurant"]["id"] == 2
            assert [item["id"] for item in result["items"]] == [2]
            assert [deal["id"] for deal in result["deals"]] == [2]
            assert [category["id"] for category in result["categories"]] == [2]
        elif path in {"/api/orders", "/api/conversations"}:
            assert [row["id"] for row in result] == [2]
        else:
            assert result["orders"] == 1
            assert result["gross_order_value"] == "2.00"
    else:
        assert snapshot(media, 2) != before_two

    if "/api/conversations/" in path:
        main.gateway_send.assert_called_once()
        assert main.gateway_send.call_args.args[:2] == (2, "fixture-customer")
    else:
        assert_no_external_calls(main)
    main.await_order_print.assert_not_called()
    main.print_order_bill.assert_not_called()


@pytest.mark.parametrize(("method", "path", "options"), [
    entry for entry in ROUTES if "{id}" in entry[1]
])
@pytest.mark.parametrize("explicit", [False, True])
def test_foreign_order_and_conversation_ids(shop_data, method, path, options, explicit):
    client, main, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]
    response = client.request(
        method, path.format(id=1), headers=headers(make_token),
        params={"restaurant_id": 2} if explicit else {}, **options,
    )
    assert response.status_code == 404
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    assert_no_external_calls(main)


def test_explicit_super_admin_target_and_shop_passkey_restriction(shop_data):
    client, main, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]
    super_headers = headers(make_token, "super", None)
    params = {"restaurant_id": 2}
    response = client.get("/api/menu", params=params, headers=super_headers)
    assert response.status_code == 200
    assert response.json()["restaurant"]["id"] == 2
    response = client.patch(
        "/api/admin/restaurant", params=params, headers=headers(make_token),
        json={"name": "Rejected change", "access_code": "fixture-new"},
    )
    assert response.status_code == 400
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    response = client.patch(
        "/api/admin/restaurant", params=params, headers=super_headers,
        json={"access_code": "fixture-new"},
    )
    assert response.status_code == 200
    assert snapshot(media, 1) == before[0]
    assert snapshot(media, 2) != before[1]
    assert_no_external_calls(main)


@pytest.mark.parametrize(("role", "tenant"), [
    ("gateway", None), ("unknown", 2), ("shop", None), ("shop", -1), ("super", 2),
])
def test_invalid_principals(shop_data, role, tenant):
    client, main, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]
    response = client.get(
        "/api/menu", params={"restaurant_id": 2}, headers=headers(make_token, role, tenant),
    )
    assert response.status_code == 401
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    assert_no_external_calls(main)
