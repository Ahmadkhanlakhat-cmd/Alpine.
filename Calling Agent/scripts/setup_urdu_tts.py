"""Download and cache the local Urdu voice model under this project."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from calling_agent.urdu_tts import download_model


if __name__ == "__main__":
    print("Downloading/loading the Urdu voice model into .models\\huggingface …")
    download_model()
    print("Urdu voice model is ready. It runs locally when the agent speaks Urdu.")
