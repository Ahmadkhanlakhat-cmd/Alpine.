"""Local browser voice console backed by the Restaurant AI Platform API."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from calling_agent.conversation import ConversationService
from calling_agent.gemini_voice import (
    GeminiKeyMissing,
    GeminiVoiceError,
    synthesize_roman_urdu,
    transcribe_roman_urdu,
)
from calling_agent.platform_client import PlatformAPIError, PlatformClient, PlatformOrderBook

app = FastAPI(title="Restaurant Calling Agent", version="0.3.0")


@app.on_event("startup")
def warm_urdu_voice() -> None:
    """Load the Urdu voice before the first reply so speech starts sooner."""
    import threading

    def _load() -> None:
        try:
            from calling_agent.urdu_tts import load_model
            load_model()
        except Exception:
            return

    threading.Thread(target=_load, name="urdu-voice", daemon=True).start()
platform_client = PlatformClient()
service = ConversationService(order_book=PlatformOrderBook(platform_client))
STATIC_DIR = Path(__file__).parent / "static"
MAX_AUDIO_BYTES = 10 * 1024 * 1024


class StartCallRequest(BaseModel):
    called_number: str = Field(min_length=5, max_length=32, description="Restaurant destination number")
    language: str = Field(default="en", pattern="^(auto|en|ur)$")
    category: str = Field(default="", max_length=80)


class TurnRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000, description="Caller transcription")


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1800, description="Roman Urdu reply to speak")


@app.get("/", include_in_schema=False)
def voice_console() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, object]:
    platform = platform_client.health()
    return {
        "status": "ok" if platform["status"] == "connected" else "degraded",
        "mode": "shared_platform_api",
        "languages": ["en", "ur"],
        "platform": platform,
    }


@app.get("/restaurants")
def restaurants() -> list[dict[str, str]]:
    """Return only destinations configured in the shared platform."""
    try:
        return platform_client.restaurants()
    except PlatformAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


def _restaurant_or_error(called_number: str):
    try:
        restaurant = platform_client.load_restaurant(called_number)
    except PlatformAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No restaurant is configured for this number")
    return restaurant


@app.get("/categories")
def categories(called_number: str) -> list[dict[str, str]]:
    """Menu categories stored for the restaurant reached by this phone number."""
    restaurant = _restaurant_or_error(called_number)
    return [{"name": name} for name in restaurant.categories]


@app.get("/menu")
def menu(called_number: str, category: str = "") -> dict[str, object]:
    """Available database items, filtered to one category when one is selected."""
    restaurant = _restaurant_or_error(called_number)
    selected = category.strip()
    items = []
    for item in restaurant.items:
        if not item.available:
            continue
        if selected and item.category.casefold() != selected.casefold():
            continue
        items.append({
            "name": item.name,
            "category": item.category,
            "sizes": list(item.size_labels.values()) or ([] if item.price is None else ["one size"]),
        })
    return {
        "restaurant": restaurant.name,
        "category": selected,
        "count": len(items),
        "items": items[:30],
    }


@app.post("/calls", status_code=201)
def start_call(request: StartCallRequest) -> dict[str, str]:
    try:
        restaurant = platform_client.load_restaurant(request.called_number)
    except PlatformAPIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    if restaurant is None:
        raise HTTPException(status_code=404, detail="No restaurant is configured for this number")
    session, reply = service.start(
        restaurant,
        called_number=request.called_number,
        language=request.language,
        category=request.category,
    )
    return {"call_id": session.id, "restaurant": restaurant.name, "state": session.state,
            "language": session.language, "reply": reply}


@app.post("/calls/{call_id}/turn")
def call_turn(call_id: str, request: TurnRequest) -> dict[str, str]:
    try:
        reply, session = service.turn(call_id, request.text)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    result = {"call_id": session.id, "state": session.state,
              "language": session.language, "reply": reply}
    if session.last_order:
        result["order_id"] = str(session.last_order.platform_id or session.last_order.id)
        result["order_number"] = session.last_order.id
        result["total"] = str(session.last_order.total)
    return result


@app.post("/speech/transcribe")
async def transcribe_speech(
    request: Request,
    x_call_id: str = Header(alias="X-Call-ID"),
) -> dict[str, str]:
    """Transcribe a short recording with Gemini, biased by this live menu."""
    session = service.sessions.get(x_call_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Call session not found")
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("audio/"):
        raise HTTPException(status_code=415, detail="Send a microphone recording")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Recording is too long. Please try a shorter phrase.")
    audio = await request.body()
    if not audio:
        raise HTTPException(status_code=400, detail="The recording was empty")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Recording is too long. Please try a shorter phrase.")

    terms = [session.restaurant.name, *session.restaurant.categories]
    for item in session.restaurant.items:
        if item.available:
            terms.append(item.name)
            terms.extend(item.size_labels.values())
            terms.extend(addon for addon, _price in item.addons)
    try:
        transcript = await run_in_threadpool(
            transcribe_roman_urdu, audio, content_type, list(dict.fromkeys(terms))
        )
    except GeminiKeyMissing as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GeminiVoiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"text": transcript}


@app.post("/speech/urdu")
async def speak_urdu(request: SpeechRequest) -> Response:
    """Speak an Urdu reply with the local Urdu voice. The text never leaves this computer."""
    from calling_agent.urdu_tts import synthesize_urdu

    try:
        audio = await run_in_threadpool(synthesize_urdu, request.text)
    except OSError as exc:
        raise HTTPException(
            status_code=503,
            detail="The Urdu voice is not installed. Run scripts/setup_urdu_tts.py, then restart the calling agent.",
        ) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Urdu speech could not be generated.") from exc
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@app.post("/speech/roman-urdu")
async def speak_roman_urdu(request: SpeechRequest) -> Response:
    """Generate Roman Urdu speech; the Gemini key is read only on the server."""
    try:
        audio = await run_in_threadpool(synthesize_roman_urdu, request.text)
    except GeminiKeyMissing as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GeminiVoiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})
