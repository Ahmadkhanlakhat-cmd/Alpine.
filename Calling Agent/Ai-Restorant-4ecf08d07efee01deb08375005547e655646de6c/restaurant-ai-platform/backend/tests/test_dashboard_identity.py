"""Run alone with no inherited DATABASE_URL."""

import pytest

from test_tenant_security_phase1 import (
    assert_no_external_calls, headers, isolated_app, shop_data, snapshot,
)


def test_auth_me_uses_signed_identity_even_with_an_explicit_tenant_query(shop_data):
    client, main, media, make_token = shop_data
    before = [snapshot(media, rid) for rid in (1, 2)]

    response = client.get("/api/auth/me?restaurant_id=1", headers=headers(make_token))
    assert response.status_code == 200
    assert response.json()["role"] == "shop"
    assert response.json()["restaurant"]["id"] == 2
    assert response.json()["restaurant"]["has_access_code"] is True

    response = client.get("/api/auth/me", headers=headers(make_token, "super", None))
    assert response.status_code == 200
    assert response.json() == {"role": "super", "restaurant": None}
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    assert_no_external_calls(main)


@pytest.mark.parametrize("shop_state", ["deleted", "no-passkey"])
def test_auth_me_rejects_unavailable_shop(shop_data, shop_state):
    from app.db import SessionLocal
    from app.models import Restaurant

    client, main, media, make_token = shop_data
    shop_headers = headers(make_token)
    with SessionLocal.begin() as db:
        restaurant = db.get(Restaurant, 2)
        if shop_state == "deleted":
            db.delete(restaurant)
        else:
            restaurant.access_code_hash = ""
    before = [snapshot(media, rid) for rid in (1, 2)]

    response = client.get("/api/auth/me", headers=shop_headers)
    assert response.status_code == 401
    assert response.json() == {"detail": "Restaurant access is unavailable. Sign in again."}
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    assert_no_external_calls(main)
