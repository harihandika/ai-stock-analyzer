"""Durable database worker. Run separately: python -m app.worker.product_worker."""

import argparse
import asyncio
import logging
import time

from app.core.config import settings
from app.infrastructure.database import AsyncSessionLocal, engine
from app.services.jobs import process_one

# Antrean job dicek tiap 2 detik saat idle agar analisis yang diminta cepat dimulai.
IDLE_SLEEP_SECONDS = 2
# Saat tidak ada saham tertinggal, cek ulang jadwal pembaruan harian tiap menit saja. Jeda ini
# juga membatasi analisis AI otomatis menjadi satu saham per menit (batas provider AI).
SYNC_CHECK_SECONDS = 60


# Setelah error database sesaat (misalnya SQLite terkunci), tunggu sebentar lalu lanjut.
ERROR_BACKOFF_SECONDS = 5

logger = logging.getLogger("app.worker")


async def _tick(auto_sync, next_sync_check):
    processed = await process_one(AsyncSessionLocal)
    if not processed and time.monotonic() >= next_sync_check:
        # Job pengguna didahulukan; pembaruan harian mengisi waktu luang.
        from app.services.auto_analysis import enqueue_next
        from app.services.eod_sync import sync_next_due

        if auto_sync:
            processed = await sync_next_due(AsyncSessionLocal) is not None
        if not processed:
            # Harga semua saham (dan indeks acuan) sudah masuk, baru AI membacanya.
            await enqueue_next(AsyncSessionLocal)
            next_sync_check = time.monotonic() + SYNC_CHECK_SECONDS
    from app.services.alerts import evaluate_alerts

    async with AsyncSessionLocal() as db:
        await evaluate_alerts(db)
    return processed, next_sync_check


async def main(once=False, auto_sync=None):
    auto_sync = settings.EOD_AUTO_SYNC if auto_sync is None else auto_sync
    next_sync_check = 0.0
    try:
        while True:
            try:
                processed, next_sync_check = await _tick(auto_sync, next_sync_check)
            except Exception:
                if once:
                    raise
                # Worker jalan terus-menerus: satu putaran gagal tidak boleh menghentikan
                # antrean job, pembaruan harian, dan alert. Job yang terputus dipulihkan oleh
                # mekanisme lease/deadline di putaran berikutnya.
                logger.exception("Putaran worker gagal; dicoba lagi")
                await asyncio.sleep(ERROR_BACKOFF_SECONDS)
                continue
            if once:
                return
            await asyncio.sleep(1 if processed else IDLE_SLEEP_SECONDS)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--no-auto-sync",
        action="store_true",
        help="Jangan perbarui data harian otomatis (EOD_AUTO_SYNC).",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    # Tampilkan progres pembaruan harian tanpa log INFO dari library pihak ketiga.
    logging.getLogger("app").setLevel(logging.INFO)
    asyncio.run(main(args.once, auto_sync=False if args.no_auto_sync else None))
