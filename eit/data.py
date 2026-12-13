"""Pemuatan harga harian (yfinance atau CSV) dan berkas peristiwa."""
from __future__ import annotations

import pandas as pd

BENCHMARK = "^JKSE"  # IHSG


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "date" not in df.columns:
        raise ValueError("CSV harga butuh kolom 'date'")
    price_col = "adj close" if "adj close" in df.columns else "close"
    if price_col not in df.columns:
        raise ValueError("CSV harga butuh kolom 'close' (atau 'adj close')")
    out = pd.DataFrame({
        "date": pd.to_datetime(df["date"]).dt.tz_localize(None).dt.normalize(),
        "close": pd.to_numeric(df[price_col], errors="coerce"),
    })
    out["volume"] = pd.to_numeric(df["volume"], errors="coerce") if "volume" in df.columns else float("nan")
    return out.dropna(subset=["close"]).drop_duplicates("date").sort_values("date").set_index("date")


def load_csv(path) -> pd.DataFrame:
    """CSV dengan kolom date, close (atau adj close), volume (opsional)."""
    return _clean(pd.read_csv(path))


def load_yfinance(symbol: str, start: str, end: str | None = None) -> pd.DataFrame:
    """Harga harian dari Yahoo Finance. Kode IDX diberi akhiran .JK otomatis."""
    import yfinance as yf

    if not symbol.startswith("^") and not symbol.endswith(".JK"):
        symbol = f"{symbol}.JK"
    raw = yf.download(symbol, start=start, end=end, auto_adjust=True, progress=False)
    if raw.empty:
        raise RuntimeError(f"Tidak ada data harga untuk {symbol}")
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    return _clean(raw.reset_index().rename(columns={"Date": "date"}))


def load_events(path) -> pd.DataFrame:
    """CSV peristiwa. Wajib: id, tanggal, judul. Opsional: jam (HH:MM WIB), kategori,
    sumber_jenis (resmi/media/rumor), sentimen (positif/negatif/netral), url."""
    ev = pd.read_csv(path, dtype=str).fillna("")
    for col in ("id", "tanggal", "judul"):
        if col not in ev.columns:
            raise ValueError(f"CSV peristiwa butuh kolom '{col}'")
    for col in ("jam", "kategori", "sumber_jenis", "sentimen", "url"):
        if col not in ev.columns:
            ev[col] = ""
    ev["tanggal"] = pd.to_datetime(ev["tanggal"]).dt.normalize()
    return ev.sort_values("tanggal").reset_index(drop=True)


def merge_prices(stock: pd.DataFrame, market: pd.DataFrame) -> pd.DataFrame:
    """Susun data di atas kalender hari bursa IHSG.

    Hari ketika indeks diperdagangkan tetapi saham tidak punya data atau volumenya 0
    (biasanya suspensi) ditandai ``ada_data = False`` dan return-nya kosong. Return hari pertama setelah
    jeda itu adalah akumulasi sejak harga terakhir, dan ditandai ``setelah_jeda``.
    """
    stock = stock.copy()
    # Yahoo mengisi hari suspensi dengan harga datar dan volume 0: anggap tidak ada data.
    stock.loc[stock["volume"] == 0, "close"] = float("nan")
    df = market[["close"]].rename(columns={"close": "m_close"}).join(stock, how="left")
    df = df[df.index >= stock.index.min()]
    df["ada_data"] = df["close"].notna()
    last = df["close"].ffill()
    df["prev_close"] = last.shift(1)
    df["ret"] = (df["close"] / df["prev_close"] - 1).where(df["ada_data"])
    df["m_ret"] = df["m_close"].pct_change()
    gap_before = (~df["ada_data"]).shift(1, fill_value=False)
    df["setelah_jeda"] = df["ada_data"] & gap_before
    return df.iloc[1:]
