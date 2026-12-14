"""Provenance is explicit; an unavailable exchange calendar is never guessed."""

import hashlib
import json
from datetime import UTC, datetime
from functools import lru_cache

import numpy as np
import pandas as pd

from app.core.config import settings

OHLC = ["open", "high", "low", "close"]


def tidy_ohlcv(frame: pd.DataFrame) -> pd.DataFrame | None:
    """Validasi histori OHLCV provider; None bila candle benar-benar rusak.

    Harga yang disesuaikan dividen (auto_adjust) membawa galat pembulatan float, misalnya
    high 7582.904297 vs close 7582.904297000001. Toleransi relatif 1e-9 menerima galat itu,
    tetapi selisih rupiah/sen tetap ditolak. Sisa galat dirapikan sehingga candle yang
    dikembalikan selalu konsisten (low <= open/close <= high). Dipakai sync dan backtest
    agar keduanya menerima data yang sama.
    """
    body_low = frame[["open", "close"]].min(axis=1)
    body_high = frame[["open", "close"]].max(axis=1)
    tolerance = body_high.abs() * 1e-9
    if (
        not np.isfinite(frame[[*OHLC, "volume"]].to_numpy(dtype=float)).all()
        or (frame[OHLC] <= 0).any().any()
        or (frame["volume"] < 0).any()
        or (frame["low"] > body_low + tolerance).any()
        or (frame["high"] < body_high - tolerance).any()
        or frame["trading_date"].duplicated().any()
    ):
        return None
    tidy = frame.copy()
    tidy["low"] = np.minimum(tidy["low"], body_low)
    tidy["high"] = np.maximum(tidy["high"], body_high)
    return tidy


def history_revision(frame: pd.DataFrame, provenance: dict | None = None) -> str:
    cols = ["trading_date", "open", "high", "low", "close", "volume"]
    data = frame[cols].sort_values("trading_date").copy()
    data["trading_date"] = pd.to_datetime(data["trading_date"]).dt.strftime("%Y-%m-%d")
    payload = data.to_json(orient="records", double_precision=10) + json.dumps(
        provenance or {}, sort_keys=True
    )
    return hashlib.sha256(payload.encode()).hexdigest()


@lru_cache(maxsize=8)
def exchange_calendar(name, year):
    import exchange_calendars as xc

    return xc.get_calendar(name, start=f"{year - 2}-01-01", end=f"{year + 1}-12-31")


EXCHANGE_CALENDARS = {
    "IDX": ("XIDX", "Asia/Jakarta"),
    "JK": ("XIDX", "Asia/Jakarta"),
    "JKT": ("XIDX", "Asia/Jakarta"),
    "NYSE": ("XNYS", "America/New_York"),
    "NASDAQ": ("XNYS", "America/New_York"),
    "NYQ": ("XNYS", "America/New_York"),
    "NMS": ("XNYS", "America/New_York"),
    "US": ("XNYS", "America/New_York"),
}


def calendar_for(exchange_name):
    """(kode exchange_calendars, timezone) atau None bila bursa tidak dikenal."""
    return EXCHANGE_CALENDARS.get((exchange_name or "").upper())


# Dipakai bila delay publikasi belum diisi di .env.
FALLBACK_DELAY_MINUTES = 120


def publication_delay(stock=None) -> int:
    for delay in (
        getattr(stock, "publication_delay_minutes", None),
        settings.EOD_PUBLICATION_DELAY_MINUTES,
    ):
        if delay is not None:
            return delay
    return FALLBACK_DELAY_MINUTES


def session_is_final(timezone_name, day, now=None) -> bool:
    """True bila `day` adalah sesi bursa (dikenali dari zona waktunya) yang sudah ditutup
    dan melewati delay publikasi, sehingga bar hariannya tidak lagi parsial.

    Zona waktu yang tidak dikenal atau hari tanpa sesi dianggap belum final.
    """
    code = next((c for c, tz in EXCHANGE_CALENDARS.values() if tz == timezone_name), None)
    if code is None:
        return False
    try:
        close = exchange_calendar(code, day.year).schedule["close"].get(pd.Timestamp(day))
    except (ValueError, KeyError, IndexError):
        return False
    if close is None:
        return False
    return close + pd.Timedelta(minutes=publication_delay()) <= pd.Timestamp(now or utcnow())


def session_status(stock, market_date, now=None):
    result = {
        "data_state": "unknown" if market_date else "unavailable",
        "market_status": "unknown",
        "session_timezone": None,
        "expected_market_date": None,
    }
    exchange = calendar_for(stock.exchange)
    if not exchange:
        return result
    result["session_timezone"] = exchange[1]
    delay = stock.publication_delay_minutes
    if not settings.MARKET_CALENDAR_VERIFIED or delay is None or delay < 0:
        return result
    now = pd.Timestamp(now or utcnow())
    try:
        cal = exchange_calendar(exchange[0], now.year)
        schedule = cal.schedule.loc[
            (now - pd.Timedelta(days=30)).date().isoformat() : now.date().isoformat()
        ]
        mature = schedule[schedule["close"] + pd.Timedelta(minutes=delay) <= now]
        if mature.empty:
            return result
        expected = mature.index[-1].date()
        result.update(
            expected_market_date=expected.isoformat(),
            market_status="open" if cal.is_open_on_minute(now.floor("min")) else "closed",
        )
        if market_date:
            result["data_state"] = (
                "fresh"
                if market_date == expected
                else "stale"
                if market_date < expected
                else "unknown"
            )
        return result
    except (ValueError, KeyError, IndexError):
        return result


def metadata(stock, market_date=None) -> dict:
    # Calendar-aware freshness is unknown until a verified exchange calendar is configured.
    return {
        "source": stock.market_source,
        "currency": stock.currency,
        "exchange": stock.exchange,
        "interval": "1d",
        "market_as_of": market_date.isoformat() if market_date else None,
        "fetched_at": as_utc(stock.data_fetched_at),
        "data_revision": stock.data_revision,
        **session_status(stock, market_date),
        "publication_delay_minutes": stock.publication_delay_minutes,
        "calendar_verified": settings.MARKET_CALENDAR_VERIFIED,
        "price_adjustment": stock.price_adjustment or "unknown",
        "volume_adjustment": stock.volume_adjustment or "unknown",
    }


def utcnow():
    return datetime.now(UTC)


def as_utc(value):
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
