@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion
cd /d "%~dp0"

echo ========================================================
echo   Instalasi NLLB-200 Live Caption (Windows CPU INT8)
echo ========================================================
echo.

set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    py -3 --version >nul 2>&1
    if !errorlevel!==0 set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>&1
    if %errorlevel%==0 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo [ERROR] Python 3.10+ tidak ditemukan di komputer ini.
    echo Silakan instal Python 3.11 atau 3.12 dari https://www.python.org/downloads/
    echo Pastikan mencentang "Add python.exe to PATH" saat instalasi.
    pause
    exit /b 1
)

for /f "tokens=2 delims= " %%v in ('%PY_CMD% --version 2^>^&1') do set "PY_VER=%%v"
echo Python terdeteksi: %PY_VER%

%PY_CMD% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if %errorlevel% neq 0 (
    echo [ERROR] Dibutuhkan Python 3.10 atau lebih baru. Versi saat ini: %PY_VER%
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Membuat virtual environment (.venv)...
    %PY_CMD% -m venv .venv
    if !errorlevel! neq 0 (
        echo [ERROR] Gagal membuat .venv
        pause
        exit /b 1
    )
)

echo Memperbarui pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip

echo Menginstal dependensi (tanpa PyTorch, hemat ruang ^& ringan di CPU)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Gagal menginstal dependensi dari requirements.txt
    pause
    exit /b 1
)

echo Memverifikasi library inti...
".venv\Scripts\python.exe" -c "import ctranslate2, faster_whisper, sentencepiece, PySide6, pyaudiowpatch; print('Semua library siap!')"
if %errorlevel% neq 0 (
    echo [ERROR] Verifikasi import gagal. Periksa log error di atas.
    pause
    exit /b 1
)

echo.
echo ========================================================
echo   Instalasi selesai!
echo   Jalankan aplikasi lewat: run_windows.bat
echo   (Saat pertama kali digunakan, model NLLB-200 INT8 ~600MB
echo    dan Faster-Whisper base ~145MB akan diunduh otomatis.)
echo ========================================================
pause
