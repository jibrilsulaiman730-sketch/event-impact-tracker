# Dashboard Event Impact Tracker: image untuk Render, Railway, Fly.io, Google Cloud Run, dll.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    SMW_DATA_DIR=/app/smart-money-data

WORKDIR /app
COPY requirements-web.txt .
RUN pip install -r requirements-web.txt

COPY eit/ eit/
COPY analisis/ analisis/
COPY web/ web/
COPY data/ data/
COPY laporan/ laporan/
# Smart Money Swing Tool, dipasang di /smart-money
COPY smart-money-web/app.py smart-money-web/wsgi.py smart-money-web/
COPY smart-money-web/core/ smart-money-web/core/
COPY smart-money-web/static/ smart-money-web/static/
COPY smart-money-web/templates/ smart-money-web/templates/
COPY smart-money-web/tools/ smart-money-web/tools/

# Jalankan sebagai pengguna biasa; output/ untuk cache harga, smart-money-data/ untuk database Smart Money
# (keduanya hilang saat kontainer diganti, kecuali SMW_DATA_DIR diarahkan ke disk persisten).
RUN useradd --create-home app && mkdir -p output /app/smart-money-data/inbox && chown -R app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/healthz', timeout=4)"
CMD ["sh", "-c", "uvicorn web.server:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
