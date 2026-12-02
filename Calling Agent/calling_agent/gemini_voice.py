"""Gemini speech transcription and Roman Urdu speech generation."""

from __future__ import annotations

import base64
import os
import re
from pathlib import Path

import httpx

PLATFORM_ROOT = (
    Path(__file__).resolve().parents[1]
    / "Ai-Restorant-4ecf08d07efee01deb08375005547e655646de6c"
    / "restaurant-ai-platform"
)
API_ROOT = "https://generativelanguage.googleapis.com/v1beta"


class GeminiKeyMissing(RuntimeError):
    pass


class GeminiVoiceError(RuntimeError):
    pass


def _platform_setting(name: str, default: str = "") -> str:
    value = (os.getenv(name) or "").strip()
    if value:
        return value.strip("\"'")
    try:
        for line in (PLATFORM_ROOT / ".env").read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, content = line.split("=", 1)
                if key.strip() == name:
                    return content.strip().strip("\"'") or default
    except OSError:
        pass
    return default


def _api_key() -> str:
    key = _platform_setting("GEMINI_API_KEY")
    if not key or key.lower().startswith(("your_", "replace_", "change_")):
        raise GeminiKeyMissing(
            "Add GEMINI_API_KEY to the restaurant platform .env file to enable voice."
        )
    return key


def _request(model: str, payload: dict, timeout: float = 45.0) -> dict:
    key = _api_key()
    safe_model = re.sub(r"[^A-Za-z0-9_.-]", "", model)
    if not safe_model:
        raise GeminiVoiceError("The configured Gemini model name is invalid.")
    try:
        response = httpx.post(
            f"{API_ROOT}/models/{safe_model}:generateContent",
            headers={"x-goog-api-key": key},
            json=payload,
            timeout=httpx.Timeout(timeout, connect=10.0),
        )
    except httpx.RequestError as exc:
        raise GeminiVoiceError("Gemini could not be reached. Check the internet connection and try again.") from exc
    if not response.is_success:
        try:
            body = response.json()
            detail = body.get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        if response.status_code in {401, 403}:
            raise GeminiVoiceError("Gemini rejected the configured key. Check GEMINI_API_KEY in the platform .env file.")
        if response.status_code == 429:
            raise GeminiVoiceError("Gemini's request limit was reached. Wait briefly and try again.")
        safe_detail = str(detail)[:240]
        raise GeminiVoiceError(safe_detail or f"Gemini returned an error ({response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise GeminiVoiceError("Gemini returned an unreadable response.") from exc


def _interaction_request(model: str, payload: dict, timeout: float = 45.0) -> dict:
    key = _api_key()
    try:
        response = httpx.post(
            f"{API_ROOT}/interactions",
            headers={"x-goog-api-key": key},
            json={"model": model, **payload},
            timeout=httpx.Timeout(timeout, connect=10.0),
        )
    except httpx.RequestError as exc:
        raise GeminiVoiceError("Gemini could not be reached. Check the internet connection and try again.") from exc
    if not response.is_success:
        try:
            detail = response.json().get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        if response.status_code in {401, 403}:
            raise GeminiVoiceError("Gemini rejected the configured key. Check GEMINI_API_KEY in the platform .env file.")
        if response.status_code == 429:
            raise GeminiVoiceError("Gemini's request limit was reached. Wait briefly and try again.")
        raise GeminiVoiceError(str(detail)[:240] or f"Gemini returned an error ({response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise GeminiVoiceError("Gemini returned an unreadable response.") from exc


def _response_text(response: dict) -> str:
    candidates = response.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return " ".join(str(part.get("text", "")).strip() for part in parts if part.get("text")).strip()


def transcribe_roman_urdu(audio: bytes, mime_type: str, menu_terms: list[str]) -> str:
    """Transcribe Urdu/English speech, preserving restaurant menu names."""
    if not audio:
        return ""
    allowed_mime = mime_type.split(";", 1)[0].strip().lower()
    if allowed_mime not in {
        "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/aac",
    }:
        raise GeminiVoiceError("This browser's audio format is not supported. Try Chrome or Edge.")
    model = _platform_setting("GEMINI_MODEL", "gemini-3.5-flash")
    prompt = (
        "Transcribe only what the caller says in this restaurant-ordering call. "
        "Return one plain-text transcript. If they speak Urdu, write Urdu script. "
        "If they speak English, write English. Keep menu item names exactly as listed. "
        "Do not translate, answer, or guess unclear words. "
        "Menu names and terms: " + ", ".join(menu_terms[:100])
    )
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": allowed_mime, "data": base64.b64encode(audio).decode("ascii")}},
            ]
        }],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 256},
    }
    response = _request(model, payload)
    text = _response_text(response)
    if not text:
        raise GeminiVoiceError("I could not hear clear words. Please say that again more slowly.")
    return text


def synthesize_roman_urdu(text: str) -> bytes:
    """Speak Roman Urdu with Gemini's speech model; the API key stays server-side."""
    model = _platform_setting("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
    safe_text = text[:1800]
    payload = {
        "input": [{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": safe_text,
                "annotations": [{
                    "type": "speech_metadata",
                    "style": "Warm, clear Pakistani Urdu pronunciation, conversational and at a moderate pace. Read Roman Urdu naturally. Preserve English dish names.",
                }],
            }],
        }],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": "Kore"}]},
    }
    response = _interaction_request(model, payload)
    output_audio = response.get("output_audio") or {}
    encoded = output_audio.get("data") if isinstance(output_audio, dict) else None
    if not encoded:
        for step in reversed(response.get("steps") or []):
            if step.get("type") != "model_output":
                continue
            for part in step.get("content") or []:
                if part.get("type") == "audio" and part.get("data"):
                    encoded = part["data"]
                    break
            if encoded:
                break
    if encoded:
        try:
            return base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise GeminiVoiceError("Gemini returned invalid audio data.") from exc
    raise GeminiVoiceError("Gemini did not return speech audio. Check that the configured model supports speech output.")
