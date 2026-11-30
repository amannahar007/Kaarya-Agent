"""Centralized configuration loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Gemini Live API (server-side only)
    gemini_api_key: str = Field(default="")
    gemini_live_model: str = Field(default="gemini-2.5-flash-native-audio-preview-12-2025")
    gemini_voice_name: str = Field(default="Puck")

    # n8n Tool Gateway (server-side only)
    n8n_webhook_url: str = Field(default="")
    n8n_secret: str = Field(default="")
    n8n_timeout_seconds: float = Field(default=8.0)
    n8n_gateway_mode: str = Field(default="auto")  # auto | dukaan | orders
    use_local_csv_gateway: bool = Field(default=False)

    @property
    def resolved_gateway_mode(self) -> str:
        mode = self.n8n_gateway_mode.strip().lower()
        if mode in {"dukaan", "orders"}:
            return mode
        if "voice-agent-action" in self.n8n_webhook_url.lower():
            return "orders"
        return "dukaan"

    # Firebase Realtime Database
    firebase_rtdb_url: str = Field(default="https://kaarya-agent-default-rtdb.firebaseio.com")
    firebase_service_account_path: str = Field(default="")
    firebase_db_secret: str = Field(default="")

    # Security & Session Limits
    ws_auth_secret: str = Field(default="dev-ws-auth-secret-change-in-production")
    ws_token_ttl_seconds: int = Field(default=300)
    allowed_origins: str = Field(default="http://localhost:3000,https://dukaanvoice.in")
    max_session_seconds: int = Field(default=600)
    rate_limit_requests_per_minute: int = Field(default=60)
    store_transcripts: bool = Field(default=False)

    # Caching
    read_cache_ttl_seconds: int = Field(default=15)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
