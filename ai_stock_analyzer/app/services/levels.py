"""Saran level rencana (entry, stop, target) dari support/resistance dan ATR.

Perhitungannya deterministik dan bisa dijelaskan, bukan keluaran AI:
- support/resistance = swing low/high yang terkonfirmasi PIVOT_SPAN sesi di kiri dan kanan,
  dalam LOOKBACK_SESSIONS sesi terakhir;
- stop = 0,5 ATR di bawah support terdekat, atau 2 ATR di bawah entry bila support tidak ada
  atau terlalu jauh;
- target = resistance terdekat yang memberi reward/risk >= 1,5, atau 2R bila tidak ada.
Harga dibulatkan ke fraksi harga BEI (saham .JK) atau sen (lainnya).
"""

import math
from typing import NamedTuple

from app.services.formatting import format_number

PIVOT_SPAN = 3
LOOKBACK_SESSIONS = 120
STOP_BUFFER_ATR = 0.5
MAX_STOP_ATR = 3.0
FALLBACK_STOP_ATR = 2.0
MIN_REWARD_RISK = 1.5
FALLBACK_REWARD_RISK = 2.0
ENTRY_ZONE_ATR = 0.25

LIMITATIONS = (
    "Level dihitung otomatis dari swing high/low dan ATR(14) harga penutupan harian; bukan "
    "rekomendasi. Periksa grafik dan sesuaikan sebelum dipakai. Stop tidak menjamin harga "
    "eksekusi saat gap."
)


class Bar(NamedTuple):
    trading_date: object
    high: float
    low: float
    close: float


class LevelsUnavailableError(ValueError):
    pass


def tick_size(price: float, idx: bool) -> float:
    """Fraksi harga BEI menurut rentang harga; saham non-BEI memakai sen."""
    if not idx:
        return 0.01
    if price < 200:
        return 1
    if price < 500:
        return 2
    if price < 2000:
        return 5
    if price < 5000:
        return 10
    return 25


def to_tick(price: float, idx: bool, up: bool = False) -> float:
    tick = tick_size(price, idx)
    steps = price / tick
    steps = math.ceil(steps - 1e-9) if up else math.floor(steps + 1e-9)
    return round(steps * tick, 2)


def swing_points(bars, span=PIVOT_SPAN):
    """(swing low, swing high) yang sudah dikonfirmasi `span` sesi di kiri dan kanan."""
    lows, highs = [], []
    for i in range(span, len(bars) - span):
        window = bars[i - span : i + span + 1]
        if bars[i].low == min(bar.low for bar in window):
            lows.append(bars[i])
        if bars[i].high == max(bar.high for bar in window):
            highs.append(bars[i])
    return lows, highs


def _ratio(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def suggest_levels(bars: list[Bar], atr: float | None, idx: bool) -> dict:
    """Saran level untuk posisi long dari bar harian (urut tanggal naik)."""
    if len(bars) < 2 * PIVOT_SPAN + 2:
        raise LevelsUnavailableError("Histori harga belum cukup untuk mencari support/resistance.")
    if atr is None or not math.isfinite(atr) or atr <= 0:
        raise LevelsUnavailableError("ATR(14) belum tersedia untuk sesi terakhir.")
    fmt = format_number
    last = bars[-1]
    # Harga yang disesuaikan dividen bisa jatuh di antara fraksi; order BEI tidak bisa.
    tick = tick_size(last.close, idx)
    entry = round(round(last.close / tick) * tick, 2)
    notes = [f"Entry: penutupan terakhir {fmt(last.close)} ({last.trading_date})."]
    lows, highs = swing_points(bars)

    below = [bar for bar in lows if bar.low < entry]
    support = max(below, key=lambda bar: bar.low) if below else None
    if support and entry - (support.low - STOP_BUFFER_ATR * atr) <= MAX_STOP_ATR * atr:
        stop = to_tick(support.low - STOP_BUFFER_ATR * atr, idx)
        notes.append(
            f"Stop {fmt(stop)}: 0,5 ATR di bawah support {fmt(support.low)} "
            f"(swing low {support.trading_date})."
        )
        invalidation = f"Penutupan di bawah support {fmt(to_tick(support.low, idx))}."
    else:
        stop = to_tick(entry - FALLBACK_STOP_ATR * atr, idx)
        why = (
            f"support terdekat {fmt(support.low)} lebih jauh dari 3 ATR"
            if support
            else "tidak ada swing low di bawah harga"
        )
        notes.append(f"Stop {fmt(stop)}: 2 ATR di bawah entry; {why}.")
        invalidation = f"Penutupan di bawah stop {fmt(stop)}."
    if stop <= 0 or stop >= entry:
        raise LevelsUnavailableError(
            "Volatilitas terlalu besar dibanding harga untuk stop berbasis ATR."
        )
    risk = entry - stop

    above = sorted((bar for bar in highs if bar.high > entry), key=lambda bar: bar.high)
    target, target_bar = None, None
    for bar in above:
        candidate = to_tick(bar.high, idx)
        if candidate > entry and (candidate - entry) / risk >= MIN_REWARD_RISK:
            target, target_bar = candidate, bar
            break
    if target_bar:
        notes.append(
            f"Target {fmt(target)}: resistance swing high {target_bar.trading_date}; "
            f"R/R {_ratio((target - entry) / risk)}."
        )
    else:
        target = to_tick(entry + FALLBACK_REWARD_RISK * risk, idx)
        notes.append(
            f"Target {fmt(target)}: 2R dari entry; tidak ada resistance dengan R/R minimal "
            f"1,5 dalam {len(bars)} sesi terakhir."
        )
    if above and above[0] is not target_bar:
        notes.append(
            f"Perhatikan resistance lebih dekat {fmt(above[0].high)} "
            f"({above[0].trading_date}) yang bisa menahan kenaikan."
        )

    above_stop = round(stop + tick_size(stop, idx), 2)
    entry_low = min(max(to_tick(entry - ENTRY_ZONE_ATR * atr, idx), above_stop), entry)
    entry_high = min(to_tick(entry + ENTRY_ZONE_ATR * atr, idx, up=True), target)
    entry_high = max(entry_high, entry)
    notes.append(f"Area entry {fmt(entry_low)}–{fmt(entry_high)}: ±0,25 ATR (ATR {fmt(atr)}).")
    return {
        "entry": entry,
        "entry_low": entry_low,
        "entry_high": entry_high,
        "stop": stop,
        "target": target,
        "atr": atr,
        "reward_risk": (target - entry) / risk,
        "support": {"price": support.low, "date": support.trading_date} if support else None,
        "resistance": {"price": above[0].high, "date": above[0].trading_date} if above else None,
        "invalidation": invalidation,
        "notes": notes,
        "limitations": LIMITATIONS,
    }


def plan_status(plan_input: dict, close, ema_50, market_as_of) -> dict | None:
    """Sinyal exit sederhana: posisi penutupan terakhir terhadap level rencana long."""
    if close is None:
        return None
    fmt = format_number
    close = float(close)
    stop, target = float(plan_input["stop"]), float(plan_input["target"])
    if close <= stop:
        state = "stop"
        message = (
            f"Stop loss tersentuh: penutupan {fmt(close)} di bawah/sama dengan stop {fmt(stop)}. "
            "Sesuai rencana: keluar."
        )
    elif close >= target:
        state = "target"
        message = (
            f"Target tercapai: penutupan {fmt(close)} di atas/sama dengan target {fmt(target)}. "
            "Pertimbangkan ambil untung atau naikkan stop."
        )
    elif ema_50 is not None and close < float(ema_50):
        state = "warning"
        message = (
            f"Waspada: penutupan {fmt(close)} di bawah EMA 50 ({fmt(float(ema_50))}); "
            "tren jangka menengah melemah."
        )
    else:
        state = "ok"
        message = f"Masih dalam rencana: penutupan {fmt(close)} di antara stop dan target."
    return {
        "state": state,
        "message": message,
        "close": close,
        "market_as_of": str(market_as_of),
    }
