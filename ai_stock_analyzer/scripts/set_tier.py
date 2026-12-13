"""Ubah paket akun tanpa panel admin, misalnya akun pribadi Anda jadi tanpa batas kuota.

Jalankan dari folder backend:
    python -m scripts.set_tier email@anda.com premium
    python -m scripts.set_tier email@anda.com free
"""

import argparse
import asyncio

from sqlalchemy import func, select

from app.domain.models.models import User
from app.infrastructure.database import AsyncSessionLocal, engine

TIERS = ("free", "premium")


async def set_tier(email: str, tier: str, factory=AsyncSessionLocal) -> bool:
    async with factory() as db:
        user = await db.scalar(
            select(User).where(func.lower(User.email) == email.strip().lower())
        )
        if not user:
            return False
        user.subscription_tier = tier
        await db.commit()
        return True


async def _main(email: str, tier: str) -> int:
    try:
        if not await set_tier(email, tier):
            print(f"Akun {email} tidak ditemukan. Daftar dulu lewat aplikasi.")
            return 1
    finally:
        await engine.dispose()
    label = "Premium (analisis AI tanpa batas harian)" if tier == "premium" else "Gratis (3 analisis/hari)"
    print(f"Paket {email} sekarang: {label}.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ubah paket akun.")
    parser.add_argument("email")
    parser.add_argument("tier", choices=TIERS)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_main(args.email, args.tier)))
