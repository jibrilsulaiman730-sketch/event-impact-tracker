"""Dampak kenaikan harga BBM subsidi ke kelompok saham terkait.

1. Event study historis pada kenaikan BBM 2013, 2014 dan 2022: CAR per saham dan per portofolio
   kelompok (bobot sama, agar korelasi antar-saham pada tanggal yang sama tidak membesarkan t).
2. Reaksi intraday pada tanggal berita: return pagi (sebelum jam berita) dan return sesudah jam
   berita, masing-masing dengan AR = return - beta x return IHSG.

python analisis/bbm_kenaikan.py                         # unduh data, hitung semuanya
python analisis/bbm_kenaikan.py --tanggal 2026-12-15 --jam 12:05 --cache output/bbm
Hasil CSV ditulis ke folder --cache (bawaan output/bbm).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eit import data  # noqa: E402
from eit.event_study import Config, run_event, wname  # noqa: E402
from eit.screener import stock_frame  # noqa: E402

KELOMPOK = {
    "Distribusi BBM & energi": "AKRA ELSA PGAS ESSA MEDC",
    "Otomotif & suku cadang": "ASII AUTO DRMA MPMX IMAS SMSM GJTL",
    "Pembiayaan kendaraan": "ADMF BFIN WOMF CFIN",
    "Transportasi & logistik": "BIRD ASSA SMDR TMAS WEHA TRJA",
    "Konsumer & ritel": "UNVR ICBP INDF MYOR AMRT MIDI ACES RALS LPPF SIDO",
    "Bank": "BBRI BMRI BBCA",
}
GRUP = {k: g for g, s in KELOMPOK.items() for k in s.split()}
# (id, tanggal pengumuman, jam WIB, keterangan); t=0 = hari bursa pertama setelah pengumuman
PERISTIWA = [
    ("2013-06", "2013-06-21", "22:00", "Premium Rp4.500->6.500, solar Rp4.500->5.500"),
    ("2014-11", "2014-11-17", "21:00", "Premium Rp6.500->8.500, solar Rp5.500->7.500"),
    ("2022-09", "2022-09-03", "14:30", "Pertalite Rp7.650->10.000, solar Rp5.150->6.800"),
]
JENDELA = [(-10, -1), (-1, 1), (0, 5), (-10, 10)]


def unduh(cache: Path, start: str = "2012-06-01") -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    from eit.universe import download_panel

    pc, pv, pm = cache / "close.csv", cache / "volume.csv", cache / "ihsg.csv"
    if not pc.exists():
        close, vol = download_panel([f"{k}.JK" for k in GRUP], start)
        data.load_yfinance(data.BENCHMARK, start).to_csv(pm)
        close.to_csv(pc)
        vol.to_csv(pv)
    rd = lambda p: pd.read_csv(p, index_col=0, parse_dates=True)  # noqa: E731
    return rd(pc), rd(pv), rd(pm)


def _car_cols(r) -> dict:
    row = {}
    for w in JENDELA:
        c = r.cars.get(wname(w))
        row[wname(w)] = c["car"] if c else np.nan
        row["t" + wname(w)[3:]] = c["t"] if c else np.nan
        row["sig" + wname(w)[3:]] = c["signifikan"] if c else None
    return row


def per_saham(close, vol, market) -> pd.DataFrame:
    rows = []
    for k in close.columns:
        f = stock_frame(close, vol, market, k)
        for eid, tg, jam, _ in PERISTIWA:
            base = {"peristiwa": eid, "kode": k, "grup": GRUP.get(k, "")}
            if f is None:
                rows.append({**base, "status": "tidak ada data harga"})
                continue
            r = run_event(f, pd.Series({"id": f"{eid}-{k}", "tanggal": pd.Timestamp(tg), "jam": jam}), Config(), [])
            rows.append({**base, "status": r.status, "t0": r.t0.date().isoformat() if r.t0 is not None else "",
                         "beta": r.beta, **_car_cols(r)})
    return pd.DataFrame(rows)


def per_portofolio(close, vol, market) -> pd.DataFrame:
    """Indeks bobot sama per kelompok (hari tanpa transaksi dianggap tidak ada data)."""
    ret = close.where(vol > 0).pct_change(fill_method=None)
    rows = []
    for g, s in KELOMPOK.items():
        ks = [k for k in s.split() if k in ret]
        pr = ret[ks].mean(axis=1, skipna=True)
        ada = ret[ks].notna().any(axis=1)
        idx = (1 + pr.fillna(0)).cumprod() * 100
        f = data.merge_prices(pd.DataFrame({"close": idx, "volume": 1.0})[ada], market)
        for eid, tg, jam, _ in PERISTIWA:
            r = run_event(f, pd.Series({"id": eid, "tanggal": pd.Timestamp(tg), "jam": jam}), Config(), [])
            n = int(ret[ks].loc[:pd.Timestamp(tg)].iloc[-130:].notna().any().sum())
            rows.append({"grup": g, "peristiwa": eid, "n_saham": n, "status": r.status, "beta": r.beta, **_car_cols(r)})
    return pd.DataFrame(rows)


def intraday(close, market, tanggal: str, jam: str) -> pd.DataFrame:
    """Return pagi (penutupan kemarin -> bar terakhir sebelum jam berita) dan sesudah berita
    (bar terakhir sebelum jam berita -> bar terakhir hari itu), dengan AR memakai beta 130 hari."""
    import yfinance as yf

    syms = [f"{k}.JK" for k in close.columns] + [data.BENCHMARK]
    raw = yf.download(syms, period="5d", interval="5m", progress=False, auto_adjust=True, group_by="column")["Close"]
    raw.columns = [c.replace(".JK", "") for c in raw.columns]
    raw.index = raw.index.tz_convert("Asia/Jakarta").tz_localize(None)
    day = pd.Timestamp(tanggal)
    prev = raw[raw.index < day].ffill().iloc[-1]
    today = raw[raw.index.normalize() == day].ffill()
    if today.empty:
        raise RuntimeError(f"Belum ada data intraday untuk {tanggal}")
    split = day + pd.Timedelta(hours=int(jam[:2]), minutes=int(jam[3:]))
    before = today[today.index < split]
    p_before = before.iloc[-1] if len(before) else prev
    p_last = today.iloc[-1] if (today.index >= split).any() else p_before * np.nan  # belum ada data sesudah berita

    ret_d = close.pct_change(fill_method=None)
    rm = market["close"].pct_change()
    est = ret_d.index[ret_d.index < day][-140:-10]
    beta = {}
    for k in close.columns:
        x = pd.concat([ret_d.loc[est, k], rm.reindex(est)], axis=1).dropna()
        beta[k] = np.polyfit(x.iloc[:, 1], x.iloc[:, 0], 1)[0] if len(x) >= 60 else np.nan
    out = pd.DataFrame({"kode": close.columns, "grup": [GRUP.get(k, "") for k in close.columns]})
    out["beta"] = out["kode"].map(beta)
    m_pagi = p_before[data.BENCHMARK] / prev[data.BENCHMARK] - 1
    m_sesudah = p_last[data.BENCHMARK] / p_before[data.BENCHMARK] - 1
    out["ret_pagi"] = [p_before[k] / prev[k] - 1 for k in out["kode"]]
    out["ret_sesudah"] = [p_last[k] / p_before[k] - 1 for k in out["kode"]]
    out["ar_pagi"] = out["ret_pagi"] - out["beta"] * m_pagi
    out["ar_sesudah"] = out["ret_sesudah"] - out["beta"] * m_sesudah
    out.attrs.update(ihsg_pagi=m_pagi, ihsg_sesudah=m_sesudah, bar_sebelum=str(before.index[-1]) if len(before) else "",
                     bar_terakhir=str(today.index[-1]))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cache", default=str(ROOT / "output" / "bbm"))
    ap.add_argument("--tanggal", help="tanggal berita untuk reaksi intraday (YYYY-MM-DD)")
    ap.add_argument("--jam", default="12:05", help="jam berita WIB")
    args = ap.parse_args()
    cache = Path(args.cache)
    cache.mkdir(parents=True, exist_ok=True)
    close, vol, market = unduh(cache)
    pd.set_option("display.width", 200)

    saham = per_saham(close, vol, market)
    saham.to_csv(cache / "per_saham.csv", index=False)
    porto = per_portofolio(close, vol, market)
    porto.to_csv(cache / "per_portofolio.csv", index=False)
    for w in JENDELA:
        n = wname(w)
        tab = porto.assign(v=[f"{c * 100:+.1f}% (t={t:.1f}{'*' if s else ''})" if c == c else "" for c, t, s in
                              zip(porto[n], porto["t" + n[3:]], porto["sig" + n[3:]])])
        print(f"\nCAR {list(w)} per portofolio (* signifikan 5%)")
        print(tab.pivot(index="grup", columns="peristiwa", values="v").to_string())

    if args.tanggal:
        it = intraday(close, market, args.tanggal, args.jam)
        it.to_csv(cache / f"intraday_{args.tanggal}.csv", index=False)
        a = it.attrs
        if it["ret_sesudah"].isna().all():
            print(f"\nBelum ada data intraday sesudah {args.jam} WIB; jalankan lagi setelah bursa tutup.")
        print(f"\nIntraday {args.tanggal}: IHSG pagi {a['ihsg_pagi'] * 100:+.2f}%, sesudah {args.jam} "
              f"{a['ihsg_sesudah'] * 100:+.2f}% (bar {a['bar_sebelum']} -> {a['bar_terakhir']})")
        g = it.groupby("grup")[["ar_pagi", "ar_sesudah"]].mean().mul(100).round(2)
        print(g.to_string())
        print(it.sort_values("ar_sesudah").head(8)[["kode", "grup", "ret_sesudah", "ar_sesudah"]].round(4).to_string(index=False))


if __name__ == "__main__":
    main()
