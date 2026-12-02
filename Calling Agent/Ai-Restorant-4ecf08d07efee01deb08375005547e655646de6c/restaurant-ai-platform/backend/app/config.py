import os
from pathlib import Path
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

def _env(name: str, default: str) -> str:
    value = (os.getenv(name) or "").strip()
    return value or default

@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "Restaurant AI Platform")
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./restaurant_ai.db")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    groq_api_key: str = _env("GROQ_API_KEY", "")
    groq_model: str = _env("GROQ_MODEL", "openai/gpt-oss-120b")
    gemini_api_key: str = _env("GEMINI_API_KEY", "")
    gemini_model: str = _env("GEMINI_MODEL", "gemini-3.5-flash")
    ai_primary_provider: str = _env("AI_PRIMARY_PROVIDER", "groq")
    ai_secondary_provider: str = _env("AI_SECONDARY_PROVIDER", "gemini")
    ai_last_fallback_provider: str = _env("AI_LAST_FALLBACK_PROVIDER", "ollama")
    ai_fallback_enabled: bool = _env("AI_FALLBACK_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    # primary = LLM understands first, rules validate orders; off = legacy rules only
    agent_mode: str = os.getenv("AGENT_MODE", "primary")
    demo_mode: bool = os.getenv("DEMO_MODE", "true").lower() == "true"
    whatsapp_enabled: bool = os.getenv("WHATSAPP_ENABLED", "false").lower() == "true"
    whatsapp_verify_token: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "change-this-to-a-long-random-value")
    whatsapp_app_secret: str = os.getenv("WHATSAPP_APP_SECRET", "")
    auth_secret: str = _env("AUTH_SECRET", "restaurant-ai-local-access-secret")
    super_access_code: str = _env("SUPER_ACCESS_CODE", "SUPER-ADMIN")
    voice_agent_api_key: str = _env("VOICE_AGENT_API_KEY", "")
    gateway_url: str = os.getenv("GATEWAY_URL", "http://127.0.0.1:8001").rstrip("/")
    bill_printer_name: str = os.getenv("BILL_PRINTER_NAME", "").strip()
    cors_origins: tuple = tuple(
        x.strip()
        for x in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if x.strip()
    )

settings = Settings()
