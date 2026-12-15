"""Siapkan dan uji notifikasi Telegram.

Jalankan dari folder backend:
    python -m scripts.telegram_test --chat-id   tampilkan chat id dari pesan terbaru ke bot
    python -m scripts.telegram_test             kirim pesan uji ke TELEGRAM_CHAT_ID

Langkah: buat bot lewat @BotFather, isi TELEGRAM_BOT_TOKEN di .env, kirim pesan apa saja
ke bot Anda, lalu jalankan --chat-id dan isi TELEGRAM_CHAT_ID serta TELEGRAM_OWNER_EMAIL.
"""

import argparse
import asyncio

from app.core.config import settings
from app.services.telegram import send_telegram, telegram_enabled, telegram_request


async def show_chat_ids() -> int:
    if not settings.TELEGRAM_BOT_TOKEN.strip():
        print("TELEGRAM_BOT_TOKEN belum diisi di .env.")
        return 1
    updates = await telegram_request("getUpdates")
    if updates is None:
        print("Telegram menolak token atau tidak dapat dihubungi. Periksa TELEGRAM_BOT_TOKEN.")
        return 1
    chats = {}
    for update in updates:
        message = update.get("message") or update.get("channel_post") or {}
        chat = message.get("chat") or {}
        if "id" in chat:
            name = chat.get("title") or " ".join(
                filter(None, [chat.get("first_name"), chat.get("last_name")])
            )
            chats[chat["id"]] = name or chat.get("username") or "-"
    if not chats:
        print("Belum ada pesan ke bot. Kirim pesan apa saja ke bot Anda, lalu jalankan lagi.")
        return 1
    for chat_id, name in chats.items():
        print(f"TELEGRAM_CHAT_ID={chat_id}   ({name})")
    return 0


async def send_test() -> int:
    missing = [
        name
        for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "TELEGRAM_OWNER_EMAIL")
        if not getattr(settings, name).strip()
    ]
    if missing:
        print("Belum diisi di .env: " + ", ".join(missing))
        return 1
    assert telegram_enabled()
    if not await send_telegram("✅ Tes notifikasi AI Stock Analyzer berhasil."):
        print("Pesan uji gagal dikirim; lihat peringatan di atas.")
        return 1
    print(f"Pesan uji terkirim. Alert milik {settings.TELEGRAM_OWNER_EMAIL} akan dikirim ke sini.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Uji notifikasi Telegram.")
    parser.add_argument("--chat-id", action="store_true", help="Tampilkan chat id.")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(show_chat_ids() if args.chat_id else send_test()))
