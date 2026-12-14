"""
AI Stock Analyzer - Database Infrastructure
Menyediakan engine SQLAlchemy async, sesi database, dan base model.
"""

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

# ---- Async Engine ----
# Pool size dan max_overflow bisa diatur sesuai kebutuhan production
engine_kwargs = {
    # Never tie SQL echo to DEBUG: echoed parameters include e-mails and password hashes.
    "echo": settings.DB_ECHO,
}
IS_SQLITE = "sqlite" in settings.DATABASE_URL
# Untuk SQLite, berapa lama sebuah penulis menunggu kunci database sebelum menyerah. Sync satu
# saham 5 tahun menulis ribuan baris (~20 detik); bawaan 5 detik membuat worker atau API gagal.
SQLITE_BUSY_TIMEOUT_SECONDS = 60
if IS_SQLITE:
    engine_kwargs["connect_args"] = {"timeout": SQLITE_BUSY_TIMEOUT_SECONDS}
else:
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20
    engine_kwargs["pool_pre_ping"] = True

engine = create_async_engine(
    settings.DATABASE_URL,
    **engine_kwargs
)

if IS_SQLITE and ":memory:" not in settings.DATABASE_URL:

    @event.listens_for(engine.sync_engine, "connect")
    def _sqlite_concurrency(dbapi_connection, _record):
        # WAL: pembaca tidak memblokir penulis (backend, worker dan frontend jalan bersamaan).
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_SECONDS * 1000}")
        cursor.close()

# ---- Async Session Factory ----
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,    # Cegah lazy-loading error setelah commit
    autocommit=False,
    autoflush=False,
)


# ---- Declarative Base ----
class Base(DeclarativeBase):
    """
    Base class untuk semua ORM Model di aplikasi ini.
    Semua model harus mewarisi class ini.
    """
    pass
