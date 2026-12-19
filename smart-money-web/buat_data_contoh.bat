@echo off
REM Membuat 120 hari data SINTETIS (kode fiktif berawalan Z) ke data\inbox untuk mencoba aplikasi.
cd /d "%~dp0"
if not exist .venv (python -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt)
.venv\Scripts\python tools\buat_data_contoh.py
pause
