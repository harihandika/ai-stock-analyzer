# Audit kesiapan pasar — AI Stock Analyzer

Tanggal: 13 Desember 2026. Commit yang diuji: `d17f260` (branch default).

## Ringkasan

Secara teknis aplikasi ini sudah matang: test lulus, data antar-user terisolasi, kuota dan validasi input benar, dan aplikasi jujur soal data yang belum tersedia. **Namun aplikasi ini belum siap dijual.** Ada empat jenis penghalang:

1. **Legal dan lisensi data.** Belum ada kepastian izin untuk memberi rekomendasi BUY berbayar, belum ada lisensi data pasar komersial, dan belum ada Syarat & Ketentuan, Kebijakan Privasi, atau penghapusan akun.
2. **Data.** Saat pertama dipasang, database saham kosong. User harus menekan "Sinkronkan" untuk setiap ticker secara manual. Belum ada pengambilan data EOD terjadwal.
3. **Monetisasi.** Belum ada landing page, halaman harga, pembayaran, upgrade ke Premium, atau panel admin.
4. **Keamanan produksi.** Rate limit login bisa di-bypass. Log berisi hash password. Default konfigurasinya belum aman untuk produksi.

Di luar itu, nilai jual produknya masih tipis. AI hanya membaca indikator teknikal, tidak ada sinyal SELL atau target harga, dan belum ada rekam jejak performa AI. Saat ini produknya sulit bersaing dengan platform gratis yang sudah populer di Indonesia.

## Cara pengujian dan batasannya

| Pemeriksaan | Hasil |
|---|---|
| Suite backend (pytest, SQLite) | **107 lulus**, 0 gagal |
| Lint, TypeScript, dan build produksi frontend (Next 16) | Lulus |
| Smoke browser bawaan repo (`tests/browser_smoke.py`) | **19/19 lulus** |
| Uji eksplorasi sebagai user (Playwright, desktop 1366px dan mobile 390px) | Lihat temuan di bawah |
| Uji API: IDOR, validasi, kuota, rate limit, header keamanan | Lihat temuan di bawah |

Batasan: jaringan sandbox memblokir Yahoo Finance dan tidak ada API key AI. Karena itu ada dua mode pengujian:

- **(a) Mode normal**, tanpa data. Dipakai untuk melihat pengalaman user baru.
- **(b) Mode fixture repo** (`tests.browser_app`). Data pasar dan jawaban AI di sini adalah data tiruan yang terkontrol.

Akurasi data nyata, kualitas analisis AI nyata, pengiriman email, dan status CI di GitHub **belum terverifikasi**.

---

## Yang sudah bagus (pertahankan)

- **Isolasi data antar-user sudah benar.** User lain mendapat 404 saat membaca, mengubah, atau menghapus rencana transaksi, alert, dan hasil backtest milik user lain.
- **Validasi input ketat.** Contohnya: stop < entry < target, mata uang rencana harus sama dengan mata uang saham, dan batas TP/SL/tahun backtest. `PATCH /auth/me` menolak field `subscription_tier`, jadi user tidak bisa menaikkan sendiri ke Premium.
- **Kuota Free 3x/hari berjalan atomik.** Analisis ke-4 ditolak (`QUOTA_EXHAUSTED`). Cache hit tidak memotong kuota.
- **Rotasi refresh token, sesi yang bisa dicabut, dan logout yang mencabut access token** sudah teruji.
- **Aplikasi jujur soal data.** Tidak ada angka palsu, ticker invalid tidak menampilkan sinyal, dan skor tidak diklaim sebagai probabilitas.
- **Tampilan mobile 390px tidak meluber ke samping.** Grafik candlestick dan indikator juga tampil baik.

---

## P0 — Penghalang sebelum dijual

### 1. Legal dan kepatuhan (konsultasikan dengan konsultan hukum pasar modal)

- **Rekomendasi BUY berbayar.** Di Indonesia, pemberian nasihat efek untuk imbalan pada umumnya termasuk kegiatan Penasihat Investasi yang diatur dan diawasi OJK. Pastikan dulu apakah model bisnisnya memerlukan izin, atau perlu diposisikan sebagai alat edukasi/analisis tanpa rekomendasi personal. Hal ini menentukan copywriting, label BUY/HOLD/WAIT, dan cara pemasaran.
- **Lisensi data pasar.** Yahoo Finance (provider default) tidak ditujukan untuk penggunaan komersial atau redistribusi. Menampilkan data harga IDX kepada pelanggan berbayar umumnya memerlukan lisensi dari BEI atau dari vendor data resmi. Adapter EODHD sudah ada, tetapi hak display-nya juga perlu dicek sesuai paket yang dibeli. Laporan sebelumnya pun mencatat ini sebagai gerbang G1 yang masih terbuka.
- **UU PDP (UU 27/2022).** Belum ada Kebijakan Privasi, persetujuan pemrosesan data, fitur hapus akun, ataupun ekspor data pribadi. Tidak ada endpoint `DELETE /auth/me`.
- **Belum ada Syarat & Ketentuan dan disclaimer risiko** yang harus disetujui user saat registrasi.

### 2. Data: aplikasi kosong saat pertama dipakai

- Instalasi baru menampilkan **"Total Saham Tersedia: 0"**. Screener, rekomendasi, dan alert kosong.
- User harus tahu ticker-nya, lalu menekan **Sinkronkan Data** per saham. Pencarian "bca" malah menyarankan ticker `BCA`, bukan `BBCA.JK`.
- Perbaikan:
  - Preload seluruh emiten IDX beserta sektornya, ditambah daftar populer seperti LQ45 dan IDX30.
  - Jalankan pengambilan EOD terjadwal (cron/worker) setelah penutupan bursa, lengkap dengan monitoring kegagalan.
  - Buat autocomplete yang otomatis menerima "BBCA" sebagai `BBCA.JK`.
- Alert dan screener baru bernilai jika data diperbarui otomatis setiap hari. Saat ini kalender bursa juga masih `unknown` secara default (`MARKET_CALENDAR_VERIFIED=False`), sehingga alert tidak akan pernah terpicu.

### 3. Monetisasi belum ada

- `/` langsung diarahkan ke `/login`. **Tidak ada landing page** yang menjelaskan produk, harga, FAQ, atau contoh hasil.
- **Tidak ada pembayaran** (misalnya Midtrans atau Xendit) dan tidak ada alur upgrade ke Premium. Halaman panduan bahkan menyatakan bahwa upgrade belum tersedia.
- **Tidak ada panel admin** untuk mengelola user, tier, refund, dan biaya AI. Mengubah tier hanya bisa langsung lewat database.
- **Momen kuota habis tidak dimanfaatkan.** UI hanya menulis *"Job analisis: Gagal; hasil terakhir dipertahankan"*, tanpa alasan, waktu reset, atau tombol upgrade. Padahal itu momen niat beli tertinggi.
- Belum ada analytics produk (funnel registrasi → analisis → upgrade) maupun pelacakan biaya token AI per user.

### 4. Keamanan produksi (sudah direproduksi)

| Temuan | Bukti | Perbaikan |
|---|---|---|
| **Rate limit login bisa di-bypass** | Lewat proxy Next, mengirim `X-Forwarded-For` acak di setiap request menghasilkan 12+ percobaan password salah tanpa 429. Login dengan password benar tetap lolos saat IP asli sudah kena limit. Brute-force password jadi praktis tanpa batas. | Hanya percayai header forwarded dari proxy milik sendiri (`--forwarded-allow-ips`), tambahkan lockout per akun/email, dan gunakan storage Redis untuk limiter. |
| **Rate limit dihitung per IP dan disimpan di memori** | Selama pengujian, user baru ikut terblokir 429 karena percobaan sebelumnya dari IP yang sama. Pengguna di balik NAT kantor/kampus akan berbagi kuota 5 login/menit. Limiter tidak tersinkron antar-worker. | Gunakan key per akun dan per IP, dengan storage Redis. |
| **Hash password dan email masuk log** | Default `DEBUG=True` membuat SQLAlchemy `echo=True`. Dalam beberapa menit, log berisi 12 hash bcrypt dan email user, dengan ukuran sekitar 1 MB. | Gunakan default `DEBUG=False` dan `APP_ENV=production`. Pisahkan `echo` dari `DEBUG`. |
| **Konfigurasi produksi tidak dijaga** | `SECRET_KEY` contoh di `.env.example` tetap diterima. `/docs` dan `/openapi.json` selalu terbuka. `/health` membocorkan nama environment. | Validasi saat startup: tolak secret lemah/default di produksi, dan matikan docs di produksi. |
| **Token bisa dibaca JavaScript dan tidak ada header keamanan** | Access/refresh token disimpan di cookie `js-cookie` (bukan httpOnly). Tidak ada CSP, X-Frame-Options, HSTS, atau nosniff. Satu celah XSS saja bisa berujung pengambilalihan akun. | Pindahkan refresh token ke cookie httpOnly yang di-set server, lalu tambahkan header keamanan di `next.config.ts`. |
| **Docker image bisa ikut membawa rahasia** | Tidak ada `.dockerignore`, sedangkan `Dockerfile` menjalankan `COPY . .`, sehingga `.env`, `.venv`, dan database lokal ikut masuk ke image. Container berjalan sebagai root. | Tambahkan `.dockerignore`, user non-root, dan multi-stage build. |
| **Akun premium bawaan dengan password lemah** | `seed_db.py` membuat `admin@example.com`/`admin123` dan `create_test_user.py` membuat `admin@test.com`/`password`, keduanya bertier premium. | Pindahkan ke folder dev-only dan jangan dijalankan di produksi. |

---

## P1 — Nilai produk (alasan orang mau membayar)

- **AI hanya membaca indikator teknikal.** Belum ada data fundamental (PER, PBV, ROE, dividen), berita/sentimen, maupun broker summary/foreign flow yang sangat dicari trader ritel Indonesia.
- **Tidak ada sinyal SELL atau exit.** Pilihannya hanya `BUY`/`HOLD`/`WAIT`, padahal user yang sudah memegang saham butuh tahu kapan keluar.
- **Target harga dan stop loss dari AI sengaja dihapus.** Alasannya bisa dimengerti, tetapi user biasanya membeli produk seperti ini justru untuk mendapat area entry, TP, dan SL. Solusinya, buat level dari metode yang bisa dijelaskan (support/resistance, ATR, order block) lalu isi otomatis ke Rencana Transaksi. Saat ini semua field rencana diisi manual.
- **Belum ada bukti bahwa AI-nya bagus.** Backtest yang ada menguji satu strategi rule-based yang tetap (Wyckoff Spring + Stopping Volume, atau FVG + CHoCH), bukan rekomendasi AI. Di data uji, hasilnya 0 transaksi. Untuk pemasaran, yang paling meyakinkan adalah **rekam jejak publik**: semua sinyal AI yang pernah keluar dan bagaimana hasilnya 5, 10, dan 20 hari kemudian.
- **Notifikasi hanya in-app.** Pasar Indonesia sangat bergantung pada Telegram/WhatsApp, email, dan push notification di HP.
- **Pesaing.** Platform gratis seperti Stockbit dan RTI Business sudah menyediakan grafik, fundamental, dan komunitas. Diferensiasinya perlu dibuat tegas, misalnya "ringkasan AI harian watchlist Anda + alert Telegram + rekam jejak transparan".

## P1 — UX dan kerapian (temuan uji sebagai user)

1. **Bahasa campur Inggris/Indonesia.** Contoh: "Welcome Back", "Sign In", "Sign Out", "Settings", "Free Tier", "Configuration", "Run Backtest", "Win Rate", "Trade History", dan status `succeeded`.
2. **Copy terasa seperti catatan engineer.** "Provenance real", "Revisi data: 7b630fa7…" (hash 64 karakter), kode mentah `bullish_fvg`/`bos`/`choch` di screener, serta empat baris status keterkinian di setiap kartu saham. Sederhanakan, lalu pindahkan detail teknis ke tooltip.
3. **Format angka.** Harga IDR tampil dengan 4 desimal ("Rp 99,7111"), sedangkan harga adjusted dari provider memang sering pecahan. Pemisah desimal juga tidak konsisten ("Rp 99,7111" vs OHLC "99.711" vs "0.72%"). Modal backtest tampil "10000000" tanpa pemisah ribuan. Perubahan harga tidak diberi warna hijau/merah.
4. **Registrasi tidak langsung login.** User diarahkan ke halaman login dan harus mengetik ulang emailnya.
5. **Saham yang belum disinkron tampil sebagai kotak error merah** berisi tiga pesan ("tidak ditemukan") dan "Pembaruan belum berhasil", padahal user belum melakukan apa-apa. Ganti dengan empty state yang ramah dan satu tombol "Ambil data".
6. **Gaya komponen tidak konsisten.** Tombol pagination dashboard tampil polos tanpa styling, menu "Panduan dan glosarium" di sidebar tidak punya ikon, dan jarak antarbagian dashboard rapat.
7. **Proteksi route tidak lengkap.** Middleware hanya melindungi `/dashboard`, `/stock`, dan `/watchlist`. `/research` dan `/settings` hanya bergantung pada pengecekan di sisi client.
8. **Belum ada onboarding** untuk user baru, misalnya tur singkat atau watchlist contoh yang sudah terisi.

## P2 — Operasional dan teknis

- `ai_stock_analyzer/.github/workflows/deploy.yml` berada di folder bersarang, sehingga **tidak pernah dijalankan GitHub**. Belum ada pipeline deploy, image frontend, konfigurasi worker produksi, reverse proxy/TLS, backup database, ataupun monitoring error (Sentry/uptime).
- Dependensi inti tidak di-pin (`pandas`, `numpy`, `scipy`, `pandas-ta`). Saat ini terpasang pandas 3.x yang memunculkan banyak deprecation warning. Sebaliknya, `anthropic==0.29.0` sudah sangat lama. Buat lockfile (misalnya `uv lock`).
- Next.js 16 memberi peringatan bahwa `middleware.ts` sudah deprecated dan perlu diganti ke `proxy`.
- `celery_broker.sqlite` ikut ter-commit. Jalur Celery lama dan worker produk berjalan berdampingan, jadi pilih satu.
- Dashboard memanggil `/price` satu per satu untuk setiap saham (N+1 request). Sebaiknya gabungkan dalam satu endpoint.
- Belum ada uji beban. Target PRD (100 ticker × 5 tahun × 20 user) juga belum diukur.

---

## Urutan kerja yang disarankan

**Tahap 1 — Layak dibuka untuk beta tertutup (gratis)**

- Perbaiki keamanan P0: rate limit, log, konfigurasi produksi, cookie httpOnly + header keamanan, dan `.dockerignore`.
- Siapkan provider data berlisensi, preload emiten IDX, jalankan EOD terjadwal, dan verifikasi kalender bursa.
- Satukan bahasa ke Indonesia, rapikan copy dan format angka, aktifkan login otomatis setelah registrasi, dan buat empty state yang ramah.
- Siapkan deploy produksi beserta backup dan monitoring.

**Tahap 2 — Layak dijual**

- Selesaikan konsultasi legal (OJK/PDP), lalu terbitkan Syarat & Ketentuan, Kebijakan Privasi, disclaimer, dan fitur hapus akun.
- Buat landing page, halaman harga, pembayaran (Midtrans/Xendit), upgrade/downgrade, dan panel admin.
- Tampilkan CTA upgrade saat kuota habis, dan pasang analytics funnel.

**Tahap 3 — Alasan membeli dan bertahan**

- Bangun rekam jejak sinyal AI yang transparan, tambahkan sinyal exit/SELL serta level entry/TP/SL yang bisa dijelaskan.
- Tambahkan alert via Telegram/WhatsApp/email dan ringkasan harian watchlist.
- Tambahkan data fundamental dan foreign flow.
- Jalankan pilot dengan 5–20 user nyata, lalu ukur retensi 7 dan 30 hari.
