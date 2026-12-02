"""Run alone with no inherited DATABASE_URL."""

import asyncio
import logging
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote
from uuid import uuid4

import pytest

from test_tenant_security_phase1 import gateway_headers, headers, isolated_app, shop_data, snapshot


def test_media_roles_and_legacy_transition(shop_data):
    client, _, _, make_token = shop_data
    url = "/media/2/menu.png"
    shop = headers(make_token)
    response = client.get(url, headers=shop)
    assert response.status_code == 200
    assert response.content == b"shop 2 fixture"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-media-auth-deprecated" not in response.headers
    assert client.get("/media/1/menu.png", headers=shop).status_code == 403
    assert client.get(url).status_code == 401
    assert client.get(url, headers=gateway_headers(2)).status_code == 401

    super_admin = headers(make_token, "super", None)
    assert client.get(url, headers=super_admin).content == b"shop 2 fixture"
    assert client.get("/media/menu.png", headers=super_admin).status_code == 404
    assert client.get("/media/0/menu.png", headers=super_admin).status_code == 422

    legacy = {"access_token": make_token("shop", 2)}
    response = client.get(url, params=legacy)
    assert response.status_code == 400
    assert legacy["access_token"] not in response.text
    assert client.get(url, params=legacy, headers={"Authorization": "Basic invalid"}).status_code == 400
    assert client.get(url, params=legacy, headers=shop).status_code == 400


@pytest.mark.parametrize("path", ["/media/2/menu.png", "/media/2/menu.png/", "/media"])
def test_rejected_media_query_is_removed_before_redirect_and_access_log(shop_data, path):
    from fastapi.testclient import TestClient
    from uvicorn.protocols.utils import get_path_with_query_string

    _, main, _, make_token = shop_data
    token = make_token("shop", 2)
    logged_paths = []

    async def observe_access_log(scope, receive, send):
        async def record(message):
            if message["type"] == "http.response.start":
                logged_paths.append(get_path_with_query_string(scope))
            await send(message)
        await main.app(scope, receive, record)

    client = TestClient(observe_access_log)
    try:
        response = client.get(path, params={"access_token": token}, follow_redirects=False)
    finally:
        client.close()
    assert response.status_code == 400
    assert response.json() == {"detail": "Media URLs do not accept query parameters"}
    assert "location" not in response.headers
    assert logged_paths == [path]


def _request_scope_fields(scope):
    from uvicorn.protocols.utils import get_path_with_query_string

    return scope["path"], scope.get("raw_path"), scope.get("query_string"), get_path_with_query_string(scope)


@pytest.mark.parametrize("transport", ["get", "preflight", "websocket", "raw-target"])
def test_outer_media_boundary_redacts_before_middleware_and_protocol_logging(shop_data, monkeypatch, transport):
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    _, main, _, make_token = shop_data
    path = "/prefix/media/2/menu.png"
    downstream = []
    logged = []
    inner = main.app.build_middleware_stack()

    async def observe_inner(scope, receive, send):
        downstream.append(_request_scope_fields(scope))
        await inner(scope, receive, send)

    async def observe_server(scope, receive, send):
        # Some adapters include the request target in raw_path. Keep the test
        # independent of TestClient's URL parsing and exercise that case too.
        scope["raw_path"] = path.encode() + b"?" + scope["query_string"]
        if transport == "raw-target":
            scope["path"] = scope["raw_path"].decode()
            scope["query_string"] = b""

        async def record(message):
            if message["type"] in {"http.response.start", "websocket.close"}:
                logged.append(_request_scope_fields(scope))
            await send(message)

        await main.app(scope, receive, record)

    monkeypatch.setattr(main.app, "middleware_stack", observe_inner)
    monkeypatch.setattr(main, "registered_photo_path", lambda *_: pytest.fail("Rejected request accessed media"))
    token = make_token("shop", 2)
    client = TestClient(observe_server, root_path="/prefix")
    try:
        options = {"params": {"access_token": token}, "headers": headers(make_token)}
        if transport == "websocket":
            with pytest.raises(WebSocketDisconnect) as error:
                with client.websocket_connect(path, **options):
                    pytest.fail("Query-bearing media upgrade was accepted")
            assert error.value.code == 1008
        else:
            method = "GET"
            if transport == "preflight":
                method = "OPTIONS"
                options["headers"].update({
                    "Origin": "https://dashboard.invalid",
                    "Access-Control-Request-Method": "GET",
                    "Access-Control-Request-Headers": "authorization",
                })
            response = client.request(method, path, follow_redirects=False, **options)
            assert response.status_code == 400
            assert response.json() == {"detail": "Media URLs do not accept query parameters"}
            assert "location" not in response.headers
    finally:
        client.close()

    assert downstream == []
    assert logged == [(path, path.encode(), b"", path)]


def test_outer_boundary_preserves_bearer_media_cors_and_non_media_queries(shop_data, monkeypatch):
    client, main, _, make_token = shop_data
    downstream = []
    inner = main.app.build_middleware_stack()

    async def observe_inner(scope, receive, send):
        downstream.append(_request_scope_fields(scope))
        await inner(scope, receive, send)

    monkeypatch.setattr(main.app, "middleware_stack", observe_inner)
    path = "/media/2/menu.png"
    origin = "https://dashboard.invalid"
    response = client.get(path, headers={**headers(make_token), "Origin": origin})
    assert response.status_code == 200
    assert response.content == b"shop 2 fixture"
    assert "access-control-allow-origin" in response.headers
    preflight = client.options(path, headers={
        "Origin": origin,
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    })
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin
    assert "authorization" in preflight.headers["access-control-allow-headers"].lower()
    response = client.get("/api/menu", params={"restaurant_id": 2}, headers=headers(make_token))
    assert response.status_code == 200
    assert response.json()["restaurant"]["id"] == 2
    assert downstream[:2] == [(path, path.encode(), b"", path)] * 2
    assert downstream[2][2:] == (b"restaurant_id=2", "/api/menu?restaurant_id=2")


def test_outer_boundary_preserves_application_lifespan(shop_data, monkeypatch):
    from fastapi.testclient import TestClient

    _, main, _, make_token = shop_data
    events = []
    monkeypatch.setattr(main, "verify_media_root", lambda: events.append("startup"))
    monkeypatch.setattr(main, "bootstrap_access", lambda: None)
    monkeypatch.setattr(main, "load_menu_cache", lambda: None)
    monkeypatch.setattr(main, "refresh_whatsapp_sessions_from_gateway", lambda db: None)
    monkeypatch.setattr(main.app.router, "on_shutdown", [*main.app.router.on_shutdown, lambda: events.append("shutdown")])

    with TestClient(main.app) as client:
        assert events == ["startup"]
        assert client.get("/media/2/menu.png", headers=headers(make_token)).status_code == 200
    assert events == ["startup", "shutdown"]


class _MemoryTransport(asyncio.Transport):
    """Drive Uvicorn's protocol without listening on a socket."""

    def __init__(self, protocol):
        self.protocol = protocol
        self.closed = asyncio.Event()
        self.writes = []

    def get_extra_info(self, name, default=None):
        return {"sockname": ("127.0.0.1", 8000), "peername": ("127.0.0.1", 12345)}.get(name, default)

    def get_protocol(self):
        return self.protocol

    def set_protocol(self, protocol):
        self.protocol = protocol

    def set_write_buffer_limits(self, high=None, low=None):
        pass

    def get_write_buffer_size(self):
        return 0

    def pause_reading(self):
        pass

    def resume_reading(self):
        pass

    def can_write_eof(self):
        return False

    def write(self, data):
        self.writes.append(data)

    def is_closing(self):
        return self.closed.is_set()

    def close(self):
        if not self.closed.is_set():
            self.closed.set()
            asyncio.get_running_loop().call_soon(self.protocol.connection_lost, None)

    def abort(self):
        self.close()


@pytest.mark.parametrize(("case", "status", "expected_path"), [
    ("origin-query", 400, "/media/2/menu.png"),
    ("absolute-query", 400, "/media/2/menu.png"),
    ("https-query", 400, "/media/2/menu.png"),
    ("encoded-absolute-query", 400, "/media/2/menu.png"),
    ("mounted-absolute-query", 400, "/prefix/media/2/menu.png"),
    ("absolute-no-query", 404, "http://fixture.invalid/media/2/menu.png"),
    ("non-media-absolute", 404, "http://fixture.invalid/api/menu?restaurant_id=2"),
    ("malformed-absolute", 400, "/"),
    ("file-single-slash", 400, "/media/2/menu.png"),
    ("file-triple-slash", 400, "/media/2/menu.png"),
    ("non-media-file", 404, "file:/api/menu?restaurant_id=2"),
    ("malformed-scheme", 400, "/"),
    ("malformed-scheme-port", 400, "/"),
    ("preflight", 400, "/media/2/menu.png"),
    ("websocket", 403, "/media/2/menu.png"),
    ("bearer", 200, "/media/2/menu.png"),
])
def test_h11_request_targets_and_access_logs(shop_data, monkeypatch, caplog, case, status, expected_path):
    from uvicorn import Config
    from uvicorn.protocols.http.h11_impl import H11Protocol
    from uvicorn.server import ServerState

    _, main, _, make_token = shop_data
    token = f"fixture-{uuid4().hex}"
    bearer = make_token("shop", 2)
    method = "OPTIONS" if case == "preflight" else "GET"
    path = "/media/2/menu.png"
    target = {
        "absolute-query": "http://fixture.invalid" + path,
        "https-query": "HTTPS://fixture.invalid:8443" + path,
        "encoded-absolute-query": "https://fixture.invalid/%6dedia%2F2/menu.png",
        "mounted-absolute-query": "http://fixture.invalid" + path,
        "absolute-no-query": "http://fixture.invalid" + path,
        "non-media-absolute": "http://fixture.invalid/api/menu?restaurant_id=2",
        "malformed-absolute": "http://[invalid" + path,
        "file-single-slash": "file:" + path,
        "file-triple-slash": "file://" + path,
        "non-media-file": "file:/api/menu?restaurant_id=2",
        "malformed-scheme": "1file:" + path,
        "malformed-scheme-port": "item://fixture.invalid:no-port" + path,
    }.get(case, path)
    if case not in {"absolute-no-query", "non-media-absolute", "non-media-file", "bearer"}:
        target += f"?access_token={token}"

    request_headers = {"Host": "fixture.invalid", "Connection": "close", "Authorization": f"Bearer {bearer}"}
    if case == "preflight":
        request_headers.update({
            "Origin": "https://dashboard.invalid",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        })
    if case == "websocket":
        request_headers.update({
            "Connection": "Upgrade",
            "Upgrade": "websocket",
            "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
            "Sec-WebSocket-Version": "13",
        })

    lookup = main.registered_photo_path
    lookups = []

    def observe_lookup(restaurant, filename):
        lookups.append((restaurant.id, filename))
        if case != "bearer":
            pytest.fail("Rejected request attempted a media lookup")
        return lookup(restaurant, filename)

    monkeypatch.setattr(main, "registered_photo_path", observe_lookup)
    caplog.set_level(logging.INFO, logger="uvicorn.access")
    caplog.set_level(logging.INFO, logger="uvicorn.error")

    async def drive():
        root_path = "/prefix" if case == "mounted-absolute-query" else ""
        config = Config(
            main.app, http="h11", ws="websockets", lifespan="off", root_path=root_path,
            proxy_headers=False, log_config=None,
        )
        protocol = H11Protocol(config, ServerState(), {})
        transport = _MemoryTransport(protocol)
        protocol.connection_made(transport)
        raw_headers = "".join(f"{name}: {value}\r\n" for name, value in request_headers.items())
        protocol.data_received(f"{method} {target} HTTP/1.1\r\n{raw_headers}\r\n".encode())
        await asyncio.wait_for(transport.closed.wait(), timeout=5)
        return b"".join(transport.writes), transport.protocol.scope

    response, scope = asyncio.run(drive())
    assert int(response.split(b" ", 2)[1]) == status
    assert token.encode() not in response
    assert token not in caplog.text
    assert bearer not in caplog.text
    assert lookups == ([(2, "menu.png")] if case == "bearer" else [])
    if case == "bearer":
        assert b"shop 2 fixture" in response
    if status in {400, 403}:
        assert scope["path"] == expected_path
        expected_raw = b"/%6dedia%2F2/menu.png" if case == "encoded-absolute-query" else expected_path.encode()
        assert scope["raw_path"] == expected_raw
        assert scope["query_string"] == b""
    if case in {"non-media-absolute", "non-media-file"}:
        path_part, _, query_part = expected_path.partition("?")
        assert scope["path"] == path_part
        assert scope["raw_path"] == path_part.encode()
        assert scope["query_string"] == query_part.encode()

    if case == "websocket":
        assert any(f'"WebSocket {expected_path}" 403' in message for message in caplog.messages)
    else:
        log_path, separator, query = expected_path.partition("?")
        logged_target = quote(log_path) + separator + query
        access = [record.getMessage() for record in caplog.records if record.name == "uvicorn.access"]
        assert len(access) == 1
        assert f'"{method} {logged_target} HTTP/1.1" {status}' in access[0]


def test_removed_and_unknown_tenants_cannot_read_residual_files(shop_data):
    from app.db import SessionLocal
    from app.models import Restaurant

    client, _, media, make_token = shop_data
    (media / "3").mkdir()
    (media / "3" / "menu.png").write_bytes(b"orphaned")
    with SessionLocal.begin() as db:
        db.delete(db.get(Restaurant, 2))
    for rid in (2, 3):
        for auth in (headers(make_token, tenant=rid), headers(make_token, "super", None)):
            assert client.get(f"/media/{rid}/menu.png", headers=auth).status_code == 404
        assert (media / str(rid) / "menu.png").is_file()


def test_read_operations_do_not_create_directory_or_serve_unregistered_files(shop_data):
    client, _, media, make_token = shop_data
    auth = headers(make_token)
    orphan = media / "2" / "orphan.png"
    orphan.write_bytes(b"unregistered")
    assert client.get("/media/2/orphan.png", headers=auth).status_code == 404
    assert client.delete("/api/admin/photos/orphan.png", headers=auth).status_code == 404
    assert orphan.read_bytes() == b"unregistered"
    orphan.unlink()
    (media / "2" / "menu.png").unlink()
    (media / "2").rmdir()

    assert client.get("/media/2/menu.png", headers=auth).status_code == 404
    assert client.get("/api/admin/photos", headers=auth).json() == {"photos": []}
    assert not (media / "2").exists()


def test_photo_write_and_delete_are_tenant_scoped(shop_data):
    client, _, media, make_token = shop_data
    auth = headers(make_token)
    foreign_before = snapshot(media, 1)
    victim = "/api/admin/photos/menu.png?restaurant_id=1"
    files = {"file": ("menu.png", b"replacement")}
    assert client.post("/api/admin/photos?restaurant_id=1", headers=auth, files=files).status_code == 403
    assert client.delete(victim, headers=auth).status_code == 403

    response = client.post("/api/admin/photos", headers=auth, files=files)
    assert response.status_code == 200
    assert client.get(response.json()["url"], headers=auth).content == b"replacement"
    assert len(client.get("/api/admin/photos", headers=auth).json()["photos"]) == 1
    assert client.delete("/api/admin/photos/menu.png", headers=auth).status_code == 200
    assert client.get("/media/2/menu.png", headers=auth).status_code == 404
    assert snapshot(media, 1) == foreign_before


@pytest.mark.parametrize("filename", [
    "../1/menu.png", r"..\1\menu.png", "/menu.png", r"C:\menu.png",
    r"\\server\share\menu.png", "menu.png:other.png", "NUL.png",
])
def test_unsafe_filenames_cannot_read_write_or_delete(shop_data, filename):
    from app.db import SessionLocal
    from app.models import Restaurant
    from app.photos import menu_images_for, registered_photo_path

    client, _, media, make_token = shop_data
    with SessionLocal.begin() as db:
        restaurant = db.get(Restaurant, 2)
        restaurant.menu_photos = [*restaurant.menu_photos, {"file": filename}]
        with pytest.raises(FileNotFoundError):
            registered_photo_path(restaurant, filename)
        assert len(menu_images_for(restaurant)) == 1
    before = [snapshot(media, rid) for rid in (1, 2)]
    auth = headers(make_token)
    escaped = quote(filename, safe="")
    assert client.get(f"/media/2/{escaped}", headers=auth).status_code == 404
    assert client.delete(f"/api/admin/photos/{escaped}", headers=auth).status_code == 404
    result = client.post("/api/admin/photos", headers=auth, files={"file": (filename, b"replacement")})
    assert result.status_code == 400
    assert [snapshot(media, rid) for rid in (1, 2)] == before


@pytest.mark.parametrize("link_kind", ["file-symlink", "directory-symlink", "junction", "hardlink"])
def test_link_escape_cannot_read_write_or_delete(shop_data, link_kind):
    from app.db import SessionLocal
    from app.models import Restaurant
    from app.photos import menu_images_for

    client, _, media, make_token = shop_data
    original = media / "2" / "menu.png"
    foreign = media / "1" / "menu.png"
    before = snapshot(media, 1)
    original.unlink()
    link = original if link_kind in {"file-symlink", "hardlink"} else original.parent
    if link != original:
        link.rmdir()
    try:
        if link_kind == "junction":
            if os.name != "nt":
                pytest.skip("Windows junctions require Windows")
            result = subprocess.run(
                ["cmd.exe", "/c", "mklink", "/J", str(link), str(foreign.parent)],
                capture_output=True,
            )
            if result.returncode:
                pytest.skip("Could not create fixture junction")
        elif link_kind == "hardlink":
            os.link(foreign, link)
        else:
            is_dir = link_kind == "directory-symlink"
            link.symlink_to(foreign.parent if is_dir else foreign, target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        pytest.skip(f"{link_kind} is unavailable")

    try:
        auth = headers(make_token)
        assert client.get("/media/2/menu.png", headers=auth).status_code == 404
        assert client.get("/api/admin/photos", headers=auth).json() == {"photos": []}
        assert client.delete("/api/admin/photos/menu.png", headers=auth).status_code == 404
        assert client.patch("/api/admin/photos/menu.png", headers=auth, json={"caption": "Changed"}).status_code == 404
        result = client.post("/api/admin/photos", headers=auth, files={"file": ("menu.png", b"replacement")})
        assert result.status_code == 400
        with SessionLocal() as db:
            assert menu_images_for(db.get(Restaurant, 2)) == []
        assert snapshot(media, 1) == before
    finally:
        if link_kind == "junction":
            link.rmdir()
        else:
            link.unlink()


def test_catalog_refresh_cannot_delete_other_tenant_media(shop_data):
    from app.db import SessionLocal
    from app.models import Restaurant

    client, _, media, make_token = shop_data
    with SessionLocal.begin() as db:
        restaurant = db.get(Restaurant, 2)
        restaurant.menu_photos = [{"file": "menu-pizzas.jpg"}]
    (media / "2" / "menu-pizzas.jpg").write_bytes(b"fixture legacy")
    before = snapshot(media, 2)
    response = client.post(
        "/api/admin/menu?restaurant_id=1", headers=headers(make_token, tenant=1),
        json={"name": "Fixture", "price": 1, "category_id": 1},
    )
    assert response.status_code == 200
    assert snapshot(media, 2) == before


def test_demo_templates_and_gateway_menu_keep_their_own_media(shop_data, monkeypatch):
    from app.db import SessionLocal
    from app.models import Restaurant

    client, main, media, make_token = shop_data
    monkeypatch.setattr(main, "agent_mode_enabled", lambda: False)
    with SessionLocal.begin() as db:
        db.get(Restaurant, 1).menu_photos = []
    bundled = ("menu-pizzas.jpg", "menu-deals.jpg", "menu-bar.jpg")
    for filename in bundled:
        (media / filename).write_bytes(b"fixture template")

    demo = client.post("/api/chat", headers=headers(make_token, tenant=1), json={"message": "menu"})
    assert demo.status_code == 200
    assert [entry["path"] for entry in demo.json()["images"]] == [str(media / "1" / filename) for filename in bundled]

    own = client.post(
        "/api/chat", headers=gateway_headers(2),
        json={"restaurant_id": 2, "message": "menu"},
    )
    assert own.status_code == 200
    assert own.json()["images"] == [{"path": str(media / "2" / "menu.png"), "caption": "Photo 2"}]


@pytest.mark.skipif(os.name != "nt", reason="Requires Windows ACLs")
def test_windows_provisioning_and_startup_verify_media_permissions(isolated_app, monkeypatch):
    from app import main, photos

    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(photos.__file__).with_name("media_permissions.ps1")
    args = [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    with TemporaryDirectory(prefix="zuno-media-acl-", dir=Path.home()) as parent:
        root = Path(parent) / "media"
        root.mkdir()
        existing = root / "2"
        existing.mkdir()
        photo = existing / "menu.png"
        photo.write_bytes(b"fixture")
        monkeypatch.setattr(photos, "MENU_IMAGE_DIR", root)

        bootstrapped = []
        monkeypatch.setattr(main, "bootstrap_access", lambda: bootstrapped.append(True))
        monkeypatch.setattr(main, "load_menu_cache", lambda: None)
        monkeypatch.setattr(main, "refresh_whatsapp_sessions_from_gateway", lambda db: None)

        def provision():
            result = subprocess.run(
                [*args, "-File", str(script), "-MediaRoot", str(root), "-Mode", "Provision"],
                capture_output=True, text=True,
            )
            assert result.returncode == 0, result.stderr

        with pytest.raises(RuntimeError, match="Media startup check failed"):
            main.startup()
        assert bootstrapped == []

        provision()
        main.startup()
        assert bootstrapped == [True]
        photos._write_photo(3, "new.png", b"inherited ACL")
        photos._write_photo(2, "menu.png", b"atomic replacement")
        photos.verify_media_root()
        assert photo.read_bytes() == b"atomic replacement"
        assert (root / "3" / "new.png").read_bytes() == b"inherited ACL"

        hardlink = root / "2" / "linked.png"
        outside = root.parent / "outside.png"
        outside.write_bytes(b"outside fixture")
        os.link(outside, hardlink)
        try:
            with pytest.raises(RuntimeError, match="Media startup check failed"):
                photos.verify_media_root()
            result = subprocess.run(
                [*args, "-File", str(script), "-MediaRoot", str(root), "-Mode", "Provision"],
                capture_output=True, text=True,
            )
            assert result.returncode != 0 and "hardlinks" in result.stderr
        finally:
            hardlink.unlink()

        def grant_to_everyone(path, rights):
            subprocess.run(
                [*args, "-Command", """
                    $ErrorActionPreference = 'Stop'
                    $path = $env:ZUNO_TEST_ACL_TARGET
                    $section = [Security.AccessControl.AccessControlSections]::Access
                    $isDirectory = [IO.Directory]::Exists($path)
                    $acl = if ($isDirectory) { [IO.Directory]::GetAccessControl($path, $section) }
                           else { [IO.File]::GetAccessControl($path, $section) }
                    $sid = [Security.Principal.SecurityIdentifier]::new('S-1-1-0')
                    $rule = [Security.AccessControl.FileSystemAccessRule]::new(
                        $sid, $env:ZUNO_TEST_ACL_RIGHTS, 'Allow')
                    $acl.AddAccessRule($rule)
                    if ($isDirectory) { [IO.Directory]::SetAccessControl($path, $acl) }
                    else { [IO.File]::SetAccessControl($path, $acl) }
                """],
                env={**os.environ, "ZUNO_TEST_ACL_TARGET": str(path), "ZUNO_TEST_ACL_RIGHTS": rights},
                check=True, capture_output=True,
            )

        grant_to_everyone(photo, "Write")
        with pytest.raises(RuntimeError, match="Media startup check failed"):
            photos.verify_media_root()
        provision()
        photos.verify_media_root()
        grant_to_everyone(root.parent, "DeleteSubdirectoriesAndFiles")
        with pytest.raises(RuntimeError, match="Media startup check failed"):
            photos.verify_media_root()
