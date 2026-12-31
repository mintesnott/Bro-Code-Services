import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# apps/bot/bot/config.py -> parents[3] is the project root that holds the shared .env
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    TELEGRAM_BOT_TOKEN: str
    BOT_API_KEY: str
    BACKEND_URL: str = "http://127.0.0.1:8000"
    MINIAPP_URL: str = ""  # HTTPS URL of the customer-facing Telegram Mini App
    SUPPORT_CONTACT: str = ""          # e.g. "@your_support_username"
    ADMIN_IDS: str = ""                # Telegram user ids of admins, comma separated, e.g. "123456789,987654321"
    CHANNEL_URL: str = ""              # e.g. "https://t.me/your_channel"  (button on the guide)
    CHANNEL1: str = ""
    CHANNEL2: str = ""
    REVIEWS_URL: str = ""              # e.g. "https://t.me/your_reviews_channel"
    LOGS_URL: str = ""                 # public link to the activity channel
    LOG_CHANNEL_ID: str = ""           # "@channelname" or "-100..."; the bot must be an admin there
    BOT_STATE_DB: str = "bot_state.db"  # small local file: language per user + orders being watched
    POLL_INTERVAL_SECONDS: int = 10

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )


@lru_cache
def get_settings() -> Settings:
    env_file = os.environ.get("BOT_ENV_FILE", str(PROJECT_ROOT / ".env.urbrocode"))
    return Settings(_env_file=env_file)
