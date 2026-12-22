"""Rekam jejak sinyal AI: apa yang terjadi pada harga setelah setiap rekomendasi.

Dihitung ulang dari harga tersimpan setiap kali diminta, jadi tidak ada tabel tambahan dan
penyesuaian dividen/split selalu konsisten antara harga masuk dan keluar.

Aturan (dibuat agar tidak memakai informasi masa depan):
- Masuk di harga pembukaan sesi pertama yang dibuka setelah analisis dibuat.
- Keluar di penutupan sesi ke-N; sesi masuk dihitung sebagai sesi ke-1.
- Beberapa analisis untuk saham dan sesi masuk yang sama dihitung satu kali (yang terakhir).
- Indeks acuan diukur pada tanggal masuk dan keluar yang sama persis.
"""

from bisect import bisect_left
from datetime import time, timedelta
from statistics import mean
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.domain.models.models import AIAnalysis, DailyPrice, Stock
from app.services.ai_context import benchmark_for, tradable
from app.services.market_metadata import as_utc, calendar_for

# Prompt meminta horizon swing: beberapa hari sampai beberapa minggu.
HORIZONS = (5, 10, 20)
SIGNALS = ("BUY", "HOLD", "WAIT", "SELL")
# Di bawah jumlah ini persentase mudah berubah hanya karena kebetulan.
MIN_SAMPLE = 30

OPENING_TIME = {"XIDX": time(9, 0), "XNYS": time(9, 30)}


class PriceBar(NamedTuple):
    trading_date: object
    open: float
    close: float


def earliest_entry(exchange, generated_at):
    """Tanggal paling awal yang pembukaannya terjadi setelah analisis dibuat."""
    generated = as_utc(generated_at)
    calendar = calendar_for(exchange)
    if not calendar:
        return generated.date() + timedelta(days=1)
    local = generated.astimezone(ZoneInfo(calendar[1]))
    before_open = local.time() < OPENING_TIME[calendar[0]]
    return local.date() if before_open else local.date() + timedelta(days=1)


def is_hit(recommendation, return_pct):
    """BUY tepat bila harga naik, SELL bila turun. HOLD/WAIT bukan tebakan arah: None."""
    if recommendation == "BUY":
        return return_pct > 0
    if recommendation == "SELL":
        return return_pct < 0
    return None


def _change(entry, exit_):
    return (exit_ / entry - 1) * 100


def evaluate(recommendation, bars, start, index_bars):
    """Nilai satu sinyal. `bars` urut naik; `start` = posisi sesi masuk; index_bars per tanggal."""
    held = bars[start:]
    if not held:
        return {
            "entry_date": None,
            "entry_price": None,
            "sessions_elapsed": 0,
            "latest": None,
            "outcomes": [],
        }
    entry = held[0]
    index_entry = index_bars.get(entry.trading_date)

    def outcome(sessions):
        bar = held[sessions - 1]
        index_exit = index_bars.get(bar.trading_date)
        result = _change(entry.open, bar.close)
        index = _change(index_entry.open, index_exit.close) if index_entry and index_exit else None
        return {
            "sessions": sessions,
            "exit_date": bar.trading_date,
            "return_pct": round(result, 2),
            "index_return_pct": None if index is None else round(index, 2),
            "excess_pct": None if index is None else round(result - index, 2),
            "hit": is_hit(recommendation, result),
        }

    return {
        "entry_date": entry.trading_date,
        "entry_price": entry.open,
        "sessions_elapsed": len(held),
        "latest": outcome(len(held)),
        "outcomes": [outcome(n) for n in HORIZONS if len(held) >= n],
    }


def _average(values):
    return round(mean(values), 2) if values else None


def _share(flags):
    return round(sum(flags) / len(flags) * 100, 1) if flags else None


def summarize(signals):
    """Ringkasan per rekomendasi dan horizon; hanya sinyal yang sudah genap N sesi."""
    summary = []
    for label in SIGNALS:
        group = [s for s in signals if s["recommendation"] == label]
        horizons = []
        for sessions in HORIZONS:
            done = [o for s in group for o in s["outcomes"] if o["sessions"] == sessions]
            excess = [o["excess_pct"] for o in done if o["excess_pct"] is not None]
            horizons.append(
                {
                    "sessions": sessions,
                    "evaluated": len(done),
                    "avg_return_pct": _average([o["return_pct"] for o in done]),
                    "up_pct": _share([o["return_pct"] > 0 for o in done]),
                    "hit_pct": _share([o["hit"] for o in done if o["hit"] is not None]),
                    "with_index": len(excess),
                    "avg_excess_pct": _average(excess),
                    "beat_index_pct": _share([value > 0 for value in excess]),
                }
            )
        summary.append({"recommendation": label, "signals": len(group), "horizons": horizons})
    return summary


async def _price_bars(db, tickers, since):
    rows = await db.execute(
        select(DailyPrice.stock_ticker, DailyPrice.trading_date, DailyPrice.open, DailyPrice.close)
        .where(DailyPrice.stock_ticker.in_(tickers), DailyPrice.trading_date > since)
        .order_by(DailyPrice.stock_ticker, DailyPrice.trading_date)
    )
    bars = {}
    for ticker, day, open_, close in rows:
        bars.setdefault(ticker, []).append(PriceBar(day, float(open_), float(close)))
    return bars


async def track_record(db, *, ticker=None, prompt_version=None):
    """Semua sinyal AI asli beserta hasilnya, terbaru lebih dulu, dan ringkasannya."""
    real = (AIAnalysis.provenance == "real", AIAnalysis.recommendation.in_(SIGNALS), tradable())
    versions = (
        await db.scalars(
            select(AIAnalysis.prompt_version)
            .join(Stock, Stock.ticker == AIAnalysis.stock_ticker)
            .where(*real, AIAnalysis.prompt_version.is_not(None))
            .distinct()
            .order_by(AIAnalysis.prompt_version.desc())
        )
    ).all()
    query = (
        select(
            AIAnalysis.id,
            AIAnalysis.stock_ticker,
            AIAnalysis.analysis_date,
            AIAnalysis.recommendation,
            AIAnalysis.confidence_score,
            AIAnalysis.generated_at,
            AIAnalysis.prompt_version,
            Stock,
        )
        .join(Stock, Stock.ticker == AIAnalysis.stock_ticker)
        .where(*real)
        .order_by(AIAnalysis.generated_at.desc(), AIAnalysis.id)
    )
    if ticker:
        query = query.where(AIAnalysis.stock_ticker == ticker)
    if prompt_version:
        query = query.where(AIAnalysis.prompt_version == prompt_version)
    rows = (await db.execute(query)).all()

    bars, index_by_date = {}, {}
    if rows:
        benchmarks = {b[0] for row in rows if (b := benchmark_for(row.Stock))}
        bars = await _price_bars(
            db,
            {row.stock_ticker for row in rows} | benchmarks,
            min(row.analysis_date for row in rows),
        )
        index_by_date = {b: {bar.trading_date: bar for bar in bars.get(b, [])} for b in benchmarks}

    signals, seen = [], set()
    for row in rows:
        history = bars.get(row.stock_ticker, [])
        first_day = max(
            earliest_entry(row.Stock.exchange, row.generated_at),
            row.analysis_date + timedelta(days=1),
        )
        start = bisect_left(history, first_day, key=lambda bar: bar.trading_date)
        # Terbaru lebih dulu, jadi yang pertama terlihat adalah analisis terakhir sebelum masuk.
        if (row.stock_ticker, start) in seen:
            continue
        seen.add((row.stock_ticker, start))
        benchmark = benchmark_for(row.Stock)
        signals.append(
            {
                "analysis_id": row.id,
                "ticker": row.stock_ticker,
                "company_name": row.Stock.company_name,
                "currency": row.Stock.currency,
                "recommendation": row.recommendation,
                "confidence_score": row.confidence_score,
                "analysis_date": row.analysis_date,
                "generated_at": as_utc(row.generated_at),
                "prompt_version": row.prompt_version,
                "benchmark": benchmark[1] if benchmark else None,
                **evaluate(
                    row.recommendation,
                    history,
                    start,
                    index_by_date.get(benchmark[0], {}) if benchmark else {},
                ),
            }
        )
    return {
        "signals": signals,
        "summary": summarize(signals),
        "prompt_versions": list(versions),
        "analyses": len(rows),
    }
