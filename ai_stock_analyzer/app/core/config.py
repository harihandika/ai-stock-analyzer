"""
AI Stock Analyzer - Application Configuration
Menggunakan Pydantic Settings untuk membaca environment variables dari file .env
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Placeholder values shipped in templates/docs; never acceptable outside development.
_INSECURE_SECRET_KEYS = {
    "your_super_secret_key_change_this_in_production",
    "changeme",
    "secret",
}


class Settings(BaseSettings):
    """
    Konfigurasi utama aplikasi.
    Semua nilai akan dibaca dari environment variables atau file .env.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True, extra="ignore"
    )

    # ----- Application -----
    APP_NAME: str = "AI Stock Analyzer"
    APP_ENV: Literal["development", "staging", "production"] = "development"
    # DEBUG only raises log verbosity; SQL echo is controlled separately by DB_ECHO because
    # echoed statements contain e-mail addresses and password hashes.
    DEBUG: bool = False
    DB_ECHO: bool = False
    # Swagger/ReDoc/OpenAPI are disabled in production unless explicitly enabled.
    ENABLE_API_DOCS: bool | None = None

    # ----- Database (PostgreSQL) -----
    DATABASE_URL: str
    SYNC_DATABASE_URL: str

    # ----- Security (JWT) -----
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 jam
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ----- Brute-force protection -----
    LOGIN_MAX_FAILED_ATTEMPTS: int = Field(default=5, ge=1, le=100)
    LOGIN_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)
    # slowapi/limits storage. Use redis://... in production so limits are shared by all workers.
    RATE_LIMIT_STORAGE_URI: str = "memory://"

    # ----- Anthropic AI -----
    AI_PROVIDER: Literal["anthropic", "gemini", "openai"] = "anthropic"
    ANTHROPIC_API_KEY: str = ""
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    # Provider yang kompatibel dengan OpenAI Chat Completions (OpenAI sendiri atau gateway lain).
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = ""
    AI_MODEL_OPERATIONAL: str = "claude-sonnet-4-6"
    AI_MODEL_STRATEGIC: str = "claude-opus-4-6"

    # ----- Redis (Celery Broker + Cache) -----
    REDIS_URL: str = "redis://localhost:6379/0"

    # ----- Market Data -----
    ALPACA_API_KEY: str = ""
    ALPACA_SECRET_KEY: str = ""
    MARKET_DATA_PROVIDER: Literal["yahoo", "eodhd"] = "yahoo"
    EODHD_API_KEY: str = ""
    EOD_PUBLICATION_DELAY_MINUTES: int | None = Field(default=None, ge=0, le=1440)
    MARKET_CALENDAR_VERIFIED: bool = False
    # Worker produk memperbarui harga saham tersimpan setiap hari setelah bursa tutup.
    # Hanya data harga dan indikator; analisis AI otomatis diatur per akun di Pengaturan dan
    # hanya berjalan untuk saham yang datanya sudah diperbarui.
    EOD_AUTO_SYNC: bool = True
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    APP_PUBLIC_URL: str = "http://localhost:3000"
    # Notifikasi alert ke Telegram (opsional). Hanya alert milik TELEGRAM_OWNER_EMAIL dikirim.
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    TELEGRAM_OWNER_EMAIL: str = ""

    # ----- CORS -----
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse string CORS origins menjadi list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def api_docs_enabled(self) -> bool:
        if self.ENABLE_API_DOCS is not None:
            return self.ENABLE_API_DOCS
        return not self.is_production

    @model_validator(mode="after")
    def _refuse_insecure_production(self) -> "Settings":
        if not self.is_production:
            return self
        problems = []
        if len(self.SECRET_KEY) < 32 or self.SECRET_KEY.lower() in _INSECURE_SECRET_KEYS:
            problems.append("SECRET_KEY harus acak dan minimal 32 karakter")
        if self.DEBUG or self.DB_ECHO:
            problems.append("DEBUG dan DB_ECHO harus False")
        if "sqlite" in self.DATABASE_URL:
            problems.append("DATABASE_URL produksi tidak boleh SQLite")
        if self.RATE_LIMIT_STORAGE_URI.startswith("memory"):
            problems.append("RATE_LIMIT_STORAGE_URI harus storage bersama (mis. redis://)")
        if any(o.startswith("http://") and "localhost" not in o for o in self.cors_origins_list):
            problems.append("CORS_ORIGINS produksi harus https")
        if problems:
            raise ValueError("Konfigurasi produksi tidak aman: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    """
    Menggunakan lru_cache agar Settings hanya dibuat sekali selama lifecycle aplikasi.
    """
    return Settings()


# Ekspor instance settings untuk diimpor di modul lain
settings = get_settings()
