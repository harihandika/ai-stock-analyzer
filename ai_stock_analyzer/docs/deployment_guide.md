# Deployment Guide: AI Stock Analyzer

Panduan ini akan membantu Anda meng-hosting AI Stock Analyzer agar bisa diakses dari internet dan berjalan 24/7.
Kita akan menggunakan arsitektur gratis (free tier) yang terdiri dari:
1. **Supabase** (Database PostgreSQL)
2. **Upstash** (Redis Cloud)
3. **Render** (Hosting Backend & Background Worker)

## 0. Wajib sebelum go-live

Backend menolak start dengan `APP_ENV=production` bila konfigurasinya tidak
aman. Pesan galatnya diawali `Konfigurasi produksi tidak aman:` dan menyebut
setiap masalah. Yang diperiksa:

| Variabel | Nilai produksi |
| --- | --- |
| `APP_ENV` | `production` |
| `SECRET_KEY` | minimal 32 karakter acak: `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DEBUG`, `DB_ECHO` | `False`. Log SQL berisi email dan hash password. |
| `DATABASE_URL` | PostgreSQL, bukan SQLite |
| `RATE_LIMIT_STORAGE_URI` | URL Redis (mis. sama dengan `REDIS_URL`). `memory://` membuat setiap proses punya hitungan sendiri dan hilang saat restart. |
| `CORS_ORIGINS` | hanya origin `https://` frontend Anda |
| `ENABLE_API_DOCS` | biarkan kosong; Swagger `/docs` otomatis mati di produksi |

### IP klien yang benar untuk rate limit

Rate limit login (5/menit) dan registrasi (3/menit) dihitung per IP. IP itu
diambil dari header `X-Forwarded-For` **hanya** bila koneksi datang dari alamat
di `FORWARDED_ALLOW_IPS`. Dua kesalahan yang ditemukan saat audit:

- Proxy yang meneruskan `X-Forwarded-For` kiriman klien apa adanya (termasuk
  rewrite Next.js `/api/v1/*`) membuat penyerang bebas mengganti IP di setiap
  request, sehingga rate limit tidak berlaku.
- Tanpa header itu, semua pengguna terlihat dari IP proxy yang sama dan saling
  menghabiskan kuota satu sama lain.

Karena itu:

1. Taruh backend di belakang reverse proxy yang **menambahkan** IP klien asli,
   misalnya nginx:
   ```nginx
   proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
   proxy_set_header X-Forwarded-Proto $scheme;
   ```
2. Jalankan uvicorn dengan `--proxy-headers` dan set `FORWARDED_ALLOW_IPS` ke
   alamat proxy tersebut saja (jangan `*`). Image Docker sudah memakai
   `--proxy-headers` dengan default `127.0.0.1`.
3. Arahkan browser ke backend lewat proxy itu (`NEXT_PUBLIC_API_URL`), bukan
   lewat rewrite Next.js.
4. Setelah deploy, uji dari satu mesin: kirim 6 login salah ke email berbeda
   dengan nilai `X-Forwarded-For` acak di tiap request. Request ke-6 harus
   mendapat HTTP 429. Bila tidak, IP masih bisa dipalsukan.

Lapisan kedua tidak bergantung IP: akun dikunci sementara setelah
`LOGIN_MAX_FAILED_ATTEMPTS` (default 5) login gagal selama
`LOGIN_LOCKOUT_MINUTES` (default 15 menit). Reset password atau ganti password
membuka kunci itu.

### Akun awal

`seed_db.py` dan `create_test_user.py` menolak berjalan di produksi. Untuk
mereset password pengguna gunakan `python reset_password.py email@domain`;
password diminta lewat prompt, tidak ditulis di perintah.

## 1. Setup Database di Supabase
Supabase menyediakan PostgreSQL gratis berkapasitas 500MB yang sangat cukup untuk tahap awal.
1. Buka [Supabase.com](https://supabase.com/) dan buat project baru.
2. Masukkan nama project dan buat password database yang kuat.
3. Setelah project selesai dibuat, buka menu **Settings > Database**.
4. Cari bagian **Connection String** dan pilih opsi **URI**.
5. Copy Connection String tersebut. Formatnya akan seperti ini:
   `postgresql://postgres.xxxxxx:[YOUR-PASSWORD]@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres`
6. Buka terminal di komputer Anda, masuk ke folder project, lalu jalankan migrasi Alembic untuk membuat struktur tabel di Supabase:
   ```bash
   # Ganti URL di bawah dengan koneksi Supabase Anda
   set SYNC_DATABASE_URL=postgresql://postgres.xxxxxx:PASSWORD_ANDA@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres
   
   alembic upgrade head
   ```

## 2. Setup Redis di Upstash
Upstash menyediakan Redis serverless gratis yang sempurna untuk Celery broker.
1. Buka [Upstash.com](https://upstash.com/) dan login.
2. Buat database Redis baru (pilih region Singapore agar dekat dengan Supabase).
3. Scroll ke bawah dan cari bagian **Redis Connect**.
4. Copy `REDIS_URL`. Formatnya akan seperti: `rediss://default:xxxxx@yyyy.upstash.io:32456`.

## 3. Deploy Backend ke Render
Render akan menjalankan FastAPI (Web Service) dan Celery (Background Worker).
1. Buka [Render.com](https://render.com/) dan hubungkan dengan akun GitHub Anda.
2. Buat layanan baru: **New > Web Service**.
3. Hubungkan repositori GitHub AI Stock Analyzer Anda.
4. Isi konfigurasi berikut:
   - **Environment**: Python
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port 10000 --proxy-headers` (lihat bagian 0 tentang `FORWARDED_ALLOW_IPS`)
5. Tambahkan **Environment Variables** berikut:
   - `DATABASE_URL`: `postgresql+asyncpg://...` (Ubah awalan URL Supabase dari `postgresql://` menjadi `postgresql+asyncpg://`)
   - `SYNC_DATABASE_URL`: `postgresql://...` (URL Supabase original)
   - `SECRET_KEY`: Buat string acak yang panjang
   - `ANTHROPIC_API_KEY`: API Key Claude Anda
   - `REDIS_URL`: URL Upstash Anda
   - `APP_ENV`: `production`
   - `RATE_LIMIT_STORAGE_URI`: URL Upstash Anda (boleh sama dengan `REDIS_URL`)
   - `CORS_ORIGINS`: domain frontend, mis. `https://app-anda.vercel.app`
   - `FORWARDED_ALLOW_IPS`: alamat proxy di depan backend (lihat bagian 0)
6. Klik **Create Web Service**.

## 4. Deploy Worker ke Render

### Worker job produk (wajib)
Job analisis AI (sinkron data lalu analisis) dan evaluasi alert diproses oleh
worker yang membaca antrean di database. Tanpa worker ini job analisis tetap
berstatus antre dan alert tidak pernah terpicu.
1. Di Dashboard Render, klik **New > Background Worker** dan hubungkan repositori.
2. **Build Command**: `pip install -r requirements.txt`
3. **Start Command**: `python -m app.worker.product_worker`
4. Masukkan Environment Variables yang sama dengan Web Service.

### Celery Worker & Beat (opsional, jadwal lama)
Agar sinkronisasi harian berjalan otomatis, Anda butuh Background Worker.
1. Di Dashboard Render, klik **New > Background Worker**.
2. Hubungkan kembali repositori yang sama.
3. Isi konfigurasi:
   - **Environment**: Python
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `celery -A app.worker.celery_app worker --loglevel=info`
4. Masukkan Environment Variables yang sama dengan Web Service.
5. Ulangi langkah 1-4 untuk membuat satu worker lagi, tapi ubah **Start Command**-nya menjadi:
   `celery -A app.worker.celery_app beat --loglevel=info`

## 5. Monitoring (UptimeRobot)
Render versi gratis akan "tertidur" jika tidak ada aktivitas selama 15 menit. Agar aplikasi selalu hidup:
1. Buka [UptimeRobot.com](https://uptimerobot.com/).
2. Buat Monitor baru bertipe **HTTP(s)**.
3. Masukkan URL Web Service Render Anda ditambah `/api/v1/health` (contoh: `https://ai-stock-xxx.onrender.com/api/v1/health`).
4. Set interval ping setiap 10 menit.

Aplikasi Anda sekarang sudah berjalan di cloud dan akan menganalisis saham secara otomatis setiap pukul 17:30 WIB!

## 6. Deploy Frontend ke Vercel (Next.js)
Karena kita memiliki frontend berbasis Next.js (`ai_stock_analyzer_frontend`), tempat terbaik dan gratis untuk melakukan deployment adalah **Vercel**.
1. Pastikan seluruh kode frontend Anda sudah di-push ke GitHub.
2. Buka [Vercel.com](https://vercel.com/) dan login dengan GitHub.
3. Klik **Add New... > Project**.
4. Import repositori GitHub AI Stock Analyzer Anda.
5. Pada bagian **Root Directory**, klik **Edit** dan pilih folder `ai_stock_analyzer_frontend` karena aplikasi Next.js berada di dalam folder tersebut.
6. Pada bagian **Environment Variables**, tambahkan:
   - `NEXT_PUBLIC_API_URL`: URL Backend Render Anda (contoh: `https://ai-stock-xxx.onrender.com/api/v1`)
7. Klik **Deploy**. Tunggu beberapa menit hingga proses build selesai.
8. Aplikasi Frontend interaktif Anda kini bisa diakses secara publik lewat domain dari Vercel!
