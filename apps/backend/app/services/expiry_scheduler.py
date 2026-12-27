"""Periodic background execution of expiry jobs."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from app.scripts.run_expiry import run_expiry_jobs

log = logging.getLogger("expiry_scheduler")

EXPIRY_INTERVAL_SECONDS = 5 * 60


async def expiry_scheduler_loop(
    *,
    interval_seconds: int = EXPIRY_INTERVAL_SECONDS,
    run_once: Callable[[], Awaitable[bool]] = run_expiry_jobs,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Run expiry jobs immediately and repeat at the configured interval."""
    while True:
        try:
            success = await run_once()
            if not success:
                log.error("One or more expiry jobs failed; they will be retried next cycle.")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Expiry scheduler cycle failed; retrying next cycle.")

        await sleep(interval_seconds)
