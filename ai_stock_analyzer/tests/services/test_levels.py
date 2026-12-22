"""Saran level rencana dari support/resistance + ATR, dan status exit rencana."""

from datetime import date, timedelta

import pytest
from sqlalchemy import update

from app.domain.models.models import TechnicalIndicator
from app.services.levels import (
    Bar,
    LevelsUnavailableError,
    plan_status,
    suggest_levels,
    tick_size,
    to_tick,
)
from tests.support import login, seed_market

START = date(2026, 11, 2)


def bars(closes, spread=10):
    return [
        Bar(START + timedelta(days=i), close + spread, close - spread, close)
        for i, close in enumerate(closes)
    ]


# Turun ke swing low (low 950, hari ke-7), naik ke swing high (high 1160, hari ke-17),
# lalu kembali ke 1000.
SWING = [1100, 1080, 1060, 1040, 1020, 1000, 980, 960, 970, 990]
SWING += [1010, 1030, 1050, 1070, 1090, 1110, 1130, 1150, 1130, 1110]
SWING += [1090, 1070, 1050, 1030, 1010, 1000, 1005, 1000, 995, 1000]


def test_idx_tick_sizes():
    assert [tick_size(p, True) for p in (150, 300, 1500, 3000, 6000)] == [1, 2, 5, 10, 25]
    assert to_tick(937.5, True) == 935 and to_tick(1006.25, True, up=True) == 1010
    assert to_tick(5712, True) == 5700 and to_tick(12.345, False) == 12.34


def test_levels_use_nearest_support_and_resistance():
    result = suggest_levels(bars(SWING), atr=25, idx=True)
    assert result["entry"] == 1000
    # Stop 0,5 ATR di bawah swing low 950, dibulatkan ke bawah ke fraksi 5.
    assert result["stop"] == 935
    assert result["target"] == 1160
    assert (result["entry_low"], result["entry_high"]) == (990, 1010)
    assert result["support"] == {"price": 950, "date": START + timedelta(days=7)}
    assert result["reward_risk"] == pytest.approx(160 / 65)
    assert result["invalidation"] == "Penutupan di bawah support 950."
    assert "Stop 935: 0,5 ATR di bawah support 950" in result["notes"][1]
    assert "R/R 2,5" in result["notes"][2]


def test_levels_fall_back_to_atr_and_2r_without_swings():
    falling = list(range(1290, 990, -10))  # tiap hari low baru: tidak ada swing
    result = suggest_levels(bars(falling), atr=25, idx=True)
    assert result["support"] is None and result["resistance"] is None
    assert (result["stop"], result["target"]) == (950, 1100)
    assert "tidak ada swing low" in result["notes"][1]
    assert "2R dari entry" in result["notes"][2]


def test_levels_warn_about_a_closer_resistance():
    # Swing high kecil di 1050 sebelum close: R/R terlalu kecil, jadi target memakai 1160
    # tetapi resistance 1030 tetap disebut.
    closes = SWING[:25] + [1000, 1040, 1000, 990, 980, 985, 990, 1000]
    result = suggest_levels(bars(closes), atr=25, idx=True)
    # Support terdekat kini swing low 970 (hari ke-29): stop 955, risiko 45.
    assert (result["stop"], result["target"]) == (955, 1160)
    assert any("resistance lebih dekat 1.050" in note for note in result["notes"])


def test_levels_need_history_and_atr():
    with pytest.raises(LevelsUnavailableError):
        suggest_levels(bars(SWING[:5]), atr=25, idx=True)
    with pytest.raises(LevelsUnavailableError):
        suggest_levels(bars(SWING), atr=None, idx=True)


@pytest.mark.parametrize(
    "close, ema_50, state",
    [(940, 1000, "stop"), (1120, 1000, "target"), (990, 1005, "warning"), (1010, 990, "ok")],
)
def test_plan_status(close, ema_50, state):
    status = plan_status({"stop": 950, "target": 1100}, close, ema_50, date(2026, 12, 15))
    assert status["state"] == state
    assert status["market_as_of"] == "2026-12-15"


@pytest.mark.asyncio
async def test_levels_endpoint_and_plan_status(client, db_session):
    await seed_market(db_session)
    headers = await login(client, "levels@example.com")
    path = "/api/v1/trade-plans/levels?ticker=bbca.jk"
    missing_atr = await client.get(path, headers=headers)
    assert missing_atr.status_code == 422
    assert "ATR" in missing_atr.json()["detail"]
    await db_session.execute(update(TechnicalIndicator).values(atr_14=5))
    await db_session.commit()
    response = await client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    levels = response.json()
    assert levels["market_as_of"] == "2025-03-01"
    assert levels["stop"] < levels["entry_low"] <= levels["entry"] <= levels["entry_high"]
    assert levels["entry"] < levels["target"]
    plan = {
        "ticker": "BBCA.JK",
        "currency": "IDR",
        "capital": 10000000,
        "risk_pct": 1,
        "lot_size": 100,
        "horizon": "10 sesi",
        "reason": "Uji level otomatis",
        "invalidation": levels["invalidation"],
        **{k: levels[k] for k in ("entry_low", "entry_high", "entry", "stop", "target")},
    }
    created = await client.post("/api/v1/trade-plans", headers=headers, json=plan)
    assert created.status_code == 201, created.text
    assert created.json()["status"]["state"] in ("ok", "warning")
    hit = await client.post(
        "/api/v1/trade-plans",
        headers=headers,
        json={
            **plan,
            "stop": 110,
            "entry_low": 111,
            "entry": 112,
            "entry_high": 113,
            "target": 130,
        },
    )
    assert hit.status_code == 201, hit.text
    listed = (await client.get("/api/v1/trade-plans", headers=headers)).json()["data"]
    assert sorted(p["status"]["state"] for p in listed) == sorted(
        [created.json()["status"]["state"], "stop"]
    )


def test_entry_follows_the_idx_tick_even_when_adjusted_prices_do_not():
    """Harga yang disesuaikan dividen bisa berdesimal; order BEI tetap harus sesuai fraksi."""
    off_tick = [close + 6.84 for close in SWING[:-1]] + [13806.8388]
    result = suggest_levels(bars(off_tick), atr=25, idx=True)
    assert result["entry"] == 13800
    assert result["entry_low"] <= result["entry"] <= result["entry_high"]
    assert "13.806,84" in result["notes"][0]  # angka aslinya tetap dijelaskan
    us = suggest_levels(bars(SWING[:-1] + [1000.1234]), atr=25, idx=False)
    assert us["entry"] == 1000.12
