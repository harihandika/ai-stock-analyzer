@echo off
rem Menyalakan AI Stock Analyzer (backend, worker, frontend) untuk pemakaian pribadi.
rem
rem   start.bat              frontend mode pengembangan (next dev)
rem   start.bat prod         build frontend dulu lalu next start (lebih ringan dipakai harian)
rem   start.bat nobrowser    jangan membuka browser setelah siap
rem
rem Setiap proses berjalan di jendelanya sendiri ("AI Stock - ..."). Tutup ketiga jendela
rem itu untuk mematikan aplikasi.
setlocal EnableExtensions
cd /d "%~dp0"
set "BACKEND=%CD%\ai_stock_analyzer"
set "FRONTEND=%CD%\ai_stock_analyzer_frontend"
set "PY=%BACKEND%\.venv\Scripts\python.exe"
set "MODE=dev"
set "OPEN_BROWSER=1"
for %%A in (%*) do (
  if /I "%%~A"=="prod" set "MODE=prod"
  if /I "%%~A"=="nobrowser" set "OPEN_BROWSER=0"
)

if not exist "%PY%" (
  echo [GAGAL] Python venv tidak ditemukan: %PY%
  echo         Buat dulu di folder ai_stock_analyzer:
  echo         python -m venv .venv
  echo         .venv\Scripts\pip install -r requirements.txt
  goto :fail
)
if not exist "%BACKEND%\.env" (
  echo [GAGAL] %BACKEND%\.env belum ada. Salin dari .env.example lalu isi.
  goto :fail
)
where npm >nul 2>nul
if errorlevel 1 (
  echo [GAGAL] npm tidak ditemukan. Pasang Node.js terlebih dahulu.
  goto :fail
)
for %%P in (8000 3000) do (
  netstat -ano -p tcp | findstr /R /C:":%%P .*LISTENING" >nul
  if not errorlevel 1 (
    echo [GAGAL] Port %%P sudah dipakai. Aplikasi mungkin sudah berjalan;
    echo         tutup jendela "AI Stock - ..." yang lama dulu.
    goto :fail
  )
)

echo [1/4] Memperbarui database (alembic upgrade head)...
pushd "%BACKEND%"
"%PY%" -m alembic upgrade head
if errorlevel 1 (
  popd
  echo [GAGAL] Migrasi database gagal. Periksa pesan di atas.
  goto :fail
)
popd

echo [2/4] Menyalakan backend di http://127.0.0.1:8000 ...
start "AI Stock - Backend" /D "%BACKEND%" cmd /k .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

echo [3/4] Menyalakan worker (job analisis, pembaruan harian, alert)...
start "AI Stock - Worker" /D "%BACKEND%" cmd /k .venv\Scripts\python.exe -m app.worker.product_worker

echo [4/4] Menyalakan frontend di http://localhost:3000 (mode %MODE%)...
pushd "%FRONTEND%"
if not exist node_modules (
  echo       node_modules belum ada, menjalankan npm install...
  call npm install
  if errorlevel 1 (
    popd
    echo [GAGAL] npm install gagal.
    goto :fail
  )
)
if "%MODE%"=="prod" (
  call npm run build
  if errorlevel 1 (
    popd
    echo [GAGAL] Build frontend gagal.
    goto :fail
  )
  start "AI Stock - Frontend" cmd /k npm run start -- --port 3000
) else (
  start "AI Stock - Frontend" cmd /k npm run dev -- --port 3000
)
popd

echo Menunggu aplikasi siap (kompilasi pertama frontend bisa 1-2 menit)...
rem curl.exe bawaan Windows 10/11; ping dipakai sebagai jeda karena timeout gagal bila input dialihkan.
set /a TRIES=0
:wait
curl.exe -sf -o NUL -m 5 http://127.0.0.1:8000/docs >nul 2>nul
if errorlevel 1 goto :retry
curl.exe -sf -o NUL -m 180 http://127.0.0.1:3000/login >nul 2>nul
if not errorlevel 1 goto :ready
:retry
set /a TRIES+=1
if %TRIES% GEQ 90 (
  echo [PERINGATAN] Aplikasi belum merespons setelah beberapa menit. Periksa jendela "AI Stock - ...".
  goto :fail
)
ping -n 3 127.0.0.1 >nul
goto :wait

:ready
echo Siap: http://localhost:3000
if "%OPEN_BROWSER%"=="1" start "" http://localhost:3000
echo Tutup ketiga jendela "AI Stock - ..." untuk mematikan aplikasi.
exit /b 0

:fail
pause
exit /b 1
