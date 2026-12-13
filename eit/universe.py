"""Daftar saham Bursa Efek Indonesia dan unduhan harga massal dari Yahoo Finance."""
from __future__ import annotations

import csv
import time
from pathlib import Path

import pandas as pd


def fetch_universe(path: Path) -> pd.DataFrame:
    """Semua saham dengan exchange JKT menurut screener Yahoo (cakupannya bisa kurang dari daftar BEI)."""
    import yfinance as yf
    from yfinance import EquityQuery

    q = EquityQuery("eq", ["exchange", "JKT"])
    rows, off = [], 0
    while True:
        r = yf.screen(q, offset=off, size=250, sortField="intradaymarketcap", sortAsc=False)
        quotes = r.get("quotes", [])
        rows += [(x["symbol"], x.get("shortName") or x.get("longName", ""), x.get("marketCap")) for x in quotes]
        off += 250
        if not quotes or off >= r.get("total", 0):
            break
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "nama", "market_cap"])
        w.writerows(rows)
    return pd.read_csv(path)


def download_panel(symbols: list[str], start: str, chunk: int = 100, pause: float = 1.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Harga penutupan (disesuaikan) dan volume harian, kolom = kode tanpa .JK."""
    import yfinance as yf

    closes, vols = [], []
    for i in range(0, len(symbols), chunk):
        part = symbols[i:i + chunk]
        raw = yf.download(part, start=start, auto_adjust=True, progress=False, threads=True, group_by="column")
        if raw.empty:
            continue
        c, v = raw["Close"], raw["Volume"]
        if isinstance(c, pd.Series):
            c, v = c.to_frame(part[0]), v.to_frame(part[0])
        closes.append(c)
        vols.append(v)
        time.sleep(pause)
    close = pd.concat(closes, axis=1)
    vol = pd.concat(vols, axis=1)
    for df in (close, vol):
        df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
        df.columns = [str(s).replace(".JK", "") for s in df.columns]
    return close.loc[:, ~close.columns.duplicated()], vol.loc[:, ~vol.columns.duplicated()]
