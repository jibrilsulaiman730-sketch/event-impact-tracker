"""Mesin sinyal v2: metrik turunan, skor harian, skor multi-horizon, tanda (flag), dan alarm.

Semua dihitung VEKTOR untuk seluruh riwayat sekaligus, sehingga tampilan harian dan backtest
memakai fungsi yang sama persis (tidak ada perbedaan logika antara layar dan uji historis).

Perubahan dari v1:
- Nego TIDAK menambah skor. Porsi nego >= 10% = tanda "cek broker"; >= 30% = dikeluarkan dari alarm.
- Kriteria baru "serap_panik": harga turun >= 2% tapi asing net beli >= 8% volume.
  Pada hari itu tutup_kuat & belum_lari dinetralkan (tidak menghukum pola serap).
- Ambang Rp1 M diganti z-score net asing vs 20 hari saham itu sendiri (fallback v1 bila riwayat < 20 hari).
- Horizon 20 dan 60 hari bursa, plus kotak akumulasi, rasio akumulator, dan averaging up.
- Hari lonjakan volume (> 5x median 20 hari) ditandai dan dikeluarkan dari flow organik.
- Tanda aliran pasif: tanggal rebalancing indeks (diisi manual) atau mayoritas big cap dibeli asing bersamaan.
"""
import datetime as dt

import numpy as np
import pandas as pd

KRIT_HARIAN = ["asing_beli", "tutup_kuat", "belum_lari", "trx_besar", "serap_panik"]
KRIT_MULTI = ["asing_konsisten", "akumulator", "volume_naik", "trx_membesar", "kotak_akumulasi"]

LABEL = {
    "asing_beli": "Asing net beli tidak biasa (z-score)",
    "tutup_kuat": "Tutup dekat high",
    "belum_lari": "Harga belum lari",
    "trx_besar": "Rp/transaksi besar",
    "serap_panik": "Serap saat panik",
    "asing_konsisten": "Asing konsisten (20H)",
    "akumulator": "Pola akumulator (60H)",
    "volume_naik": "Volume naik",
    "trx_membesar": "Order membesar",
    "kotak_akumulasi": "Kotak akumulasi",
}


def _g(df):
    return df.groupby("kode", sort=False)


def _roll(df, col, win, fn, minp=None, shift=1):
    """Rolling per saham. shift=1 berarti baseline TIDAK memuat hari ini."""
    minp = minp or win
    s = _g(df)[col]
    if shift:
        s = s.shift(shift).groupby(df["kode"], sort=False)
    r = s.rolling(win, min_periods=minp)
    out = getattr(r, fn)()
    return out.reset_index(level=0, drop=True)


def hitung_metrik(raw: pd.DataFrame, s: dict) -> pd.DataFrame:
    df = raw.copy()
    df = df.sort_values(["kode", "tanggal"]).reset_index(drop=True)
    traded = df["close"] > 0
    df["close"] = np.where(traded, df["close"], df["sebelumnya"])
    df["high"] = np.where(df["high"] > 0, df["high"], df["close"])
    df["low"] = np.where(df["low"] > 0, df["low"], df["close"])
    df["open"] = np.where(df["open"] > 0, df["open"], df["sebelumnya"])

    with np.errstate(divide="ignore", invalid="ignore"):
        df["chg"] = np.where(df["sebelumnya"] > 0, df["close"] / df["sebelumnya"] - 1, np.nan)
        df["net_lbr"] = df["foreign_buy"] - df["foreign_sell"]
        df["net_rp"] = df["net_lbr"] * df["close"]
        df["net_pct_vol"] = np.where(df["volume"] > 0, df["net_lbr"] / df["volume"], 0.0)
        rng = df["high"] - df["low"]
        df["pos_close"] = np.where(rng > 0, (df["close"] - df["low"]) / rng, 0.5)
        reg_nilai = (df["nilai"] - df["nonreg_nilai"]).clip(lower=0)
        reg_frek = (df["frekuensi"] - df["nonreg_frek"]).clip(lower=0)
        df["rp_trx"] = np.where(reg_frek > 0, reg_nilai / reg_frek, np.nan)
        df["nego_pct"] = np.where(df["nilai"] > 0, df["nonreg_nilai"] / df["nilai"], 0.0)
        df["vwap"] = np.where(df["volume"] > 0, df["nilai"] / df["volume"], df["close"])
        df["range_pct"] = np.where(df["low"] > 0, df["high"] / df["low"] - 1, 0.0)
        df["asing_total"] = df["foreign_buy"] + df["foreign_sell"]
    df["mcap"] = df["close"] * df["listed"]
    df["grup"] = np.select(
        [df["mcap"] >= s["bigcap_min"], df["mcap"] >= s["midcap_min"]], ["Big cap", "Mid cap"], "Lapis dua")
    df["likuid"] = (df["nilai"] >= s["min_nilai_rp"]) & (df["frekuensi"] >= s["min_frekuensi"]) & \
                   (df["close"] >= s["min_harga"])
    df["n_hist"] = _g(df).cumcount() + 1

    # --- lonjakan volume (dikeluarkan dari flow organik) ---
    df["vol_med20"] = _roll(df, "volume", 20, "median", minp=10)
    df["lonjakan"] = (df["vol_med20"] > 0) & (df["volume"] > s["lonjakan_x_median"] * df["vol_med20"])
    org = ~df["lonjakan"]
    df["net_org"] = df["net_rp"].where(org, 0.0)
    df["net_lbr_org"] = df["net_lbr"].where(org, 0.0)
    df["asing_total_org"] = df["asing_total"].where(org, 0.0)
    df["net_pos"] = (df["net_rp"] > 0).astype(float).where(org)

    # --- baseline 20 hari saham itu sendiri ---
    m = _roll(df, "net_org", 20, "mean", minp=15)
    sd = _roll(df, "net_org", 20, "std", minp=15)
    df["z_asing"] = np.where(sd > 0, (df["net_rp"] - m) / sd, np.nan)
    df["rp_trx_med20"] = _roll(df, "rp_trx", 20, "median", minp=10)
    df["trx_rel"] = df["rp_trx"] / df["rp_trx_med20"]
    df["trx_pctl"] = df[df["likuid"]].groupby("tanggal")["rp_trx"].rank(pct=True) * 100
    df["trx_pctl"] = df["trx_pctl"].fillna(0)

    hp, hm = int(s["horizon_pendek"]), int(s["horizon_menengah"])
    # jendela yang MEMUAT hari ini (shift=0)
    df["cum_net_5"] = _roll(df, "net_org", 5, "sum", minp=3, shift=0)
    df["cum_net_p"] = _roll(df, "net_org", hp, "sum", minp=int(hp * .75), shift=0)
    df["cum_net_m"] = _roll(df, "net_org", hm, "sum", minp=int(hm * .66), shift=0)
    df["konsisten_p"] = _roll(df, "net_pos", hp, "mean", minp=int(hp * .75), shift=0)
    df["konsisten_5"] = _roll(df, "net_pos", 5, "mean", minp=3, shift=0)
    s_net_m = _roll(df, "net_lbr_org", hm, "sum", minp=int(hm * .66), shift=0)
    s_tot_m = _roll(df, "asing_total_org", hm, "sum", minp=int(hm * .66), shift=0)
    df["akum_ratio"] = np.where(s_tot_m > 0, s_net_m / s_tot_m, np.nan)
    df["vol5"] = _roll(df, "volume", 5, "mean", minp=5, shift=0)
    df["vol20"] = _roll(df, "volume", 20, "mean", minp=15, shift=1)
    df["trx5"] = _roll(df, "rp_trx", 5, "median", minp=3, shift=0)
    df["trx60"] = _roll(df, "rp_trx", hm, "median", minp=20, shift=1)
    df["chg_p"] = df["close"] / _g(df)["close"].shift(hp) - 1

    # --- harga rata-rata beli asing (proxy modal asing): sum(FB x vwap) / sum(FB) ---
    df["fb_val"] = df["foreign_buy"] * df["vwap"]
    for h, name in [(hp, "avg_asing_p"), (hm, "avg_asing_m")]:
        num = _roll(df, "fb_val", h, "sum", minp=int(h * .66), shift=0)
        den = _roll(df, "foreign_buy", h, "sum", minp=int(h * .66), shift=0)
        df[name] = np.where(den > 0, num / den, np.nan)

    # --- kotak akumulasi: dihitung dari N hari SEBELUM hari ini, statusnya dari close hari ini ---
    b = int(s["box_hari"])
    df["box_hi"] = _roll(df, "high", b, "max", minp=b)
    df["box_lo"] = _roll(df, "low", b, "min", minp=b)
    c_awal = _g(df)["close"].shift(b)
    c_akhir = _g(df)["close"].shift(1)
    df["box_net"] = _roll(df, "net_org", b, "sum", minp=b)
    with np.errstate(divide="ignore", invalid="ignore"):
        box_ok = (df["box_hi"] / df["box_lo"] - 1 <= s["box_range_max"]) & \
                 ((c_akhir / c_awal - 1).abs() <= s["box_ubah_max"])
    df["box_valid"] = box_ok.fillna(False)
    df["box_status"] = np.select(
        [~df["box_valid"], df["close"] > df["box_hi"], df["close"] < df["box_lo"]],
        ["", "breakout", "breakdown"], "di dalam box")
    return df


def hitung_sinyal(raw: pd.DataFrame, s: dict) -> pd.DataFrame:
    df = hitung_metrik(raw, s)
    cukup20 = df["n_hist"] >= 20

    # ---------- skor harian ----------
    v1_asing = (df["net_rp"] >= s["asing_min_rp"]) & (df["net_pct_vol"] >= s["asing_min_pct_vol"])
    v2_asing = (df["z_asing"] >= s["asing_z_min"]) & (df["net_rp"] > 0)
    df["asing_beli"] = np.where(cukup20 & df["z_asing"].notna(), v2_asing, v1_asing)
    df["serap_panik"] = (df["chg"] <= s["panik_turun"]) & (df["net_pct_vol"] >= s["panik_net_pct_vol"])
    df["kapitulasi"] = (df["chg"] <= s["panik_turun"]) & (df["net_pct_vol"] <= -s["panik_net_pct_vol"])
    df["tutup_kuat"] = (df["pos_close"] >= s["tutup_kuat_min"]) | df["serap_panik"]
    df["belum_lari"] = df["chg"].between(s["belum_lari_min"], s["belum_lari_max"]) | df["serap_panik"]
    df["trx_besar"] = (df["trx_pctl"] >= s["trx_besar_pctl"]) | (df["trx_rel"] >= s["trx_big_fund_x"])

    # ---------- skor multi-horizon ----------
    df["asing_konsisten"] = (df["konsisten_p"] >= s["konsisten_min_hari"]) & (df["cum_net_p"] > 0)
    df["akumulator"] = (df["akum_ratio"] >= s["akumulator_net_total"]) & (df["cum_net_m"] > 0)
    df["volume_naik"] = df["vol5"] >= s["volume_naik_x"] * df["vol20"]
    df["trx_membesar"] = df["trx5"] >= s["trx_membesar_x"] * df["trx60"]
    df["kotak_akumulasi"] = df["box_valid"] & (df["box_net"] > 0) & \
        df["box_status"].isin(["di dalam box", "breakout"])

    for c in KRIT_HARIAN + KRIT_MULTI:
        df[c] = df[c].fillna(False).astype(bool)
    df["skor_harian"] = df[KRIT_HARIAN].sum(axis=1)
    df["skor_multi"] = df[KRIT_MULTI].sum(axis=1).where(cukup20, 0)
    df["skor"] = df["skor_harian"] + df["skor_multi"]

    # ---------- tanda ----------
    df["nego_cek"] = df["nego_pct"] >= s["nego_cek_broker"]
    df["nego_dominan"] = df["nego_pct"] >= s["nego_dominan"]
    df["averaging_up"] = (df["avg_asing_p"] >= df["avg_asing_m"] * (1 + s["averaging_up_pct"])) & \
                         (df["close"] <= df["avg_asing_p"] * 1.03)
    df["vs_avg_asing"] = df["close"] / df["avg_asing_m"] - 1

    # aliran pasif: breadth big cap + tanggal rebalancing manual
    big = df[df["likuid"]].copy()
    big["rk"] = big.groupby("tanggal")["mcap"].rank(ascending=False)
    big = big[big["rk"] <= s["pasif_bigcap_n"]]
    breadth = big.groupby("tanggal")["net_rp"].apply(lambda x: (x > 0).mean())
    df["breadth_bigcap"] = df["tanggal"].map(breadth).fillna(0)
    pasif = df["breadth_bigcap"] >= s["pasif_bigcap_pct"]
    rebal = _tanggal_dekat_rebalancing(df["tanggal"].unique(), s)
    df["pasif"] = pasif | df["tanggal"].isin(rebal)

    syarat_asing = df["asing_beli"] if s["wajib_asing"] else True
    df["alarm"] = df["likuid"] & syarat_asing & (df["skor"] >= s["alarm_skor_min"]) & \
        ~df["nego_dominan"] & ~df["lonjakan"]
    return df


def _tanggal_dekat_rebalancing(tanggal_unik, s):
    out = set()
    tgl = sorted(tanggal_unik)
    idx = {t: i for i, t in enumerate(tgl)}
    w = int(s["pasif_jendela_hari"])
    for r in s.get("tanggal_rebalancing", []):
        r = str(r).strip()
        if not r:
            continue
        # posisi tanggal rebalancing di kalender data (atau tanggal bursa berikutnya)
        pos = next((idx[t] for t in tgl if t >= r), None)
        if pos is None:
            continue
        for i in range(max(0, pos - w), min(len(tgl), pos + w + 1)):
            out.add(tgl[i])
    return out


def penyeimbang(row) -> list:
    """Bukti yang MELAWAN sinyal akumulasi. Ditampilkan berdampingan dengan alasan sinyal."""
    out = []
    if row.get("n_hist", 0) < 20:
        out.append(f"Riwayat baru {int(row['n_hist'])} hari: skor multi-horizon belum aktif, z-score belum ada.")
    if row.get("nego_cek"):
        out.append(f"Porsi nego {row['nego_pct']:.0%}: net asing bisa berasal dari crossing, cek broker.")
    if row.get("lonjakan"):
        out.append("Volume > 5x median: hari lonjakan, tidak dihitung flow organik.")
    if row.get("kapitulasi"):
        out.append("Pola kapitulasi: harga turun dan asing ikut jual besar.")
    if pd.notna(row.get("konsisten_5")) and row["konsisten_5"] < 0.5:
        out.append(f"Asing net beli hanya {row['konsisten_5']:.0%} dari 5 hari terakhir.")
    if pd.notna(row.get("cum_net_m")) and row["cum_net_m"] < 0:
        out.append("Net asing 60 hari masih negatif: belum ada akumulasi menengah.")
    if row.get("averaging_up"):
        out.append("Averaging up: avg asing 20H naik mendekati harga. Fase partisipasi lanjut, rawan markdown.")
    v = row.get("vs_avg_asing")
    if pd.notna(v) and v > 0.10:
        out.append(f"Harga {v:+.0%} di atas avg beli asing 60H: jauh dari value area.")
    if row.get("pasif"):
        out.append("Kemungkinan aliran pasif (rebalancing indeks / big cap dibeli asing serentak).")
    if row.get("box_status") == "breakdown":
        out.append("Harga breakdown dari kotak sideways.")
    if row.get("grup") == "Lapis dua":
        out.append("Lapis dua: cek free float & likuiditas, risiko sulit keluar.")
    out.append("Asing ≠ smart money: akumulasi institusi lokal tidak terlihat di data ini. Konfirmasi broker summary.")
    return out


def alasan(row) -> list:
    return [LABEL[c] for c in KRIT_HARIAN + KRIT_MULTI if row.get(c)]


def status_alarm(df: pd.DataFrame, tanggal: str) -> dict:
    """Bandingkan alarm hari ini vs hari bursa sebelumnya: baru / tetap / keluar."""
    tgl = sorted(df["tanggal"].unique())
    if tanggal not in tgl:
        return {}
    i = tgl.index(tanggal)
    now = set(df.loc[(df["tanggal"] == tanggal) & df["alarm"], "kode"])
    prev = set(df.loc[(df["tanggal"] == tgl[i - 1]) & df["alarm"], "kode"]) if i > 0 else set()
    st = {k: ("tetap" if k in prev else "baru") for k in now}
    st.update({k: "keluar" for k in prev - now})
    return st


def hari_alarm_beruntun(df: pd.DataFrame, tanggal: str) -> pd.Series:
    """Berapa hari bursa berturut-turut (sampai tanggal) saham masuk alarm."""
    sub = df[df["tanggal"] <= tanggal][["kode", "tanggal", "alarm"]].sort_values(["kode", "tanggal"])

    def run(x):
        a = x["alarm"].values[::-1]
        n = 0
        for v in a:
            if not v:
                break
            n += 1
        return n

    return sub.groupby("kode").apply(run, include_groups=False)


def to_date(s):
    return dt.date.fromisoformat(s)
