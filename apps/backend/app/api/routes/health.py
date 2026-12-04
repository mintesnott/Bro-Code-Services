import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.db.session import engine

router = APIRouter(tags=["system"])


async def _check_db() -> str:
    try:
        async with engine.connect() as conn:
            await asyncio.wait_for(conn.execute(text("SELECT 1")), timeout=3)
        return "ok"
    except (SQLAlchemyError, TimeoutError):
        return "unavailable"


async def _check_redis() -> str:
    client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        await client.ping()
        return "ok"
    except RedisError:
        return "unavailable"
    finally:
        await client.aclose()


@router.get("/health")
async def liveness():
    """Is the process up? Does not touch dependencies."""
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness():
    """Can it actually serve traffic? 503 if the database or Redis is down."""
    checks = {"database": await _check_db(), "redis": await _check_redis()}
    ok = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ready" if ok else "degraded", **checks},
    )