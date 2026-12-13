"""Account deletion removes personal data, keeps shared data and other accounts intact."""

import pytest
from sqlalchemy import func, select

from app.domain.models.models import (
    AlertRule,
    RefreshToken,
    Stock,
    TradePlan,
    User,
    Watchlist,
)
from tests.conftest import TestSessionLocal
from tests.support import login, seed_market

PLAN = {
    "ticker": "BBCA.JK",
    "currency": "IDR",
    "entry_low": 990,
    "entry_high": 1010,
    "entry": 1000,
    "stop": 950,
    "target": 1100,
    "capital": 10000000,
    "risk_pct": 1,
    "lot_size": 100,
    "horizon": "10 sesi",
    "reason": "Pantau volume",
    "invalidation": "Harga di bawah support",
}


async def _fill(client, headers):
    assert (
        await client.post("/api/v1/stocks/watchlist", headers=headers, json={"ticker": "BBCA.JK"})
    ).status_code in (200, 201)
    assert (
        await client.post(
            "/api/v1/alerts",
            headers=headers,
            json={"ticker": "BBCA.JK", "kind": "price", "direction": "above", "threshold": 1100},
        )
    ).status_code == 201
    assert (await client.post("/api/v1/trade-plans", headers=headers, json=PLAN)).status_code == 201


async def _count(model, *where):
    async with TestSessionLocal() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


@pytest.mark.asyncio
async def test_delete_account_requires_password_and_confirmation(client, db_session):
    headers = await login(client, "keep@example.com")
    wrong = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        headers=headers,
        json={"password": "not-the-password", "confirmation": "HAPUS"},
    )
    assert wrong.status_code == 400
    unconfirmed = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        headers=headers,
        json={"password": "test-password-123", "confirmation": "ya"},
    )
    assert unconfirmed.status_code == 422
    assert (await client.get("/api/v1/auth/me", headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_delete_account_erases_personal_data_only(client, db_session):
    await seed_market(db_session)
    owner = await login(client, "erase-me@example.com")
    other = await login(client, "stay@example.com")
    await _fill(client, owner)
    await _fill(client, other)

    response = await client.request(
        "DELETE",
        "/api/v1/auth/me",
        headers=owner,
        json={"password": "test-password-123", "confirmation": "HAPUS"},
    )
    assert response.status_code == 200, response.text

    # The old access token is dead and the e-mail can no longer sign in.
    assert (await client.get("/api/v1/auth/me", headers=owner)).status_code == 401
    relogin = await client.post(
        "/api/v1/auth/token",
        json={"email": "erase-me@example.com", "password": "test-password-123"},
    )
    assert relogin.status_code == 401

    assert await _count(User, User.email == "erase-me@example.com") == 0
    for model in (Watchlist, AlertRule, TradePlan, RefreshToken):
        assert await _count(model) == 1, model.__name__  # only the other account's row
    assert await _count(Stock) == 1  # shared market data is untouched
    assert (await client.get("/api/v1/auth/me", headers=other)).status_code == 200
