@echo off
REM Klik dua kali untuk menjalankan Smart Money Swing Tool.
cd /d "%~dp0"
REM .venv sisa percobaan yang gagal (tanpa python.exe) dibuang dulu
if exist .venv if not exist .venv\Scripts\python.exe rmdir /s /q .venv
if not exist .venv (
  call cari_python.bat || exit /b 1
  echo Menyiapkan lingkungan Python pertama kali (butuh internet, sekitar 1 menit^)...
  call %%PY%% -m venv .venv || (echo Gagal membuat .venv. & pause & exit /b 1)
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt || (echo Gagal memasang library. Cek koneksi internet lalu coba lagi. & rmdir /s /q .venv & pause & exit /b 1)
)
echo Membuka http://127.0.0.1:5000  (tutup jendela ini untuk berhenti)
.venv\Scripts\python app.py
pause
