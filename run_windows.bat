@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo [INFO] Virtual environment belum ditemukan.
    echo Jalankan setup_windows.bat terlebih dahulu untuk memasang dependensi.
    pause
    exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" main.py
