"""Uji cepat logika inti:  python -m pytest tests  (atau: python tests/test_inti.py)"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import settings, sinyal  # noqa: E402
from core.backtest import jalankan  # noqa: E402


def _panel(n_hari=40, nego_hari=None, panik_hari=None):
    rows = []
    harga = 1000.0
    for i in range(n_hari):
        tgl = (pd.Timestamp("2026-01-01") + pd.offsets.BDay(i)).date().isoformat()
        prev = harga
        harga = prev * (0.97 if i == panik_hari else 1.0 + (0.002 if i % 2 else -0.001))
        vol = 10_000_000
        fb, fs = 2_000_000, 2_000_000
        if i == panik_hari:
            fb = 4_000_000  # net beli 20% volume saat harga turun 3%
        nr = 0.5 * vol * harga if i == nego_hari else 0
        rows.append(dict(tanggal=tgl, kode="ZTES", nama="", sebelumnya=prev, open=prev, high=max(prev, harga) * 1.005,
                         low=min(prev, harga) * 0.995, close=harga, volume=vol, nilai=vol * harga + nr, frekuensi=2000,
                         listed=1e10, foreign_buy=fb, foreign_sell=fs, nonreg_volume=0, nonreg_nilai=nr, nonreg_frek=2 if nr else 0))
    return pd.DataFrame(rows)


def test_nego_tidak_menambah_skor():
    s = settings.DEFAULT
    a = sinyal.hitung_sinyal(_panel(), s)
    b = sinyal.hitung_sinyal(_panel(nego_hari=30), s)
    ra, rb = a.iloc[30], b.iloc[30]
    assert rb["nego_dominan"] and not ra["nego_dominan"]
    assert rb["skor"] <= ra["skor"] + 1  # rp_trx boleh beda sedikit, tapi tidak ada kriteria nego
    assert not rb["alarm"]  # nego dominan dikeluarkan dari alarm


def test_serap_panik_tidak_dihukum():
    d = sinyal.hitung_sinyal(_panel(panik_hari=30), settings.DEFAULT)
    r = d.iloc[30]
    assert r["serap_panik"] and r["tutup_kuat"] and r["belum_lari"]


def test_backtest_masuk_open_besok():
    s = dict(settings.DEFAULT, bt_horizon=[5])
    d = sinyal.hitung_sinyal(_panel(), s)
    d["likuid"] = True
    hasil = jalankan(d, s)
    assert hasil["horizon"][0]["h"] == 5
    assert hasil["horizon"][0]["baris"][0]["n"] == 40 - 5  # sinyal tanpa H hari ke depan tidak dihitung


def test_tanggal_bulan_indonesia():
    import io

    from core import ingest

    df = pd.DataFrame({"Kode Saham": ["ZAAA"], "Sebelumnya": [100], "Tertinggi": [105], "Terendah": [99],
                       "Penutupan": [104], "Volume": [1e6], "Nilai": [1e8], "Frekuensi": [300],
                       "Foreign Buy": [3e5], "Foreign Sell": [1e5], "Tanggal Perdagangan Terakhir": ["11 Des 2026"]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    buf.seek(0)
    assert ingest.parse_ringkasan(buf, "ringkasan.xlsx")["tanggal"].iloc[0] == "2026-12-11"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK", name)
