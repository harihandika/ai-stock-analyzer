"""Analisis AI otomatis harian untuk saham di Watchlist.

Aktif per akun bila `User.auto_analysis_limit` > 0 (diatur di halaman Pengaturan). Worker
memanggil `enqueue_next` saat menganggur; satu panggilan memasukkan paling banyak satu job ke
antrean yang sama dengan job manual, sehingga kuota, cache, dan penanganan error-nya sama.

Sebuah saham dianalisis hanya bila data tersimpannya sudah memuat sesi final terakhir dan sesi
itu belum pernah dianalisis. Saham yang sinyalnya paling lama didahulukan, jadi Watchlist yang
lebih panjang dari batas harian dianalisis bergiliran.
"""

import logging
from datetime import UTC, date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from app.domain.models.models import AIAnalysis, AnalysisJob, DailyPrice, Stock, User, Watchlist
from app.domain.schemas.product import JobCreate
from app.infrastructure.ai_client import ai_configured
from app.infrastructure.market_data import market_identity
from app.services.ai_context import tradable
from app.services.eod_sync import has_current_data
from app.services.jobs import submit
from app.services.market_metadata import as_utc, utcnow
from app.services.quota import JAKARTA, snapshot

logger = logging.getLogger(__name__)

# Data saham itu sendiri yang kurang (mis. baru IPO): AI belum dipanggil dan datanya tidak
# berubah hari itu, jadi cukup saham itu yang dilewati tanpa menahan saham lain.
STOCK_DATA_ERRORS = {"DATA_INSUFFICIENT", "DATA_UNVERIFIED"}
# Kegagalan lain tidak dihitung ke batas harian, tetapi dibatasi sendiri supaya gangguan
# provider atau kunci API yang salah tidak menghabiskan jatah permintaan.
RETRY_AFTER_FAILURE = timedelta(hours=1)
MAX_FAILURES_PER_DAY = 3

# Peringatan kunci kosong cukup sekali per proses worker, bukan setiap menit.
_missing_key_logged = False


async def _jobs_today(db, user_id, now):
    today = now.astimezone(JAKARTA).date()
    # SQLite menyimpan datetime tanpa zona waktu, jadi batas hari harus dalam UTC.
    start = datetime.combine(today, time.min, tzinfo=JAKARTA).astimezone(UTC)
    rows = await db.scalars(
        select(AnalysisJob).where(
            AnalysisJob.user_id == user_id,
            AnalysisJob.automatic.is_(True),
            AnalysisJob.created_at >= start,
        )
    )
    return today, rows.all()


async def _due_stocks(db, user_id, now):
    """(ticker, tanggal sesi) yang perlu dianalisis, dari sinyal paling lama."""
    market_date = (
        select(func.max(DailyPrice.trading_date))
        .where(DailyPrice.stock_ticker == Stock.ticker)
        .correlate(Stock)
        .scalar_subquery()
    )
    analysed_date = (
        select(func.max(AIAnalysis.analysis_date))
        .where(AIAnalysis.stock_ticker == Stock.ticker, AIAnalysis.provenance == "real")
        .correlate(Stock)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(Stock, market_date, analysed_date)
        .join(Watchlist, Watchlist.stock_ticker == Stock.ticker)
        .where(Watchlist.user_id == user_id, Stock.is_active.is_(True), tradable())
    )
    source = market_identity()
    due = [
        (analysed or date.min, stock.ticker, latest)
        for stock, latest, analysed in rows
        if has_current_data(stock, source, latest, now) and (analysed is None or analysed < latest)
    ]
    return [(ticker, latest) for _, ticker, latest in sorted(due)]


async def _next_for(db, user, now):
    """(ticker, kunci idempotensi) job berikutnya untuk akun ini, atau None."""
    if snapshot(user)["quota_remaining"] == 0:
        return None
    today, jobs = await _jobs_today(db, user.id, now)
    # attempts == 0 berarti job kedaluwarsa di antrean karena worker mati, bukan gagal.
    failed = [job for job in jobs if job.status == "failed" and job.attempts > 0]
    skipped = {job.ticker for job in failed if (job.error or {}).get("code") in STOCK_DATA_ERRORS}
    failed = [job for job in failed if job.ticker not in skipped]
    if sum(job.status != "failed" for job in jobs) >= user.auto_analysis_limit:
        return None
    if len(failed) >= MAX_FAILURES_PER_DAY or any(
        as_utc(job.created_at) + RETRY_AFTER_FAILURE > now for job in failed
    ):
        return None
    due = [item for item in await _due_stocks(db, user.id, now) if item[0] not in skipped]
    if not due:
        return None
    failed_tickers = {job.ticker for job in failed}
    # sorted() stabil: urutan sinyal terlama tetap, yang gagal hari ini dicoba paling akhir.
    ticker, latest = sorted(due, key=lambda item: item[0] in failed_tickers)[0]
    tries = sum(job.ticker == ticker for job in jobs)
    return ticker, f"auto:{ticker}:{latest}:{today}:{tries}"


async def enqueue_next(factory, now=None):
    """Masukkan satu analisis otomatis yang jatuh tempo. Mengembalikan ticker-nya."""
    global _missing_key_logged
    now = now or utcnow()
    async with factory() as db:
        users = await db.scalars(
            select(User)
            .where(User.is_active.is_(True), User.auto_analysis_limit > 0)
            .order_by(User.created_at, User.id)
        )
        users = users.all()
        if users and not ai_configured():
            if not _missing_key_logged:
                logger.warning(
                    "Analisis AI otomatis menyala tetapi kunci API AI belum diisi di file .env"
                )
                _missing_key_logged = True
            return None
        for user in users:
            upcoming = await _next_for(db, user, now)
            if not upcoming:
                continue
            ticker, key = upcoming
            try:
                await submit(
                    db, user, JobCreate(ticker=ticker, idempotency_key=key), automatic=True
                )
            except HTTPException:
                # Saham yang sama sedang dianalisis manual; dicek lagi pada giliran berikutnya.
                await db.rollback()
                return None
            logger.info("Analisis AI otomatis %s masuk antrean", ticker)
            return ticker
    return None
