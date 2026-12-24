"""Backtest sinyal.

Aturan anti-bias:
- Harga masuk = OPEN hari bursa berikutnya (bukan close hari sinyal).
- Harga keluar = close setelah H hari bursa.
- Pembanding = rata-rata return (equal weight) semua saham likuid yang masuk di hari yang sama
  dengan aturan yang sama. (File Ringkasan Saham tidak memuat IHSG; equal-weight universe dipakai sebagai proxy.)
- Saham yang hilang dari data sebelum H hari (delisting/suspensi) TETAP dihitung, keluar di close terakhir
  yang tersedia, dan jumlahnya dilaporkan. Sinyal yang belum genap H hari karena data habis tidak dihitung.
- Sinyal pada hari lonjakan volume (> 5x median) dikeluarkan.
- Hit stop = low terendah selama periode pegang menyentuh harga masuk x (1 - stop%).
"""
import numpy as np
import pandas as pd

from .sinyal import KRIT_HARIAN, KRIT_MULTI, LABEL


def _forward(df, h, tanggal_akhir):
    g = df.groupby("kode", sort=False)
    entry = g["open"].shift(-1)
    exit_ = g["close"].shift(-h)
    last_close = g["close"].transform("last")
    last_tgl = g["tanggal"].transform("last")
    pos = g.cumcount()
    n = g["kode"].transform("size")
    sisa = n - 1 - pos  # baris tersisa sesudah hari ini
    hilang = (sisa < h) & (sisa >= 1) & (last_tgl < tanggal_akhir)  # delisting / suspensi
    exit_ = exit_.where(~hilang, last_close)
    lows = pd.concat([g["low"].shift(-k) for k in range(1, h + 1)], axis=1).min(axis=1)
    ret = exit_ / entry - 1
    return ret, lows, hilang


def jalankan(df: pd.DataFrame, s: dict) -> dict:
    df = df.sort_values(["kode", "tanggal"]).reset_index(drop=True)
    tanggal_akhir = df["tanggal"].max()
    hasil = {"horizon": [], "catatan": [], "periode": [df["tanggal"].min(), tanggal_akhir],
             "jumlah_hari": int(df["tanggal"].nunique())}
    if hasil["jumlah_hari"] < 30:
        hasil["catatan"].append(
            f"Baru {hasil['jumlah_hari']} hari data. Hasil backtest belum bermakna; kumpulkan minimal 60 hari, idealnya 6–12 bulan.")

    for h in s["bt_horizon"]:
        h = int(h)
        ret, lows, hilang = _forward(df, h, tanggal_akhir)
        d = df.assign(ret=ret, hilang=hilang)
        d["stop"] = lows <= df.groupby("kode", sort=False)["open"].shift(-1) * (1 - s["bt_stop_pct"])
        d = d[d["ret"].notna() & d["likuid"] & np.isfinite(d["ret"])]
        bench = d.groupby("tanggal")["ret"].mean().rename("bench")
        d = d.join(bench, on="tanggal")
        d["excess"] = d["ret"] - d["bench"]
        org = d[~d["lonjakan"]]

        def ringkas(mask, nama):
            x = org[mask]
            if len(x) == 0:
                return {"nama": nama, "n": 0}
            return {
                "nama": nama, "n": int(len(x)), "hari_sinyal": int(x["tanggal"].nunique()),
                "win_rate": float((x["ret"] > 0).mean()),
                "beat_rate": float((x["excess"] > 0).mean()),
                "avg_ret": float(x["ret"].mean()), "median_ret": float(x["ret"].median()),
                "avg_excess": float(x["excess"].mean()),
                "hit_stop": float(x["stop"].mean()),
                "gagal": int((x["ret"] <= 0).sum()),
                "hilang": int(x["hilang"].sum()),
            }

        baris = [ringkas(pd.Series(True, index=org.index), "Semua saham likuid (pembanding)"),
                 ringkas(org["alarm"], "ALARM (skor ≥ ambang)")]
        for sk in range(3, 11):
            baris.append(ringkas(org["skor"] >= sk, f"Skor ≥ {sk}"))
        for c in KRIT_HARIAN + KRIT_MULTI:
            baris.append(ringkas(org[c], f"Kriteria: {LABEL[c]}"))
        baris.append(ringkas(org["kapitulasi"], "Tanda: kapitulasi"))
        baris.append(ringkas(org["nego_cek"], "Tanda: nego ≥ 10%"))
        baris.append(ringkas(org["averaging_up"], "Tanda: averaging up"))
        for grp in ["Big cap", "Mid cap", "Lapis dua"]:
            baris.append(ringkas(org["alarm"] & (org["grup"] == grp), f"ALARM – {grp}"))

        hasil["horizon"].append({
            "h": h, "baris": baris,
            "dikeluarkan_lonjakan": int(d["lonjakan"].sum()),
        })
    hasil["catatan"].append("Kriteria yang excess return-nya ≤ 0 secara konsisten di semua horizon layak dibuang atau diubah ambangnya.")
    hasil["catatan"].append("Hasil masa lalu tidak menjamin hasil masa depan. Periksa juga apakah hasil hanya ditopang sedikit hari sinyal (kolom 'hari sinyal').")
    return hasil
