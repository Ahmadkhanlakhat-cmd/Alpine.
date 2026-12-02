"""Run alone with no inherited DATABASE_URL."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from test_tenant_security_phase1 import (
    CONTROL_TOKEN, assert_no_external_calls, fixture_gateway_store, gateway_headers, headers,
    isolated_app, shop_data, snapshot,
)


@pytest.fixture
def store(shop_data, tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    fixture_gateway_store(path)
    monkeypatch.setenv("GATEWAY_CREDENTIALS_FILE", str(path))
    return path


def chat(client, auth, tenant=2):
    return client.post("/api/chat", headers=auth, json={
        "restaurant_id": tenant, "message": "menu", "customer_key": "gateway-fixture",
    })


@pytest.mark.parametrize(("variant", "expected"), [
    ("missing", 401), ("foreign", 403), ("invalid", 401), ("expired", 401),
    ("control-header", 401), ("control-as-inbound", 401), ("legacy", 401),
    ("duplicate", 401), ("mixed-purpose", 401), ("mixed-dashboard", 400), ("bad-store", 401),
])
def test_denied_gateway_chat_has_no_side_effects(shop_data, store, variant, expected):
    client, main, media, make_token = shop_data
    inbound = gateway_headers(2)
    if variant in {"expired", "bad-store"}:
        data = json.loads(store.read_text(encoding="utf-8"))
        data["tenants"]["2"]["expires_at"] = 1
        store.write_text(json.dumps(data) if variant == "expired" else "{", encoding="utf-8")
    auth = {
        "missing": {}, "foreign": gateway_headers(1), "invalid": {"X-Gateway-Tenant-Token": "in_" + "X" * 43},
        "control-header": {"X-Gateway-Control-Token": CONTROL_TOKEN},
        "control-as-inbound": {"X-Gateway-Tenant-Token": CONTROL_TOKEN},
        "legacy": {"X-Gateway-Secret": "retired-fixture-key"},
        "duplicate": [*inbound.items(), *gateway_headers(1).items()],
        "mixed-purpose": {**inbound, "X-Gateway-Control-Token": CONTROL_TOKEN},
        "mixed-dashboard": {**inbound, **headers(make_token)},
    }.get(variant, inbound)
    before = [snapshot(media, rid) for rid in (1, 2)]
    response = chat(client, auth)
    assert response.status_code == expected, response.text
    assert CONTROL_TOKEN not in response.text and next(iter(inbound.values())) not in response.text
    assert [snapshot(media, rid) for rid in (1, 2)] == before
    assert_no_external_calls(main)


def test_tenant_rotation_and_revocation_are_live(shop_data, store, monkeypatch):
    from app.gateway_credentials import read_store, update_credential

    client, main, media, _ = shop_data
    monkeypatch.setattr(main, "agent_mode_enabled", lambda: False)
    other = snapshot(media, 1)
    update_credential(store, tenant=2, revoke=False, days=1)
    rotated = read_store(store)["tenants"]["2"]["token"]
    assert len(rotated) == 46
    before = snapshot(media, 2)
    assert chat(client, gateway_headers(2)).status_code == 401
    assert snapshot(media, 2) == before
    response = chat(client, {"X-Gateway-Tenant-Token": rotated})
    assert response.status_code == 200, response.text
    assert response.json()["conversation_id"]
    assert rotated not in response.text
    assert snapshot(media, 2) != before
    update_credential(store, tenant=2, revoke=True)
    before = snapshot(media, 2)
    assert chat(client, {"X-Gateway-Tenant-Token": rotated}).status_code == 401
    assert read_store(store)["tenants"]["2"] is None
    assert snapshot(media, 1) == other and snapshot(media, 2) == before
    assert_no_external_calls(main)


def test_backend_control_client_rotates_and_fails_closed(store, monkeypatch):
    import httpx
    from app import gateway_client
    from app.gateway_credentials import read_store, update_credential

    calls = []

    def reply(request):
        assert "x-gateway-tenant-token" not in request.headers
        assert "x-gateway-secret" not in request.headers
        calls.append((request.url.path, request.headers["x-gateway-control-token"]))
        return httpx.Response(200, json={"restaurant_id": 2, "status": "disconnected"})

    client = httpx.Client
    patch = httpx.MockTransport(reply)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=patch, **kwargs))
    monkeypatch.setattr(gateway_client, "settings", type("Config", (), {"gateway_url": "http://127.0.0.1:8001"}))
    gateway_client.gateway_status(2)
    assert calls == [("/status", CONTROL_TOKEN)]
    update_credential(store, tenant=None, revoke=False, days=1)
    rotated = read_store(store)["control"]["token"]
    assert rotated != CONTROL_TOKEN
    gateway_client.gateway_connect(2, force=True)
    gateway_client.gateway_resume(2)
    gateway_client.gateway_reset(2)
    gateway_client.gateway_disconnect(2)
    gateway_client.gateway_send(2, "fixture", "fixture")
    assert calls[1:] == [(route, rotated) for route in ("/connect", "/resume", "/reset", "/disconnect", "/send")]
    update_credential(store, tenant=None, revoke=True)
    with pytest.raises(gateway_client.GatewayError, match="^transport$"):
        gateway_client.gateway_status(2)
    assert len(calls) == 6


def test_concurrent_credential_updates_serialize_across_processes(store):
    from app.gateway_credentials import read_store

    before = read_store(store)
    worker = """
import sys
import time
from pathlib import Path
from app import gateway_credentials as credentials

path, operation = Path(sys.argv[1]), sys.argv[2]
credentials.verify_store_directory = lambda directory: None
read = credentials.read_store

def observe(*args, **kwargs):
    data = read(*args, **kwargs)
    (path.parent / (operation + ".read")).touch()
    if operation == "revoke":
        deadline = time.monotonic() + 10
        while not (path.parent / "release").exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("Timed out waiting for test")
            time.sleep(0.01)
    return data

credentials.read_store = observe
if operation == "rotate":
    sleep = time.sleep

    def observe_contention(seconds):
        (path.parent / "rotate.waiting").touch()
        sleep(seconds)

    credentials.time.sleep = observe_contention
credentials.credential_path = lambda: path
sys.argv[1:] = (["revoke-tenant", "--restaurant-id", "1"] if operation == "revoke"
                else ["set-tenant", "--restaurant-id", "2"])
credentials.main()
"""
    processes = []

    def start(operation):
        process = subprocess.Popen([sys.executable, "-B", "-c", worker, str(store), operation])
        processes.append(process)
        return process

    def wait_for(name):
        deadline = time.monotonic() + 5
        while not (store.parent / name).exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert (store.parent / name).exists()

    try:
        revoke = start("revoke")
        wait_for("revoke.read")
        rotate = start("rotate")
        wait_for("rotate.waiting")
        assert not (store.parent / "rotate.read").exists()
        (store.parent / "release").touch()
        assert revoke.wait(timeout=10) == rotate.wait(timeout=10) == 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
    after = read_store(store)
    assert after["tenants"]["1"] is None
    assert after["tenants"]["2"] != before["tenants"]["2"]
    assert after["tenants"]["99"] == before["tenants"]["99"]
    assert after["control"] == before["control"]


def test_lock_timeout_and_failed_update_leave_store_intact(store, monkeypatch):
    from app import gateway_credentials as credentials

    before = store.read_bytes()
    monkeypatch.setattr(credentials, "LOCK_TIMEOUT_SECONDS", 0)
    with credentials._administration_lock(store.parent):
        with pytest.raises(credentials.CredentialStoreError, match="administration is busy"):
            credentials.update_credential(store, tenant=1, revoke=True)
    assert store.read_bytes() == before

    with monkeypatch.context() as patch:
        def fail_replace(*args):
            raise OSError("fixture replacement failure")

        patch.setattr(credentials.os, "replace", fail_replace)
        with pytest.raises(credentials.CredentialStoreError, match="update failed"):
            credentials.update_credential(store, tenant=1, revoke=True)
    assert store.read_bytes() == before
    credentials.update_credential(store, tenant=1, revoke=True)
    credentials.update_credential(store, tenant=2, revoke=True)
    assert credentials.read_store(store)["tenants"]["1"] is None
    assert credentials.read_store(store)["tenants"]["2"] is None


@pytest.mark.parametrize("message, status", [
    ("a" * 2000, 200), ("a" * 2001, 422),
    ("😀" * 2000, 200), ("😀" * 2001, 422),
    ("a" * 1000 + "😀" * 1000, 200), ("a" * 1000 + "😀" * 1001, 422),
], ids=["ascii-limit", "ascii-over", "supplementary-limit", "supplementary-over", "mixed-limit", "mixed-over"])
def test_dashboard_reply_code_point_limit_precedes_commit(shop_data, message, status):
    client, main, media, make_token = shop_data
    before = snapshot(media, 2)
    response = client.post("/api/conversations/2/reply", headers=headers(make_token), json={"message": message})
    assert response.status_code == status
    if status == 200:
        assert response.json()["messages"][-1]["content"] == message
        assert snapshot(media, 2) != before
        main.gateway_send.assert_called_once_with(2, "fixture-customer", message)
    else:
        assert snapshot(media, 2) == before
        assert_no_external_calls(main)


@pytest.mark.skipif(os.name != "nt", reason="Requires Windows ACLs")
def test_windows_cli_requires_protected_storage_and_never_prints_tokens(isolated_app, monkeypatch):
    from app import gateway_credentials

    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(gateway_credentials.__file__).with_name("media_permissions.ps1")
    with TemporaryDirectory(prefix="zuno-gateway-acl-", dir=Path.home()) as temp:
        root = Path(temp) / "private"
        root.mkdir()
        path = root / "credentials.json"
        monkeypatch.setenv("GATEWAY_CREDENTIALS_FILE", str(path))

        def cli(*args):
            return subprocess.run(
                [sys.executable, "-B", "-m", "app.gateway_credentials", *args],
                capture_output=True, text=True, check=False, timeout=120,
            )

        denied = cli("set-control")
        assert denied.returncode != 0 and not path.exists()
        subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script), "-MediaRoot", str(root), "-Mode", "Provision"],
            capture_output=True, check=True, timeout=120,
        )
        for operation in [("set-control",), ("set-tenant", "--restaurant-id", "2")]:
            result = cli(*operation)
            assert result.returncode == 0 and not result.stderr
            assert result.stdout.strip() == "Gateway credential updated."
        data = gateway_credentials.read_store(path)
        assert data["control"]["token"].startswith("ctl_")
        assert data["tenants"]["2"]["token"].startswith("in_")
