"""HTTP client for the local multi-restaurant WhatsApp gateway."""
from __future__ import annotations

import httpx
from urllib.parse import urlsplit

from .config import settings
from .gateway_credentials import CONTROL_HEADER, CredentialStoreError, active_token, credential_path, read_store


class GatewayError(Exception):
    """An upstream failure identified by a fixed diagnostic code."""


def _headers() -> dict:
    try:
        token = active_token(read_store(credential_path())["control"])
    except CredentialStoreError:
        raise GatewayError("transport") from None
    if not token:
        raise GatewayError("transport")
    return {CONTROL_HEADER: token}


def _request(method: str, path: str, timeout: float, **kwargs) -> httpx.Response:
    try:
        base = urlsplit(settings.gateway_url)
        if (not base.hostname or base.username is not None or base.password is not None
                or (base.scheme != "https" and
                    (base.scheme != "http" or base.hostname not in {"127.0.0.1", "localhost", "::1"}))):
            raise GatewayError("transport")
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            response = client.request(
                method,
                f"{settings.gateway_url.rstrip('/')}{path}",
                headers=_headers(),
                **kwargs,
            )
            response.raise_for_status()
    except httpx.HTTPStatusError:
        raise GatewayError("http_status") from None
    except (httpx.RequestError, httpx.InvalidURL, ValueError):
        raise GatewayError("transport") from None
    return response


def _request_status(method: str, path: str, timeout: float, **kwargs) -> dict:
    response = _request(method, path, timeout, **kwargs)

    try:
        result = response.json()
    except (ValueError, RecursionError):
        raise GatewayError("invalid_json") from None

    if not isinstance(result, dict):
        raise GatewayError("invalid_response")
    if "ok" in result and type(result["ok"]) is not bool:
        raise GatewayError("invalid_response")
    if result.get("ok") is False:
        raise GatewayError("upstream_failure")
    if not isinstance(result.get("status"), str) or not result["status"]:
        raise GatewayError("invalid_response")
    for field in ("qr_data_url", "phone", "whatsapp_jid", "error"):
        value = result.get(field)
        if value is not None and not isinstance(value, str):
            raise GatewayError("invalid_response")
    if "post_scan" in result and type(result["post_scan"]) is not bool:
        raise GatewayError("invalid_response")
    return result


def gateway_status(restaurant_id: int) -> dict:
    return _request_status("GET", "/status", 8.0, params={"restaurant_id": restaurant_id})


def gateway_connect(restaurant_id: int, *, force: bool = False) -> dict:
    return _request_status("POST", "/connect", 55.0, json={"restaurant_id": restaurant_id, "force": force})


def gateway_resume(restaurant_id: int) -> dict:
    return _request_status("POST", "/resume", 55.0, json={"restaurant_id": restaurant_id})


def gateway_disconnect(restaurant_id: int) -> dict:
    return _request_status("POST", "/disconnect", 15.0, json={"restaurant_id": restaurant_id})


def gateway_reset(restaurant_id: int) -> dict:
    return _request_status("POST", "/reset", 15.0, json={"restaurant_id": restaurant_id})


def gateway_retire(restaurant_id: int) -> dict:
    return _request_status("POST", "/retire", 30.0, json={"restaurant_id": restaurant_id})


def gateway_send(restaurant_id: int, to: str, message: str) -> None:
    _request("POST", "/send", 15.0, json={"restaurant_id": restaurant_id, "to": to, "message": message})
