@echo off
REM Cari Python 3.10+ dan simpan perintahnya di %PY%. Melewati Python lama (mis. bawaan MGLTools)
REM yang kebetulan ada di PATH. Dipanggil oleh jalankan_web.bat dan buat_data_contoh.bat.
set "PY="
set "CEK=import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
for %%V in (3.13 3.12 3.11 3.10 3) do (
  if not defined PY (
    py -%%V -c "%CEK%" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  for %%P in ("%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%LOCALAPPDATA%\Programs\Python\Python310\python.exe" "%ProgramFiles%\Python313\python.exe" "%ProgramFiles%\Python312\python.exe" "%ProgramFiles%\Python311\python.exe" "%ProgramFiles%\Python310\python.exe") do (
    if not defined PY if exist %%P (
      %%P -c "%CEK%" >nul 2>&1 && set PY="%%~P"
    )
  )
)
if not defined PY (
  python -c "%CEK%" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo.
  echo Python 3.10 atau lebih baru tidak ditemukan.
  echo Python yang ada di PATH sekarang:
  where python 2>nul
  echo.
  echo 1. Unduh Python 3.12 dari https://www.python.org/downloads/windows/
  echo 2. Saat memasang, centang "Add python.exe to PATH" dan biarkan "py launcher" tercentang.
  echo 3. Tutup jendela ini, lalu klik dua kali jalankan_web.bat lagi.
  echo.
  pause
  exit /b 1
)
exit /b 0
