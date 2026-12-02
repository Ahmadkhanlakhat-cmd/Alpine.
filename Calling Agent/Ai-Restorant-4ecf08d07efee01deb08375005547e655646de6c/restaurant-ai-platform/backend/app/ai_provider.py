"""Groq, then Gemini, then Ollama. Switch only when a provider fails."""
from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

from .config import settings

BACKOFF_SECONDS = (0.4, 1.2)
RETRYABLE_STATUS = {408, 409, 500, 502, 503, 504}
QUOTA_STATUS = {429}
AUTH_STATUS = {401, 403}
NOW = time.monotonic


def _env(name: str, current: str) -> str:
    if name in os.environ:
        return (os.environ.get(name) or "").strip()
    return (current or "").strip()


def _flag(name: str, current: bool) -> bool:
    if name in os.environ:
        return (os.environ.get(name) or "").strip().lower() in {"1", "true", "yes", "on"}
    return bool(current)


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class Turn:
    provider: str
    model: str
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0


class _Health:
    def __init__(self) -> None:
        self.day = datetime.now(timezone.utc).date().isoformat()
        self.active_provider = ""
        self.active_model = ""
        self.requests_today = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.rate_limit_errors = 0
        self.failed_requests = 0
        self.fallback_count = 0
        self.duplicate_tools = 0
        self.last_success_at = ""
        self.outcome = "idle"
        self.providers: dict[str, dict] = {}
        self.cooldown_until: dict[str, float] = {}
        self.cooldown_strikes: dict[str, int] = {}

    def _roll_day(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        if today != self.day:
            self.day = today
            self.requests_today = 0
            self.prompt_tokens = 0
            self.completion_tokens = 0
            self.rate_limit_errors = 0
            self.failed_requests = 0
            self.fallback_count = 0
            for row in self.providers.values():
                row["requests"] = 0
                row["failures"] = 0
                row["rate_limits"] = 0
                row["tokens"] = 0

    def row(self, name: str) -> dict:
        self._roll_day()
        if name not in self.providers:
            self.providers[name] = {
                "requests": 0,
                "failures": 0,
                "rate_limits": 0,
                "tokens": 0,
                "last_success_at": "",
            }
        return self.providers[name]

    def snapshot(self) -> dict:
        self._roll_day()
        now = NOW()
        providers = []
        for name in provider_order(include_unconfigured=True):
            row = self.row(name)
            until = self.cooldown_until.get(name, 0)
            providers.append({
                "name": name,
                "configured": _configured(name),
                "available": _configured(name) and until <= now,
                "in_cooldown": until > now,
                "requests": row["requests"],
                "failures": row["failures"],
                "rate_limits": row["rate_limits"],
                "tokens": row["tokens"],
                "last_success_at": row["last_success_at"],
            })
        return {
            "active_provider": self.active_provider,
            "active_model": self.active_model,
            "requests_today": self.requests_today,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "rate_limit_errors": self.rate_limit_errors,
            "failed_requests": self.failed_requests,
            "fallback_count": self.fallback_count,
            "duplicate_tools_ignored": self.duplicate_tools,
            "last_success_at": self.last_success_at,
            "outcome": self.outcome,
            "providers": providers,
        }


HEALTH = _Health()


def reset_provider_state() -> None:
    global HEALTH
    HEALTH = _Health()


def ai_unavailable() -> bool:
    return HEALTH.outcome == "unavailable"


def health_snapshot() -> dict:
    return HEALTH.snapshot()


def provider_order(*, include_unconfigured: bool = False) -> list[str]:
    primary = _env("AI_PRIMARY_PROVIDER", settings.ai_primary_provider) or "groq"
    names = [primary]
    if _flag("AI_FALLBACK_ENABLED", settings.ai_fallback_enabled):
        secondary = _env("AI_SECONDARY_PROVIDER", settings.ai_secondary_provider) or "gemini"
        last = _env("AI_LAST_FALLBACK_PROVIDER", settings.ai_last_fallback_provider) or "ollama"
        names.extend([secondary, last])
    ordered = []
    for name in names:
        key = (name or "").strip().lower()
        if key and key not in ordered:
            ordered.append(key)
    if include_unconfigured:
        return ordered
    return [name for name in ordered if _configured(name)]


def _configured(name: str) -> bool:
    if name == "groq":
        return bool(_env("GROQ_API_KEY", settings.groq_api_key))
    if name == "gemini":
        return bool(_env("GEMINI_API_KEY", settings.gemini_api_key))
    if name == "ollama":
        return True
    return False


def _model(name: str) -> str:
    if name == "groq":
        return _env("GROQ_MODEL", settings.groq_model) or "openai/gpt-oss-120b"
    if name == "gemini":
        return _env("GEMINI_MODEL", settings.gemini_model) or "gemini-3.5-flash"
    return _env("OLLAMA_MODEL", settings.ollama_model) or "llama3.2:3b"


def _in_cooldown(name: str) -> bool:
    return HEALTH.cooldown_until.get(name, 0) > NOW()


def _mark_quota(name: str) -> None:
    strikes = HEALTH.cooldown_strikes.get(name, 0) + 1
    HEALTH.cooldown_strikes[name] = strikes
    delay = min(60 * (2 ** (strikes - 1)), 600)
    HEALTH.cooldown_until[name] = NOW() + delay
    HEALTH.rate_limit_errors += 1
    HEALTH.row(name)["rate_limits"] += 1


def _clear_quota(name: str) -> None:
    HEALTH.cooldown_strikes.pop(name, None)
    HEALTH.cooldown_until.pop(name, None)


async def request_json(provider: str, url: str, headers: dict, body: dict, timeout: float) -> tuple[int, dict]:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=body)
        try:
            payload = response.json()
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        return response.status_code, payload
    except Exception as exc:
        print(f"AI provider={provider} failed error={type(exc).__name__}")
        return 0, {}


def _groq_body(messages: list, tools: list | None, json_mode: bool, temperature: float) -> dict:
    body: dict = {
        "model": _model("groq"),
        "temperature": temperature,
        "max_tokens": 800,
        "messages": messages,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    elif json_mode:
        body["response_format"] = {"type": "json_object"}
    return body


def _parse_groq(payload: dict, model: str) -> Turn | None:
    choices = payload.get("choices") or []
    if not choices:
        return None
    message = (choices[0] or {}).get("message") or {}
    usage = payload.get("usage") or {}
    return Turn(
        provider="groq",
        model=model,
        text=(message.get("content") or "").strip() or None,
        tool_calls=_parse_tool_calls(message.get("tool_calls") or []),
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
    )


def _gemini_body(messages: list, tools: list | None, json_mode: bool, temperature: float) -> tuple[str, dict]:
    system_parts = []
    contents = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            if message.get("content"):
                system_parts.append(str(message.get("content")))
            continue
        if role == "assistant":
            parts = []
            if message.get("content"):
                parts.append({"text": str(message.get("content"))})
            for call in message.get("tool_calls") or []:
                fn = call.get("function") or {}
                args = fn.get("arguments") or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args or "{}")
                    except json.JSONDecodeError:
                        args = {}
                if not isinstance(args, dict):
                    args = {}
                parts.append({"functionCall": {"name": fn.get("name") or "", "args": args}})
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue
        if role == "tool":
            try:
                response = json.loads(message.get("content") or "{}")
            except json.JSONDecodeError:
                response = {"result": message.get("content") or ""}
            if not isinstance(response, dict):
                response = {"result": response}
            contents.append({
                "role": "user",
                "parts": [{
                    "functionResponse": {
                        "name": message.get("name") or "tool",
                        "response": response,
                    }
                }],
            })
            continue
        contents.append({"role": "user", "parts": [{"text": str(message.get("content") or "")}]})
    if not contents:
        contents = [{"role": "user", "parts": [{"text": ""}]}]
    generation: dict = {
        "temperature": temperature,
        "maxOutputTokens": 800,
        "thinkingConfig": {"thinkingBudget": 0},
    }
    if json_mode and not tools:
        generation["responseMimeType"] = "application/json"
    body: dict = {"contents": contents, "generationConfig": generation}
    if system_parts:
        body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
    if tools:
        declarations = []
        for tool in tools:
            fn = tool.get("function") or {}
            declarations.append({
                "name": fn.get("name") or "",
                "description": fn.get("description") or "",
                "parameters": fn.get("parameters") or {"type": "object", "properties": {}},
            })
        body["tools"] = [{"functionDeclarations": declarations}]
    model = _model("gemini")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    return url, body


def _parse_gemini(payload: dict, model: str) -> Turn | None:
    candidates = payload.get("candidates") or []
    if not candidates:
        return None
    parts = ((candidates[0] or {}).get("content") or {}).get("parts") or []
    texts = []
    calls = []
    for index, part in enumerate(parts):
        if part.get("thought"):
            continue
        if part.get("text"):
            texts.append(str(part.get("text")))
        call = part.get("functionCall") or {}
        if call.get("name"):
            args = call.get("args") or {}
            if not isinstance(args, dict):
                args = {}
            calls.append(ToolCall(id=f"gemini-{index}", name=str(call.get("name")), arguments=args))
    usage = payload.get("usageMetadata") or {}
    text = "\n".join(piece for piece in texts if piece).strip()
    return Turn(
        provider="gemini",
        model=model,
        text=text or None,
        tool_calls=calls,
        prompt_tokens=int(usage.get("promptTokenCount") or 0),
        completion_tokens=int(usage.get("candidatesTokenCount") or 0),
    )


def _parse_tool_calls(raw_calls: list) -> list[ToolCall]:
    calls = []
    for index, call in enumerate(raw_calls or []):
        fn = call.get("function") or call
        name = str(fn.get("name") or "")
        args = fn.get("arguments") if "arguments" in fn else fn.get("args")
        if isinstance(args, str):
            try:
                args = json.loads(args or "{}")
            except json.JSONDecodeError:
                args = {}
        if not isinstance(args, dict):
            args = {}
        if not name:
            continue
        calls.append(ToolCall(id=str(call.get("id") or f"call-{index}"), name=name, arguments=args))
    return calls


def _parse_ollama(payload: dict, model: str) -> Turn | None:
    message = payload.get("message") or {}
    if not message and not payload.get("response"):
        return None
    text = message.get("content") or payload.get("response") or ""
    usage_prompt = int(payload.get("prompt_eval_count") or 0)
    usage_out = int(payload.get("eval_count") or 0)
    return Turn(
        provider="ollama",
        model=model,
        text=str(text).strip() or None,
        tool_calls=_parse_tool_calls(message.get("tool_calls") or []),
        prompt_tokens=usage_prompt,
        completion_tokens=usage_out,
    )


async def _post_provider(name: str, messages: list, tools: list | None, json_mode: bool, temperature: float) -> tuple[int, Turn | None]:
    model = _model(name)
    if name == "groq":
        status, payload = await request_json(
            name,
            "https://api.groq.com/openai/v1/chat/completions",
            {"Authorization": f"Bearer {_env('GROQ_API_KEY', settings.groq_api_key)}"},
            _groq_body(messages, tools, json_mode, temperature),
            20.0,
        )
        return status, _parse_groq(payload, model) if status == 200 else None
    if name == "gemini":
        url, body = _gemini_body(messages, tools, json_mode, temperature)
        status, payload = await request_json(
            name,
            url,
            {"x-goog-api-key": _env("GEMINI_API_KEY", settings.gemini_api_key)},
            body,
            25.0,
        )
        return status, _parse_gemini(payload, model) if status == 200 else None
    status, payload = await request_json(
        name,
        f"{_env('OLLAMA_BASE_URL', settings.ollama_base_url).rstrip('/')}/api/chat",
        {},
        {
            "model": model,
            "stream": False,
            "messages": messages,
            "options": {"temperature": temperature},
            **({"tools": tools} if tools else {}),
            **({"format": "json"} if json_mode and not tools else {}),
        },
        20.0,
    )
    return status, _parse_ollama(payload, model) if status == 200 else None


async def _attempt(name: str, messages: list, tools: list | None, json_mode: bool, temperature: float) -> Turn | None:
    """One provider. Retry timeouts and server errors once. Do not retry quota or auth."""
    status, turn = await _post_provider(name, messages, tools, json_mode, temperature)
    if status == 400 and tools:
        status, turn = await _post_provider(name, messages, None, False, temperature)
    elif status == 400 and json_mode:
        status, turn = await _post_provider(name, messages, None, False, temperature)
    if status in QUOTA_STATUS:
        _mark_quota(name)
        print(f"AI provider={name} failed status={status}")
        HEALTH.failed_requests += 1
        HEALTH.row(name)["failures"] += 1
        return None
    if status in AUTH_STATUS or status == 404:
        print(f"AI provider={name} failed status={status}")
        HEALTH.failed_requests += 1
        HEALTH.row(name)["failures"] += 1
        return None
    if status == 200 and turn and (turn.text or turn.tool_calls):
        return turn
    if status not in RETRYABLE_STATUS and status != 0:
        print(f"AI provider={name} failed status={status or 'invalid'}")
        HEALTH.failed_requests += 1
        HEALTH.row(name)["failures"] += 1
        return None
    await asyncio.sleep(BACKOFF_SECONDS[0])
    status, turn = await _post_provider(name, messages, tools, json_mode, temperature)
    if status == 200 and turn and (turn.text or turn.tool_calls):
        return turn
    if status in QUOTA_STATUS:
        _mark_quota(name)
    print(f"AI provider={name} failed status={status or 'invalid'}")
    HEALTH.failed_requests += 1
    HEALTH.row(name)["failures"] += 1
    return None


def _safe_execute(execute, call: ToolCall, seen: set[tuple]) -> dict:
    key = (call.name, json.dumps(call.arguments, sort_keys=True, ensure_ascii=False))
    if key in seen:
        HEALTH.duplicate_tools += 1
        return {"ok": False, "error": "duplicate tool call ignored"}
    seen.add(key)
    try:
        result = execute(call.name, call.arguments)
    except Exception:
        return {"ok": False, "error": "tool failed"}
    if not isinstance(result, dict):
        return {"ok": False, "error": "tool returned an invalid result"}
    return result


async def run_turn(
    messages: list,
    *,
    tools: list | None = None,
    execute=None,
    json_mode: bool = False,
    temperature: float = 0.4,
    accept=None,
) -> Turn | None:
    """Try each provider with the same messages. A later provider sees the original context."""
    HEALTH.outcome = "pending"
    order = provider_order()
    if not order:
        HEALTH.outcome = "unavailable"
        print("AI provider=none outcome=unavailable")
        return None
    first = order[0]
    for name in order:
        if _in_cooldown(name):
            print(f"AI provider={name} skipped reason=cooldown")
            continue
        local = json.loads(json.dumps(messages))
        seen: set[tuple] = set()
        turn: Turn | None = None
        failed = False
        for _round in range(3):
            turn = await _attempt(name, local, tools, json_mode, temperature)
            if turn is None:
                failed = True
                break
            if not turn.tool_calls or execute is None:
                break
            local.append({
                "role": "assistant",
                "content": turn.text or "",
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments, ensure_ascii=False),
                        },
                    }
                    for call in turn.tool_calls
                ],
            })
            for call in turn.tool_calls:
                result = _safe_execute(execute, call, seen)
                local.append({
                    "role": "tool",
                    "name": call.name,
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False),
                })
            turn = None
        if failed or turn is None or not (turn.text or "").strip():
            continue
        if accept is not None and not accept(turn.text or ""):
            print(f"AI provider={name} failed status=invalid")
            HEALTH.failed_requests += 1
            HEALTH.row(name)["failures"] += 1
            continue
        _clear_quota(name)
        stamp = datetime.now(timezone.utc).isoformat()
        row = HEALTH.row(name)
        row["requests"] += 1
        row["tokens"] += turn.prompt_tokens + turn.completion_tokens
        row["last_success_at"] = stamp
        HEALTH.requests_today += 1
        HEALTH.prompt_tokens += turn.prompt_tokens
        HEALTH.completion_tokens += turn.completion_tokens
        HEALTH.last_success_at = stamp
        HEALTH.active_provider = name
        HEALTH.active_model = turn.model
        HEALTH.outcome = "ok"
        if name != first:
            HEALTH.fallback_count += 1
        print(f"AI provider={name} model={turn.model} fallback={str(name != first).lower()}")
        return turn
    HEALTH.outcome = "unavailable"
    print("AI provider=none outcome=unavailable")
    return None
