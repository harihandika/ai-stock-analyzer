"""
AI Stock Analyzer - Test Configuration (conftest.py)
Menyediakan fixtures yang dapat digunakan oleh semua test.
"""

import os

# Test tidak boleh memakai provider AI dan kunci asli dari .env pribadi (memakan kuota dan
# membuat hasil test bergantung pada mesin). Variabel lingkungan mengalahkan .env, dan ini
# harus dipasang sebelum app.core.config dimuat.
os.environ.update(
    {
        "AI_PROVIDER": "anthropic",
        "ANTHROPIC_API_KEY": "mock-key-for-testing",
        "GEMINI_API_KEY": "",
        "OPENAI_API_KEY": "",
        "TELEGRAM_BOT_TOKEN": "",
        "TELEGRAM_CHAT_ID": "",
        "TELEGRAM_OWNER_EMAIL": "",
    }
)

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool  # noqa: E402

from app.api.dependencies import get_db  # noqa: E402
from app.infrastructure.database import Base  # noqa: E402
from app.main import app  # noqa: E402

# Gunakan SQLite in-memory untuk testing (tidak butuh PostgreSQL)
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite:///./test.db")

test_engine = create_async_engine(
    TEST_DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False} if "sqlite" in TEST_DATABASE_URL else {},
    poolclass=NullPool,
)

TestSessionLocal = async_sessionmaker(
    bind=test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


@pytest_asyncio.fixture(scope="function")
async def db_session():
    """
    Fixture: Buat tabel baru untuk setiap test function, lalu hapus setelahnya.
    Ini memastikan test berjalan secara terisolasi.
    """
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with TestSessionLocal() as session:
        yield session

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture(scope="function")
async def client(db_session: AsyncSession):
    """
    Fixture: HTTP client AsyncClient untuk testing API endpoints.
    Override dependency get_db agar menggunakan test database.
    """

    async def override_get_db():
        # Each HTTP request owns its transaction; concurrency tests must not share a session.
        async with TestSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    from fastapi_cache import FastAPICache
    from fastapi_cache.backends.inmemory import InMemoryBackend

    FastAPICache.init(InMemoryBackend(), prefix="fastapi-cache")

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as ac:
        yield ac

    app.dependency_overrides.clear()
