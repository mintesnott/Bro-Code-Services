from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    APP_NAME: str = "Bro Code 5G API"
    APP_VERSION: str = "0.1.0"
    DEBUG: bool = True

    POSTGRES_DB: str
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str

    REDIS_PASSWORD: str

    JWT_SECRET: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    TELEGRAM_BOT_TOKEN: str = ""
    MINIAPP_AUTH_MAX_AGE_SECONDS: int = 900
    MINIAPP_SESSION_EXPIRE_MINUTES: int = 720
    MINIAPP_DEV_AUTH_ENABLED: bool = False
    MINIAPP_DEV_AUTH_CUSTOMER_ID: UUID | None = None
    DB_ECHO: bool = False

    BOT_API_KEY: str
    FRONTEND_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"
    ADMIN_IDS: str = ""  # shared Telegram admin IDs, comma-separated
    ORDER_EXPIRY_MINUTES: int = 30
    RECEIVED_AT_TOLERANCE_MINUTES: int = 10

    SMS_ALLOWED_SENDERS: str = ""   # comma-separated sender names, e.g. "CBE,127"; empty = accept any
    AUTO_VERIFY_MAX_AMOUNT: Decimal = Decimal(30000)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def DATABASE_URL(self) -> str:
        from sqlalchemy.engine import URL

        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host="localhost",
            port=5432,
            database=self.POSTGRES_DB,
        )

    @property
    def REDIS_URL(self) -> str:
        from urllib.parse import quote

        password = quote(self.REDIS_PASSWORD, safe="")
        return f"redis://:{password}@localhost:6379/0"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()