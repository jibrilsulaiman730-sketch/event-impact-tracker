@echo off
REM Membuat 120 hari data SINTETIS (kode fiktif berawalan Z) ke data\inbox untuk mencoba aplikasi.
cd /d "%~dp0"
if exist .venv if not exist .venv\Scripts\python.exe rmdir /s /q .venv
if not exist .venv (
  call cari_python.bat || exit /b 1
  call %%PY%% -m venv .venv || (echo Gagal membuat .venv. & pause & exit /b 1)
  .venv\Scripts\python -m pip install -r requirements.txt || (echo Gagal memasang library. & rmdir /s /q .venv & pause & exit /b 1)
)
.venv\Scripts\python tools\buat_data_contoh.py
pause
