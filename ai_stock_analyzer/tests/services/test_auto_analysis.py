"""Analisis otomatis Watchlist: hanya data baru, dalam batas harian, dan tahan gangguan AI."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.core.errors import AnalysisError
from app.domain.models.models import (
    AIAnalysis,
    AlertEvent,
    AlertRule,
    AnalysisJob,
    DailyPrice,
    Stock,
    TechnicalIndicator,
    User,
    Watchlist,
)
from app.services import auto_analysis
from app.services.alerts import evaluate_alerts
from app.services.auto_analysis import enqueue_next
from app.services.jobs import process_one
from app.worker import product_worker
from tests.conftest import TestSessionLocal
from tests.support import MODEL_RESPONSE, login, seed_market

# Rabu 9 Des 2026, 11:00 UTC (18:00 WIB): sesi hari itu sudah final (15:50 WIB + 120 menit).
SESSION = date(2026, 12, 9)
EVENING = datetime(2026, 12, 9, 11, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = EVENING

    def __call__(self):
        return self.now

    def forward(self, **delta):
        self.now += timedelta(**delta)


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    for module in ("auto_analysis", "jobs", "quota", "eod_sync", "analysis_execution"):
        monkeypatch.setattr(f"app.services.{module}.utcnow", clock)
    return clock


@pytest.fixture
def provider(monkeypatch):
    provider = AsyncMock(return_value=MODEL_RESPONSE)
    monkeypatch.setattr("app.services.ai_service.call_claude_sonnet", provider)
    sync = AsyncMock(side_effect=AssertionError("data sudah terbaru, tidak perlu sync"))
    monkeypatch.setattr("app.api.routers.stocks.do_sync_stock", sync)
    return provider


@pytest_asyncio.fixture
async def owner(db_session):
    user = User(
        email="auto@example.com",
        password_hash="x",
        full_name="Auto Tester",
        subscription_tier="premium",
        auto_analysis_limit=3,
    )
    db_session.add(user)
    await db_session.commit()
    return user


async def watch(db, user, ticker, end=SESSION, fetched=EVENING - timedelta(minutes=5)):
    stock = await seed_market(db, ticker, revision="rev-" + ticker, end=end)
    stock.data_fetched_at = fetched
    db.add(Watchlist(user_id=user.id, stock_ticker=ticker))
    await db.commit()


async def analysed(db, ticker, day, provenance="real"):
    db.add(
        AIAnalysis(
            stock_ticker=ticker,
            analysis_date=day,
            recommendation="WAIT",
            confidence_score=60,
            ai_summary="Lama",
            generated_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC),
            provenance=provenance,
            model_name="model",
            data_revision=f"old-{day}",
        )
    )
    await db.commit()


async def jobs(db):
    db.expire_all()
    return (await db.scalars(select(AnalysisJob).order_by(AnalysisJob.created_at))).all()


@pytest.mark.asyncio
async def test_only_new_final_sessions_of_watchlist_stocks_are_analysed(
    db_session, clock, provider, owner
):
    await watch(db_session, owner, "BBCA.JK")
    await watch(db_session, owner, "BBRI.JK")
    await analysed(db_session, "BBRI.JK", SESSION)
    # Data belum memuat sesi terakhir: AI tidak boleh menilai harga kemarin sebagai hari ini.
    await watch(db_session, owner, "TLKM.JK", end=date(2026, 12, 8))
    # Sudah tersimpan tetapi tidak ada di Watchlist.
    await seed_market(db_session, "ASII.JK", end=SESSION)

    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    # Selama job masih mengantre, saham itu tidak dimasukkan dua kali.
    assert await enqueue_next(TestSessionLocal) is None
    assert await process_one(TestSessionLocal)
    assert await enqueue_next(TestSessionLocal) is None

    (job,) = await jobs(db_session)
    assert (job.status, job.automatic) == ("succeeded", True), job.error
    result = await db_session.get(AIAnalysis, job.result_id)
    assert (result.stock_ticker, result.analysis_date) == ("BBCA.JK", SESSION)
    assert provider.await_count == 1


@pytest.mark.asyncio
async def test_disabled_by_default_and_for_inactive_accounts(db_session, clock, provider, owner):
    await watch(db_session, owner, "BBCA.JK")
    for values in ({"auto_analysis_limit": 0}, {"auto_analysis_limit": 3, "is_active": False}):
        await db_session.execute(update(User).values(**values))
        await db_session.commit()
        assert await enqueue_next(TestSessionLocal) is None
    assert User(email="new@example.com").auto_analysis_limit in (None, 0)


@pytest.mark.asyncio
async def test_oldest_signals_first_within_the_daily_limit(db_session, clock, provider, owner):
    for ticker in ("AAAA.JK", "BBBB.JK", "CCCC.JK", "DDDD.JK", "EEEE.JK"):
        await watch(db_session, owner, ticker)
    await analysed(db_session, "AAAA.JK", date(2026, 12, 8))
    await analysed(db_session, "BBBB.JK", date(2026, 12, 1))
    await analysed(db_session, "CCCC.JK", date(2026, 12, 4))
    # Hasil sintetis lama bukan sinyal asli, jadi DDDD tetap dianggap belum pernah dianalisis.
    await analysed(db_session, "DDDD.JK", SESSION, provenance="legacy_unverified")

    order = []
    while ticker := await enqueue_next(TestSessionLocal):
        order.append(ticker)
        await process_one(TestSessionLocal)
        clock.forward(minutes=1)
    assert order == ["DDDD.JK", "EEEE.JK", "BBBB.JK"]  # berhenti di batas 3 saham

    # Lewat tengah malam WIB (17:00 UTC) batasnya baru; giliran berikutnya melanjutkan sisanya
    # dan batas baru itu langsung berlaku walaupun tanggal UTC belum berganti.
    await db_session.execute(update(User).values(auto_analysis_limit=1))
    await db_session.commit()
    clock.now = datetime(2026, 12, 9, 17, 1, tzinfo=UTC)
    assert await enqueue_next(TestSessionLocal) == "CCCC.JK"
    await process_one(TestSessionLocal)
    clock.forward(minutes=1)
    assert await enqueue_next(TestSessionLocal) is None


@pytest.mark.asyncio
async def test_failures_back_off_retry_last_and_stop_for_the_day(
    db_session, clock, provider, owner
):
    await watch(db_session, owner, "BBCA.JK")
    await watch(db_session, owner, "BBRI.JK")
    provider.side_effect = AnalysisError("AI_AUTH_FAILED", "Kunci ditolak", status=424)

    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    await process_one(TestSessionLocal)
    clock.forward(minutes=59)
    assert await enqueue_next(TestSessionLocal) is None
    clock.forward(minutes=2)
    # Saham yang belum dicoba didahulukan daripada yang baru gagal.
    assert await enqueue_next(TestSessionLocal) == "BBRI.JK"
    await process_one(TestSessionLocal)
    clock.forward(minutes=61)
    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    await process_one(TestSessionLocal)
    clock.forward(minutes=61)
    assert await enqueue_next(TestSessionLocal) is None  # tiga kegagalan: berhenti hari ini
    assert provider.await_count == 3

    provider.side_effect = None
    clock.now = datetime(2026, 12, 9, 17, 1, tzinfo=UTC)
    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    await process_one(TestSessionLocal)
    assert (await jobs(db_session))[-1].status == "succeeded"


@pytest.mark.asyncio
async def test_stocks_without_enough_history_do_not_hold_back_the_others(
    db_session, clock, provider, owner
):
    """Saham baru IPO gagal sebelum AI dipanggil; saham lain tetap jalan tanpa jeda satu jam."""
    for ticker in ("NEWA.JK", "NEWB.JK", "NEWC.JK", "ZZZZ.JK"):
        await watch(db_session, owner, ticker)
    await db_session.execute(
        update(TechnicalIndicator)
        .where(TechnicalIndicator.stock_ticker.like("NEW%"))
        .values(ema_50=None)
    )
    await db_session.commit()
    order = []
    while ticker := await enqueue_next(TestSessionLocal):
        order.append(ticker)
        await process_one(TestSessionLocal)
        clock.forward(minutes=1)
    assert order == ["NEWA.JK", "NEWB.JK", "NEWC.JK", "ZZZZ.JK"]
    done = await jobs(db_session)
    assert [job.status for job in done] == ["failed"] * 3 + ["succeeded"]
    assert done[0].error["code"] == "DATA_INSUFFICIENT"
    assert provider.await_count == 1


@pytest.mark.asyncio
async def test_job_that_expired_while_the_worker_was_off_is_queued_again(
    db_session, clock, provider, owner
):
    await watch(db_session, owner, "BBCA.JK")
    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    clock.forward(minutes=30)
    assert not await process_one(TestSessionLocal)
    assert (await jobs(db_session))[0].error["code"] == "QUEUE_EXPIRED"
    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    await process_one(TestSessionLocal)
    assert [job.status for job in await jobs(db_session)] == ["failed", "succeeded"]


@pytest.mark.asyncio
async def test_free_account_never_exceeds_its_own_quota(db_session, clock, provider, owner):
    await db_session.execute(
        update(User).values(
            subscription_tier="free", analysis_quota_used=2, last_quota_reset=SESSION
        )
    )
    await db_session.commit()
    await watch(db_session, owner, "BBCA.JK")
    await watch(db_session, owner, "BBRI.JK")
    assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
    await process_one(TestSessionLocal)
    assert await enqueue_next(TestSessionLocal) is None
    assert len(await jobs(db_session)) == 1


@pytest.mark.asyncio
async def test_missing_ai_key_is_reported_once_instead_of_failing_silently(
    db_session, clock, owner, monkeypatch, caplog
):
    await watch(db_session, owner, "BBCA.JK")
    monkeypatch.setattr(auto_analysis, "_missing_key_logged", False)
    monkeypatch.setattr("app.core.config.settings.ANTHROPIC_API_KEY", "")
    assert await enqueue_next(TestSessionLocal) is None
    assert await enqueue_next(TestSessionLocal) is None
    assert caplog.text.count("kunci API AI belum diisi") == 1
    assert not await jobs(db_session)


@pytest.mark.asyncio
async def test_worker_syncs_every_price_before_queueing_and_then_waits(monkeypatch):
    calls, due = [], ["BBCA.JK", "^JKSE"]

    async def fake_sync(factory):
        calls.append("sync")
        return due.pop() if due else None

    async def fake_enqueue(factory):
        calls.append("ai")
        return "BBCA.JK"

    monkeypatch.setattr(product_worker, "process_one", AsyncMock(return_value=False))
    monkeypatch.setattr("app.services.eod_sync.sync_next_due", fake_sync)
    monkeypatch.setattr("app.services.auto_analysis.enqueue_next", fake_enqueue)
    monkeypatch.setattr("app.services.alerts.evaluate_alerts", AsyncMock())
    next_check = 0.0
    for _ in range(5):
        _, next_check = await product_worker._tick(True, next_check)
    assert calls == ["sync", "sync", "sync", "ai"]  # lalu menunggu semenit


@pytest.mark.asyncio
async def test_settings_turn_it_on_without_touching_other_preferences(client, db_session):
    headers = await login(client)
    me = "/api/v1/auth/me"
    assert (await client.get(me, headers=headers)).json()["auto_analysis_limit"] == 0
    body = {"full_name": "R1 Tester", "notifications_enabled": True}
    saved = await client.patch(me, headers=headers, json={**body, "auto_analysis_limit": 5})
    assert saved.status_code == 200 and saved.json()["auto_analysis_limit"] == 5
    # Klien yang tidak mengirim kolom ini tidak mematikan pilihan pengguna.
    assert (await client.patch(me, headers=headers, json=body)).json()["auto_analysis_limit"] == 5
    assert (
        await client.patch(me, headers=headers, json={**body, "auto_analysis_limit": 500})
    ).status_code == 422


@pytest.mark.asyncio
async def test_signal_alert_fires_when_the_automatic_analysis_turns_to_buy(
    db_session, clock, provider, owner, monkeypatch
):
    """Hari 1 WAIT menjadi acuan alert; hari 2 AI otomatis menghasilkan BUY dan alert terkirim."""
    monkeypatch.setattr("app.services.market_metadata.utcnow", clock)
    monkeypatch.setattr("app.services.alerts.utcnow", clock)
    monkeypatch.setattr("app.core.config.settings.MARKET_CALENDAR_VERIFIED", True)
    monkeypatch.setattr("app.services.alerts.telegram_owner_id", AsyncMock(return_value=owner.id))
    telegram = AsyncMock(return_value=True)
    monkeypatch.setattr("app.services.alerts.send_telegram", telegram)
    await watch(db_session, owner, "BBCA.JK")
    await db_session.execute(update(Stock).values(publication_delay_minutes=120))
    db_session.add(AlertRule(user_id=owner.id, ticker="BBCA.JK", kind="signal", signal="BUY"))
    await db_session.commit()

    async def evening(signal):
        provider.return_value = {**MODEL_RESPONSE, "recommendation": signal}
        assert await enqueue_next(TestSessionLocal) == "BBCA.JK"
        await process_one(TestSessionLocal)
        async with TestSessionLocal() as db:
            await evaluate_alerts(db)
            return (await db.scalars(select(AlertEvent))).all()

    assert await evening("WAIT") == []
    clock.forward(days=1)
    day = {"stock_ticker": "BBCA.JK", "trading_date": date(2026, 12, 10)}
    db_session.add(DailyPrice(**day, open=100, high=120, low=90, close=110, volume=1000))
    db_session.add(TechnicalIndicator(**day, rsi_14=60, ema_50=100, smc_patterns={}))
    await db_session.execute(
        update(Stock).values(data_revision="rev-2", data_fetched_at=clock() - timedelta(minutes=5))
    )
    await db_session.commit()
    (event,) = await evening("BUY")
    assert (event.ticker, event.details["market_as_of"]) == ("BBCA.JK", "2026-12-10")
    assert "Sinyal AI baru BUY" in telegram.await_args.args[0]
