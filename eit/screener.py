"""Screener abnormal return seluruh saham dan uji efek berganda isu ke emiten terkait."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats

from .data import merge_prices
from .event_study import Config, market_model, run_event, wname
from .idx_rules import day_flags


def stock_frame(close: pd.DataFrame, vol: pd.DataFrame, market: pd.DataFrame, kode: str) -> pd.DataFrame | None:
    s = pd.DataFrame({"close": close[kode], "volume": vol[kode] if kode in vol else np.nan}).dropna(subset=["close"])
    if len(s) < 30:
        return None
    return merge_prices(s, market)


def screen(close: pd.DataFrame, vol: pd.DataFrame, market: pd.DataFrame, names: dict[str, str],
           known_events: pd.DataFrame, scan_days: int = 10, est_len: int = 120, gap: int = 10,
           min_value: float = 1e9, min_est_obs: int = 60, t_cut: float = 3.0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Untuk tiap saham: market model pada 120 hari bursa yang berakhir 11 hari sebelum hari terakhir,
    lalu AR dan t (AR/σ) untuk 10 hari bursa terakhir. Saham dengan median nilai transaksi di bawah
    min_value (Rp) di periode estimasi dilewati, karena β dan AR saham tidak likuid tidak andal.

    Mengembalikan (gerakan abnormal |t| >= t_cut, ringkasan CAR 10 hari per saham)."""
    ev = known_events.copy()
    ev["tanggal"] = pd.to_datetime(ev["tanggal"])
    hits, summary = [], []
    for kode in close.columns:
        df = stock_frame(close, vol, market, kode)
        if df is None or len(df) < est_len + gap + scan_days:
            continue
        scan = df.iloc[-scan_days:]
        est = df.iloc[-(scan_days + gap + est_len):-(scan_days + gap)]
        est_ok = est[est["ada_data"] & ~est["setelah_jeda"]].dropna(subset=["ret", "m_ret"])
        value = float((est["close"] * est["volume"]).median())
        if len(est_ok) < min_est_obs or not (value >= min_value):
            continue
        a, b, s = market_model(est_ok["ret"].to_numpy(), est_ok["m_ret"].to_numpy())
        ar = scan["ret"] - (a + b * scan["m_ret"])
        t = ar / s
        ars = ar.dropna()
        car = float(ars.sum()) if len(ars) else np.nan
        t_car = car / (s * np.sqrt(len(ars))) if len(ars) else np.nan
        dof = len(est_ok) - 2
        own = ev[ev["kode"] == kode]
        summary.append({"kode": kode, "nama": names.get(kode, ""), "car_10h": car, "t_car_10h": t_car,
                        "p_car_10h": float(2 * (1 - stats.t.cdf(abs(t_car), dof))) if t_car == t_car else np.nan,
                        "beta": b, "sigma": s, "nilai_median": value, "hari_diperdagangkan": int(len(ars))})
        for d, row in scan.iterrows():
            tv = t.loc[d]
            if tv != tv or abs(tv) < t_cut:
                continue
            near = own[(own["tanggal"] >= d - pd.Timedelta(days=4)) & (own["tanggal"] <= d + pd.Timedelta(days=1))]
            fl = day_flags(row["prev_close"], row["ret"], row["volume"]) + (["dibuka setelah jeda"] if row["setelah_jeda"] else [])
            hits.append({"kode": kode, "nama": names.get(kode, ""), "tanggal": d.date().isoformat(),
                         "ret": row["ret"], "m_ret": row["m_ret"], "ar": ar.loc[d], "t": tv, "beta": b,
                         "nilai_median": value, "arah": "naik" if ar.loc[d] > 0 else "turun",
                         "berita_tercatat": "; ".join(near["judul"].astype(str)) if len(near) else "",
                         "penanda": ", ".join(fl)})
    hits_df = pd.DataFrame(hits)
    if len(hits_df):
        hits_df = hits_df.reindex(hits_df["t"].abs().sort_values(ascending=False).index)
    return hits_df, pd.DataFrame(summary)


def multiplier_study(close: pd.DataFrame, vol: pd.DataFrame, market: pd.DataFrame, issues: pd.DataFrame,
                     cfg: Config | None = None) -> pd.DataFrame:
    """Event study per isu untuk emiten sumber dan tiap emiten yang disebut terdampak."""
    cfg = cfg or Config()
    frames: dict[str, pd.DataFrame | None] = {}
    rows = []
    for _, iss in issues.iterrows():
        src = str(iss["kode"]).strip().upper()
        targets = [(src, "sumber")] + [(k, "terdampak") for k in
                                       [x.strip().upper() for x in str(iss.get("terdampak", "")).split(";")] if k and k != src]
        for kode, peran in targets:
            base = {"isu_id": iss["id"], "tanggal_isu": str(iss["tanggal"])[:10], "kode_isu": src, "judul": iss["judul"],
                    "kategori": iss["kategori"], "saluran": iss.get("saluran", ""), "skor_efek": iss.get("skor_efek", ""),
                    "status_isu": iss.get("status", ""), "kode": kode, "peran": peran}
            if kode not in frames:
                frames[kode] = stock_frame(close, vol, market, kode) if kode in close.columns else None
            df = frames[kode]
            if df is None:
                rows.append({**base, "status": "tidak ada data harga"})
                continue
            evrow = pd.Series({"id": f"{iss['id']}-{kode}", "tanggal": pd.Timestamp(iss["tanggal"]), "jam": ""})
            r = run_event(df, evrow, cfg, [])
            row = {**base, "status": r.status, "t0": r.t0.date().isoformat() if r.t0 is not None else "",
                   "beta": r.beta, "bacaan": r.bacaan, "penanda": "; ".join(r.flags)}
            for w in ((-1, 1), (0, 5), (-10, 10), (-10, -1)):
                c = r.cars.get(wname(w))
                n = wname(w)
                row[n] = c["car"] if c else np.nan
                row[n.replace("car_", "t_")] = c["t"] if c else np.nan
                row[n.replace("car_", "sig_")] = c["signifikan"] if c else None
            rows.append(row)
    return pd.DataFrame(rows)


def caar(df: pd.DataFrame, by: str, col: str = "car_m1_1", alpha: float = 0.05) -> pd.DataFrame:
    """CAAR lintas pasangan isu–emiten dengan uji-t lintas-seksi."""
    d = df.dropna(subset=[col])
    if by == "saluran":
        d = d.assign(saluran=d["saluran"].astype(str).str.split(";")).explode("saluran")
        d["saluran"] = d["saluran"].str.strip()
    out = []
    for g, v in d.groupby(by):
        n = len(v)
        m = v[col].mean()
        sd = v[col].std(ddof=1) if n > 1 else np.nan
        t = m / (sd / np.sqrt(n)) if n > 1 and sd > 0 else np.nan
        p = float(2 * (1 - stats.t.cdf(abs(t), n - 1))) if t == t else np.nan
        out.append({"grup": str(g), "n": n, "caar": m, "t": t, "p": p, "signifikan": bool(p < alpha) if p == p else False,
                    "negatif": int((v[col] < 0).sum())})
    return pd.DataFrame(out)
