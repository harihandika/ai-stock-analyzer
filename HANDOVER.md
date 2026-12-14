# AI Stock Analyzer - Handover

Status per 14 Desember 2026, di `main` (branch `claude/audit-kesiapan-pasar` sudah digabung
fast-forward ke `main`; kerja baru langsung dari `main` atau branch baru darinya).

## Tujuan saat ini

Aplikasi untuk **pemakaian pribadi dan pengujian** oleh pemilik repo, di Windows (Git Bash).
Urusan OJK, lisensi data komersial, pembayaran, dan Syarat & Ketentuan **sengaja ditunda**.
Prioritas: aplikasi yang jalan dengan baik dan nyaman dipakai sendiri.

## Struktur

- `ai_stock_analyzer/` - backend FastAPI (Python 3.12, SQLAlchemy async, Alembic).
  Worker job terpisah: `python -m app.worker.product_worker`.
- `ai_stock_analyzer_frontend/` - Next.js 16 (baca `AGENTS.md` di folder itu: API Next 16
  berbeda, misalnya `src/proxy.ts` menggantikan middleware).

## Sudah dikerjakan di branch ini

1. Audit kesiapan pasar: `ai_stock_analyzer/docs/audit_kesiapan_pasar_2026-12-13.md`
   (bagian "Status perbaikan" berisi apa yang sudah dan belum dikerjakan).
2. Keamanan: kunci akun setelah 5 login gagal (migrasi `r3_security`), validasi konfigurasi
   saat `APP_ENV=production`, log SQL dipisah ke `DB_ECHO`, header keamanan (CSP dll.),
   `.dockerignore`, skrip seed aman, hapus akun `DELETE /auth/me`.
3. UX: bahasa Indonesia, format angka id-ID, registrasi langsung login, empty state,
   banner kuota habis, saran ticker `.JK`. Reset CSS global ada di `@layer base` di
   `globals.css`; jangan pindahkan keluar layer karena akan mengalahkan utility Tailwind v4.
4. Pemakaian pribadi:
   - `app/services/eod_sync.py`: worker memperbarui harga semua saham tersimpan setiap hari
     bursa setelah penutupan + delay (kalender `exchange_calendars`), tanpa AI.
   - `scripts/set_tier.py` (akun jadi Premium), `scripts/sync_universe.py` (40 saham BEI).
   - Langkah setup: bagian "Pemakaian Pribadi" di `ai_stock_analyzer/README.md`.
5. Uji pertama dengan data asli di komputer pemilik (14 Des 2026) menemukan dan memperbaiki:
   - `yfinance` 0.2.40 ditolak Yahoo (respons kosong, "possibly delisted"); dinaikkan ke
     1.8.0 (memakai `curl_cffi`).
   - Validator OHLC di `do_sync_stock` menolak seluruh histori BEI karena galat pembulatan
     float dari harga `auto_adjust` (mis. high < close sebesar 1e-12). Sekarang toleransi
     relatif 1e-9, lalu high/low dirapikan agar candle konsisten.
   - SQLite "database is locked" membuat worker mati saat sync ribuan baris. Sekarang WAL +
     `busy_timeout` 60 detik (`app/infrastructure/database.py`), dan worker mencatat error
     lalu lanjut (`app/worker/product_worker.py`).
   - Yahoo mengirim harga disesuaikan yang berbeda tipis antar-permintaan, jadi revisi data
     berubah saat job dicoba ulang dan menghasilkan `IDEMPOTENCY_CONFLICT` yang menutupi
     error asli. Kunci percobaan job kini memuat revisi data (`app/services/jobs.py`).
   - Kunci AI salah dulu tampil sebagai "tidak dapat dihubungi" dan dicoba ulang. Sekarang
     `AI_AUTH_FAILED` / `AI_MODEL_NOT_FOUND` (status 424, tidak dicoba ulang) dengan pesan
     yang menyebut variabel `.env` yang perlu diperiksa.

6. Provider AI ketiga `AI_PROVIDER=openai` (`call_openai_compatible` di
   `app/infrastructure/ai_client.py`): endpoint OpenAI Chat Completions apa pun lewat
   `OPENAI_BASE_URL` (wajib https), `OPENAI_API_KEY`, `OPENAI_MODEL`. Pemilik memakai gateway
   `https://api.xingchiapi.com/v1` dengan model `gpt-6.1-sol` (satu-satunya model yang bisa
   dipakai di gateway itu); kuncinya belum diisi, jadi analisis AI belum pernah diuji nyata.
   Permintaan memakai `response_format: json_object` tanpa `temperature`; bila gateway menolak
   salah satunya, sesuaikan di fungsi itu.

## Cara memverifikasi perubahan

- Backend: `cd ai_stock_analyzer && python -m pytest tests/ -q` (terakhir: 145 lulus).
- Frontend: `npm run lint` dan `npm run build` di `ai_stock_analyzer_frontend`.
- Smoke browser dengan data tiruan: lihat job `browser` di `.github/workflows/` untuk cara
  menyalakan `tests.browser_app`, `tests.browser_worker`, dan `next start` di port 3001,
  lalu `python tests/browser_smoke.py` (terakhir: 20/20 lulus di database baru).
- Jika endpoint API berubah, jalankan `python -m scripts.export_openapi` (CI membandingkannya).

## Catatan penting

- Data Yahoo sungguhan sudah terbukti jalan di komputer pemilik (BBCA.JK, BBRI.JK: 1.199 hari).
- Analisis AI sungguhan sudah jalan (14 Des 2026) dengan `AI_PROVIDER=gemini` dan model
  `gemini-3.5-flash-lite` (paket gratis Google AI Studio). `gemini-2.5-flash` ditolak Google
  untuk pengguna baru (404), jadi bawaan diganti. Gateway xingchiapi (poin 6) menolak aplikasi
  ini (`client_not_allowed`: hanya untuk klien coding interaktif), jadi tidak dipakai; jangan
  menyamar sebagai klien lain untuk melewatinya.
- Revisi data masih berubah tiap sync karena harga Yahoo yang disesuaikan berbeda tipis; akibatnya
  cache analisis AI jarang terpakai ulang. Kandidat perbaikan: bulatkan harga sebelum hitung revisi.
- Di komputer pemilik, `.next` lama dari branch `main` membuat semua halaman 404; hapus `.next`
  bila itu terjadi lagi setelah pindah branch.
- Untuk lokal cukup SQLite: `DATABASE_URL=sqlite+aiosqlite:///./pribadi.db` dan
  `SYNC_DATABASE_URL=sqlite:///./pribadi.db`. Redis dan Docker tidak wajib.
- Jangan commit `.env` atau berkas database.

## Rencana berikutnya (urutan prioritas pemilik)

1. `start.bat` di root repo: menyalakan backend, worker, dan frontend sekaligus
   (cek venv `.venv/Scripts`, jalankan `alembic upgrade head` dulu).
2. Notifikasi alert ke Telegram (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` di `.env`),
   dikirim dari `app/services/alerts.py` saat event alert dibuat; gagal kirim tidak boleh
   menggagalkan evaluasi alert.
3. Sinyal exit/SELL dan level entry/TP/SL otomatis dari support/resistance dan ATR,
   terisi ke Rencana Transaksi (`app/services/trade_plans.py`, halaman `/research?tab=plans`).
4. Lainnya: dashboard N+1 (`/price` per saham), data fundamental, lockfile `uv lock`.
