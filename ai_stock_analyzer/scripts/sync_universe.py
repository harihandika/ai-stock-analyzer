"""Ambil histori harga untuk banyak saham sekaligus agar dashboard dan screener terisi.

Jalankan dari folder backend:
    python -m scripts.sync_universe              # daftar awal saham besar BEI di bawah
    python -m scripts.sync_universe BBCA.JK AAPL # ticker pilihan Anda, persis seperti ditulis

Setelah saham tersimpan, worker (`python -m app.worker.product_worker`) memperbaruinya
otomatis setiap hari bursa. Saham yang gagal diambil dilewati dan bisa dicoba lagi.
"""

import argparse
import asyncio

# Saham berkapitalisasi besar dan likuid di BEI. Ini daftar awal untuk pemakaian pribadi,
# bukan komposisi resmi indeks mana pun; tambah atau kurangi sesuai kebutuhan Anda.
DEFAULT_TICKERS = [
    "BBCA.JK", "BBRI.JK", "BMRI.JK", "BBNI.JK", "BRIS.JK",
    "TLKM.JK", "ISAT.JK", "EXCL.JK", "TOWR.JK", "GOTO.JK",
    "ASII.JK", "UNTR.JK", "UNVR.JK", "ICBP.JK", "INDF.JK",
    "KLBF.JK", "SIDO.JK", "CPIN.JK", "AMRT.JK", "MAPI.JK",
    "ACES.JK", "HMSP.JK", "ADRO.JK", "PTBA.JK", "ITMG.JK",
    "ANTM.JK", "INCO.JK", "MDKA.JK", "AMMN.JK", "PGAS.JK",
    "MEDC.JK", "AKRA.JK", "SMGR.JK", "JSMR.JK", "BRPT.JK",
    "TPIA.JK", "INKP.JK", "CTRA.JK", "BSDE.JK", "PWON.JK",
    # IHSG: acuan kondisi pasar untuk analisis AI; tidak tampil di daftar saham/screener.
    "^JKSE",
]


async def sync_all(tickers, factory=None, pause=1.0, report=print):
    from app.api.routers.stocks import do_sync_stock
    from app.infrastructure.database import AsyncSessionLocal

    factory = factory or AsyncSessionLocal
    failed = []
    for index, ticker in enumerate(tickers, 1):
        async with factory() as db:
            try:
                result = await do_sync_stock(ticker, db)
                report(f"[{index}/{len(tickers)}] {ticker}: {result['total_days_synced']} hari")
            except Exception as exc:
                await db.rollback()
                detail = getattr(exc, "detail", None) or str(exc)
                if isinstance(detail, dict):
                    detail = detail.get("message", detail)
                report(f"[{index}/{len(tickers)}] {ticker}: GAGAL - {detail}")
                failed.append(ticker)
        if pause and index < len(tickers):
            await asyncio.sleep(pause)
    return failed


async def _main(tickers) -> int:
    from app.infrastructure.database import engine

    try:
        failed = await sync_all(tickers)
    finally:
        await engine.dispose()
    print(f"Selesai: {len(tickers) - len(failed)} berhasil, {len(failed)} gagal.")
    if failed:
        # Tanda kutip: ^ (mis. ^JKSE) adalah karakter escape di Command Prompt Windows.
        retry = " ".join(f'"{ticker}"' if "^" in ticker else ticker for ticker in failed)
        print("Coba lagi yang gagal: python -m scripts.sync_universe " + retry)
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ambil data banyak saham sekaligus.")
    parser.add_argument("tickers", nargs="*", help="Kosongkan untuk daftar awal saham BEI.")
    args = parser.parse_args()
    chosen = [ticker.upper() for ticker in args.tickers] or DEFAULT_TICKERS
    raise SystemExit(asyncio.run(_main(chosen)))
