"""Mocked Groq, Gemini, and Ollama fallback. No live orders and no real keys."""
import asyncio
import json
import os

import pytest

from app import ai_provider
from app.agent import make_tool_executor, parse_agent_json, plan_from_dict
from app.ai_provider import reset_provider_state, run_turn

PLAN = {
    "reply": "Theek hai, ek large pizza add kar deta hon.",
    "reply_only": False,
    "order_phrase": "1 Large Margherita Pizza",
    "confirm": False,
    "show_menu": False,
    "show_deals": False,
    "handoff": False,
    "clear_cart": False,
    "fulfillment": None,
    "address": None,
    "phone": None,
}


def _plan_text() -> str:
    return json.dumps(PLAN)


def _groq(text: str) -> tuple[int, dict]:
    return 200, {
        "choices": [{"message": {"content": text}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 7},
    }


@pytest.fixture(autouse=True)
def _quiet_backoff(monkeypatch):
    monkeypatch.setattr(ai_provider, "BACKOFF_SECONDS", (0, 0))
    saved = {name: os.environ.get(name) for name in (
        "GROQ_API_KEY", "GEMINI_API_KEY", "AI_FALLBACK_ENABLED",
        "AI_PRIMARY_PROVIDER", "AI_SECONDARY_PROVIDER", "AI_LAST_FALLBACK_PROVIDER",
        "OLLAMA_BASE_URL",
    )}
    os.environ["GROQ_API_KEY"] = "test-groq"
    os.environ["GEMINI_API_KEY"] = "test-gemini"
    os.environ["AI_FALLBACK_ENABLED"] = "true"
    os.environ["AI_PRIMARY_PROVIDER"] = "groq"
    os.environ["AI_SECONDARY_PROVIDER"] = "gemini"
    os.environ["AI_LAST_FALLBACK_PROVIDER"] = "ollama"
    os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"
    reset_provider_state()
    yield
    reset_provider_state()
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def _install(monkeypatch, handler):
    async def request_json(provider, url, headers, body, timeout):
        return await handler(provider, url, headers, body, timeout)

    monkeypatch.setattr(ai_provider, "request_json", request_json)


def test_groq_success_does_not_call_other_providers(monkeypatch):
    seen = []

    async def handler(provider, url, headers, body, timeout):
        seen.append(provider)
        assert "Bhai kuch acha suggest karo" in json.dumps(body)
        public_headers = {key: value for key, value in headers.items() if key.lower() != "authorization"}
        assert "Bearer" not in json.dumps(public_headers)
        return _groq(_plan_text())

    _install(monkeypatch, handler)
    turn = asyncio.run(run_turn(
        [{"role": "system", "content": "rules"}, {"role": "user", "content": "Bhai kuch acha suggest karo."}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert turn is not None
    assert turn.provider == "groq"
    assert seen == ["groq"]
    plan = plan_from_dict(parse_agent_json(turn.text))
    assert plan.order_phrase == "1 Large Margherita Pizza"
    assert plan.confirm is False


def test_groq_failure_uses_gemini_with_same_context(monkeypatch):
    seen = []

    async def handler(provider, url, headers, body, timeout):
        seen.append(provider)
        assert "Kal wala pizza dobara" in json.dumps(body)
        if provider == "groq":
            return 401, {}
        if provider == "gemini":
            return 200, {
                "candidates": [{"content": {"parts": [{"text": _plan_text()}]}}],
                "usageMetadata": {"promptTokenCount": 2, "candidatesTokenCount": 3},
            }
        raise AssertionError(provider)

    _install(monkeypatch, handler)
    turn = asyncio.run(run_turn(
        [{"role": "user", "content": "Kal wala pizza dobara bhej do"}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert seen == ["groq", "gemini"]
    assert turn.provider == "gemini"
    assert ai_provider.HEALTH.fallback_count == 1


def test_groq_and_gemini_failure_uses_ollama(monkeypatch):
    seen = []

    async def handler(provider, url, headers, body, timeout):
        seen.append(provider)
        if provider == "groq":
            return 503, {}
        if provider == "gemini":
            return 503, {}
        return 200, {"message": {"content": _plan_text()}, "prompt_eval_count": 1, "eval_count": 1}

    _install(monkeypatch, handler)
    turn = asyncio.run(run_turn(
        [{"role": "user", "content": "Delivery kitni dair mein aye gi?"}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert seen == ["groq", "groq", "gemini", "gemini", "ollama"]
    assert turn.provider == "ollama"


def test_all_providers_fail_is_unavailable(monkeypatch):
    async def handler(provider, url, headers, body, timeout):
        return 401, {}

    _install(monkeypatch, handler)
    turn = asyncio.run(run_turn([{"role": "user", "content": "THANK YOU SO MUCH"}], json_mode=True))
    assert turn is None
    assert ai_provider.ai_unavailable()


def test_groq_quota_falls_back_and_recovers(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(ai_provider, "NOW", lambda: clock["t"])
    seen = []

    async def handler(provider, url, headers, body, timeout):
        seen.append(provider)
        if provider == "groq":
            return 429, {}
        if provider == "gemini":
            return 200, {"candidates": [{"content": {"parts": [{"text": _plan_text()}]}}]}
        return 500, {}

    _install(monkeypatch, handler)
    first = asyncio.run(run_turn(
        [{"role": "user", "content": "price?"}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert first.provider == "gemini"
    seen.clear()
    second = asyncio.run(run_turn(
        [{"role": "user", "content": "price?"}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert "groq" not in seen
    assert second.provider == "gemini"
    clock["t"] = 5000.0
    seen.clear()

    async def recovered(provider, url, headers, body, timeout):
        seen.append(provider)
        if provider == "groq":
            return _groq(_plan_text())
        raise AssertionError(provider)

    _install(monkeypatch, recovered)
    third = asyncio.run(run_turn(
        [{"role": "user", "content": "price?"}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert seen == ["groq"]
    assert third.provider == "groq"


def test_gemini_quota_uses_ollama(monkeypatch):
    seen = []

    async def handler(provider, url, headers, body, timeout):
        seen.append(provider)
        if provider == "groq":
            return 401, {}
        if provider == "gemini":
            return 429, {}
        return 200, {"message": {"content": _plan_text()}}

    _install(monkeypatch, handler)
    turn = asyncio.run(run_turn(
        [{"role": "user", "content": "Deal mein kya kya milta hai?"}],
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert seen == ["groq", "gemini", "ollama"]
    assert turn.provider == "ollama"


def test_duplicate_tool_call_runs_once_and_does_not_change_cart(monkeypatch):
    cart = {"lines": [{"name": "Garlic Bread", "quantity": 1}], "fulfillment": None}
    calls = {"n": 0}

    def execute(name, arguments):
        calls["n"] += 1
        assert name == "get_cart"
        return {"ok": True, "cart": {"lines": list(cart["lines"])}}

    stage = {"n": 0}

    async def handler(provider, url, headers, body, timeout):
        assert provider == "groq"
        stage["n"] += 1
        if stage["n"] == 1:
            return 200, {
                "choices": [{
                    "message": {
                        "content": "",
                        "tool_calls": [
                            {"id": "a", "type": "function", "function": {"name": "get_cart", "arguments": "{}"}},
                            {"id": "b", "type": "function", "function": {"name": "get_cart", "arguments": "{}"}},
                        ],
                    }
                }]
            }
        return _groq(_plan_text())

    _install(monkeypatch, handler)
    turn = asyncio.run(run_turn(
        [{"role": "user", "content": "cart?"}],
        tools=[{"type": "function", "function": {"name": "get_cart", "parameters": {"type": "object", "properties": {}}}}],
        execute=execute,
        json_mode=True,
        accept=lambda text: parse_agent_json(text) is not None,
    ))
    assert calls["n"] == 1
    assert ai_provider.HEALTH.duplicate_tools == 1
    assert cart["lines"] == [{"name": "Garlic Bread", "quantity": 1}]
    assert turn.provider == "groq"
    assert plan_from_dict(parse_agent_json(turn.text)).confirm is False


def test_same_json_parses_for_every_provider_shape():
    text = _plan_text()
    groq = ai_provider._parse_groq({"choices": [{"message": {"content": text}}]}, "llama-3.3-70b-versatile")
    gemini = ai_provider._parse_gemini({"candidates": [{"content": {"parts": [{"text": text}]}}]}, "gemini-3.5-flash")
    ollama = ai_provider._parse_ollama({"message": {"content": text}}, "llama3.2:3b")
    phrases = [plan_from_dict(parse_agent_json(item.text)).order_phrase for item in (groq, gemini, ollama)]
    assert phrases == ["1 Large Margherita Pizza"] * 3


def test_read_tools_reject_bad_arguments_and_do_not_confirm():
    cart = {"lines": []}
    execute = make_tool_executor(
        [{"name": "Margherita Pizza", "category": "Pizza", "price": 850, "sizes": {"Large": 1750}, "addons": [{"name": "Extra cheese", "price": 180}]}],
        [{"name": "Student Deal", "price": 999, "description": "pizza and drink"}],
        cart,
        "PKR",
        "150",
        {"order_number": "A1", "status": "confirmed", "items": ["1x Margherita Pizza"]},
    )
    assert execute("search_menu", {"query": "pizza"})["items"][0]["price"] == 850
    assert execute("get_item", {"name": "Margherita Pizza"})["item"]["addons"][0]["price"] == 180
    assert execute("search_menu", {"query": "pizza", "sql": "drop table"})["ok"] is False
    assert execute("confirm_order", {})["ok"] is False
    assert cart == {"lines": []}
    assert execute("get_previous_order", {})["order"]["order_number"] == "A1"
    assert execute("delivery_info", {})["delivery_fee"] == "150"
