"""Track record must never use prices the user could not have traded at."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.domain.models.models import AIAnalysis, DailyPrice, Stock
from app.services import track_record as tr
from tests.support import login


def weekdays(start, count):
    days, day = [], start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


MONDAY = date(2026, 3, 2)
DAYS = weekdays(MONDAY, 30)


async def add_stock(db, ticker, opens, closes, exchange="IDX"):
    db.add(
        Stock(
            ticker=ticker,
            company_name="PT " + ticker,
            exchange=exchange,
            currency="IDR",
            market_source="Yahoo Finance",
            data_revision="r",
        )
    )
    for day, open_, close in zip(DAYS, opens, closes, strict=False):
        db.add(
            DailyPrice(
                stock_ticker=ticker,
                trading_date=day,
                open=open_,
                high=max(open_, close),
                low=min(open_, close),
                close=close,
                volume=1000,
            )
        )
    await db.commit()


def analysis(ticker, day_index, recommendation="BUY", hour_utc=11, **values):
    """Default: dibuat 18:00 WIB, setelah bursa tutup pada hari analisis."""
    day = DAYS[day_index]
    return AIAnalysis(
        **{
            "stock_ticker": ticker,
            "analysis_date": day,
            "recommendation": recommendation,
            "confidence_score": 70,
            "generated_at": datetime(day.year, day.month, day.day, hour_utc, tzinfo=UTC),
            "provenance": "real",
            "prompt_version": "v4",
            "data_revision": "r",
            **values,
        }
    )


def test_entry_is_the_first_open_after_the_analysis_was_made():
    # 01:30 UTC = 08:30 WIB: before the 09:00 open, so today's open is still reachable.
    assert tr.earliest_entry("IDX", datetime(2026, 3, 3, 1, 30, tzinfo=UTC)) == date(2026, 3, 3)
    # 09:00 WIB exactly and later: that open has passed.
    assert tr.earliest_entry("JKT", datetime(2026, 3, 3, 2, 0, tzinfo=UTC)) == date(2026, 3, 4)
    # 18:00 UTC is already the next calendar day in Jakarta (01:00 WIB), before its open.
    assert tr.earliest_entry("IDX", datetime(2026, 3, 3, 18, 0, tzinfo=UTC)) == date(2026, 3, 4)
    # Naive timestamps come back from SQLite and mean UTC.
    assert tr.earliest_entry("IDX", datetime(2026, 3, 3, 1, 30)) == date(2026, 3, 3)
    # Unknown exchange: never assume today's open was reachable.
    assert tr.earliest_entry("XYZ", datetime(2026, 3, 3, 1, 30, tzinfo=UTC)) == date(2026, 3, 4)


@pytest.mark.asyncio
async def test_return_runs_from_next_open_to_nth_close_against_the_index(db_session):
    # Signal on day 0 (close 100). Day 1 gaps up to open 110: the gap must not count as profit.
    opens = [100, 110] + [115] * 28
    closes = [100, 112, 113, 114, 115, 121] + [99] * 24
    await add_stock(db_session, "BBCA.JK", opens, closes)
    await add_stock(db_session, "^JKSE", [1000] * 30, [1000] * 5 + [1050] * 25)
    db_session.add(analysis("BBCA.JK", 0))
    await db_session.commit()

    record = await tr.track_record(db_session)

    (signal,) = record["signals"]
    assert signal["entry_date"] == DAYS[1]
    assert signal["entry_price"] == 110
    assert signal["sessions_elapsed"] == 29
    five, ten, twenty = signal["outcomes"]
    assert five["exit_date"] == DAYS[5]  # entry session counts as session 1
    assert five["return_pct"] == 10.0  # 110 -> 121, not 100 -> 121
    assert five["index_return_pct"] == 5.0
    assert five["excess_pct"] == 5.0
    assert five["hit"] is True
    assert ten["return_pct"] == -10.0 and ten["hit"] is False
    assert twenty["exit_date"] == DAYS[20]
    buy = next(s for s in record["summary"] if s["recommendation"] == "BUY")
    assert [h["hit_pct"] for h in buy["horizons"]] == [100.0, 0.0, 0.0]


@pytest.mark.asyncio
async def test_unfinished_signals_are_shown_but_not_scored(db_session):
    await add_stock(db_session, "BBCA.JK", [100] * 30, [101] * 30)
    db_session.add_all(
        [
            analysis("BBCA.JK", 26),  # entry day 27: only 3 sessions so far
            analysis("BBCA.JK", 29),  # last stored session: entry has not happened yet
        ]
    )
    await db_session.commit()

    record = await tr.track_record(db_session)

    waiting, running = record["signals"]
    assert (waiting["entry_date"], waiting["latest"], waiting["outcomes"]) == (None, None, [])
    assert running["sessions_elapsed"] == 3
    assert running["latest"]["return_pct"] == 1.0
    assert running["latest"]["excess_pct"] is None  # no index stored
    assert running["outcomes"] == []
    buy = next(s for s in record["summary"] if s["recommendation"] == "BUY")
    assert buy["signals"] == 2
    assert all(h["evaluated"] == 0 and h["hit_pct"] is None for h in buy["horizons"])


@pytest.mark.asyncio
async def test_repeat_analyses_for_the_same_entry_count_once_and_latest_wins(db_session):
    await add_stock(db_session, "BBCA.JK", [100] * 30, [101] * 30)
    friday = 4
    monday_morning = datetime(2026, 3, 9, 1, 0, tzinfo=UTC)  # 08:00 WIB, before the open
    db_session.add_all(
        [
            analysis("BBCA.JK", friday, "BUY"),
            analysis("BBCA.JK", friday, "WAIT", generated_at=monday_morning),
            analysis("BBCA.JK", friday + 1, "SELL"),  # Monday evening: a new entry on Tuesday
        ]
    )
    await db_session.commit()

    record = await tr.track_record(db_session)

    assert record["analyses"] == 3
    assert [(s["recommendation"], s["entry_date"]) for s in record["signals"]] == [
        ("SELL", DAYS[6]),
        ("WAIT", DAYS[5]),
    ]


@pytest.mark.asyncio
async def test_sell_is_right_when_price_falls_and_wait_is_never_scored(db_session):
    await add_stock(db_session, "DOWN.JK", [100] * 30, [95] * 30)
    db_session.add_all([analysis("DOWN.JK", 0, "SELL"), analysis("DOWN.JK", 8, "WAIT")])
    await db_session.commit()

    summary = {
        s["recommendation"]: s["horizons"][0]
        for s in (await tr.track_record(db_session))["summary"]
    }

    assert summary["SELL"]["hit_pct"] == 100.0
    assert summary["SELL"]["avg_return_pct"] == -5.0
    assert summary["WAIT"]["hit_pct"] is None
    assert summary["WAIT"]["avg_return_pct"] == -5.0


@pytest.mark.asyncio
async def test_endpoint_filters_pages_and_excludes_untrusted_rows(client, db_session):
    assert (await client.get("/api/v1/track-record")).status_code == 401
    headers = await login(client)
    empty = (await client.get("/api/v1/track-record", headers=headers)).json()
    assert (empty["signals"], empty["data"], empty["prompt_versions"]) == (0, [], [])

    await add_stock(db_session, "BBCA.JK", [100] * 30, [101] * 30)
    await add_stock(db_session, "TLKM.JK", [100] * 30, [99] * 30)
    await add_stock(db_session, "^JKSE", [1000] * 30, [1000] * 30)
    db_session.add_all(
        [
            analysis("BBCA.JK", 0, prompt_version="v3"),
            analysis("BBCA.JK", 3),
            analysis("TLKM.JK", 3, "WAIT"),
            analysis("TLKM.JK", 5, provenance="unknown"),
            analysis("^JKSE", 5),
        ]
    )
    await db_session.commit()

    async def get(query=""):
        response = await client.get("/api/v1/track-record" + query, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    everything = await get()
    assert everything["signals"] == 3
    assert everything["prompt_versions"] == ["v4", "v3"]
    assert {row["ticker"] for row in everything["data"]} == {"BBCA.JK", "TLKM.JK"}
    assert (await get("?ticker=tlkm.jk"))["signals"] == 1
    assert (await get("?prompt_version=v3"))["signals"] == 1

    # Filtering the list by signal must not hide the comparison rows in the summary.
    waits = await get("?recommendation=WAIT")
    assert [row["ticker"] for row in waits["data"]] == ["TLKM.JK"]
    assert waits["summary"] == everything["summary"]

    second = await get("?per_page=2&page=2")
    assert len(second["data"]) == 1
    assert second["pagination"] == {"page": 2, "per_page": 2, "total": 3, "total_pages": 2}
