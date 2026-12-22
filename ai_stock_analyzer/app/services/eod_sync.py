"""Pembaruan data harian otomatis untuk saham yang sudah tersimpan.

Worker memanggil `sync_next_due` di setiap putaran. Satu saham diperbarui per
panggilan agar job analisis yang diminta pengguna tidak menunggu lama. Hanya
harga dan indikator yang diperbarui; analisis AI otomatis ada di
`auto_analysis.py` karena memakan biaya API dan kuota.
"""

import logging
from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import func, select

from app.domain.models.models import DailyPrice, Stock
from app.services.market_metadata import (
    as_utc,
    calendar_for,
    exchange_calendar,
    publication_delay,
    utcnow,
)

logger = logging.getLogger(__name__)

RETRY_AFTER_FAILURE = timedelta(hours=1)
# Provider kadang memuat sesi terakhir lebih lambat dari delay publikasi.
LATE_DATA_RECHECK = timedelta(hours=1)
LATE_DATA_WINDOW = timedelta(hours=12)

# Saham yang gagal diperbarui tidak dicoba lagi sebelum waktu ini (per proses worker).
_retry_after: dict[str, pd.Timestamp] = {}


def final_session(stock, now):
    """(tanggal sesi, waktu final) sesi terakhir yang datanya dianggap final, atau None.

    Untuk bursa yang dikenal, waktu final adalah penutupan sesi ditambah delay
    publikasi, sehingga hari libur dan akhir pekan ikut diperhitungkan. Bursa
    yang tidak dikenal (tanggal sesi None) diperbarui paling sering sekali sehari.
    """
    now = pd.Timestamp(now)
    delay = publication_delay(stock)
    exchange = calendar_for(stock.exchange)
    if not exchange:
        return None, now - pd.Timedelta(days=1)
    try:
        calendar = exchange_calendar(exchange[0], now.year)
        schedule = calendar.schedule.loc[
            (now - pd.Timedelta(days=14)).date().isoformat() : now.date().isoformat()
        ]
    except (ValueError, KeyError, IndexError):
        return None, now - pd.Timedelta(days=1)
    final = schedule["close"] + pd.Timedelta(minutes=delay)
    final = final[final <= now]
    return None if final.empty else (final.index[-1].date(), final.iloc[-1])


def latest_final_session(stock, now):
    """Waktu sejak data sesi terakhir dianggap final, atau None bila belum ada."""
    session = final_session(stock, now)
    return None if session is None else session[1]


def _lacks_session(market_date, session_date) -> bool:
    """True bila bar terakhir yang tersimpan belum mencakup sesi final yang diketahui."""
    return session_date is not None and market_date is not None and market_date < session_date


def needs_sync(stock, now, market_date=None) -> bool:
    """`market_date` adalah tanggal bar terakhir yang tersimpan (None bila tidak diketahui)."""
    now = pd.Timestamp(now)
    session = final_session(stock, now)
    if session is None:
        return False
    session_date, final_at = session
    fetched = as_utc(stock.data_fetched_at)
    if fetched is None or pd.Timestamp(fetched) < final_at:
        return True
    # Sudah diambil setelah sesi final, tetapi provider belum memuat sesi itu (publikasi
    # telat). Coba lagi berkala selama beberapa jam, bukan menunggu sesi berikutnya.
    # Setelah jendela itu lewat (mis. libur yang tidak ada di kalender) berhenti mencoba.
    return (
        _lacks_session(market_date, session_date)
        and pd.Timestamp(fetched) + LATE_DATA_RECHECK <= now
        and now <= final_at + LATE_DATA_WINDOW
    )


def has_current_data(stock, source, market_date, now=None) -> bool:
    """True bila data tersimpan dari `source` sudah mencakup sesi final terakhir.

    Job analisis memakai ini untuk melewati sync 5 tahun yang tidak akan membawa data baru.
    `market_date` adalah tanggal bar terakhir yang tersimpan.
    """
    if not stock or not stock.data_revision or stock.data_fetched_at is None:
        return False
    if stock.market_source != source or market_date is None:
        return False
    session = final_session(stock, pd.Timestamp(now or utcnow()))
    if session is None:
        return True
    session_date, final_at = session
    fetched = pd.Timestamp(as_utc(stock.data_fetched_at))
    return fetched >= final_at and not _lacks_session(market_date, session_date)


async def latest_market_dates(db) -> dict:
    """Tanggal bar terakhir yang tersimpan per ticker."""
    rows = await db.execute(
        select(DailyPrice.stock_ticker, func.max(DailyPrice.trading_date)).group_by(
            DailyPrice.stock_ticker
        )
    )
    return dict(rows.all())


async def next_due_ticker(db, now=None):
    now = pd.Timestamp(now or utcnow())
    stocks = (await db.scalars(select(Stock).where(Stock.is_active.is_(True)))).all()
    market_dates = await latest_market_dates(db)
    # Yang paling lama tidak diperbarui didahulukan.
    never = datetime.min.replace(tzinfo=UTC)
    stocks.sort(key=lambda stock: as_utc(stock.data_fetched_at) or never)
    for stock in stocks:
        if _retry_after.get(stock.ticker, now) > now:
            continue
        if needs_sync(stock, now, market_dates.get(stock.ticker)):
            return stock.ticker
    return None


async def sync_next_due(factory, now=None):
    """Perbarui satu saham yang datanya sudah tertinggal. Mengembalikan ticker-nya."""
    from app.api.routers.stocks import do_sync_stock

    now = pd.Timestamp(now or utcnow())
    async with factory() as db:
        ticker = await next_due_ticker(db, now)
    if not ticker:
        return None
    async with factory() as db:
        try:
            await do_sync_stock(ticker, db)
            _retry_after.pop(ticker, None)
            logger.info("Data harian %s diperbarui otomatis", ticker)
        except Exception as exc:  # provider down, ticker delisted, data invalid
            await db.rollback()
            _retry_after[ticker] = now + RETRY_AFTER_FAILURE
            logger.warning("Pembaruan otomatis %s gagal, dicoba lagi 1 jam lagi: %s", ticker, exc)
    return ticker
