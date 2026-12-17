# Dashboard Event Impact Tracker: image untuk Render, Railway, Fly.io, Google Cloud Run, dll.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app
COPY requirements-web.txt .
RUN pip install -r requirements-web.txt

COPY eit/ eit/
COPY analisis/ analisis/
COPY web/ web/
COPY data/ data/
COPY laporan/ laporan/

# Jalankan sebagai pengguna biasa; output/ untuk cache harga (hilang saat kontainer diganti).
RUN useradd --create-home app && mkdir -p output && chown -R app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/healthz', timeout=4)"
CMD ["sh", "-c", "uvicorn web.server:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
