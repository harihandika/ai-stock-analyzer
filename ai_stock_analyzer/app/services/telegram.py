"""Notifikasi alert ke Telegram (opsional, untuk pemakaian pribadi).

Aktif bila TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, dan TELEGRAM_OWNER_EMAIL diisi di .env.
Chat Telegram milik satu orang, jadi hanya alert milik akun TELEGRAM_OWNER_EMAIL yang dikirim.
Pengiriman best-effort: gagal kirim hanya dicatat di log worker dan tidak menggagalkan
evaluasi alert (notifikasi di aplikasi tetap tersimpan).
"""

import logging

import httpx
from sqlalchemy import func, select

from app.core.config import settings
from app.domain.models.models import User
from app.services.formatting import format_number

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


def telegram_enabled() -> bool:
    return bool(
        settings.TELEGRAM_BOT_TOKEN.strip()
        and settings.TELEGRAM_CHAT_ID.strip()
        and settings.TELEGRAM_OWNER_EMAIL.strip()
    )


async def telegram_owner_id(db):
    """ID akun pemilik chat Telegram, atau None bila Telegram tidak aktif/akun belum ada."""
    if not telegram_enabled():
        return None
    email = settings.TELEGRAM_OWNER_EMAIL.strip().lower()
    return await db.scalar(select(User.id).where(func.lower(User.email) == email))


def describe_alert(ticker: str, details: dict) -> str:
    kind = details.get("kind")
    direction = "naik melewati" if details.get("direction") == "above" else "turun melewati"
    if kind == "signal":
        what = f"Sinyal AI baru {details.get('signal')}"
    elif kind == "change_pct":
        what = (
            f"Perubahan harian {direction} {format_number(details['threshold'])}% "
            f"(sesi ini {format_number(details['value'], 2)}%)"
        )
    else:
        what = (
            f"Harga penutupan {direction} {format_number(details['threshold'])} "
            f"(penutupan {format_number(details['value'])})"
        )
    note = details.get("note")
    return "\n".join(
        [
            f"🔔 {ticker}: {what}",
            *([note] if note else []),
            f"Data {details.get('market_as_of')} · {details.get('source')}",
            settings.APP_PUBLIC_URL.rstrip("/") + "/stock/" + ticker,
        ]
    )


async def telegram_request(method: str, **payload):
    """Panggil Bot API. Mengembalikan isi `result`, atau None bila gagal (tanpa raise)."""
    token = settings.TELEGRAM_BOT_TOKEN.strip()
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            response = await client.post(f"{TELEGRAM_API}/bot{token}/{method}", json=payload)
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        # Pesan exception httpx memuat URL berisi token; catat jenisnya saja.
        logger.warning("Telegram %s gagal: %s", method, type(exc).__name__)
        return None
    if response.status_code != 200 or not body.get("ok"):
        logger.warning(
            "Telegram %s ditolak (HTTP %s): %s",
            method,
            response.status_code,
            str(body.get("description", ""))[:200],
        )
        return None
    return body.get("result")


async def send_telegram(text: str) -> bool:
    if not telegram_enabled():
        return False
    result = await telegram_request(
        "sendMessage",
        chat_id=settings.TELEGRAM_CHAT_ID.strip(),
        text=text,
        disable_web_page_preview=True,
    )
    return result is not None
