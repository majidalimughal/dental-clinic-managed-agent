"""Shared test fixtures.

* Unit tests need nothing external.
* DB tests use a real PostgreSQL test database (``TEST_DATABASE_URL``). If it
  can't be reached, those tests are skipped with a clear reason.
* The Anthropic API is never called. ``FakeManagedAgents`` stands in for it,
  so no API key is needed.
"""

from __future__ import annotations

import os

# Must be set before the app is imported. Real .env values are overridden.
os.environ["APP_ENV"] = "test"
os.environ["JWT_SECRET"] = "test-jwt-secret-that-is-long-enough-0123456789abcdef"
os.environ["ANTHROPIC_API_KEY"] = "test-key-not-real"
os.environ["ANTHROPIC_AGENT_ID"] = "agent_test"
os.environ["ANTHROPIC_ENVIRONMENT_ID"] = "env_test"
os.environ["ANTHROPIC_AGENT_VERSION"] = ""
os.environ["FRONTEND_URL"] = "http://localhost:3000"
os.environ["SESSION_BUDGET_USD"] = "10"
os.environ["STREAM_MAX_RECONNECTS"] = "3"
os.environ["LOG_LEVEL"] = "WARNING"

import asyncio  # noqa: E402
from collections.abc import AsyncIterator  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from app.agents.broadcaster import broadcaster  # noqa: E402
from app.agents.runner_registry import registry  # noqa: E402
from app.agents.session_runner import ResearchRunner  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db import session as db_session  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.models import User  # noqa: E402
from tests.fakes import FakeManagedAgents  # noqa: E402

get_settings.cache_clear()

ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "correct-horse-battery-staple"
CSRF = {"X-Requested-With": "DentalReach"}


def _test_db_url() -> str | None:
    return os.environ.get("TEST_DATABASE_URL") or (
        get_settings().test_database_url.get_secret_value() if get_settings().test_database_url else None
    )


@pytest_asyncio.fixture(scope="session")
async def db_url() -> AsyncIterator[str]:
    url = _test_db_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - environment dependent
        await engine.dispose()
        pytest.skip(f"PostgreSQL test database not reachable: {type(exc).__name__}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    yield url


@pytest_asyncio.fixture
async def db(db_url: str) -> AsyncIterator[AsyncSession]:
    """Fresh tables for every test. ``session_scope`` is routed to the test DB."""
    db_session.init_engine(db_url)
    engine = db_session.get_engine()
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    async with db_session.get_sessionmaker()() as session:
        yield session
    await registry.shutdown()
    await db_session.dispose_engine()


@pytest.fixture
def fake_client() -> FakeManagedAgents:
    return FakeManagedAgents()


@pytest.fixture
def use_fake_runner(fake_client: FakeManagedAgents) -> FakeManagedAgents:
    """Make the global registry build runners that talk to ``fake_client``."""
    original = registry.runner_factory

    def factory(project_id: int, settings):  # type: ignore[no-untyped-def]
        return ResearchRunner(
            project_id, client=fake_client, settings=settings, broadcaster=broadcaster, reconnect_base_delay=0.01
        )

    registry.runner_factory = factory
    import app.services.research_control as rc

    original_get = rc.get_anthropic_client
    rc.get_anthropic_client = lambda settings=None: fake_client  # type: ignore[assignment]
    yield fake_client
    registry.runner_factory = original
    rc.get_anthropic_client = original_get


@pytest_asyncio.fixture
async def app(db: AsyncSession):  # type: ignore[no-untyped-def]
    from app.main import create_app

    return create_app(reattach=False)


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:  # type: ignore[no-untyped-def]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest_asyncio.fixture
async def admin(db: AsyncSession) -> User:
    user = User(email=ADMIN_EMAIL, password_hash=hash_password(ADMIN_PASSWORD), is_active=True)
    db.add(user)
    await db.commit()
    return user


@pytest_asyncio.fixture
async def auth_client(client: httpx.AsyncClient, admin: User) -> httpx.AsyncClient:
    r = await client.post("/api/v1/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, headers=CSRF)
    assert r.status_code == 200, r.text
    return client


async def wait_for(predicate, within: float = 5.0, interval: float = 0.02):  # type: ignore[no-untyped-def]
    """Poll an async predicate until it returns truthy."""
    deadline = asyncio.get_running_loop().time() + within
    while True:
        result = await predicate()
        if result:
            return result
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(interval)
