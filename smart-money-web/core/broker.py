"""Analisis broker summary (opsional, diimpor manual dari aplikasi sekuritas / vendor data).

Format CSV (lihat templates/broker_summary_template.csv):
tanggal,kode,broker,beli_lot,beli_nilai,beli_frek,jual_lot,jual_nilai,jual_frek
beli_frek/jual_frek opsional; tanpa itu lot/frek (proxy big fund) tidak bisa dihitung.
"""
import numpy as np
import pandas as pd

from . import db


def data_broker(kode, dari=None, sampai=None):
    sql = "SELECT * FROM broker WHERE kode=?"
    p = [kode]
    if dari:
        sql += " AND tanggal>=?"
        p.append(dari)
    if sampai:
        sql += " AND tanggal<=?"
        p.append(sampai)
    return db.query_df(sql + " ORDER BY tanggal", p)


def analisis(kode, dari=None, sampai=None, top_n=3):
    df = data_broker(kode, dari, sampai)
    if df.empty:
        return None
    df = df.fillna({"beli_lot": 0, "jual_lot": 0, "beli_nilai": 0, "jual_nilai": 0})
    df["net_lot"] = df["beli_lot"] - df["jual_lot"]
    df["net_nilai"] = df["beli_nilai"] - df["jual_nilai"]
    hari = df["tanggal"].nunique()

    g = df.groupby("broker")
    tab = pd.DataFrame({
        "beli_lot": g["beli_lot"].sum(), "jual_lot": g["jual_lot"].sum(),
        "beli_nilai": g["beli_nilai"].sum(), "jual_nilai": g["jual_nilai"].sum(),
        "net_lot": g["net_lot"].sum(), "net_nilai": g["net_nilai"].sum(),
        "hari_aktif": g["tanggal"].nunique(),
    })
    tab["avg_beli"] = np.where(tab["beli_lot"] > 0, tab["beli_nilai"] / (tab["beli_lot"] * 100), np.nan)
    tab["avg_jual"] = np.where(tab["jual_lot"] > 0, tab["jual_nilai"] / (tab["jual_lot"] * 100), np.nan)
    total = tab["beli_lot"] + tab["jual_lot"]
    tab["net_per_total"] = np.where(total > 0, tab["net_lot"] / total, 0)

    arah = np.sign(df.groupby("broker")["net_lot"].sum())
    df["searah"] = np.sign(df["net_lot"]) == df["broker"].map(arah)
    tab["konsisten"] = df.groupby("broker")["searah"].mean()

    def karakter(r):
        if abs(r["net_per_total"]) >= 0.30 and r["konsisten"] >= 0.60:
            return "Akumulator" if r["net_lot"] > 0 else "Distributor"
        if abs(r["net_per_total"]) < 0.12:
            return "Trader bolak-balik"
        return "Campuran"
    tab["karakter"] = tab.apply(karakter, axis=1)

    # lot per transaksi vs rata-rata pasar (proxy big fund >= 1,8x)
    if df["beli_frek"].notna().any() or df["jual_frek"].notna().any():
        frek = g["beli_frek"].sum(min_count=1).fillna(0) + g["jual_frek"].sum(min_count=1).fillna(0)
        tab["lot_per_frek"] = np.where(frek > 0, total / frek, np.nan)
        pasar = total.sum() / frek.sum() if frek.sum() > 0 else np.nan
        tab["x_pasar"] = tab["lot_per_frek"] / pasar
        tab["big_fund"] = tab["x_pasar"] >= 1.8
    else:
        tab["lot_per_frek"] = np.nan
        tab["x_pasar"] = np.nan
        tab["big_fund"] = None

    tab = tab.sort_values("net_lot", ascending=False)
    top = list(tab.index[:top_n])
    top_jual = list(tab.sort_values("net_lot").index[:top_n])

    # konsentrasi: porsi top-3 pembeli dari total net beli vs porsi top-3 penjual dari total net jual
    nb = tab.loc[tab["net_lot"] > 0, "net_lot"]
    ns = -tab.loc[tab["net_lot"] < 0, "net_lot"]
    konsentrasi = {
        "top3_beli_pct": float(nb.nlargest(3).sum() / nb.sum()) if nb.sum() > 0 else None,
        "top3_jual_pct": float(ns.nlargest(3).sum() / ns.sum()) if ns.sum() > 0 else None,
        "jumlah_pembeli_net": int((tab["net_lot"] > 0).sum()),
        "jumlah_penjual_net": int((tab["net_lot"] < 0).sum()),
    }

    # kurva net kumulatif per broker (top beli + top jual) dan gabungan top 3
    piv = df.pivot_table(index="tanggal", columns="broker", values="net_lot", aggfunc="sum").fillna(0).cumsum()
    kurva = {b: [{"time": t, "value": float(v)} for t, v in piv[b].items()] for b in dict.fromkeys(top + top_jual)}
    top3_cum = piv[top].sum(axis=1)
    sub = df[df["broker"].isin(top)].groupby("tanggal")[["beli_nilai", "beli_lot"]].sum().cumsum()
    top3_avg = (sub["beli_nilai"] / (sub["beli_lot"] * 100)).replace([np.inf, -np.inf], np.nan)

    tab = tab.reset_index()
    return {
        "hari": int(hari), "top": top, "top_jual": top_jual,
        "tabel": tab.replace({np.nan: None}).to_dict("records"),
        "konsentrasi": konsentrasi,
        "kurva": kurva,
        "top3_cum": [{"time": t, "value": float(v)} for t, v in top3_cum.items()],
        "top3_avg": [{"time": t, "value": float(v)} for t, v in top3_avg.dropna().items()],
    }
