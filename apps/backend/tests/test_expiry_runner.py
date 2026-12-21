from datetime import UTC, datetime

from app.scripts.run_expiry import run_expiry_jobs


class FakeSession:
    def __init__(self):
        self.committed = False
        self.rolled_back = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        if exc_type is not None and not self.committed:
            self.rolled_back = True
        return False

    async def commit(self):
        self.committed = True


class FakeSessionFactory:
    def __init__(self):
        self.sessions = []

    def __call__(self):
        session = FakeSession()
        self.sessions.append(session)
        return session


async def test_run_expiry_jobs_runs_each_job_in_its_own_session():
    now = datetime(2030, 1, 10, 12, 0, tzinfo=UTC)
    factory = FakeSessionFactory()
    calls = []

    async def operation(db, *, now, limit):
        calls.append((db, now, limit))
        return 2

    jobs = (
        ("first", operation),
        ("second", operation),
        ("third", operation),
    )

    success = await run_expiry_jobs(
        limit=25,
        now=now,
        session_factory=factory,
        jobs=jobs,
    )

    assert success is True
    assert len(factory.sessions) == 3
    assert all(session.committed for session in factory.sessions)
    assert all(not session.rolled_back for session in factory.sessions)
    assert [call[0] for call in calls] == factory.sessions
    assert all(call[1] is now for call in calls)
    assert all(call[2] == 25 for call in calls)


async def test_run_expiry_jobs_continues_after_failure_and_reports_failure():
    now = datetime(2030, 1, 10, 12, 0, tzinfo=UTC)
    factory = FakeSessionFactory()
    calls = []

    async def succeeds(db, *, now, limit):
        calls.append("success")
        return 1

    async def fails(db, *, now, limit):
        calls.append("failure")
        raise RuntimeError("Simulated expiry failure")

    success = await run_expiry_jobs(
        now=now,
        session_factory=factory,
        jobs=(
            ("first", succeeds),
            ("failing", fails),
            ("last", succeeds),
        ),
    )

    assert success is False
    assert calls == ["success", "failure", "success"]
    assert len(factory.sessions) == 3
    assert factory.sessions[0].committed is True
    assert factory.sessions[1].committed is False
    assert factory.sessions[1].rolled_back is True
    assert factory.sessions[2].committed is True
