from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/bot/bot/config.py -> parents[3] is the project root that holds the shared .env
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    TELEGRAM_BOT_TOKEN: str
    BOT_API_KEY: str
    BACKEND_URL: str = "http://127.0.0.1:8000"
    SUPPORT_CONTACT: str = ""          # e.g. "@your_support_username"
    BOT_STATE_DB: str = "bot_state.db"  # small local file: language per user + orders being watched
    POLL_INTERVAL_SECONDS: int = 10

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
