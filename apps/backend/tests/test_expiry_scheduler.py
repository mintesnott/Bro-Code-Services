import asyncio

import pytest

from app.services.expiry_scheduler import expiry_scheduler_loop


async def test_expiry_scheduler_runs_immediately_and_waits_for_interval():
    calls = []
    sleeps = []

    async def run_once():
        calls.append("run")
        return True

    async def sleep(seconds):
        sleeps.append(seconds)
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await expiry_scheduler_loop(
            interval_seconds=300,
            run_once=run_once,
            sleep=sleep,
        )

    assert calls == ["run"]
    assert sleeps == [300]


async def test_expiry_scheduler_retries_after_a_failed_cycle():
    calls = []
    sleeps = []

    async def run_once():
        calls.append("run")
        if len(calls) == 1:
            raise RuntimeError("temporary failure")
        return True

    async def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await expiry_scheduler_loop(
            interval_seconds=300,
            run_once=run_once,
            sleep=sleep,
        )

    assert calls == ["run", "run"]
    assert sleeps == [300, 300]

async def test_fastapi_lifespan_starts_and_cancels_expiry_scheduler(monkeypatch):
    from app import main

    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def fake_scheduler():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    monkeypatch.setattr(main, "expiry_scheduler_loop", fake_scheduler)

    async with main.app.router.lifespan_context(main.app):
        await asyncio.wait_for(started.wait(), timeout=1)

    assert cancelled.is_set()

