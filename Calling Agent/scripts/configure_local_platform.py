"""Create local-only platform settings for the Calling Agent demo."""

from __future__ import annotations

import os
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PLATFORM = ROOT / "Ai-Restorant-4ecf08d07efee01deb08375005547e655646de6c" / "restaurant-ai-platform"
ENV_PATH = PLATFORM / ".env"
EXAMPLE_PATH = PLATFORM / ".env.example"


def configure() -> None:
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    else:
        lines = EXAMPLE_PATH.read_text(encoding="utf-8").splitlines()
        lines = [
            "DATABASE_URL=sqlite:///./restaurant_ai.db" if line.startswith("DATABASE_URL=") else line
            for line in lines
        ]

    values: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            name, value = stripped.split("=", 1)
            values[name.strip()] = value.strip().strip("\"'")

    if not values.get("DATABASE_URL"):
        values["DATABASE_URL"] = "sqlite:///./restaurant_ai.db"
    generated = False
    if not values.get("VOICE_AGENT_API_KEY"):
        values["VOICE_AGENT_API_KEY"] = secrets.token_urlsafe(48)
        generated = True
    if not values.get("AUTH_SECRET"):
        values["AUTH_SECRET"] = secrets.token_urlsafe(48)
    if not values.get("MENU_IMAGE_DIR"):
        profile = Path(os.environ.get("USERPROFILE") or Path.home())
        values["MENU_IMAGE_DIR"] = str(
            profile / "AppData" / "Local" / "RestaurantAIPlatform" / "CallingAgent" / "menu-images"
        )

    keys = {line.split("=", 1)[0].strip() for line in lines if "=" in line and not line.lstrip().startswith("#")}
    updated = []
    for line in lines:
        name = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
        if name in {"DATABASE_URL", "VOICE_AGENT_API_KEY", "AUTH_SECRET", "MENU_IMAGE_DIR"}:
            updated.append(f"{name}={values[name]}")
        else:
            updated.append(line)
    for name in ("DATABASE_URL", "VOICE_AGENT_API_KEY", "AUTH_SECRET", "MENU_IMAGE_DIR"):
        if name not in keys:
            updated.append(f"{name}={values[name]}")

    ENV_PATH.write_text("\n".join(updated).rstrip() + "\n", encoding="utf-8")
    print("Local platform configuration is ready. Secrets were written to its ignored .env file.")
    print(f"Database mode: {'SQLite' if values['DATABASE_URL'].startswith('sqlite:') else 'existing configured database'}.")
    print("A shared local Calling Agent key is configured; its value was not displayed.")


if __name__ == "__main__":
    configure()
