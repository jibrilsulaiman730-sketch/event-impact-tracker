@echo off
REM Klik dua kali untuk menjalankan Smart Money Swing Tool.
cd /d "%~dp0"
if not exist .venv (
  echo Menyiapkan lingkungan Python pertama kali...
  python -m venv .venv || (echo Python belum terpasang. Unduh dari python.org dan centang "Add to PATH". & pause & exit /b 1)
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
)
echo Membuka http://127.0.0.1:5000  (tutup jendela ini untuk berhenti)
.venv\Scripts\python app.py
pause
