"""Brute-force lockout and production configuration guards found in the market-readiness audit."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.config import Settings, settings
from app.domain.models.models import User
from tests.conftest import TestSessionLocal

EMAIL = "lockout@example.com"
PASSWORD = "Rahasia#2026"


async def _register(client: AsyncClient):
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": EMAIL, "password": PASSWORD, "full_name": "Lockout User"},
    )
    assert response.status_code == 201


async def _login(client: AsyncClient, password: str, ip: str = "10.0.0.1"):
    # Each attempt claims a different client IP: the lockout must not depend on it.
    return await client.post(
        "/api/v1/auth/token",
        json={"email": EMAIL, "password": password},
        headers={"X-Forwarded-For": ip},
    )


@pytest.mark.asyncio
async def test_repeated_failures_lock_account_even_with_correct_password(client: AsyncClient):
    await _register(client)
    limit = settings.LOGIN_MAX_FAILED_ATTEMPTS
    for attempt in range(limit - 1):
        assert (await _login(client, "wrong-password", f"10.0.0.{attempt}")).status_code == 401
    locked = await _login(client, "wrong-password", "10.0.1.1")
    assert locked.status_code == 429
    assert "dikunci" in locked.json()["detail"]
    assert int(locked.headers["Retry-After"]) == settings.LOGIN_LOCKOUT_MINUTES * 60

    # While locked, even the right password from a "new" IP is refused.
    assert (await _login(client, PASSWORD, "10.0.2.2")).status_code == 429


@pytest.mark.asyncio
async def test_lock_expires_and_success_resets_counter(client: AsyncClient):
    await _register(client)
    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS):
        await _login(client, "wrong-password")
    async with TestSessionLocal() as db:
        await db.execute(
            update(User)
            .where(User.email == EMAIL)
            .values(locked_until=datetime.now(UTC) - timedelta(seconds=1))
        )
        await db.commit()

    assert (await _login(client, PASSWORD)).status_code == 200
    async with TestSessionLocal() as db:
        user = await db.scalar(select(User).where(User.email == EMAIL))
        assert user.failed_login_attempts == 0
        assert user.locked_until is None

    # A fresh failure after success starts counting from zero again (no immediate lock).
    assert (await _login(client, "wrong-password")).status_code == 401


@pytest.mark.asyncio
async def test_unknown_email_is_generic_401(client: AsyncClient):
    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS + 1):
        response = await client.post(
            "/api/v1/auth/token", json={"email": "nobody@example.com", "password": "x" * 8}
        )
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_health_does_not_leak_environment_and_sets_headers(client: AsyncClient):
    response = await client.get("/health")
    assert response.json() == {"status": "healthy", "version": "1.0.0"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def _production(**overrides):
    values = {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql+asyncpg://app@db/app",
        "SYNC_DATABASE_URL": "postgresql+psycopg2://app@db/app",
        "SECRET_KEY": "a" * 64,
        "DEBUG": False,
        "DB_ECHO": False,
        "RATE_LIMIT_STORAGE_URI": "redis://redis:6379/3",
        "CORS_ORIGINS": "https://app.example.com",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_secure_production_settings_are_accepted_and_hide_docs():
    config = _production()
    assert config.is_production
    assert config.api_docs_enabled is False
    assert _production(ENABLE_API_DOCS=True).api_docs_enabled is True


@pytest.mark.parametrize(
    "override",
    [
        {"SECRET_KEY": "your_super_secret_key_change_this_in_production"},
        {"SECRET_KEY": "short"},
        {"DEBUG": True},
        {"DB_ECHO": True},
        {"DATABASE_URL": "sqlite+aiosqlite:///./prod.db"},
        {"RATE_LIMIT_STORAGE_URI": "memory://"},
        {"CORS_ORIGINS": "http://app.example.com"},
    ],
)
def test_insecure_production_settings_are_refused(override):
    with pytest.raises(ValidationError, match="Konfigurasi produksi tidak aman"):
        _production(**override)


def test_development_defaults_do_not_echo_sql():
    config = Settings(
        _env_file=None,
        DATABASE_URL="sqlite+aiosqlite:///./x.db",
        SYNC_DATABASE_URL="sqlite:///./x.db",
        SECRET_KEY="dev",
    )
    assert config.DEBUG is False
    assert config.DB_ECHO is False
    assert config.api_docs_enabled is True
