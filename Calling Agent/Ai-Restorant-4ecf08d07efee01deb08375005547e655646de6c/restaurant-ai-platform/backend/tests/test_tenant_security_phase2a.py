"""Run alone with no inherited DATABASE_URL."""

import hashlib
import hmac
from unittest.mock import ANY

import pytest

from test_tenant_security_phase1 import (
    assert_no_external_calls, gateway_headers, headers, isolated_app, shop_data, snapshot,
)


WHATSAPP = [
    ("GET", "status", "gateway_status"),
    ("POST", "resume", "gateway_resume"),
    ("POST", "connect", "gateway_resume"),
    ("POST", "reset", "gateway_reset"),
    ("POST", "disconnect", "gateway_disconnect"),
]
GATEWAY_HEADERS = gateway_headers(2)


def state(media):
    return [snapshot(media, rid) for rid in (1, 2)]


def gateway_result(rid):
    return {
        "restaurant_id": rid, "status": "linked", "qr_data_url": "fixture-qr",
        "phone": "fixture-phone", "whatsapp_jid": "fixture-jid",
    }


@pytest.mark.parametrize(("role", "rid", "age", "status"), [
    ("shop", 1, 0, 200), ("shop", 2, -60, 200), ("super", 0, 0, 200),
    ("shop", 2, 14 * 86400, 200), ("shop", 2, 14 * 86400 + 1, 401),
    ("shop", 2, -61, 401), ("shop", 0, 0, 401), ("shop", -1, 0, 401),
    ("shop", "invalid", 0, 401), ("super", 2, 0, 401),
    ("gateway", 0, 0, 401), ("unknown", 2, 0, 401),
])
def test_signed_dashboard_claims(shop_data, monkeypatch, role, rid, age, status):
    from app import auth

    client, main, media, _ = shop_data
    monkeypatch.setattr(auth, "time", type("Clock", (), {"time": staticmethod(lambda: 2_000_000)}))
    before = state(media)
    payload = f"{role}:{rid}:{2_000_000 - age}"
    signature = hmac.new(auth.settings.auth_secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {payload}:{signature}"})
    assert response.status_code == status
    if status == 200:
        result = response.json()
        assert result["role"] == role
        assert (result["restaurant"]["id"] if result["restaurant"] else 0) == rid
    assert state(media) == before
    assert_no_external_calls(main)


@pytest.mark.parametrize("non_ascii", [False, True])
def test_invalid_dashboard_signature(shop_data, non_ascii):
    client, main, media, make_token = shop_data
    before = state(media)
    auth_headers = headers(make_token)
    token = auth_headers["Authorization"]
    if non_ascii:
        auth_headers = {b"Authorization": token[:-1].encode() + b"\xe9"}
    else:
        auth_headers["Authorization"] = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert client.get("/api/auth/me", headers=auth_headers).status_code == 401
    assert state(media) == before
    assert_no_external_calls(main)


@pytest.mark.parametrize(("method", "action", "operation"), WHATSAPP)
@pytest.mark.parametrize("rid", [1, 2])
@pytest.mark.parametrize("selection", ["omitted", "matching", "foreign"])
def test_whatsapp_shop_targets(shop_data, method, action, operation, rid, selection):
    client, main, media, make_token = shop_data
    before = state(media)
    call = getattr(main, operation)
    call.return_value = gateway_result(rid)
    params = {} if selection == "omitted" else {"restaurant_id": rid if selection == "matching" else 3 - rid}
    response = client.request(
        method, f"/api/admin/whatsapp/{action}", headers=headers(make_token, tenant=rid), params=params,
    )
    if selection == "foreign":
        assert response.status_code == 403
        assert state(media) == before
        assert_no_external_calls(main)
        return

    assert response.status_code == 200, response.text
    assert response.json()["restaurant_id"] == rid
    if action in {"status", "resume", "connect"}:
        assert response.json()["qr_data_url"] == "fixture-qr"
    call.assert_called_once_with(rid)
    assert snapshot(media, 3 - rid) == before[2 - rid]
    if action == "status":
        assert state(media) == before
    else:
        assert snapshot(media, rid)[0]["restaurants"][0].whatsapp_jid == "fixture-jid"


@pytest.mark.parametrize(("method", "action", "operation"), WHATSAPP)
@pytest.mark.parametrize("target", [None, 2])
def test_whatsapp_super_permissions(shop_data, method, action, operation, target):
    client, main, media, make_token = shop_data
    before = state(media)
    call = getattr(main, operation)
    call.return_value = gateway_result(2)
    response = client.request(
        method, f"/api/admin/whatsapp/{action}", headers=headers(make_token, "super", None),
        params={} if target is None else {"restaurant_id": target},
    )
    if action == "status" and target is not None:
        assert response.status_code == 200
        assert response.json()["restaurant_id"] == target
        assert response.json()["qr_data_url"] == ""
        assert state(media) == before
        call.assert_called_once_with(target)
    else:
        assert response.status_code == (422 if action == "status" else 403)
        assert state(media) == before
        assert_no_external_calls(main)


def test_forced_connect(shop_data):
    client, main, media, make_token = shop_data
    before = snapshot(media, 1)
    main.gateway_connect.return_value = gateway_result(2)
    response = client.post("/api/admin/whatsapp/connect", params={"force": "true"}, headers=headers(make_token))
    assert response.status_code == 200
    assert response.json()["qr_data_url"] == "fixture-qr"
    main.gateway_connect.assert_called_once_with(2, force=True)
    main.gateway_resume.assert_not_called()
    assert snapshot(media, 1) == before


@pytest.mark.parametrize(("method", "action", "operation"), WHATSAPP)
@pytest.mark.parametrize("response_id", [None, 1, "2", True])
def test_bad_gateway_response_never_persists_or_leaks(shop_data, method, action, operation, response_id):
    client, main, media, make_token = shop_data
    before = state(media)
    result = gateway_result(response_id)
    if response_id is None:
        del result["restaurant_id"]
    call = getattr(main, operation)
    call.return_value = result
    response = client.request(method, f"/api/admin/whatsapp/{action}", headers=headers(make_token))
    assert response.status_code == 502
    assert response.json() == {"detail": "WhatsApp gateway returned an invalid restaurant ID"}
    assert state(media) == before
    call.assert_called_once_with(2)


@pytest.mark.parametrize("bad_result", [{"status": "linked"}, {"restaurant_id": 2, "status": "linked"}])
def test_startup_sync_skips_bad_result_and_keeps_matching_result(shop_data, bad_result):
    from app.db import SessionLocal

    _, main, media, _ = shop_data
    before = snapshot(media, 1)
    main.gateway_status.side_effect = lambda rid: bad_result if rid == 1 else gateway_result(rid)
    try:
        with SessionLocal() as db:
            main.refresh_whatsapp_sessions_from_gateway(db)
    finally:
        main.gateway_status.side_effect = None
    assert snapshot(media, 1) == before
    assert snapshot(media, 2)[0]["restaurants"][0].whatsapp_jid == "fixture-jid"
    assert {call.args for call in main.gateway_status.call_args_list} == {(1,), (2,)}


def body_for(path, rid):
    if path == "/api/orders":
        return {"lines": [{"item_id": rid, "quantity": 1}]}
    return {"message": "hello", "customer_key": "fixture-customer"}


@pytest.mark.parametrize("path", ["/api/orders", "/api/chat"])
@pytest.mark.parametrize(("role", "rid", "requested", "status"), [
    ("shop", 1, None, 200), ("shop", 1, 1, 200), ("shop", 1, 2, 403),
    ("shop", 2, None, 200), ("shop", 2, 2, 200), ("shop", 2, 1, 403),
    ("super", None, None, 422), ("super", None, 2, 200), ("super", None, 99, 404),
    ("shop", 2, 0, 422), ("shop", 2, -1, 422), ("shop", 2, True, 422),
])
def test_body_tenant_resolution(shop_data, monkeypatch, path, role, rid, requested, status):
    client, main, media, make_token = shop_data
    monkeypatch.setattr(main, "agent_mode_enabled", lambda: False)
    before = state(media)
    effective = requested if role == "super" and requested else rid or 2
    body = body_for(path, effective)
    if requested is not None:
        body["restaurant_id"] = requested
    response = client.post(path, json=body, headers=headers(make_token, role, rid))
    assert response.status_code == status, response.text
    if status == 200:
        assert snapshot(media, 3 - effective) == before[2 - effective]
        changed = snapshot(media, effective)[0]
        if path == "/api/orders":
            assert response.json()["restaurant_id"] == effective
            assert len(changed["orders"]) == 2
        else:
            assert response.json()["conversation_id"] == effective
            assert changed["conversations"][0].messages[-1]["role"] == "assistant"
    else:
        assert state(media) == before
    assert_no_external_calls(main)


def test_direct_order_cannot_use_foreign_menu_item(shop_data):
    client, main, media, make_token = shop_data
    before = state(media)
    response = client.post("/api/orders", json=body_for("/api/orders", 1), headers=headers(make_token))
    assert response.status_code == 422
    assert state(media) == before
    assert_no_external_calls(main)


@pytest.mark.parametrize(("variant", "target", "status"), [
    ("gateway", 1, 200), ("gateway", 2, 200), ("gateway", None, 422),
    ("gateway", 0, 422), ("gateway", 99, 404), ("invalid", 2, 401),
    ("mixed", 1, 400), ("foreign", 1, 403),
])
def test_chat_gateway_only_authentication(shop_data, monkeypatch, variant, target, status):
    client, main, media, make_token = shop_data
    monkeypatch.setattr(main, "agent_mode_enabled", lambda: False)
    before = state(media)
    auth_headers = gateway_headers(target if variant == "gateway" and target in (1, 2, 99) else 2)
    if variant == "invalid":
        auth_headers["X-Gateway-Tenant-Token"] = "incorrect-fixture-value"
    elif variant == "mixed":
        auth_headers.update(headers(make_token))
    body = body_for("/api/chat", target)
    if target is not None:
        body["restaurant_id"] = target
    response = client.post("/api/chat", json=body, headers=auth_headers)
    assert response.status_code == status, response.text
    if status == 200:
        assert response.json()["conversation_id"] == target
        assert snapshot(media, target) != before[target - 1]
        assert snapshot(media, 3 - target) == before[2 - target]
    else:
        assert state(media) == before
    assert_no_external_calls(main)


@pytest.mark.parametrize(("method", "path", "options"), [
    ("POST", "/api/orders", {"json": {"restaurant_id": 2, "lines": [{"item_id": 2, "quantity": 1}]}}),
    ("GET", "/api/auth/me", {}),
    ("GET", "/api/admin/whatsapp/status", {"params": {"restaurant_id": 2}}),
    ("POST", "/api/admin/whatsapp/connect", {"params": {"restaurant_id": 2}}),
    ("GET", "/media/2/menu.png", {}),
])
def test_gateway_header_cannot_authenticate_other_routes(shop_data, method, path, options):
    client, main, media, _ = shop_data
    before = state(media)
    assert client.request(method, path, headers=GATEWAY_HEADERS, **options).status_code == 401
    assert state(media) == before
    assert_no_external_calls(main)
