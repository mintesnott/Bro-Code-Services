import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_device_key,
    hash_device_key,
    hash_password,
)
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import AdminUser, Category, Device, Product

TEST_DB = f"{settings.POSTGRES_DB}_test"
PHONE_FIELD = [{"key": "phone_number", "label": "Phone number", "required": True}]


@pytest_asyncio.fixture(scope="session")
async def engine():
    # Create the test database if it doesn't exist (needs a role allowed to CREATE DATABASE).
    admin_engine = create_async_engine(
        settings.DATABASE_URL.set(database="postgres"),
        isolation_level="AUTOCOMMIT", poolclass=NullPool,
    )
    async with admin_engine.connect() as conn:
        exists = await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB})
        if not exists:
            await conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    await admin_engine.dispose()

    eng = create_async_engine(settings.DATABASE_URL.set(database=TEST_DB), poolclass=NullPool)
    assert eng.url.database.endswith("_test"), "refusing to run tests against a non-test database"
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture(scope="session")
async def session_factory(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest_asyncio.fixture(autouse=True)
async def _clean_tables(engine):
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO admin_rotation (id) VALUES (1) "
                "ON CONFLICT (id) DO NOTHING"
            )
        )
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest_asyncio.fixture
async def db(session_factory):
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(session_factory):
    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


# ---------------------------------------------------------------- actors
@pytest_asyncio.fixture
async def make_admin(db):
    async def _make(role: str, telegram_id: int | None = None) -> dict:
        admin = AdminUser(
            email=f"{role}-{uuid.uuid4().hex[:8]}@test.local",
            full_name=f"Test {role}",
            password_hash=hash_password("unused-in-tests"),
            role=role,
            telegram_id=telegram_id,
        )
        db.add(admin)
        await db.commit()
        return {"Authorization": f"Bearer {create_access_token(str(admin.id))}"}
    return _make


@pytest_asyncio.fixture
async def super_h(make_admin):
    return await make_admin("super_admin")


@pytest_asyncio.fixture
async def admin_h(make_admin):
    return await make_admin("admin")


@pytest_asyncio.fixture
async def support_h(make_admin):
    return await make_admin("support")


@pytest_asyncio.fixture
def bot_h():
    return {"X-Bot-Key": settings.BOT_API_KEY}


@pytest_asyncio.fixture
async def make_device(db):
    async def _make(receiving_account_id=None) -> dict:
        key = generate_device_key()
        db.add(Device(name="test phone", key_hash=hash_device_key(key), receiving_account_id=receiving_account_id))
        await db.commit()
        return {"X-Device-Key": key}
    return _make


@pytest_asyncio.fixture
async def device_h(make_device):
    return await make_device()


@pytest_asyncio.fixture
async def catalog(db):
    root = Category(name="Ethio Telecom", slug="ethio-telecom")
    child = Category(name="Daily", slug="ethio-telecom-daily", parent=root)
    p5 = Product(
        category=child,
        name="5 Birr Daily",
        price=Decimal(5),
        input_fields=PHONE_FIELD,
        stock_quantity=1000,
    )
    p10 = Product(
        category=child,
        name="10 Birr Daily",
        price=Decimal(10),
        input_fields=PHONE_FIELD,
        stock_quantity=1000,
    )
    db.add_all([root, child, p5, p10])
    await db.commit()
    return SimpleNamespace(root=root, child=child, p5=p5, p10=p10)

@pytest.fixture(autouse=True)
def _test_defaults(monkeypatch):
    """Tests must not depend on the real .env values for these two settings."""
    monkeypatch.setattr(settings, "SMS_ALLOWED_SENDERS", "")
    monkeypatch.setattr(settings, "AUTO_VERIFY_MAX_AMOUNT", Decimal(1000))
    monkeypatch.setattr(settings, "ADMIN_IDS", "9001,9002,9003")