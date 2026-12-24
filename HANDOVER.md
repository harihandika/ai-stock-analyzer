# AI Stock Analyzer - Handover

Status per 24 Desember 2026. Semua pekerjaan di bawah sudah ada di `main`; kerja baru dibuat
di branch dari `main`, dan digabung hanya setelah pemilik menyetujui.

## Posisi terakhir (baca ini dulu)

- Perbaikan hasil uji pengguna (poin 14) sudah digabung (`1d94191`); CI hijau.
- Semua fitur sejak 14 Des 2026 hanya diuji dengan data dan AI tiruan. Pemilik belum bisa
  mengetes sendiri.
- Dari sesi cloud, harga Yahoo tidak bisa diambil (ditolak karena alamat server, terakhir
  dicoba 23 Des). Jangan menyamar sebagai klien lain untuk melewatinya.
- Tes Gemini asli dari sesi cloud **dilewati atas keputusan pemilik** (24 Des). Kunci yang
  disimpan sebagai secret `Authorization: Bearer` ditolak Google (400). Aplikasi sendiri
  mengirim header `x-goog-api-key`, yang tidak bisa disimpan lewat form di sesi.
- Belum terbukti dengan layanan asli: prompt `technical-r1-v4` ke Gemini, data IHSG dari
  Yahoo, pengiriman Telegram.

## Tujuan saat ini

Aplikasi untuk **pemakaian pribadi dan pengujian** oleh pemilik repo, di Windows (Git Bash).
Urusan OJK, lisensi data komersial, pembayaran, dan Syarat & Ketentuan **sengaja ditunda**.
Prioritas: aplikasi yang jalan dengan baik dan nyaman dipakai sendiri.

## Struktur

- `ai_stock_analyzer/` - backend FastAPI (Python 3.12, SQLAlchemy async, Alembic).
  Worker job terpisah: `python -m app.worker.product_worker`.
- `ai_stock_analyzer_frontend/` - Next.js 16 (baca `AGENTS.md` di folder itu: API Next 16
  berbeda, misalnya `src/proxy.ts` menggantikan middleware).

## Sudah dikerjakan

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
   - Revisi data yang berubah di antara percobaan job dulu menghasilkan `IDEMPOTENCY_CONFLICT`
     yang menutupi error asli. Kunci percobaan job kini memuat revisi data
     (`app/services/jobs.py`).
   - Kunci AI salah dulu tampil sebagai "tidak dapat dihubungi" dan dicoba ulang. Sekarang
     `AI_AUTH_FAILED` / `AI_MODEL_NOT_FOUND` (status 424, tidak dicoba ulang) dengan pesan
     yang menyebut variabel `.env` yang perlu diperiksa.

6. Provider AI ketiga `AI_PROVIDER=openai` (`call_openai_compatible` di
   `app/infrastructure/ai_client.py`): endpoint OpenAI Chat Completions apa pun lewat
   `OPENAI_BASE_URL` (wajib https), `OPENAI_API_KEY`, `OPENAI_MODEL`. Pemilik memakai gateway
   `https://api.xingchiapi.com/v1` dengan model `gpt-6.1-sol` (satu-satunya model yang bisa
   dipakai di gateway itu), tetapi gateway itu menolak aplikasi ini (lihat "Catatan penting").
   Permintaan memakai `response_format: json_object` tanpa `temperature`; bila gateway menolak
   salah satunya, sesuaikan di fungsi itu.
7. Perbaikan dari uji alur di browser (14 Des 2026):
   - Revisi data stabil: harga dibulatkan ke presisi penyimpanan (4 desimal), dan hari yang
     hanya bergeser karena galat float Yahoo (mis. 2952.1621 vs 2952.1619) memakai harga
     tersimpan (`keep_stored_prices` di `app/api/routers/stocks.py`, toleransi relatif 1e-6).
     Revisi hanya berubah bila ada hari baru, koreksi, atau penyesuaian dividen baru. Efeknya:
     cache analisis AI terpakai ulang, rencana transaksi tidak lagi ditandai usang tanpa sebab,
     dan job yang diulang tidak memotong kuota dua kali. Revisi saham lama berubah sekali saat
     sync pertama setelah perubahan ini.
   - Job analisis melewati sync 5 tahun bila data dari provider aktif sudah mencakup sesi
     final terakhir (`has_current_data` di `app/services/eod_sync.py`); job jadi ~5 detik.
   - `POST /trade-plans/calculate` memakai skema `PlanCalculation`: horizon, alasan, dan kondisi
     pembatalan opsional untuk menghitung lot, tetap wajib saat menyimpan rencana.
   - Pilihan "Ambil data …" di pencarian membuka `/stock/<ticker>?ambil=1`, dan halaman saham
     langsung mengambil data bila belum tersimpan (tanpa klik kedua).
8. Perbaikan dari uji sebagai pengguna (14 Des 2026):
   - Backtest gagal di data asli ("Data historis tidak valid") karena validator OHLC di
     `app/worker/backtester.py` tanpa toleransi float. Sync dan backtest kini memakai satu
     fungsi `tidy_ohlcv` di `app/services/market_metadata.py`.
   - Bar sesi hari ini dulu selalu dibuang saat fetch Yahoo, sehingga setiap malam data
     tertinggal satu sesi ("Data lama") dan analisis AI memakai data kemarin. Sekarang
     `completed_sessions` di `app/infrastructure/market_data.py` menyimpannya setelah
     penutupan + delay publikasi menurut kalender bursa.
   - Data dianggap terkini hanya bila bar terakhir yang tersimpan mencakup sesi final
     (`has_current_data` / `needs_sync` di `app/services/eod_sync.py`). Bila provider telat
     memuat sesi itu, worker mencoba lagi tiap jam selama 12 jam, dan job analisis selalu sync.
   - Prompt AI `technical-r1-v2`: faktor pendukung/penyangkal relatif terhadap rekomendasi
     (untuk WAIT, pendukung = alasan menunggu), horizon berbahasa Indonesia, dan WAIT/HOLD
     diakhiri kondisi yang akan mengubah pandangan.
   - Waktu run backtest kini dikirim dengan zona UTC (dulu tampil 7 jam lebih awal).
   - Frontend: grafik 3Y/5Y; roda mouse di atas grafik menggulir halaman (zoom lewat pinch
     atau seret sumbu); entry rencana terisi dari penutupan terakhir; label alert dan
     notifikasi berbahasa Indonesia.
9. Rencana berikutnya poin 1-3 (15 Des 2026):
   - `start.bat` di root repo: cek venv, `.env`, npm, dan port 8000/3000, lalu
     `alembic upgrade head`, membuka jendela "AI Stock - Backend/Worker/Frontend", menunggu
     keduanya merespons (curl.exe), lalu membuka browser. Opsi `prod` dan `nobrowser`.
     Jangan memakai `Invoke-WebRequest` PowerShell 5.1 untuk menunggu: halaman `next dev`
     besar membuatnya habis waktu terus. Saat diuji dari alat otomatis, pipe/`Start-Process
     -Wait` ikut menunggu jendela anak; itu bukan bug skrip.
   - Telegram (`app/services/telegram.py`): alert yang terpicu dikirim setelah event tersimpan,
     hanya untuk akun `TELEGRAM_OWNER_EMAIL`; gagal kirim hanya dicatat (token tidak ikut
     log). Siapkan dengan `python -m scripts.telegram_test --chat-id` lalu
     `python -m scripts.telegram_test`. Belum diuji dengan bot sungguhan (belum ada token).
   - Kolom `alert_rules.note` (migrasi `r4_alert_note`) untuk label seperti "Stop loss rencana".
   - Level otomatis `GET /trade-plans/levels` (`app/services/levels.py`): swing high/low
     120 sesi + ATR(14), dibulatkan ke fraksi harga BEI; tombol "Isi level otomatis" di
     Rencana transaksi beserta alasan tiap angka.
   - Sinyal exit: setiap rencana tersimpan diberi `status` dari penutupan terakhir (stop
     tersentuh, target tercapai, waspada di bawah EMA 50, masih dalam rencana), dan tombol
     "Buat alert stop & target" membuat dua alert harga berlabel (tanpa duplikat).
   - Rekomendasi AI kini BUY/HOLD/WAIT/SELL (SELL = keluar/hindari, bukan short), prompt
     `technical-r1-v3`; kartu AI menampilkan arti tiap label.
10. Data AI lebih lengkap (22 Des 2026, branch `claude/data-ai-lengkap`):
   - `app/services/ai_context.py` menghitung ringkasan dari data tersimpan (~260 sesi harga,
     30 sesi indikator): return 5/20/60/250 sesi, rentang 52 minggu, volume vs rata-rata 20
     sesi, close vs EMA 20/50/200 dan kemiringan EMA 50, RSI sekarang vs 5 sesi lalu, MACD
     dan persilangannya, ATR %, arah OBV, level dari `levels.py`, 10 sesi OHLCV terakhir,
     dan kondisi IHSG (`^JKSE`) beserta selisih return saham vs indeks. None = belum ada data.
   - Prompt `technical-r1-v4` (`prompt_builder.py`) mengirim ringkasan itu sebagai JSON dan
     mewajibkan setiap faktor menyebut angka dari input. Skema keluaran AI tidak berubah.
   - Ringkasan (tanpa 10 sesi mentah) disimpan di `details.input_context` dan ditampilkan di
     kartu AI ("Data yang dibaca AI"). Analisis lama tanpa ringkasan diberi catatan.
   - IHSG disimpan sebagai saham `^JKSE` (masuk daftar `sync_universe`, ikut sync harian),
     tetapi tidak tampil di daftar saham tanpa pencarian, screener, atau rekomendasi
     (`ai_context.tradable()`). Tanpa data IHSG, AI diberi tahu bahwa konteks pasar kosong.
   - Tanggal data IHSG ikut menjadi identitas input (`benchmark_session`): analisis yang
     dibuat sebelum IHSG tersedia tidak dipakai ulang dari cache.

11. Rekam jejak sinyal AI (22 Des 2026, branch `claude/rekam-jejak-ai`):
   - `app/services/track_record.py` + `GET /track-record` (filter `ticker`, `prompt_version`,
     `recommendation`) dan halaman `/track-record`. Dihitung ulang dari `ai_analyses` dan
     `daily_prices` setiap kali dibuka; tidak ada tabel atau migrasi baru.
   - Masuk di pembukaan sesi pertama setelah analisis dibuat, keluar di penutupan sesi ke-5,
     10, 20, dibanding indeks pada tanggal yang sama. Jangan ganti ke harga penutupan hari
     analisis: harga itu sudah lewat saat sinyal keluar, sehingga hasil terlihat lebih bagus.
   - Analisis ulang untuk saham dan sesi masuk yang sama dihitung sekali (yang terakhir).
     HOLD/WAIT hanya pembanding, tidak dinilai tepat/meleset. Biaya transaksi belum dihitung.
   - UI memberi peringatan bila sinyal BUY yang dinilai kurang dari 30 (`MIN_SAMPLE`).
   - Perbaikan ikutan: harga entry otomatis di Rencana transaksi tidak lagi mengisi kolom yang
     sedang difokus (dulu ketikan menempel, `99.7111` + `1000` = `99.71111000`; ini juga yang
     membuat smoke CI kadang gagal).

12. Label sinyal AI di Watchlist (22 Des 2026, branch `claude/label-watchlist`):
   - `GET /stocks/watchlist` menyertakan `signal` (sinyal asli terakhir, sama dengan halaman
     saham) dan `sessions_since`, jumlah sesi tersimpan sesudah data yang dianalisis.
   - Kartu menampilkan sinyal, skor, dan umur datanya; lebih dari 5 sesi ditandai perlu
     dianalisis ulang. Ada filter per sinyal, termasuk "Belum dianalisis".

13. Analisis AI otomatis untuk Watchlist (22 Des 2026, branch `claude/ai-otomatis`):
   - Per akun dan mati secara bawaan: `users.auto_analysis_limit` (0/3/5/10/20 saham per hari,
     migrasi `r5_auto_analysis`), diatur di Pengaturan. Watchlist menampilkan statusnya.
   - `app/services/auto_analysis.py` dipanggil worker saat menganggur dan semua harga sudah
     diperbarui, paling banyak satu saham per menit, lewat antrean job biasa
     (`analysis_jobs.automatic`). Hanya saham yang datanya memuat sesi final terakhir dan sesi
     itu belum dianalisis; sinyal paling lama didahulukan.
   - Gangguan AI: jeda 1 jam, berhenti setelah 3 kegagalan sehari. Data saham kurang
     (`DATA_INSUFFICIENT`): hanya saham itu yang dilewati, yang lain tetap jalan.
   - Alert "Sinyal AI baru" ikut terpicu (dan ke Telegram bila aktif) dari hasil otomatis.

14. Temuan uji pengguna (22 Des 2026, branch `claude/perbaikan-temuan`, sudah digabung):
   - Alert "Sinyal AI baru" tidak pernah bisa disimpan dari UI: form mengirim `direction: null`
     (422). Sekarang jalan dan diuji di smoke lewat form, bukan lewat database.
   - Kuota akun Gratis yang membatasi analisis otomatis kini terlihat di Watchlist dan
     Pengaturan.
   - Harga entry (otomatis dan isian awal) mengikuti fraksi BEI; pesan kode salah ketik tidak
     lagi menyebut "data terakhir"; tombol "Analisis AI" sebelum ada hasil; tanggal kartu BUY
     dan tata letak notifikasi dirapikan.

## Cara memverifikasi perubahan

- Backend: `cd ai_stock_analyzer && python -m pytest tests/ -q` (terakhir: 198 lulus).
- Frontend: `npm run lint` dan `npm run build` di `ai_stock_analyzer_frontend`.
- Smoke browser dengan data tiruan: lihat job `browser` di `.github/workflows/` untuk cara
  menyalakan `tests.browser_app`, `tests.browser_worker`, dan `next start` di port 3001,
  lalu `python tests/browser_smoke.py` (CI menjalankannya di setiap push). Teks UI yang
  dicari smoke ikut diperbarui bila teks halaman diubah: smoke CI sempat gagal sejak
  `c96a9ae` karena teks status alert berubah. Di komputer Windows pemilik smoke tidak
  stabil karena masalah waktu (batas tunggu 5 detik); CI yang jadi acuan.
- Jika endpoint API berubah, jalankan `python -m scripts.export_openapi` (CI membandingkannya).

## Catatan penting

- Data Yahoo sungguhan sudah terbukti jalan di komputer pemilik (BBCA.JK, BBRI.JK: 1.199 hari).
- Analisis AI sungguhan sudah jalan (14 Des 2026) dengan `AI_PROVIDER=gemini` dan model
  `gemini-3.5-flash-lite` (paket gratis Google AI Studio). `gemini-2.5-flash` ditolak Google
  untuk pengguna baru (404), jadi bawaan diganti. Gateway xingchiapi (poin 6) menolak aplikasi
  ini (`client_not_allowed`: hanya untuk klien coding interaktif), jadi tidak dipakai; jangan
  menyamar sebagai klien lain untuk melewatinya.
- Uji alur lengkap di browser dengan data asli (14 Des 2026) lulus: daftar, dashboard, cari dan
  ambil data, analisis AI, kuota, watchlist, screener, kalkulator lot, hapus akun. Sisa temuan
  kecil: notifikasi di-poll dua kali per halaman, dan dashboard N+1 (rencana poin 4).
- Di komputer pemilik, `.next` lama dari branch `main` membuat semua halaman 404; hapus `.next`
  bila itu terjadi lagi setelah pindah branch.
- Untuk lokal cukup SQLite: `DATABASE_URL=sqlite+aiosqlite:///./pribadi.db` dan
  `SYNC_DATABASE_URL=sqlite:///./pribadi.db`. Redis dan Docker tidak wajib.
- Jangan commit `.env` atau berkas database.

## Rencana berikutnya (urutan prioritas pemilik)

1. Uji Telegram dengan bot sungguhan milik pemilik (butuh token dari @BotFather).
   - Usulan fitur berikutnya, belum diminta pemilik: ringkasan harian ke Telegram.
2. Temuan uji pengguna yang belum dikerjakan:
   - Rekam jejak AI baru berisi sinyal sejak 14 Des 2026; nilai setelah 30+ sinyal BUY genap.
   - Data AI sungguhan dengan prompt `technical-r1-v4` belum dicoba di komputer pemilik:
     jalankan `python -m scripts.sync_universe "^JKSE"` (tanda kutip wajib di Command
     Prompt), lalu analisis ulang satu saham.
   - Analisis AI otomatis baru diuji dengan AI tiruan; pantau hari pertama di Riset > Alert dan
     job, dan sesuaikan batas harian dengan jatah gratis Gemini pemilik.
   - Teks Free/Premium, statistik dashboard yang memenuhi layar ponsel, belum ada onboarding.
   - Provider EODHD masih selalu berhenti di hari kemarin (`_fetch_eodhd_history`).
   - Notifikasi Telegram best-effort: pesan yang gagal tidak dicoba ulang.
   - (Reset kata sandi tanpa SMTP sudah ada: `python reset_password.py email`.)
3. Lainnya: dashboard N+1 (`/price` per saham), data fundamental, lockfile `uv lock`.
