"""Run alone with no inherited DATABASE_URL."""

import json
from types import SimpleNamespace

import pytest

from test_tenant_security_phase1 import headers, isolated_app, shop_data, snapshot


DIAGNOSTIC = "fixture-private-path other-tenant-99 fixture-session-key"
STATUS = {"status": "connected", "qr_data_url": "fixture-pairing-data", "phone": "fixture-number",
          "whatsapp_jid": "fixture-session-id", "post_scan": True}
FAILURE_ROUTES = [
    ("GET", "status", "status"),
    ("POST", "resume", "resume"),
    ("POST", "connect", "connect"),
    ("POST", "reset", "reset"),
    ("POST", "disconnect", "disconnect"),
]


@pytest.fixture
def gateway_stub(shop_data, monkeypatch):
    import httpx

    from app import gateway_client

    _, main, _, _ = shop_data
    real_client = httpx.Client
    monkeypatch.setattr(
        gateway_client, "settings",
        SimpleNamespace(gateway_url="http://127.0.0.1:8001"),
    )
    for operation in ("status", "resume", "connect", "reset", "disconnect"):
        name = f"gateway_{operation}"
        monkeypatch.setattr(main, name, getattr(gateway_client, name))

    def install(respond):
        transport = httpx.MockTransport(respond)
        monkeypatch.setattr(
            httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs),
        )

    return install


def nested_gateway_response():
    import httpx

    depth = 20_000
    payload = json.dumps({**STATUS, "error": DIAGNOSTIC})
    return httpx.Response(200, text="[" * depth + payload + "]" * depth)


def test_decoder_classifies_nested_json(gateway_stub):
    from app.gateway_client import GatewayError, gateway_status

    response = nested_gateway_response()
    with pytest.raises(RecursionError):
        response.json()

    gateway_stub(lambda request: response)
    with pytest.raises(GatewayError) as error:
        gateway_status(2)
    assert error.value.args == ("invalid_json",)
    assert error.value.__suppress_context__


def test_status_returns_generic_error_for_nested_json(shop_data, gateway_stub):
    client, _, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]
    gateway_stub(lambda request: nested_gateway_response())

    response = client.get("/api/admin/whatsapp/status", headers=headers(make_token))

    assert response.status_code == 502
    assert response.json() == {"detail": "WhatsApp gateway returned an invalid response"}
    assert [snapshot(media, rid) for rid in (1, 2)] == before


def upstream_failure(request, failure):
    import httpx

    if failure == "transport":
        raise httpx.ConnectError(DIAGNOSTIC, request=request)
    if failure == "invalid-json":
        return httpx.Response(200, text=DIAGNOSTIC)
    if failure == "http":
        return httpx.Response(401, json={"error": DIAGNOSTIC, **STATUS})
    if failure == "shape":
        return httpx.Response(200, json=[{"error": DIAGNOSTIC, **STATUS}])
    if failure == "field-type":
        return httpx.Response(200, json={**STATUS, "restaurant_id": 2, "error": [DIAGNOSTIC]})
    return httpx.Response(200, json={**STATUS, "restaurant_id": 2, "ok": False, "error": DIAGNOSTIC})


@pytest.mark.parametrize(("method", "action", "gateway_path"), FAILURE_ROUTES)
@pytest.mark.parametrize(("failure", "code"), [
    ("transport", 503), ("invalid-json", 502), ("http", 502), ("shape", 502),
    ("field-type", 502), ("upstream-failure", 502),
])
def test_routes_sanitize_gateway_failures(shop_data, gateway_stub, method, action, gateway_path, failure, code):
    client, _, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]
    attempted = []

    def respond(request):
        attempted.append(request.url.path)
        return upstream_failure(request, failure)

    gateway_stub(respond)
    response = client.request(
        method, f"/api/admin/whatsapp/{action}", headers=headers(make_token),
        params={"force": "true"} if action == "connect" else {},
    )
    assert response.status_code == code
    assert response.json() == {"detail": (
        "WhatsApp gateway unavailable" if code == 503 else "WhatsApp gateway returned an invalid response"
    )}
    assert attempted == [f"/{gateway_path}"]
    assert [snapshot(media, rid) for rid in (1, 2)] == before


@pytest.mark.parametrize(("method", "action", "_gateway_path"), FAILURE_ROUTES)
def test_valid_tenant_warning_has_safe_fields(shop_data, gateway_stub, method, action, _gateway_path):
    import httpx

    client, _, media, make_token = shop_data
    before = snapshot(media, 1)
    gateway_stub(lambda request: httpx.Response(
        200, json={**STATUS, "restaurant_id": 2, "ok": True, "error": DIAGNOSTIC},
    ))
    response = client.request(
        method, f"/api/admin/whatsapp/{action}", headers=headers(make_token),
        params={"force": "true"} if action == "connect" else {},
    )
    assert response.status_code == 200
    expected = {
        "restaurant_id": 2, "status": "connected", "phone": "",
        "error": "WhatsApp gateway reported a session issue",
    }
    if action != "disconnect":
        expected["qr_data_url"] = ""
    if action == "status":
        expected.update(whatsapp_jid="", post_scan=False)
    assert response.json() == expected
    assert snapshot(media, 1) == before


@pytest.mark.parametrize(("invalid_response", "diagnostic_code"), [
    ("invalid-json", "invalid_json"), ("missing-id", "tenant_mismatch"), ("foreign-id", "tenant_mismatch"),
    ("nested-json", "invalid_json"),
])
def test_startup_skips_invalid_middle_tenant(shop_data, gateway_stub, caplog, invalid_response, diagnostic_code):
    import httpx

    from app.db import SessionLocal
    from app.models import Restaurant

    _, main, media, _ = shop_data
    with SessionLocal.begin() as db:
        db.add(Restaurant(id=3, name="Shop 3", slug="shop-3", menu_photos=[]))
    before = snapshot(media, 2)
    fetched = []

    def respond(request):
        rid = int(request.url.params["restaurant_id"])
        fetched.append(rid)
        payload = {**STATUS, "restaurant_id": rid}
        if rid == 2:
            if invalid_response == "nested-json":
                return nested_gateway_response()
            payload["error"] = DIAGNOSTIC
            if invalid_response == "invalid-json":
                return httpx.Response(200, text=f"{payload} invalid JSON")
            if invalid_response == "missing-id":
                del payload["restaurant_id"]
            else:
                payload["restaurant_id"] = 1
        return httpx.Response(200, json=payload)

    gateway_stub(respond)
    with SessionLocal() as db:
        main.refresh_whatsapp_sessions_from_gateway(db)
    assert fetched == [1, 2, 3]
    assert snapshot(media, 2) == before
    for rid in (1, 3):
        row = snapshot(media, rid)[0]["restaurants"][0]
        assert row.whatsapp_status == "connected"
        assert row.whatsapp_jid == STATUS["whatsapp_jid"]
    assert caplog.messages == [f"WhatsApp session refresh skipped for restaurant 2 ({diagnostic_code})"]


def test_startup_does_not_swallow_database_commit_failure(shop_data, gateway_stub, monkeypatch):
    import httpx

    from app.db import SessionLocal

    _, main, _, _ = shop_data
    gateway_stub(lambda request: httpx.Response(
        200, json={**STATUS, "restaurant_id": int(request.url.params["restaurant_id"])},
    ))

    def fail_commit():
        raise RuntimeError("fixture database commit failure")

    with SessionLocal() as db:
        monkeypatch.setattr(db, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="fixture database commit failure"):
            main.refresh_whatsapp_sessions_from_gateway(db)
