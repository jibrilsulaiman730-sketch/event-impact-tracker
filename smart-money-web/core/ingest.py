"""Impor file Ringkasan Saham BEI (idx.co.id) dan broker summary (CSV) ke SQLite."""
import datetime as dt
import os
import re

import pandas as pd

from . import db

# nama kolom di file BEI (dinormalisasi: huruf kecil, tanpa spasi/tanda baca) -> nama kolom internal
KOLOM_BEI = {
    "kodesaham": "kode",
    "kode": "kode",
    "namaperusahaan": "nama",
    "sebelumnya": "sebelumnya",
    "openprice": "open",
    "tertinggi": "high",
    "terendah": "low",
    "penutupan": "close",
    "volume": "volume",
    "nilai": "nilai",
    "frekuensi": "frekuensi",
    "listedshares": "listed",
    "foreignsell": "foreign_sell",
    "foreignbuy": "foreign_buy",
    "nonregularvolume": "nonreg_volume",
    "nonregularvalue": "nonreg_nilai",
    "nonregularfrequency": "nonreg_frek",
    "tanggalperdaganganterakhir": "_tgl",
}
WAJIB = ["kode", "sebelumnya", "high", "low", "close", "volume", "nilai", "frekuensi",
         "foreign_buy", "foreign_sell"]

KOLOM_BROKER = {
    "tanggal": "tanggal", "date": "tanggal",
    "kode": "kode", "kodesaham": "kode", "saham": "kode", "ticker": "kode",
    "broker": "broker", "kodebroker": "broker",
    "belilot": "beli_lot", "buylot": "beli_lot",
    "belinilai": "beli_nilai", "buyval": "beli_nilai", "buyvalue": "beli_nilai",
    "belifrek": "beli_frek", "buyfreq": "beli_frek",
    "juallot": "jual_lot", "selllot": "jual_lot",
    "jualnilai": "jual_nilai", "sellval": "jual_nilai", "sellvalue": "jual_nilai",
    "jualfrek": "jual_frek", "sellfreq": "jual_frek",
}


# file BEI memakai nama bulan Indonesia ("11 Des 2026", "05 Agt 2026")
BULAN_ID = {"jan": "Jan", "feb": "Feb", "mar": "Mar", "apr": "Apr", "mei": "May", "jun": "Jun", "jul": "Jul",
            "agu": "Aug", "agt": "Aug", "agus": "Aug", "sep": "Sep", "okt": "Oct", "nov": "Nov", "des": "Dec"}


def _tanggal_kolom(seri):
    def ubah(v):
        if isinstance(v, (dt.date, pd.Timestamp)):
            return v
        teks = str(v).strip()
        bagian = teks.split()
        if len(bagian) == 3 and bagian[1].lower().rstrip(".") in BULAN_ID:
            bagian[1] = BULAN_ID[bagian[1].lower().rstrip(".")]
            return pd.to_datetime(" ".join(bagian), format="%d %b %Y", errors="coerce")
        return pd.to_datetime(teks, errors="coerce", dayfirst=True)
    return pd.to_datetime(seri.map(ubah), errors="coerce")


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _tanggal_dari_nama(nama):
    m = re.search(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})", os.path.basename(nama))
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    return None


def _baca_tabel(path_or_buf, nama):
    low = nama.lower()
    if low.endswith(".csv"):
        return pd.read_csv(path_or_buf)
    return pd.read_excel(path_or_buf)


def parse_ringkasan(path_or_buf, nama_file):
    raw = _baca_tabel(path_or_buf, nama_file)
    # beberapa file punya baris judul di atas header; cari baris yang memuat "Kode Saham"
    if "kodesaham" not in {_norm(c) for c in raw.columns}:
        for i in range(min(10, len(raw))):
            if "kodesaham" in {_norm(v) for v in raw.iloc[i].values}:
                raw.columns = raw.iloc[i].values
                raw = raw.iloc[i + 1:]
                break
    rename = {}
    for c in raw.columns:
        k = _norm(c)
        if k in KOLOM_BEI and KOLOM_BEI[k] not in rename.values():
            rename[c] = KOLOM_BEI[k]
    df = raw.rename(columns=rename)[list(rename.values())].copy()
    hilang = [c for c in WAJIB if c not in df.columns]
    if hilang:
        raise ValueError(f"{nama_file}: kolom wajib tidak ditemukan: {', '.join(hilang)}")

    tgl = _tanggal_dari_nama(nama_file)
    if tgl is None and "_tgl" in df.columns:
        t = _tanggal_kolom(df["_tgl"]).dropna()
        if len(t):
            tgl = t.mode().iloc[0].date().isoformat()
    if tgl is None:
        raise ValueError(f"{nama_file}: tanggal tidak ditemukan (nama file harus memuat YYYYMMDD)")
    df = df.drop(columns=["_tgl"], errors="ignore")

    df["kode"] = df["kode"].astype(str).str.strip().str.upper()
    df = df[df["kode"].str.len().between(1, 7)]
    num = [c for c in df.columns if c not in ("kode", "nama")]
    for c in num:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ["open", "listed", "nonreg_volume", "nonreg_nilai", "nonreg_frek"]:
        if c not in df.columns:
            df[c] = 0.0
    if "nama" not in df.columns:
        df["nama"] = ""
    df = df.fillna({c: 0 for c in num + ["open", "listed", "nonreg_volume", "nonreg_nilai", "nonreg_frek"]})
    df.insert(0, "tanggal", tgl)
    return df


def impor_ringkasan(path_or_buf, nama_file):
    df = parse_ringkasan(path_or_buf, nama_file)
    n = db.upsert_df("ringkasan", df)
    return {"file": os.path.basename(nama_file), "tanggal": df["tanggal"].iloc[0], "baris": n}


def impor_broker(path_or_buf, nama_file):
    raw = _baca_tabel(path_or_buf, nama_file)
    rename = {c: KOLOM_BROKER[_norm(c)] for c in raw.columns if _norm(c) in KOLOM_BROKER}
    df = raw.rename(columns=rename)[list(rename.values())].copy()
    for c in ["tanggal", "kode", "broker"]:
        if c not in df.columns:
            raise ValueError(f"{nama_file}: kolom '{c}' wajib ada")
    df["tanggal"] = pd.to_datetime(df["tanggal"], dayfirst=False, errors="coerce").dt.date.astype(str)
    df["kode"] = df["kode"].astype(str).str.strip().str.upper()
    df["broker"] = df["broker"].astype(str).str.strip().str.upper()
    for c in ["beli_lot", "beli_nilai", "beli_frek", "jual_lot", "jual_nilai", "jual_frek"]:
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df.columns else None
    df = df.dropna(subset=["tanggal"])
    df = df.groupby(["tanggal", "kode", "broker"], as_index=False).sum(min_count=1)
    n = db.upsert_df("broker", df)
    return {"file": os.path.basename(nama_file), "baris": n}


def impor_folder(folder):
    """Impor semua file di folder inbox, lalu pindahkan ke inbox/sudah_diimpor."""
    hasil = []
    if not os.path.isdir(folder):
        return hasil
    done = os.path.join(folder, "sudah_diimpor")
    os.makedirs(done, exist_ok=True)
    for f in sorted(os.listdir(folder)):
        p = os.path.join(folder, f)
        if not os.path.isfile(p) or not f.lower().endswith((".xlsx", ".xls", ".csv")):
            continue
        try:
            if f.lower().startswith("broker"):
                r = impor_broker(p, f)
            else:
                r = impor_ringkasan(p, f)
            os.replace(p, os.path.join(done, f))
            hasil.append({**r, "ok": True})
        except Exception as e:  # noqa: BLE001 - tampilkan ke pengguna
            hasil.append({"file": f, "ok": False, "error": str(e)})
    return hasil


def cek_data_bolong(tanggal_list, hari_libur=()):
    """Hari bursa (Senin-Jumat, bukan libur) di antara tanggal pertama dan terakhir yang filenya tidak ada."""
    if len(tanggal_list) < 2:
        return []
    ada = set(tanggal_list)
    libur = set(hari_libur)
    d0 = dt.date.fromisoformat(min(tanggal_list))
    d1 = dt.date.fromisoformat(max(tanggal_list))
    out = []
    d = d0
    while d <= d1:
        s = d.isoformat()
        if d.weekday() < 5 and s not in ada and s not in libur:
            out.append(s)
        d += dt.timedelta(days=1)
    return out
