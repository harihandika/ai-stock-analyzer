"""Ringkasan data teknikal yang dikirim ke AI, dihitung deterministik dari data tersimpan.

AI menerima angka yang sudah jadi (return per periode, posisi di rentang 52 minggu, volume
dibanding rata-rata, EMA, MACD, ATR, OBV, support/resistance, dan kondisi indeks acuan),
bukan histori mentah, supaya hemat token dan setiap angka bisa diperiksa ulang pengguna.
Nilai None berarti data belum cukup, bukan nol.
"""

from statistics import mean

from sqlalchemy import func, select

from app.domain.models.models import DailyPrice, Stock, TechnicalIndicator
from app.services.levels import LOOKBACK_SESSIONS, Bar, LevelsUnavailableError, suggest_levels
from app.services.market_metadata import calendar_for

HISTORY_SESSIONS = 260  # sekitar 52 minggu bursa
YEAR_SESSIONS = 250
RECENT_SESSIONS = 10
INDICATOR_SESSIONS = 30
RETURN_PERIODS = (5, 20, 60, 250)
CROSS_LOOKBACK = 10
IDX_EXCHANGES = ("IDX", "JK", "JKT")

# Indeks acuan per kalender bursa. Indeks disimpan seperti saham (diperbarui worker harian)
# tetapi tidak ikut daftar saham, screener, atau rekomendasi.
BENCHMARKS = {"XIDX": ("^JKSE", "IHSG"), "XNYS": ("^GSPC", "S&P 500")}


def is_index(ticker: str) -> bool:
    return ticker.startswith("^")


def tradable():
    """Filter SQL: hanya saham, bukan indeks acuan."""
    return ~Stock.ticker.startswith("^")


def benchmark_for(stock):
    if is_index(stock.ticker):
        return None
    calendar = calendar_for(stock.exchange)
    return BENCHMARKS.get(calendar[0]) if calendar else None


def _num(value):
    return None if value is None else float(value)


def _round(value, digits=2):
    return None if value is None else round(value, digits)


def _pct(value, base):
    if value is None or not base:
        return None
    return round((value / base - 1) * 100, 2)


def _returns(closes):
    return {
        f"{n}_sesi": _pct(closes[-1], closes[-1 - n]) if len(closes) > n else None
        for n in RETURN_PERIODS
    }


def price_summary(bars):
    """bars: DailyPrice urut tanggal naik."""
    closes = [_num(bar.close) for bar in bars]
    last = bars[-1]
    close = closes[-1]
    window = bars[-YEAR_SESSIONS:]
    high_bar = max(window, key=lambda bar: bar.high)
    low_bar = min(window, key=lambda bar: bar.low)
    high, low = _num(high_bar.high), _num(low_bar.low)
    previous_volumes = [bar.volume for bar in bars[-21:-1]]
    avg_volume = mean(previous_volumes) if len(previous_volumes) >= 10 else None
    return {
        "close": close,
        "returns_pct": _returns(closes),
        "range_52w": {
            "sessions_available": len(window),
            "high": high,
            "high_date": str(high_bar.trading_date),
            "low": low,
            "low_date": str(low_bar.trading_date),
            "close_vs_high_pct": _pct(close, high),
            "close_vs_low_pct": _pct(close, low),
            "position_pct": _round((close - low) / (high - low) * 100, 1) if high > low else None,
        },
        "volume": {
            "last": int(last.volume),
            "avg_20_sesi": None if avg_volume is None else round(avg_volume),
            "ratio_vs_avg_20": _round(last.volume / avg_volume) if avg_volume else None,
        },
    }


def _macd_cross(techs):
    """Persilangan MACD terakhir dalam CROSS_LOOKBACK sesi: bullish/bearish, berapa sesi lalu."""
    hist = [
        None if t.macd is None or t.macd_signal is None else float(t.macd) - float(t.macd_signal)
        for t in techs
    ]
    for back in range(1, min(CROSS_LOOKBACK, len(hist) - 1) + 1):
        now, before = hist[-back], hist[-back - 1]
        if now is None or before is None:
            continue
        if before <= 0 < now:
            return {"type": "bullish", "sessions_ago": back - 1}
        if before >= 0 > now:
            return {"type": "bearish", "sessions_ago": back - 1}
    return None


def _value_ago(techs, field, sessions):
    return _num(getattr(techs[-1 - sessions], field)) if len(techs) > sessions else None


def indicator_summary(close, techs):
    """techs: TechnicalIndicator urut tanggal naik; yang terakhir selaras dengan bar terakhir."""
    last = techs[-1]
    ema20, ema50, ema200 = _num(last.ema_20), _num(last.ema_50), _num(last.ema_200)
    macd, signal = _num(last.macd), _num(last.macd_signal)
    atr = _num(last.atr_14)
    obv_now, obv_before = last.obv, techs[-21].obv if len(techs) > 20 else None
    if obv_now is None or obv_before is None:
        obv_trend = None
    else:
        obv_trend = "naik" if obv_now > obv_before else "turun" if obv_now < obv_before else "datar"
    if ema50 is None or ema200 is None:
        trend = None
    else:
        trend = "Uptrend" if ema50 > ema200 else "Downtrend"
    return {
        "trend": {
            "ema_20": _round(ema20),
            "ema_50": _round(ema50),
            "ema_200": _round(ema200),
            "close_vs_ema_20_pct": _pct(close, ema20),
            "close_vs_ema_50_pct": _pct(close, ema50),
            "close_vs_ema_200_pct": _pct(close, ema200),
            "ema50_vs_ema200": trend,
            "ema_50_change_10_sesi_pct": _pct(ema50, _value_ago(techs, "ema_50", 10)),
        },
        "momentum": {
            "rsi_14": _round(_num(last.rsi_14), 1),
            "rsi_14_5_sesi_lalu": _round(_value_ago(techs, "rsi_14", 5), 1),
            "macd": _round(macd, 4),
            "macd_signal": _round(signal, 4),
            "macd_histogram": _round(macd - signal, 4)
            if macd is not None and signal is not None
            else None,
            "macd_cross_10_sesi": _macd_cross(techs),
        },
        "volatility": {
            "atr_14": _round(atr),
            "atr_pct_of_close": _round(atr / close * 100) if atr and close else None,
        },
        "obv_20_sesi": obv_trend,
    }


def levels_summary(bars, atr, idx):
    window = [
        Bar(bar.trading_date, float(bar.high), float(bar.low), float(bar.close))
        for bar in bars[-LOOKBACK_SESSIONS:]
    ]
    try:
        levels = suggest_levels(window, atr, idx)
    except LevelsUnavailableError as exc:
        return {"unavailable": str(exc)}

    def point(item):
        return None if not item else {"price": item["price"], "date": str(item["date"])}

    return {
        "nearest_support": point(levels["support"]),
        "nearest_resistance": point(levels["resistance"]),
        "suggested_stop": levels["stop"],
        "suggested_target": levels["target"],
        "reward_risk": _round(levels["reward_risk"]),
        "method": "swing high/low 120 sesi + ATR(14); deterministik, bukan AI",
    }


def benchmark_summary(name, ticker, bars, tech, stock_returns, stock_as_of):
    closes = [_num(bar.close) for bar in bars]
    returns = _returns(closes)
    close = closes[-1]
    ema50, ema200 = (_num(tech.ema_50), _num(tech.ema_200)) if tech else (None, None)
    relative = {
        f"{n}_sesi": None
        if stock_returns.get(f"{n}_sesi") is None or returns.get(f"{n}_sesi") is None
        else round(stock_returns[f"{n}_sesi"] - returns[f"{n}_sesi"], 2)
        for n in (20, 60)
    }
    return {
        "name": name,
        "ticker": ticker,
        "as_of": str(bars[-1].trading_date),
        "same_session_as_stock": bars[-1].trading_date == stock_as_of,
        "returns_pct": {k: returns[k] for k in ("5_sesi", "20_sesi", "60_sesi")},
        "close_vs_ema_50_pct": _pct(close, ema50),
        "close_vs_ema_200_pct": _pct(close, ema200),
        "ema50_vs_ema200": None
        if ema50 is None or ema200 is None
        else "Uptrend"
        if ema50 > ema200
        else "Downtrend",
        "stock_minus_index_return_pct": relative,
    }


def recent_sessions(bars, techs):
    tech_map = {t.trading_date: t for t in techs}
    rows = []
    for bar in bars[-RECENT_SESSIONS:]:
        tech = tech_map.get(bar.trading_date)
        flags = [
            label
            for field, label in (
                ("stopping_volume", "Stopping Volume"),
                ("no_demand", "No Demand"),
                ("climactic_volume", "Climactic Volume"),
            )
            if tech is not None and getattr(tech, field)
        ]
        rows.append(
            {
                "date": str(bar.trading_date),
                "open": _num(bar.open),
                "high": _num(bar.high),
                "low": _num(bar.low),
                "close": _num(bar.close),
                "volume": int(bar.volume),
                "rsi": _round(_num(tech.rsi_14), 1) if tech is not None else None,
                "vpa": flags,
            }
        )
    return rows


async def _history(db, ticker, sessions, until=None):
    query = select(DailyPrice).where(DailyPrice.stock_ticker == ticker)
    if until is not None:
        query = query.where(DailyPrice.trading_date <= until)
    prices = (
        await db.scalars(query.order_by(DailyPrice.trading_date.desc()).limit(sessions))
    ).all()
    return list(reversed(prices))


async def benchmark_session(db, stock):
    """Tanggal data indeks yang akan dibaca AI untuk saham ini, atau None bila belum ada.

    Bagian dari identitas input analisis: hasil yang dibuat sebelum data indeks tersedia
    tidak boleh dipakai ulang dari cache setelah indeksnya diambil.
    """
    benchmark = benchmark_for(stock) if stock else None
    if not benchmark:
        return None
    last_stock_session = (
        select(func.max(DailyPrice.trading_date))
        .where(DailyPrice.stock_ticker == stock.ticker)
        .scalar_subquery()
    )
    return await db.scalar(
        select(func.max(DailyPrice.trading_date)).where(
            DailyPrice.stock_ticker == benchmark[0],
            DailyPrice.trading_date <= last_stock_session,
        )
    )


async def _indicators(db, ticker, sessions):
    techs = (
        await db.scalars(
            select(TechnicalIndicator)
            .where(TechnicalIndicator.stock_ticker == ticker)
            .order_by(TechnicalIndicator.trading_date.desc())
            .limit(sessions)
        )
    ).all()
    return list(reversed(techs))


async def load_inputs(db, ticker):
    """(harga ~52 minggu, indikator 30 sesi) urut tanggal naik."""
    return await _history(db, ticker, HISTORY_SESSIONS), await _indicators(
        db, ticker, INDICATOR_SESSIONS
    )


async def build_context(db, stock, bars, techs):
    """Konteks lengkap untuk prompt. bars/techs dari load_inputs dan sudah divalidasi selaras."""
    price = price_summary(bars)
    indicators = indicator_summary(price["close"], techs)
    latest = techs[-1]
    patterns = {key: value for key, value in (latest.smc_patterns or {}).items() if value}
    context = {
        "ticker": stock.ticker,
        "exchange": stock.exchange,
        "currency": stock.currency,
        "as_of": str(bars[-1].trading_date),
        **price,
        **indicators,
        "levels": levels_summary(bars, _num(latest.atr_14), stock.exchange in IDX_EXCHANGES),
        "patterns": patterns,
        "wyckoff": {"is_spring": bool(latest.is_spring), "phase": latest.wyckoff_phase},
        "benchmark": None,
        "recent_sessions": recent_sessions(bars, techs),
    }
    benchmark = benchmark_for(stock)
    if benchmark:
        ticker, name = benchmark
        # Indeks bisa sudah lebih baru dari sahamnya; samakan akhir periodenya.
        index_bars = await _history(
            db, ticker, max(RETURN_PERIODS[:3]) + 1, until=bars[-1].trading_date
        )
        if index_bars:
            index_tech = await db.scalar(
                select(TechnicalIndicator).where(
                    TechnicalIndicator.stock_ticker == ticker,
                    TechnicalIndicator.trading_date == index_bars[-1].trading_date,
                )
            )
            context["benchmark"] = benchmark_summary(
                name, ticker, index_bars, index_tech, price["returns_pct"], bars[-1].trading_date
            )
        else:
            context["benchmark"] = {
                "name": name,
                "ticker": ticker,
                "unavailable": f"Data {name} ({ticker}) belum tersimpan; ambil dengan "
                # Tanda kutip wajib: ^ adalah karakter escape di Command Prompt Windows.
                f'python -m scripts.sync_universe "{ticker}"',
            }
    return context


def display_summary(context):
    """Bagian konteks yang disimpan bersama hasil analisis untuk ditampilkan di UI."""
    return {key: value for key, value in context.items() if key != "recent_sessions"}
