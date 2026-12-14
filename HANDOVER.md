# AI Stock Analyzer - Handover

Status per 14 Desember 2026, branch `claude/audit-kesiapan-pasar` (belum digabung ke `main`).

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

## Cara memverifikasi perubahan

- Backend: `cd ai_stock_analyzer && python -m pytest tests/ -q` (terakhir: 128 lulus).
- Frontend: `npm run lint` dan `npm run build` di `ai_stock_analyzer_frontend`.
- Smoke browser dengan data tiruan: lihat job `browser` di `.github/workflows/` untuk cara
  menyalakan `tests.browser_app`, `tests.browser_worker`, dan `next start` di port 3001,
  lalu `python tests/browser_smoke.py` (terakhir: 20/20 lulus di database baru).
- Jika endpoint API berubah, jalankan `python -m scripts.export_openapi` (CI membandingkannya).

## Catatan penting

- Data Yahoo dan AI sungguhan belum pernah diuji di sandbox (jaringan diblokir); semua test
  memakai fixture. Uji nyata dilakukan di komputer pemilik.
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
