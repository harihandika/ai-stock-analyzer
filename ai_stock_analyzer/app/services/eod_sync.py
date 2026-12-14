"""Pembaruan data harian otomatis untuk saham yang sudah tersimpan.

Worker memanggil `sync_next_due` di setiap putaran. Satu saham diperbarui per
panggilan agar job analisis yang diminta pengguna tidak menunggu lama. Hanya
harga dan indikator yang diperbarui; analisis AI tidak dijalankan di sini
karena memakan biaya API dan kuota.
"""

import logging
from datetime import UTC, datetime, timedelta

import pandas as pd
from sqlalchemy import select

from app.core.config import settings
from app.domain.models.models import Stock
from app.services.market_metadata import as_utc, calendar_for, exchange_calendar, utcnow

logger = logging.getLogger(__name__)

# Dipakai hanya untuk penjadwalan bila delay publikasi belum diisi di .env.
FALLBACK_DELAY_MINUTES = 120
RETRY_AFTER_FAILURE = timedelta(hours=1)

# Saham yang gagal diperbarui tidak dicoba lagi sebelum waktu ini (per proses worker).
_retry_after: dict[str, pd.Timestamp] = {}


def latest_final_session(stock, now):
    """Waktu sejak data sesi terakhir dianggap final, atau None bila belum ada.

    Untuk bursa yang dikenal, ini adalah penutupan sesi terakhir ditambah delay
    publikasi, sehingga hari libur dan akhir pekan ikut diperhitungkan. Bursa
    yang tidak dikenal diperbarui paling sering sekali sehari.
    """
    now = pd.Timestamp(now)
    delay = stock.publication_delay_minutes
    if delay is None:
        delay = settings.EOD_PUBLICATION_DELAY_MINUTES
    if delay is None:
        delay = FALLBACK_DELAY_MINUTES
    exchange = calendar_for(stock.exchange)
    if not exchange:
        return now - pd.Timedelta(days=1)
    try:
        calendar = exchange_calendar(exchange[0], now.year)
        schedule = calendar.schedule.loc[
            (now - pd.Timedelta(days=14)).date().isoformat() : now.date().isoformat()
        ]
    except (ValueError, KeyError, IndexError):
        return now - pd.Timedelta(days=1)
    final = schedule["close"] + pd.Timedelta(minutes=delay)
    final = final[final <= now]
    return None if final.empty else final.iloc[-1]


def needs_sync(stock, now) -> bool:
    final_at = latest_final_session(stock, now)
    if final_at is None:
        return False
    fetched = as_utc(stock.data_fetched_at)
    return fetched is None or pd.Timestamp(fetched) < final_at


def has_current_data(stock, source, now=None) -> bool:
    """True bila data tersimpan dari `source` sudah mencakup sesi final terakhir.

    Job analisis memakai ini untuk melewati sync 5 tahun yang tidak akan membawa data baru.
    """
    if not stock or not stock.data_revision or stock.data_fetched_at is None:
        return False
    if stock.market_source != source:
        return False
    return not needs_sync(stock, pd.Timestamp(now or utcnow()))


async def next_due_ticker(db, now=None):
    now = pd.Timestamp(now or utcnow())
    stocks = (await db.scalars(select(Stock).where(Stock.is_active.is_(True)))).all()
    # Yang paling lama tidak diperbarui didahulukan.
    never = datetime.min.replace(tzinfo=UTC)
    stocks.sort(key=lambda stock: as_utc(stock.data_fetched_at) or never)
    for stock in stocks:
        if _retry_after.get(stock.ticker, now) > now:
            continue
        if needs_sync(stock, now):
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
