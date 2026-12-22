"""The AI receives precomputed returns, 52-week range, volume, momentum, levels and index context."""

import json
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import ai_context
from app.services.ai_service import run_ai_analysis
from tests.support import MODEL_RESPONSE, login, seed_market


def bars(closes, volumes=None):
    start = date(2025, 1, 1)
    return [
        SimpleNamespace(
            trading_date=start + timedelta(days=i),
            open=close,
            high=close + 1,
            low=close - 1,
            close=close,
            volume=(volumes or [1000] * len(closes))[i],
        )
        for i, close in enumerate(closes)
    ]


def tech(**values):
    base = dict.fromkeys(
        ("rsi_14", "ema_20", "ema_50", "ema_200", "macd", "macd_signal", "atr_14", "obv")
    )
    return SimpleNamespace(**{**base, **values})


def test_price_summary_returns_range_and_volume():
    closes = [100 + i for i in range(260)]  # 100 .. 359
    volumes = [1000] * 259 + [3000]
    summary = ai_context.price_summary(bars(closes, volumes))

    assert summary["close"] == 359
    assert summary["returns_pct"]["5_sesi"] == round((359 / 354 - 1) * 100, 2)
    assert summary["returns_pct"]["250_sesi"] == round((359 / 109 - 1) * 100, 2)
    year = summary["range_52w"]
    assert year["sessions_available"] == 250
    assert (year["high"], year["low"]) == (360, 109)  # high/low of the last 250 bars
    assert year["position_pct"] == round((359 - 109) / (360 - 109) * 100, 1)
    assert summary["volume"] == {"last": 3000, "avg_20_sesi": 1000, "ratio_vs_avg_20": 3.0}


def test_short_history_reports_missing_values_instead_of_guessing():
    summary = ai_context.price_summary(bars([100, 101, 102]))
    assert summary["returns_pct"] == {
        "5_sesi": None,
        "20_sesi": None,
        "60_sesi": None,
        "250_sesi": None,
    }
    assert summary["volume"]["ratio_vs_avg_20"] is None
    assert summary["range_52w"]["sessions_available"] == 3

    indicators = ai_context.indicator_summary(102, [tech(rsi_14=50, ema_50=100)])
    assert indicators["trend"]["ema50_vs_ema200"] is None
    assert indicators["momentum"]["macd_cross_10_sesi"] is None
    assert indicators["volatility"]["atr_pct_of_close"] is None
    assert indicators["obv_20_sesi"] is None


def test_indicator_summary_trend_momentum_cross_and_obv():
    # MACD histogram turns positive between the 4th- and 3rd-last session: crossed 2 sessions ago.
    histogram = [-2] * 26 + [-1, 1, 2, 3]
    techs = [
        tech(
            rsi_14=40 + i,
            ema_20=95,
            ema_50=90 + i * 0.1,
            ema_200=80,
            macd=h,
            macd_signal=0,
            atr_14=4,
            obv=1000 + i * 10,
        )
        for i, h in enumerate(histogram)
    ]
    summary = ai_context.indicator_summary(100, techs)

    assert summary["trend"]["ema50_vs_ema200"] == "Uptrend"
    assert summary["trend"]["close_vs_ema_200_pct"] == 25.0
    assert summary["momentum"]["rsi_14"] == 69
    assert summary["momentum"]["rsi_14_5_sesi_lalu"] == 64
    assert summary["momentum"]["macd_cross_10_sesi"] == {"type": "bullish", "sessions_ago": 2}
    assert summary["volatility"]["atr_pct_of_close"] == 4.0
    assert summary["obv_20_sesi"] == "naik"


@pytest.mark.asyncio
async def test_analysis_prompt_includes_index_context_and_stores_summary(
    client, db_session, monkeypatch
):
    await seed_market(db_session)
    await seed_market(db_session, ticker="^JKSE", revision="index-1")
    provider = AsyncMock(return_value=MODEL_RESPONSE)
    monkeypatch.setattr("app.services.ai_service.call_claude_sonnet", provider)

    result = await run_ai_analysis("BBCA.JK", db_session)

    sent = json.loads(provider.await_args.args[1])
    assert sent["ticker"] == "BBCA.JK"
    assert sent["range_52w"]["sessions_available"] == 60
    assert len(sent["recent_sessions"]) == ai_context.RECENT_SESSIONS
    assert sent["benchmark"]["name"] == "IHSG"
    assert sent["benchmark"]["same_session_as_stock"] is True
    # Same seeded prices for both, so the stock neither beat nor lagged the index.
    assert sent["benchmark"]["stock_minus_index_return_pct"] == {"20_sesi": 0.0, "60_sesi": None}
    assert sent["levels"]  # either levels or the reason they are unavailable

    assert result["prompt_version"] == "technical-r1-v4"
    stored = result["input_context"]
    assert stored["benchmark"]["name"] == "IHSG"
    assert "recent_sessions" not in stored

    headers = await login(client)
    latest = (await client.get("/api/v1/stocks/BBCA.JK/analysis/latest", headers=headers)).json()
    assert latest["input_context"]["range_52w"]["sessions_available"] == 60


@pytest.mark.asyncio
async def test_missing_index_is_reported_to_the_model(db_session, monkeypatch):
    await seed_market(db_session)
    provider = AsyncMock(return_value=MODEL_RESPONSE)
    monkeypatch.setattr("app.services.ai_service.call_claude_sonnet", provider)

    await run_ai_analysis("BBCA.JK", db_session)

    benchmark = json.loads(provider.await_args.args[1])["benchmark"]
    assert benchmark["ticker"] == "^JKSE"
    # Quoted, because ^ is an escape character in the Windows Command Prompt.
    assert '"^JKSE"' in benchmark["unavailable"]


@pytest.mark.asyncio
async def test_index_data_arriving_later_invalidates_the_cached_analysis(
    client, db_session, monkeypatch
):
    await seed_market(db_session)
    provider = AsyncMock(return_value=MODEL_RESPONSE)
    monkeypatch.setattr("app.services.ai_service.call_claude_sonnet", provider)
    headers = await login(client)

    async def analyse():
        response = await client.post("/api/v1/analysis/BBCA.JK", headers=headers)
        assert response.status_code == 200, response.text
        return response.json()["result"]

    first = await analyse()
    assert "unavailable" in first["input_context"]["benchmark"]
    assert (await analyse())["id"] == first["id"]
    assert provider.await_count == 1

    await seed_market(db_session, ticker="^JKSE", revision="index-1")
    second = await analyse()
    assert second["id"] != first["id"]
    assert second["input_context"]["benchmark"]["as_of"] == "2025-03-01"
    assert (await analyse())["id"] == second["id"]
    assert provider.await_count == 2


@pytest.mark.asyncio
async def test_newer_index_sessions_are_ignored_until_the_stock_catches_up(db_session, monkeypatch):
    await seed_market(db_session)  # ends 2025-03-01
    await seed_market(db_session, ticker="^JKSE", revision="index-1", end=date(2025, 3, 4))
    provider = AsyncMock(return_value=MODEL_RESPONSE)
    monkeypatch.setattr("app.services.ai_service.call_claude_sonnet", provider)

    first = await run_ai_analysis("BBCA.JK", db_session)

    assert first["input_context"]["benchmark"]["as_of"] == "2025-03-01"
    assert first["input_context"]["benchmark"]["same_session_as_stock"] is True
    assert (await run_ai_analysis("BBCA.JK", db_session))["cached"] is True
    assert provider.await_count == 1


@pytest.mark.asyncio
async def test_index_is_searchable_but_not_part_of_the_stock_universe(client, db_session):
    await seed_market(db_session)
    await seed_market(db_session, ticker="^JKSE", revision="index-1")
    headers = await login(client)

    listed = (await client.get("/api/v1/stocks", headers=headers)).json()
    assert [s["ticker"] for s in listed["data"]] == ["BBCA.JK"]
    searched = (await client.get("/api/v1/stocks?q=JKSE", headers=headers)).json()
    assert [s["ticker"] for s in searched["data"]] == ["^JKSE"]
    screened = (await client.get("/api/v1/screener", headers=headers)).json()
    assert [row["ticker"] for row in screened["data"]] == ["BBCA.JK"]
    assert screened["coverage"]["registered_active"] == 1
