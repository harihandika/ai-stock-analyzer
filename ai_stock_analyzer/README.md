# AI Stock Analyzer

Perbaikan R1 tersedia pada checkout: [laporan implementasi dan cara menjalankan](docs/implementasi_r1.md), [PRD perbaikan](docs/prd_perbaikan_aplikasi.md). Gunakan Alembic untuk schema baru/upgrade; jangan mengandalkan create_tables.py untuk memigrasikan database lama.

Platform analisis saham berbasis AI yang menggunakan **Volume Price Analysis (VPA)**, **Wyckoff Theory**, dan **Smart Money Concepts (SMC)** untuk mengidentifikasi peluang investasi dengan probabilitas tinggi.

---

## 🏗️ Tech Stack

| Layer | Teknologi |
|---|---|
| **Backend API** | Python 3.12, FastAPI |
| **Frontend UI** | Next.js 14 (App Router), React, Tailwind CSS, Lucide Icons |
| **Database** | PostgreSQL / SQLite (Development) |
| **ORM & Migration** | SQLAlchemy 2.0 (Async), Alembic |
| **Authentication** | JWT (python-jose), bcrypt (passlib), One-Time Refresh Token Rotation |
| **Cache & Observability** | Redis (dengan InMemory Fallback), Correlation ID Middleware |
| **AI Engine** | Claude 3.5 Sonnet (Anthropic SDK) |
| **Analysis Engine** | pandas, pandas-ta, scipy, yfinance |
| **Background Worker** | Celery + Redis |

---

## ✨ Fitur Utama

1. **SMC & Pattern Recognition Engine**:
   - **Order Blocks (Bullish & Bearish)**: Menemukan area jejak institusi/market maker.
   - **Liquidity Sweeps**: Mendeteksi jebakan *false breakout* pada area High/Low.
   - **Pola Klasik**: Mendeteksi pola *Cup & Handle* dan *Bull Flag*.
2. **Backtesting Strategi Trading**:
   - Pengujian histori interaktif berbasis Target Profit (%), Stop Loss (%), dan tahun histori.
   - Perhitungan otomatis *Win Rate*, *Average Profit*, *Max Drawdown*, dan *Trade History Table*.
3. **Manajemen Akun & Kuota Harian**:
   - Fitur logout aman di sisi server (*token revocation*).
   - Pengaturan profil & grafik pemakaian kuota harian (*Free: 3x/hari*, *Premium: Unlimited*).
4. **Interactive Dashboard & Stock Detail**:
   - Pencarian real-time dengan *debounce search*.
   - Chart OHLCV interaktif dengan pilihan timeframe (1W hingga 1Y).
   - Integrasi Watchlist pribadi dengan catatan (*notes*).

---

## 🚀 Cara Menjalankan (Development)

### 1. Prerequisites
- Python 3.12
- Node.js 18+ (untuk Frontend Next.js)
- Docker Desktop (opsional untuk PostgreSQL + Redis)
- Akun Anthropic (untuk API Key Claude)

### 2. Backend Setup (`ai_stock_analyzer`)

```bash
cd ai_stock_analyzer

# Buat virtual environment
uv venv --python 3.12 .venv

# Aktivasi Venv
# Windows:
.venv\Scripts\activate
# Linux/Mac:
source .venv/bin/activate

# Install dependencies
uv pip install -r requirements.txt

# Jalankan server FastAPI
uvicorn app.main:app --reload --port 8000
```

- **Swagger UI Documentation**: http://localhost:8000/docs
- **OpenAPI Schema Specification**: `docs/openapi.yaml`

### 3. Frontend Setup (`ai_stock_analyzer_frontend`)

```bash
cd ai_stock_analyzer_frontend

# Install dependencies
npm install

# Jalankan development server
npm run dev
```

Buka aplikasi di browser: **http://localhost:3000**

---

## 👤 Pemakaian Pribadi (sekali setup)

Jalankan dari folder `ai_stock_analyzer` dengan venv aktif (di Windows Git Bash:
`source .venv/Scripts/activate`). Backend, frontend, dan worker harus memakai `.env`
yang sama.

1. **Perbarui database** setelah menarik versi baru:
   ```bash
   alembic upgrade head
   ```
2. **Tambahkan ke `.env`** agar data diperbarui otomatis dan alert bisa terpicu
   (lihat penjelasannya di `.env.example`):
   ```
   EOD_PUBLICATION_DELAY_MINUTES=120
   MARKET_CALENDAR_VERIFIED=True
   EOD_AUTO_SYNC=True
   ```
   Isi juga `ANTHROPIC_API_KEY` (atau `AI_PROVIDER=gemini` + `GEMINI_API_KEY`) untuk analisis AI.
3. **Daftar akun** lewat aplikasi (http://localhost:3000/register), lalu jadikan akun Anda
   Premium supaya analisis AI tidak dibatasi 3x/hari:
   ```bash
   python -m scripts.set_tier email@anda.com premium
   ```
4. **Isi daftar saham awal** (40 saham besar BEI plus IHSG `^JKSE` sebagai acuan pasar untuk AI,
   butuh beberapa menit). Bisa juga ticker pilihan
   sendiri, misalnya `python -m scripts.sync_universe BBCA.JK GOTO.JK`:
   ```bash
   python -m scripts.sync_universe
   ```
5. **Biarkan worker berjalan** di terminal terpisah. Worker memproses analisis AI yang Anda
   minta, mengevaluasi alert, dan memperbarui harga semua saham tersimpan setiap hari bursa
   setelah penutupan (bagian ini tidak menjalankan AI):
   ```bash
   python -m app.worker.product_worker
   ```
6. **Analisis AI otomatis (opsional)**: di Pengaturan, pilih jumlah maksimal saham Watchlist
   yang dianalisis per hari. Worker menjalankannya setelah harga hari itu masuk, dimulai dari
   sinyal yang paling lama. Setiap analisis memakai jatah provider AI Anda, jadi sesuaikan
   dengan batas paket Anda. Butuh `EOD_AUTO_SYNC=True`.

Saham yang datanya Anda ambil lewat aplikasi (tombol **Ambil data** atau **Sinkronkan Data**) otomatis ikut
diperbarui setiap hari.

### Menyalakan semuanya sekaligus (Windows)

Setelah setup di atas, cukup klik dua kali `start.bat` di root repo (atau jalankan dari
terminal). Skrip ini menjalankan `alembic upgrade head`, lalu membuka tiga jendela
"AI Stock - Backend/Worker/Frontend" dan browser di http://localhost:3000. Tutup ketiga
jendela itu untuk mematikan aplikasi.

```bat
start.bat              :: frontend mode pengembangan
start.bat prod         :: build frontend dulu, lebih ringan untuk dipakai harian
start.bat nobrowser    :: jangan membuka browser
```

### Notifikasi alert ke Telegram (opsional)

1. Buat bot lewat [@BotFather](https://t.me/BotFather) dan salin tokennya ke `.env` sebagai
   `TELEGRAM_BOT_TOKEN`.
2. Kirim pesan apa saja ke bot Anda, lalu lihat chat id Anda:
   ```bash
   python -m scripts.telegram_test --chat-id
   ```
3. Isi `TELEGRAM_CHAT_ID` dan `TELEGRAM_OWNER_EMAIL` (email akun Anda di aplikasi), lalu uji:
   ```bash
   python -m scripts.telegram_test
   ```
4. Nyalakan ulang worker. Setiap alert milik akun itu yang terpicu juga dikirim ke Telegram.
   Tombol **Buat alert stop & target** di Rencana transaksi membuat alert untuk level rencana.

Lupa kata sandi tanpa SMTP: `python reset_password.py email@anda.com`.

---

## 🧪 Menjalankan Unit & Integration Tests

```bash
cd ai_stock_analyzer
pytest tests/ --ignore=tests/worker -v
```

---

## 📖 Dokumentasi Lengkap & Changelog

- **[CHANGELOG.md](CHANGELOG.md)**: Catatan rilis lengkap dari Sprint 1 hingga Sprint 10.
- **[OpenAPI Spec](docs/openapi.yaml)**: Dokumentasi API lengkap 15 endpoint.
# Implementasi tindak lanjut PRD

Riset/pemantauan, job persisten, pilihan Gemini/EODHD, rencana transaksi, akun dan backtest berbiaya dijelaskan pada [laporan implementasi PRD](docs/implementasi_prd_20261019.md). Selain API dan frontend, jalankan worker produk terpisah dengan environment/database yang sama:

```bash
.venv/bin/alembic upgrade head
.venv/bin/python -m app.worker.product_worker
```

Worker memakai antrean pada database aplikasi; jangan memakai broker SQLite lama sebagai antrean produk. Penggunaan provider/email nyata tetap membutuhkan konfigurasi dan verifikasi sebagaimana laporan.
