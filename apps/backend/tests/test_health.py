async def test_liveness(client):
    r = await client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


async def test_readiness_returns_503_when_a_dependency_is_down(client, monkeypatch):
    from app.api.routes import health

    async def up():
        return "ok"

    async def down():
        return "unavailable"

    monkeypatch.setattr(health, "_check_db", up)
    monkeypatch.setattr(health, "_check_redis", down)
    r = await client.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["redis"] == "unavailable" and r.json()["status"] == "degraded"

    monkeypatch.setattr(health, "_check_redis", up)
    assert (await client.get("/health/ready")).status_code == 200