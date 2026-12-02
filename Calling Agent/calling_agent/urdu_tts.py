"""Local Urdu speech synthesis using the Meta MMS Urdu VITS checkpoint.

The model and all cached weights stay under this workspace. The model's
license is CC-BY-NC-4.0; use it for local evaluation only unless separately
licensed for commercial use.
"""

from __future__ import annotations

import io
import os
import threading
import wave
from pathlib import Path

MODEL_ID = "facebook/mms-tts-urd-script_arabic"
WORKSPACE = Path(__file__).resolve().parents[1]
MODEL_CACHE = WORKSPACE / ".models" / "huggingface"
MODEL_CACHE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(MODEL_CACHE))

_model = None
_tokenizer = None
_lock = threading.Lock()
_audio_cache: dict[str, bytes] = {}


def load_model(*, allow_download: bool = False):
    global _model, _tokenizer
    if _model is not None and _tokenizer is not None:
        return _model, _tokenizer
    with _lock:
        if _model is None or _tokenizer is None:
            import torch
            from transformers import AutoTokenizer, VitsModel

            torch.set_num_threads(max(1, min(4, os.cpu_count() or 1)))
            _tokenizer = AutoTokenizer.from_pretrained(
                MODEL_ID, cache_dir=str(MODEL_CACHE), local_files_only=not allow_download,
            )
            _model = VitsModel.from_pretrained(
                MODEL_ID, cache_dir=str(MODEL_CACHE), local_files_only=not allow_download,
            )
            _model.eval()
    return _model, _tokenizer


def synthesize_urdu(text: str) -> bytes:
    """Generate a mono 16-bit WAV response locally, without sending text out."""
    import numpy as np
    import torch
    from calling_agent.urdu import prepare_urdu_speech

    speech_text = prepare_urdu_speech(text)
    cached = _audio_cache.get(speech_text)
    if cached is not None:
        return cached
    model, tokenizer = load_model()
    inputs = tokenizer(speech_text, return_tensors="pt")
    with torch.inference_mode():
        audio = model(**inputs).waveform.squeeze().cpu().numpy()
    pcm = np.clip(audio * 32767.0, -32768, 32767).astype("<i2", copy=False)

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(model.config.sampling_rate))
        wav.writeframes(pcm.tobytes())
    audio = buffer.getvalue()
    if len(_audio_cache) > 24:
        _audio_cache.clear()
    _audio_cache[speech_text] = audio
    return audio


def download_model() -> None:
    """Preload the tokenizer and model weights into the D: workspace cache."""
    try:
        load_model()
    except OSError:
        load_model(allow_download=True)
