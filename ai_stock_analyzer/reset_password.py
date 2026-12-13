"""Operator tool: set a new password for one account (e.g. when SMTP is not configured).

Usage: python reset_password.py user@example.com
The new password is read without echo; all sessions are revoked and any lockout is cleared.
"""

import asyncio
import getpass
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import select, update  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.domain.models.models import RefreshToken, User  # noqa: E402
from app.infrastructure.database import AsyncSessionLocal  # noqa: E402


async def reset_password(email: str, new_password: str) -> int:
    async with AsyncSessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == email))
        if not user:
            print(f"Akun {email} tidak ditemukan.")
            return 1
        user.password_hash = hash_password(new_password)
        user.failed_login_attempts = 0
        user.locked_until = None
        await session.execute(
            update(RefreshToken).where(RefreshToken.user_id == user.id).values(is_revoked=True)
        )
        await session.commit()
        print(f"Password {email} diperbarui; semua sesi dicabut.")
        return 0


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    password = getpass.getpass("Password baru (min. 8 karakter): ")
    if len(password) < 8 or password != getpass.getpass("Ulangi password: "):
        print("Password terlalu pendek atau tidak sama.")
        return 2
    return asyncio.run(reset_password(sys.argv[1].strip(), password))


if __name__ == "__main__":
    raise SystemExit(main())
