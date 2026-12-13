"""Mesin event study: market model, abnormal return (AR), CAR dan uji-t.

Rumus (sesuai brief):
    E(R_it) = alpha_i + beta_i * R_mt                  (diestimasi pada t-130 .. t-11)
    AR_it   = R_it - E(R_it)
    CAR_i[t1, t2] = sum AR_it
    t = CAR_i / (sigma_AR * sqrt(L))                    sigma_AR = simpangan baku residual
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from .idx_rules import day_flags


@dataclass
class Config:
    est_start: int = -130
    est_end: int = -11
    window: tuple[int, int] = (-10, 10)
    car_windows: tuple[tuple[int, int], ...] = ((-10, 10), (-1, 1), (0, 5), (-10, -1), (2, 10))
    min_est_obs: int = 60
    close_time: str = "16:00"  # berita setelah jam ini (WIB) -> t=0 hari bursa berikutnya
    alpha: float = 0.05
    cluster_days: int = 1  # peristiwa lain dalam +-N hari bursa dianggap bertumpuk


def wname(w: tuple[int, int]) -> str:
    return f"car_{w[0]}_{w[1]}".replace("-", "m")


@dataclass
class EventResult:
    id: str
    tanggal: pd.Timestamp
    t0: pd.Timestamp | None
    status: str  # "ok" atau alasan tidak dihitung
    alpha: float = np.nan
    beta: float = np.nan
    sigma: float = np.nan
    n_est: int = 0
    cars: dict = field(default_factory=dict)  # nama -> dict(car, t, p, signifikan, L, n_ar)
    path: pd.DataFrame | None = None  # rel_day, date, ret, m_ret, expected, ar, car, t_ar, flags
    flags: list = field(default_factory=list)
    bacaan: str = ""


def event_t0(dates: pd.DatetimeIndex, tanggal: pd.Timestamp, jam: str, close_time: str) -> int | None:
    """Indeks hari bursa t=0: hari bursa pertama pada/sesudah tanggal berita;
    jika berita terbit setelah jam tutup pada hari bursa, geser ke hari bursa berikutnya."""
    pos = int(dates.searchsorted(tanggal))
    if pos >= len(dates):
        return None
    if jam and dates[pos] == tanggal and jam.strip() >= close_time:
        pos += 1
    return pos if pos < len(dates) else None


def market_model(rs: np.ndarray, rm: np.ndarray) -> tuple[float, float, float]:
    """OLS R_s = alpha + beta R_m. Mengembalikan alpha, beta, sigma residual (ddof=2)."""
    beta, alpha = np.polyfit(rm, rs, 1)
    resid = rs - (alpha + beta * rm)
    sigma = float(np.sqrt(np.sum(resid ** 2) / (len(rs) - 2)))
    return float(alpha), float(beta), sigma


def _bacaan(cars: dict, crit: float) -> str:
    def sig(name):
        c = cars.get(name)
        return c is not None and abs(c["t"]) >= crit

    pre, react, post = cars.get(wname((-10, -1))), cars.get(wname((-1, 1))), cars.get(wname((2, 10)))
    if pre and sig(wname((-10, -1))):
        return "Bergerak sebelum berita (ekspektasi/kebocoran)"
    if react and sig(wname((-1, 1))):
        if post and sig(wname((2, 10))):
            same = np.sign(post["car"]) == np.sign(react["car"])
            return "Berlanjut setelah berita (underreaction)" if same else "Melonjak lalu berbalik (overreaction)"
        return "Diserap cepat di sekitar t=0"
    return "Tidak signifikan"


def run_event(df: pd.DataFrame, ev: pd.Series, cfg: Config, all_t0: list[int]) -> EventResult:
    dates = df.index
    t0 = event_t0(dates, ev["tanggal"], ev.get("jam", ""), cfg.close_time)
    res = EventResult(id=str(ev["id"]), tanggal=ev["tanggal"], t0=dates[t0] if t0 is not None else None, status="ok")
    if t0 is None:
        res.status = "tanggal di luar data harga"
        return res
    if t0 + cfg.est_start < 0:
        res.status = "data sebelum peristiwa kurang untuk periode estimasi"
        return res

    est = df.iloc[t0 + cfg.est_start: t0 + cfg.est_end + 1]
    est = est[est["ada_data"] & ~est["setelah_jeda"]].dropna(subset=["ret", "m_ret"])
    if len(est) < cfg.min_est_obs:
        res.status = f"hanya {len(est)} hari valid di periode estimasi (minimal {cfg.min_est_obs})"
        return res
    a, b, s = market_model(est["ret"].to_numpy(), est["m_ret"].to_numpy())
    res.alpha, res.beta, res.sigma, res.n_est = a, b, s, len(est)
    dof = len(est) - 2

    lo, hi = cfg.window
    w = df.iloc[max(0, t0 + lo): t0 + hi + 1].copy()
    w["rel_day"] = np.arange(len(w)) + (max(0, t0 + lo) - t0)
    w["expected"] = a + b * w["m_ret"]
    w["ar"] = w["ret"] - w["expected"]
    w["car"] = w["ar"].fillna(0).cumsum().where(w["ar"].notna())
    w["t_ar"] = w["ar"] / s
    w["flags"] = [
        ", ".join(day_flags(pc, r, v) + (["suspensi/tanpa data"] if not ok else []) + (["dibuka setelah jeda"] if gap else []))
        for pc, r, v, ok, gap in zip(w["prev_close"], w["ret"], w["volume"], w["ada_data"], w["setelah_jeda"])
    ]
    path = w[["rel_day", "ret", "m_ret", "expected", "ar", "car", "t_ar", "flags"]].reset_index()
    res.path = path.rename(columns={path.columns[0]: "date"})

    if (w["rel_day"].max() if len(w) else -999) < hi:
        res.flags.append(f"jendela belum lengkap (data sampai t{int(w['rel_day'].max()):+d})")
    crit = stats.t.ppf(1 - cfg.alpha / 2, dof)
    for cw in cfg.car_windows:
        seg = w[(w["rel_day"] >= cw[0]) & (w["rel_day"] <= cw[1])]
        ars = seg["ar"].dropna()
        if len(ars) == 0:
            continue
        L = len(ars)
        car = float(ars.sum())
        t = car / (s * np.sqrt(L))
        p = float(2 * (1 - stats.t.cdf(abs(t), dof)))
        res.cars[wname(cw)] = {"car": car, "t": float(t), "p": p, "signifikan": bool(p < cfg.alpha), "L": L,
                               "lengkap": L == cw[1] - cw[0] + 1}
    day_flag_set = sorted({f for fl in w["flags"] for f in fl.split(", ") if f})
    res.flags += [f"{f} di jendela" for f in day_flag_set]
    near = [x for x in all_t0 if abs(x - t0) <= cfg.cluster_days]
    if near:
        res.flags.append("peristiwa bertumpuk")
    ar0 = w.loc[w["rel_day"] == 0, "ar"]
    if ar0.empty or ar0.isna().all():
        res.bacaan = "Tidak bisa dinilai: tidak ada perdagangan di t=0 (suspensi); reaksi tertunda ke hari dibuka kembali"
    else:
        res.bacaan = _bacaan(res.cars, crit)
    return res


def run_study(prices: pd.DataFrame, events: pd.DataFrame, cfg: Config | None = None) -> list[EventResult]:
    """prices: hasil data.merge_prices. events: hasil data.load_events."""
    cfg = cfg or Config()
    dates = prices.index
    t0s = [event_t0(dates, r["tanggal"], r.get("jam", ""), cfg.close_time) for _, r in events.iterrows()]
    out = []
    for i, (_, ev) in enumerate(events.iterrows()):
        others = [t for j, t in enumerate(t0s) if j != i and t is not None]
        out.append(run_event(prices, ev, cfg, others))
    return out


def results_table(results: list[EventResult], events: pd.DataFrame) -> pd.DataFrame:
    meta = events.set_index("id")
    rows = []
    for r in results:
        m = meta.loc[r.id] if r.id in meta.index else {}
        row = {"id": r.id, "tanggal": r.tanggal.date().isoformat(), "t0": r.t0.date().isoformat() if r.t0 is not None else "",
               "judul": m.get("judul", ""), "kategori": m.get("kategori", ""), "sentimen": m.get("sentimen", ""),
               "sumber_jenis": m.get("sumber_jenis", ""), "url": m.get("url", ""), "status": r.status,
               "alpha": r.alpha, "beta": r.beta, "sigma": r.sigma, "n_est": r.n_est, "bacaan": r.bacaan,
               "flags": "; ".join(r.flags)}
        for name, c in r.cars.items():
            row[name] = c["car"]
            row[name.replace("car_", "t_")] = c["t"]
            row[name.replace("car_", "p_")] = c["p"]
            row[name.replace("car_", "sig_")] = c["signifikan"]
        rows.append(row)
    return pd.DataFrame(rows)


def aggregate_by(results: list[EventResult], events: pd.DataFrame, key: str = "kategori",
                 window: tuple[int, int] = (-1, 1), cfg: Config | None = None) -> pd.DataFrame:
    """AAR/CAAR lintas peristiwa per kelompok, dengan uji-t lintas-seksi:
    t = CAAR / (sd(CAR_i) / sqrt(N)). Peristiwa bertumpuk tetap dihitung tetapi dicatat."""
    cfg = cfg or Config()
    name = wname(window)
    meta = events.set_index("id")
    rows = []
    for r in results:
        if r.status == "ok" and name in r.cars and r.cars[name]["lengkap"]:
            rows.append({"grup": meta.loc[r.id].get(key, "") or "(tanpa label)", "car": r.cars[name]["car"],
                         "bertumpuk": "peristiwa bertumpuk" in r.flags})
    if not rows:
        return pd.DataFrame(columns=["grup", "n", "caar", "t", "p", "signifikan", "n_bertumpuk"])
    d = pd.DataFrame(rows)
    out = []
    for g, v in d.groupby("grup"):
        n = len(v)
        caar = v["car"].mean()
        if n >= 2 and v["car"].std(ddof=1) > 0:
            t = caar / (v["car"].std(ddof=1) / np.sqrt(n))
            p = float(2 * (1 - stats.t.cdf(abs(t), n - 1)))
        else:
            t, p = np.nan, np.nan
        out.append({"grup": g, "n": n, "caar": caar, "t": t, "p": p,
                    "signifikan": bool(p < cfg.alpha) if p == p else False, "n_bertumpuk": int(v["bertumpuk"].sum())})
    return pd.DataFrame(out).sort_values("caar")
