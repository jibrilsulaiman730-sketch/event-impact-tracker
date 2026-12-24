"""Titik masuk produksi:  gunicorn wsgi:app

Mengimpor isi inbox (dan data contoh bila SMW_DEMO=1) sekali saat server mulai.
"""
from app import app, siapkan_data

siapkan_data()

__all__ = ["app"]
