"""Daily auto-sync picks only stocks whose latest exchange session is final."""

from datetime import UTC, date, datetime

import pandas as pd
import pytest
from sqlalchemy import select

from app.domain.models.models import Stock
from app.services import eod_sync
from tests.conftest import TestSessionLocal

# XIDX closes at 08:50 UTC (15:50 WIB); with a 120-minute delay data is final at 10:50 UTC.
WED_MORNING = datetime(2026, 12, 9, 3, 0, tzinfo=UTC)
WED_EVENING = datetime(2026, 12, 9, 11, 0, tzinfo=UTC)
TUE_FINAL = datetime(2026, 12, 8, 10, 55, tzinfo=UTC)
FRI_FINAL = datetime(2026, 12, 11, 11, 0, tzinfo=UTC)
SATURDAY = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def stock(ticker="BBCA.JK", exchange="JKT", fetched=None, active=True):
    return Stock(
        ticker=ticker,
        company_name=ticker,
        exchange=exchange,
        publication_delay_minutes=120,
        data_fetched_at=fetched,
        is_active=active,
    )


@pytest.fixture(autouse=True)
def clear_retry_state():
    eod_sync._retry_after.clear()
    yield
    eod_sync._retry_after.clear()


def test_idx_stock_waits_for_session_close_plus_delay():
    item = stock(fetched=TUE_FINAL)
    assert not eod_sync.needs_sync(item, WED_MORNING)
    assert eod_sync.needs_sync(item, WED_EVENING)


def test_weekend_does_not_resync_friday_data():
    assert not eod_sync.needs_sync(stock(fetched=FRI_FINAL), SATURDAY)
    assert eod_sync.needs_sync(stock(fetched=None), SATURDAY)


def test_late_provider_data_is_rechecked_hourly_for_a_limited_window():
    """Diambil setelah sesi final tetapi bar sesi itu belum ada: coba lagi tiap jam, lalu berhenti."""
    item = stock(fetched=WED_EVENING)
    tuesday, wednesday = date(2026, 12, 8), date(2026, 12, 9)
    assert not eod_sync.needs_sync(item, datetime(2026, 12, 9, 11, 30, tzinfo=UTC), tuesday)
    assert eod_sync.needs_sync(item, datetime(2026, 12, 9, 12, 5, tzinfo=UTC), tuesday)
    assert not eod_sync.needs_sync(item, datetime(2026, 12, 9, 12, 5, tzinfo=UTC), wednesday)
    # Lewat 12 jam dari sesi final (mis. libur yang tidak ada di kalender): berhenti mencoba.
    assert not eod_sync.needs_sync(item, datetime(2026, 12, 9, 23, 30, tzinfo=UTC), tuesday)
    # Tanpa tanggal bar, perilaku lama: hanya waktu fetch yang dipakai.
    assert not eod_sync.needs_sync(item, datetime(2026, 12, 9, 12, 5, tzinfo=UTC))


@pytest.mark.asyncio
async def test_sync_next_due_rechecks_stock_missing_the_final_session(db_session, monkeypatch):
    from app.domain.models.models import DailyPrice

    db_session.add(stock("BBCA.JK", fetched=WED_EVENING))
    db_session.add(
        DailyPrice(
            stock_ticker="BBCA.JK",
            trading_date=date(2026, 12, 8),
            open=100,
            high=110,
            low=90,
            close=105,
            volume=1000,
        )
    )
    await db_session.commit()
    calls = []

    async def fake_sync(ticker, db, **_):
        calls.append(ticker)

    monkeypatch.setattr("app.api.routers.stocks.do_sync_stock", fake_sync)
    assert await eod_sync.sync_next_due(TestSessionLocal, WED_EVENING) is None
    later = datetime(2026, 12, 9, 12, 5, tzinfo=UTC)
    assert await eod_sync.sync_next_due(TestSessionLocal, later) == "BBCA.JK"
    assert calls == ["BBCA.JK"]


def test_today_bar_is_kept_only_once_the_session_is_final(monkeypatch):
    """Bar hari ini disimpan setelah penutupan + delay; sebelumnya masih bisa parsial."""
    from app.core.config import settings
    from app.infrastructure.market_data import completed_sessions

    monkeypatch.setattr(settings, "EOD_PUBLICATION_DELAY_MINUTES", 120)
    index = pd.DatetimeIndex(["2026-12-08", "2026-12-09"])
    frame = pd.DataFrame({"Close": [100.0, 101.0]}, index=index.tz_localize("Asia/Jakarta"))
    closed_before_delay = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert list(completed_sessions(frame, WED_MORNING)["Close"]) == [100.0]
    assert list(completed_sessions(frame, closed_before_delay)["Close"]) == [100.0]
    assert list(completed_sessions(frame, WED_EVENING)["Close"]) == [100.0, 101.0]
    # Zona waktu tanpa kalender yang dikenal tetap konservatif: bar hari ini dibuang.
    other = pd.DataFrame({"Close": [100.0, 101.0]}, index=index.tz_localize("Europe/London"))
    evening = datetime(2026, 12, 9, 22, 0, tzinfo=UTC)
    assert list(completed_sessions(other, evening)["Close"]) == [100.0]


def test_unknown_exchange_refreshes_at_most_daily():
    assert not eod_sync.needs_sync(stock(exchange=None, fetched=WED_MORNING), WED_EVENING)
    assert eod_sync.needs_sync(stock(exchange=None, fetched=TUE_FINAL), WED_EVENING)


@pytest.mark.asyncio
async def test_sync_next_due_oldest_first_skips_inactive_and_backs_off(db_session, monkeypatch):
    db_session.add_all(
        [
            stock("BBCA.JK", fetched=TUE_FINAL),
            stock("BBRI.JK", fetched=datetime(2026, 12, 7, 11, 0, tzinfo=UTC)),
            stock("OLD.JK", fetched=None, active=False),
            stock("TLKM.JK", fetched=WED_EVENING),
        ]
    )
    await db_session.commit()

    calls = []

    async def fake_sync(ticker, db, **_):
        calls.append(ticker)
        if ticker == "BBRI.JK":
            raise RuntimeError("provider down")
        row = await db.get(Stock, ticker)
        row.data_fetched_at = WED_EVENING
        await db.commit()

    monkeypatch.setattr("app.api.routers.stocks.do_sync_stock", fake_sync)

    assert await eod_sync.sync_next_due(TestSessionLocal, WED_EVENING) == "BBRI.JK"
    # The failed ticker waits an hour; the next stale one is picked instead.
    assert await eod_sync.sync_next_due(TestSessionLocal, WED_EVENING) == "BBCA.JK"
    assert await eod_sync.sync_next_due(TestSessionLocal, WED_EVENING) is None
    assert calls == ["BBRI.JK", "BBCA.JK"]

    later = datetime(2026, 12, 9, 12, 5, tzinfo=UTC)
    assert await eod_sync.sync_next_due(TestSessionLocal, later) == "BBRI.JK"


@pytest.mark.asyncio
async def test_set_tier_script_upgrades_owner_case_insensitively(db_session):
    from app.core.security import hash_password
    from app.domain.models.models import User
    from scripts.set_tier import set_tier

    db_session.add(
        User(email="Owner@example.com", password_hash=hash_password("x" * 12), full_name="Owner")
    )
    await db_session.commit()

    assert await set_tier("owner@EXAMPLE.com", "premium", TestSessionLocal)
    assert not await set_tier("nobody@example.com", "premium", TestSessionLocal)
    async with TestSessionLocal() as db:
        user = await db.scalar(select(User).where(User.full_name == "Owner"))
        assert user.subscription_tier == "premium"


@pytest.mark.asyncio
async def test_sync_universe_continues_after_failures(db_session, monkeypatch):
    from fastapi import HTTPException

    from scripts.sync_universe import DEFAULT_TICKERS, sync_all

    assert len(DEFAULT_TICKERS) == len(set(DEFAULT_TICKERS))
    assert all(ticker.endswith(".JK") or ticker == "^JKSE" for ticker in DEFAULT_TICKERS)

    async def fake_sync(ticker, db, **_):
        if ticker == "BAD.JK":
            raise HTTPException(status_code=503, detail={"message": "Sumber data pasar gagal"})
        return {"total_days_synced": 10}

    monkeypatch.setattr("app.api.routers.stocks.do_sync_stock", fake_sync)
    lines = []
    failed = await sync_all(["AAA.JK", "BAD.JK", "CCC.JK"], TestSessionLocal, 0, lines.append)
    assert failed == ["BAD.JK"]
    assert lines[1] == "[2/3] BAD.JK: GAGAL - Sumber data pasar gagal"
    assert lines[2] == "[3/3] CCC.JK: 10 hari"
