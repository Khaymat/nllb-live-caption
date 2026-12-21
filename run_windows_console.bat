@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment belum ditemukan.
    echo Jalankan setup_windows.bat terlebih dahulu.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" main.py
if %errorlevel% neq 0 (
    echo.
    echo Aplikasi berhenti dengan kode error %errorlevel%.
    pause
)
