import asyncio
import logging
import sys
from datetime import UTC, datetime

from app.db.session import AsyncSessionLocal, engine
from app.services.orders import expire_stale_orders
from app.services.rewards import (
    expire_campaigns,
    expire_standalone_reward_claims,
)

log = logging.getLogger("expiry_runner")

JOBS = (
    ("campaigns", expire_campaigns),
    ("standalone_reward_claims", expire_standalone_reward_claims),
    ("stale_orders", expire_stale_orders),
)


async def run_expiry_jobs(
    *,
    limit: int = 100,
    now: datetime | None = None,
    session_factory=None,
    jobs=None,
) -> bool:
    now = datetime.now(UTC) if now is None else now
    session_factory = AsyncSessionLocal if session_factory is None else session_factory
    jobs = JOBS if jobs is None else jobs
    failed = False

    for name, operation in jobs:
        try:
            async with session_factory() as db:
                count = await operation(db, now=now, limit=limit)
                await db.commit()

            log.info("Expiry job '%s' completed: %s records processed.", name, count)
        except Exception:
            failed = True
            log.exception("Expiry job '%s' failed; its transaction was rolled back.", name)

    return not failed


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        success = await run_expiry_jobs()
        if not success:
            sys.exit(1)
        log.info("All expiry jobs completed successfully.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
