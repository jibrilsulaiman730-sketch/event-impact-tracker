"""Penyaring akumulasi smart money dari file "Ringkasan Saham" BEI (idx.co.id).

Cara pakai (CLI):
    python -m eit.smart_money Ringkasan_Saham-20261211.xlsx [file lain ...] [--riwayat CSV] [--out XLSX]

Setiap file harian ditambahkan ke riwayat (bawaan data/riwayat_ringkasan_saham.csv;
duplikat tanggal+kode diganti yang terbaru). Penyaring harian selalu jalan; penyaring
multi-hari aktif otomatis begitu riwayat sudah >= 5 hari bursa.

Catatan satuan: Volume, Foreign Buy/Sell di file BEI dalam lembar; 1 lot = 100 lembar.
Satu-satunya data aliran dana di file BEI adalah beli/jual asing, jadi "smart money" di
sini = asing net beli + jejak transaksi besar/nego, bukan data broker summary.
"""
from __future__ import annotations

import argparse
import io
from pathlib import Path

import numpy as np
import pandas as pd

RIWAYAT = Path(__file__).resolve().parent.parent / "data" / "riwayat_ringkasan_saham.csv"

# --- Parameter (silakan diubah) ---
MIN_NILAI = 5e9        # nilai transaksi minimal Rp5 miliar/hari (likuiditas)
MIN_FREK = 200         # frekuensi minimal
MIN_HARGA = 50
MIN_HARI_MULTI = 5     # riwayat minimal untuk penyaring multi-hari

KOLOM = {
    "Kode Saham": "kode", "Nama Perusahaan": "nama", "Sebelumnya": "prev",
    "Tertinggi": "high", "Terendah": "low", "Penutupan": "close",
    "Volume": "volume", "Nilai": "nilai", "Frekuensi": "frek",
    "Foreign Sell": "f_sell", "Foreign Buy": "f_buy",
    "Non Regular Volume": "nr_vol", "Non Regular Value": "nr_val",
    "Non Regular Frequency": "nr_frek",
}
ANGKA = [c for c in KOLOM.values() if c not in ("kode", "nama")]

BULAN = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "Mei": 5, "May": 5, "Jun": 6, "Jul": 7,
         "Agu": 8, "Agt": 8, "Aug": 8, "Sep": 9, "Okt": 10, "Oct": 10, "Nov": 11,
         "Des": 12, "Dec": 12}

KRITERIA_HARIAN = {
    "asing_beli": "Asing net beli ≥ Rp1 M dan ≥ 10% volume",
    "tutup_kuat": "Tutup di 40% teratas rentang harian",
    "belum_lari": "Perubahan harga −2% s/d +4%",
    "trx_besar": "Rata-rata nilai per transaksi reguler di persentil ≥ 70",
    "ada_nego": "Transaksi nego ≥ 10% nilai",
}
KRITERIA_MULTI = {
    "asing_konsisten": "Asing net beli ≥ 4 dari 5 hari, total 5 hari positif",
    "harga_tenang": "Harga 5 hari bergerak ≤ ±5%",
    "volume_naik": "Volume ≥ 1,3× rata-rata 20 hari",
    "trx_membesar": "Nilai per transaksi ≥ 1,3× median 20 hari",
    "range_sempit": "Rentang harian ≤ 0,9× rata-rata 20 hari",
}


def tanggal_dari(df_raw: pd.DataFrame) -> pd.Timestamp:
    v = df_raw["Tanggal Perdagangan Terakhir"].mode().iloc[0]
    if isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "year"):
        return pd.Timestamp(v).normalize()
    s = str(v).strip()
    parts = s.split()
    if len(parts) == 3 and parts[1][:3].title() in BULAN:
        h, b, t = parts
        return pd.Timestamp(int(t), BULAN[b[:3].title()], int(h))
    return pd.Timestamp(pd.to_datetime(s, dayfirst=True)).normalize()


def muat_file(sumber) -> pd.DataFrame:
    """Baca satu file Ringkasan Saham (path, bytes, atau file-like)."""
    if isinstance(sumber, (bytes, bytearray)):
        sumber = io.BytesIO(sumber)
    raw = pd.read_excel(sumber)
    kurang = [k for k in KOLOM if k not in raw.columns]
    if kurang:
        raise ValueError("Bukan file Ringkasan Saham BEI; kolom tidak ada: " + ", ".join(kurang))
    df = raw[list(KOLOM)].rename(columns=KOLOM)
    df[ANGKA] = df[ANGKA].apply(pd.to_numeric, errors="coerce").fillna(0)
    df["kode"] = df["kode"].astype(str).str.strip().str.upper()
    df.insert(0, "tanggal", tanggal_dari(raw))
    return df


def muat_riwayat(path: Path = RIWAYAT) -> pd.DataFrame:
    if Path(path).exists():
        return pd.read_csv(path, parse_dates=["tanggal"])
    return pd.DataFrame(columns=["tanggal", *KOLOM.values()])


def perbarui_riwayat(dfs: list[pd.DataFrame], path: Path = RIWAYAT) -> pd.DataFrame:
    lama = muat_riwayat(path)
    baru = pd.concat([d for d in [lama, *dfs] if len(d)], ignore_index=True)
    baru["tanggal"] = pd.to_datetime(baru["tanggal"])
    baru = baru.drop_duplicates(["tanggal", "kode"], keep="last").sort_values(["kode", "tanggal"])
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    baru.to_csv(path, index=False)
    return baru


def metrik_harian(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["net_asing_lot"] = (d.f_buy - d.f_sell) / 100
    d["net_asing_rp"] = (d.f_buy - d.f_sell) * d.close
    d["net_asing_pct"] = (d.f_buy - d.f_sell) / d.volume.replace(0, np.nan)
    d["chg_pct"] = (d.close / d.prev.replace(0, np.nan) - 1) * 100
    rng = (d.high - d.low).replace(0, np.nan)
    d["posisi_close"] = ((d.close - d.low) / rng).fillna(0.5)  # 1 = tutup di high
    d["range_pct"] = (d.high - d.low) / d.prev.replace(0, np.nan) * 100
    reg_val = d.nilai - d.nr_val
    reg_frek = (d.frek - d.nr_frek).replace(0, np.nan)
    d["rp_per_trx"] = reg_val / reg_frek            # ukuran rata-rata transaksi
    d["nonreg_pct"] = d.nr_val / d.nilai.replace(0, np.nan) * 100
    return d


def _skor(df: pd.DataFrame, k: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["skor"] = k.sum(axis=1).astype(int)
    df["kriteria"] = [", ".join(c for c in k.columns if row[c]) for _, row in k.iterrows()]
    return df


def saring_harian(d: pd.DataFrame) -> pd.DataFrame:
    likuid = d[(d.nilai >= MIN_NILAI) & (d.frek >= MIN_FREK) & (d.close >= MIN_HARGA)].copy()
    # persentil ukuran transaksi dibanding saham likuid lain hari itu
    likuid["pctl_trx"] = likuid.rp_per_trx.rank(pct=True)
    k = pd.DataFrame(index=likuid.index)
    k["asing_beli"] = (likuid.net_asing_rp >= 1e9) & (likuid.net_asing_pct >= 0.10)
    k["tutup_kuat"] = likuid.posisi_close >= 0.6
    k["belum_lari"] = likuid.chg_pct.between(-2, 4)
    k["trx_besar"] = likuid.pctl_trx >= 0.7
    k["ada_nego"] = likuid.nonreg_pct >= 10
    likuid = _skor(likuid, k)
    # wajib: asing net beli (satu-satunya data aliran dana di file BEI)
    return likuid[k.asing_beli].sort_values(["skor", "net_asing_rp"], ascending=False)


def saring_multi_hari(riw: pd.DataFrame) -> tuple[pd.DataFrame | None, int]:
    hari = sorted(riw.tanggal.unique())
    if len(hari) < MIN_HARI_MULTI:
        return None, len(hari)
    d = metrik_harian(riw).sort_values(["kode", "tanggal"])
    g = d.groupby("kode")
    d["net5_rp"] = g.net_asing_rp.transform(lambda s: s.rolling(5).sum())
    d["hari_beli5"] = g.net_asing_rp.transform(lambda s: (s > 0).astype(float).rolling(5).sum())
    d["harga5_pct"] = g.close.transform(lambda s: (s / s.shift(4) - 1) * 100)
    d["vol_vs_avg"] = g.volume.transform(lambda s: s / s.rolling(20, min_periods=5).mean())
    d["trx_vs_avg"] = g.rp_per_trx.transform(lambda s: s / s.rolling(20, min_periods=5).median())
    d["range_vs_avg"] = g.range_pct.transform(lambda s: s / s.rolling(20, min_periods=5).mean())
    akhir = d[d.tanggal == hari[-1]]
    akhir = akhir[(akhir.nilai >= MIN_NILAI) & (akhir.frek >= MIN_FREK)].copy()
    k = pd.DataFrame(index=akhir.index)
    k["asing_konsisten"] = (akhir.hari_beli5 >= 4) & (akhir.net5_rp > 0)
    k["harga_tenang"] = akhir.harga5_pct.abs() <= 5
    k["volume_naik"] = akhir.vol_vs_avg >= 1.3
    k["trx_membesar"] = akhir.trx_vs_avg >= 1.3
    k["range_sempit"] = akhir.range_vs_avg <= 0.9
    akhir = _skor(akhir, k)
    return akhir[akhir.skor >= 3].sort_values(["skor", "net5_rp"], ascending=False), len(hari)


TAMPIL_HARIAN = ["kode", "nama", "close", "chg_pct", "net_asing_rp", "net_asing_pct",
                 "posisi_close", "rp_per_trx", "nonreg_pct", "skor", "kriteria"]
TAMPIL_MULTI = ["kode", "nama", "close", "net5_rp", "hari_beli5", "harga5_pct", "vol_vs_avg",
                "trx_vs_avg", "range_vs_avg", "skor", "kriteria"]


def saring(riw: pd.DataFrame, tanggal=None) -> dict:
    """Jalankan kedua penyaring pada riwayat; tanggal = hari yang disaring (bawaan terakhir)."""
    if riw.empty:
        return {"tanggal": None, "hari": [], "harian": pd.DataFrame(columns=TAMPIL_HARIAN),
                "multi": None, "n_hari": 0}
    riw = riw.copy()
    riw["tanggal"] = pd.to_datetime(riw["tanggal"])
    tgl = pd.Timestamp(tanggal) if tanggal else riw.tanggal.max()
    sampai = riw[riw.tanggal <= tgl]
    harian = saring_harian(metrik_harian(sampai[sampai.tanggal == tgl]))
    multi, n = saring_multi_hari(sampai)
    return {
        "tanggal": tgl,
        "hari": sorted(riw.tanggal.dt.date.unique()),
        "harian": harian[TAMPIL_HARIAN],
        "multi": None if multi is None else multi[TAMPIL_MULTI],
        "n_hari": n,
    }


def ke_excel(hasil: dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        hasil["harian"].to_excel(w, sheet_name="Harian", index=False)
        if hasil["multi"] is not None:
            hasil["multi"].to_excel(w, sheet_name="Multi-hari", index=False)
    return buf.getvalue()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", help="file Ringkasan Saham BEI (.xlsx)")
    ap.add_argument("--riwayat", type=Path, default=RIWAYAT)
    ap.add_argument("--out", type=Path, help="xlsx keluaran (bawaan kandidat_YYYYMMDD.xlsx)")
    a = ap.parse_args(argv)
    riw = perbarui_riwayat([muat_file(f) for f in a.files], a.riwayat)
    h = saring(riw)
    out = a.out or Path(f"kandidat_{h['tanggal']:%Y%m%d}.xlsx")
    out.write_bytes(ke_excel(h))
    print(f"Tanggal {h['tanggal']:%d-%m-%Y} | riwayat {h['n_hari']} hari | kandidat harian: {len(h['harian'])}")
    print(h["harian"].head(15).to_string(index=False))
    if h["multi"] is None:
        print(f"\nPenyaring multi-hari aktif setelah {MIN_HARI_MULTI} hari (sekarang {h['n_hari']}).")
    else:
        print("\nMulti-hari:\n", h["multi"].head(15).to_string(index=False))
    print(f"\nTersimpan: {out}")


if __name__ == "__main__":
    main()
