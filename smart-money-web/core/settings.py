"""Pengaturan ambang screener. Disimpan di data/pengaturan.json, bisa diubah dari halaman Pengaturan.

Semua angka di sini adalah TEBAKAN AWAL, bukan angka yang sudah teruji.
Kalibrasi ulang setelah backtest.
"""
import copy
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# SMW_DATA_DIR: folder data persisten (mis. disk Render di /var/data). Bawaan: ./data
DATA_DIR = os.environ.get("SMW_DATA_DIR") or os.path.join(BASE, "data")
SETTINGS_PATH = os.path.join(DATA_DIR, "pengaturan.json")

DEFAULT = {
    # --- Filter likuiditas ---
    "min_nilai_rp": 5_000_000_000,
    "min_frekuensi": 200,
    "min_harga": 50,
    # --- Kriteria harian ---
    "wajib_asing": False,           # v1 = True. Default v2 = False supaya akumulasi lokal tidak otomatis terbuang.
    "asing_min_rp": 1_000_000_000,  # dipakai hanya saat riwayat < 20 hari (fallback v1)
    "asing_min_pct_vol": 0.10,
    "asing_z_min": 1.5,             # z-score net asing vs 20 hari saham itu sendiri
    "tutup_kuat_min": 0.6,
    "belum_lari_min": -0.02,
    "belum_lari_max": 0.04,
    "trx_besar_pctl": 70,
    "trx_big_fund_x": 1.8,          # Rp/trx >= 1,8x median 20 hari = proxy big fund
    # --- Serap panik / kapitulasi ---
    "panik_turun": -0.02,
    "panik_net_pct_vol": 0.08,
    # --- Nego & lonjakan ---
    "nego_cek_broker": 0.10,        # porsi nego >= 10% -> tanda "cek broker" (TIDAK menambah skor)
    "nego_dominan": 0.30,           # >= 30% -> tidak dihitung akumulasi murni, dikeluarkan dari alarm
    "lonjakan_x_median": 5.0,       # volume > 5x median 20 hari -> dikeluarkan dari flow organik
    # --- Multi-horizon ---
    "horizon_pendek": 20,
    "horizon_menengah": 60,
    "konsisten_min_hari": 0.60,     # >= 60% hari net beli
    "akumulator_net_total": 0.30,   # net asing / (FB+FS) >= 30%
    "volume_naik_x": 1.3,
    "trx_membesar_x": 1.3,
    "box_hari": 20,
    "box_range_max": 0.07,
    "box_ubah_max": 0.03,
    "averaging_up_pct": 0.05,
    # --- Aliran pasif ---
    "pasif_bigcap_n": 30,
    "pasif_bigcap_pct": 0.80,
    "tanggal_rebalancing": [],      # isi manual, format YYYY-MM-DD (mis. tanggal efektif MSCI/FTSE)
    "pasif_jendela_hari": 3,
    # --- Alarm ---
    "alarm_skor_min": 5,            # dari maks 10 (5 harian + 5 multi)
    # --- Grup kapitalisasi (Rp) ---
    "bigcap_min": 100_000_000_000_000,
    "midcap_min": 10_000_000_000_000,
    # --- Hari libur bursa (untuk cek data bolong) ---
    "hari_libur": [],
    # --- Backtest ---
    "bt_horizon": [5, 10, 20],
    "bt_stop_pct": 0.05,
    # --- Rencana trading ---
    "modal": 100_000_000,
    "risiko_pct": 0.01,
}


def load():
    s = copy.deepcopy(DEFAULT)
    if os.path.exists(SETTINGS_PATH):
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            s.update(json.load(f))
    return s


def save(new):
    os.makedirs(DATA_DIR, exist_ok=True)
    s = load()
    for k, v in new.items():
        if k in DEFAULT:
            default = DEFAULT[k]
            if isinstance(default, bool):
                v = bool(v)
            elif isinstance(default, (int, float)) and not isinstance(default, bool):
                v = type(default)(float(v)) if isinstance(default, int) and float(v).is_integer() else float(v)
            s[k] = v
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2, ensure_ascii=False)
    return s
