"""File-backed gateway identities. The CLI writes credentials without printing them."""

import argparse
import errno
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAX_TENANT_ID = (1 << 53) - 1
MAX_STORE_BYTES = 1_000_000
LOCK_TIMEOUT_SECONDS = 10
INBOUND_HEADER = "X-Gateway-Tenant-Token"
CONTROL_HEADER = "X-Gateway-Control-Token"
_TOKEN = re.compile(r"(in|ctl)_[a-zA-Z0-9_-]{43}")


class CredentialStoreError(ValueError):
    pass


def credential_path() -> Path:
    value = os.environ.get("GATEWAY_CREDENTIALS_FILE") or "gateway-private/credentials.json"
    return Path(os.path.abspath(PROJECT_ROOT / value))


@lru_cache(maxsize=8)
def verify_store_directory(directory: Path) -> None:
    try:
        if os.name == "nt":
            executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            subprocess.run(
                [str(executable), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(Path(__file__).with_name("media_permissions.ps1")),
                 "-MediaRoot", str(directory), "-Mode", "Verify"],
                check=True, capture_output=True, timeout=120,
            )
        else:
            uid = os.geteuid()
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077:
                raise CredentialStoreError("Credential directory is insecure")
            for parent in directory.parents:
                info = parent.lstat()
                if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in {0, uid}
                        or (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
                    raise CredentialStoreError("Credential directory is insecure")
    except (OSError, KeyError, subprocess.SubprocessError):
        raise CredentialStoreError("Credential directory verification failed") from None


def valid_token(token: str, purpose: str) -> bool:
    return isinstance(token, str) and bool(_TOKEN.fullmatch(token)) and token.startswith(purpose + "_")


def _validate_entry(entry, purpose: str) -> None:
    if entry is None:
        return
    if (not isinstance(entry, dict) or set(entry) != {"token", "expires_at"}
            or not valid_token(entry["token"], purpose)
            or type(entry["expires_at"]) is not int or not 0 < entry["expires_at"] <= MAX_TENANT_ID):
        raise CredentialStoreError("Invalid gateway credential configuration")


def read_store(path: Path, *, allow_missing: bool = False) -> dict:
    path = path.absolute()
    verify_store_directory(path.parent)
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or (os.name != "nt" and (info.st_uid != os.geteuid() or info.st_mode & 0o077))):
            raise CredentialStoreError("Insecure gateway credential file")
        with path.open("rb") as file:
            raw = file.read(MAX_STORE_BYTES + 1)
        if len(raw) > MAX_STORE_BYTES:
            raise CredentialStoreError("Invalid gateway credential configuration")
        data = json.loads(raw)
    except FileNotFoundError:
        if allow_missing:
            return {"control": None, "tenants": {}}
        raise CredentialStoreError("Gateway credentials unavailable") from None
    except (OSError, ValueError, RecursionError):
        raise CredentialStoreError("Gateway credentials unavailable") from None

    if not isinstance(data, dict) or set(data) != {"control", "tenants"} or not isinstance(data["tenants"], dict):
        raise CredentialStoreError("Invalid gateway credential configuration")
    _validate_entry(data["control"], "ctl")
    seen = set()
    for key, entry in data["tenants"].items():
        if not re.fullmatch(r"[1-9][0-9]{0,15}", key) or int(key) > MAX_TENANT_ID:
            raise CredentialStoreError("Invalid gateway credential configuration")
        _validate_entry(entry, "in")
        if entry is not None:
            if entry["token"] in seen:
                raise CredentialStoreError("Duplicate gateway credential")
            seen.add(entry["token"])
    return data


def active_token(entry: dict | None) -> str | None:
    return entry["token"] if entry and entry["expires_at"] > time.time() else None


@contextmanager
def _administration_lock(directory: Path):
    verify_store_directory(directory)
    # Keep the lock inode separate from the replaceable store and never unlink it.
    path = directory / ".gateway-credentials.lock"
    fd = None
    try:
        if path.is_symlink() or (path.exists() and
                getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise CredentialStoreError("Insecure gateway credential lock")
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(path, flags, 0o600)
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or (os.name != "nt" and (info.st_uid != os.geteuid() or info.st_mode & 0o077))):
            raise CredentialStoreError("Insecure gateway credential lock")

        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    # The Windows lock covers byte zero, even on an empty file.
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if error.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                if time.monotonic() >= deadline:
                    raise CredentialStoreError("Gateway credential administration is busy") from None
                time.sleep(0.05)
        yield
    except OSError:
        raise CredentialStoreError("Gateway credential administration lock unavailable") from None
    finally:
        if fd is not None:
            os.close(fd)


def update_credential(path: Path, *, tenant: int | None, revoke: bool, days: int = 90) -> None:
    if tenant is not None and (type(tenant) is not int or not 0 < tenant <= MAX_TENANT_ID):
        raise CredentialStoreError("Invalid restaurant ID")
    if not 1 <= days <= 365:
        raise CredentialStoreError("Expiry must be between 1 and 365 days")
    path = path.absolute()
    with _administration_lock(path.parent):
        _update_locked(path, tenant=tenant, revoke=revoke, days=days)


def _update_locked(path: Path, *, tenant: int | None, revoke: bool, days: int) -> None:
    data = read_store(path, allow_missing=not revoke)
    purpose = "ctl" if tenant is None else "in"
    entry = None if revoke else {
        "token": f"{purpose}_{secrets.token_urlsafe(32)}",
        "expires_at": int(time.time()) + days * 86400,
    }
    if tenant is None:
        data["control"] = entry
    else:
        key = str(tenant)
        if revoke and key not in data["tenants"]:
            raise CredentialStoreError("Restaurant has no gateway credential")
        data["tenants"][key] = entry

    serialized = json.dumps(data).encode("utf-8")
    if len(serialized) > MAX_STORE_BYTES:
        raise CredentialStoreError("Gateway credential configuration is too large")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(serialized)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
        temporary = None
    except OSError:
        raise CredentialStoreError("Gateway credential update failed") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("set-control", "revoke-control", "set-tenant", "revoke-tenant"))
    parser.add_argument("--restaurant-id", type=int)
    parser.add_argument("--days", type=int, default=90)
    args = parser.parse_args()
    if args.operation.endswith("-tenant") != (args.restaurant_id is not None):
        parser.error("Tenant operations require --restaurant-id. Control operations do not accept it.")
    try:
        update_credential(credential_path(), tenant=args.restaurant_id, revoke=args.operation.startswith("revoke"),
                          days=args.days)
    except CredentialStoreError as error:
        parser.exit(1, f"{error}\n")
    print("Gateway credential updated.")


if __name__ == "__main__":
    main()
