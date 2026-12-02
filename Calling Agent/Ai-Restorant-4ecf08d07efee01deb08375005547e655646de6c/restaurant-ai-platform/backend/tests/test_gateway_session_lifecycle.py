"""Run alone with no inherited DATABASE_URL."""

import pytest

from test_tenant_security_phase1 import (
    CONTROL_TOKEN, assert_no_external_calls, gateway_headers, headers, isolated_app, shop_data, snapshot,
)


def test_session_eligibility_requires_both_credentials_and_a_current_restaurant(shop_data):
    client, main, _, make_token = shop_data
    url = "/api/internal/gateway/session-eligibility"
    control = {"X-Gateway-Control-Token": CONTROL_TOKEN}
    for auth in (control, gateway_headers(2), headers(make_token, "super", None),
                 {**control, **gateway_headers(2), **headers(make_token)}):
        assert client.get(url, headers=auth).status_code == 401
    assert client.get(url, headers={**control, **gateway_headers(2)}, params={"restaurant_id": 1}).json() == {
        "restaurant_id": 2, "eligible": True,
    }
    assert client.get(url, headers={**control, **gateway_headers(99)}).json() == {
        "restaurant_id": 99, "eligible": False,
    }
    assert_no_external_calls(main)


@pytest.mark.parametrize("failure", ["transport", "wrong-tenant", "wrong-status"])
def test_restaurant_deletion_failure_preserves_database_and_can_retry(shop_data, failure):
    from app.gateway_client import GatewayError
    from app.db import SessionLocal
    from app.models import Restaurant

    client, main, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]
    url = "/api/admin/restaurants/2"
    admin = headers(make_token, "super", None)
    if failure == "transport":
        main.gateway_retire.side_effect = GatewayError("transport")
    elif failure == "wrong-tenant":
        main.gateway_retire.return_value = {"restaurant_id": 1, "status": "retired"}
    else:
        main.gateway_retire.return_value = {"restaurant_id": 2, "status": "disconnected"}
    assert client.delete(url, headers=admin).status_code == (503 if failure == "transport" else 502)
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    main.gateway_retire.assert_called_once_with(2)

    main.gateway_retire.side_effect = None
    main.gateway_retire.return_value = {"restaurant_id": 2, "status": "retired"}
    assert client.delete(url, headers=admin).json() == {"status": "ok"}
    with SessionLocal() as db:
        assert db.get(Restaurant, 2) is None
        assert db.get(Restaurant, 1) is not None
    control = {"X-Gateway-Control-Token": CONTROL_TOKEN}
    assert client.get("/api/internal/gateway/session-eligibility",
                      headers={**control, **gateway_headers(2)}).json()["eligible"] is False
    assert client.delete(url, headers=admin).status_code == 404
    assert main.gateway_retire.call_count == 2
    main.gateway_disconnect.assert_not_called()


def test_shop_cannot_retire_session_via_restaurant_delete(shop_data):
    client, main, media, make_token = shop_data
    before = snapshot(media, 2)
    assert client.delete("/api/admin/restaurants/2", headers=headers(make_token)).status_code == 403
    assert snapshot(media, 2) == before
    main.gateway_retire.assert_not_called()
