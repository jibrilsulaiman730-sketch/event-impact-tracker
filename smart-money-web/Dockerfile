# Smart Money Swing Tool: image untuk Render, Railway, Fly.io, Cloud Run, dll.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    SMW_DATA_DIR=/app/data

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app.py wsgi.py ./
COPY core/ core/
COPY static/ static/
COPY templates/ templates/
COPY tools/ tools/

RUN useradd --create-home app && mkdir -p /app/data/inbox && chown -R app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/healthz', timeout=4)"
# Satu worker (SQLite + cache di memori), beberapa thread. Timeout longgar untuk backtest & impor file besar.
CMD ["sh", "-c", "gunicorn wsgi:app --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 180"]
