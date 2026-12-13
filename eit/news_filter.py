"""Filter berita: skor red flag 0-100 dari empat sisi (masing-masing 0-25).

1. Sumber dan konfirmasi  — ada keterbukaan resmi? klaim samar? media arus utama?
2. Waktu terbit           — harga sudah bergerak abnormal sebelum berita? terbit setelah bursa tutup?
3. Siapa yang untung      — free float kecil? saham tidak likuid? (broker dan orang dalam: isi manual)
4. Kewajaran fundamental  — nilai disebut pasti? kabar baik di tengah masalah keuangan (pengalihan isu)?

Skor adalah peringatan berbasis pola, bukan bukti niat atau tuduhan, dan bukan rekomendasi.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

import numpy as np
import pandas as pd

from .event_study import Config, run_event, wname

MAINSTREAM = {
    "kontan.co.id", "cnbcindonesia.com", "bisnis.com", "kompas.com", "tempo.co", "liputan6.com", "idxchannel.com",
    "investor.id", "detik.com", "katadata.co.id", "cnnindonesia.com", "antaranews.com", "republika.co.id",
    "suara.com", "kumparan.com", "okezone.com", "tribunnews.com", "mediaindonesia.com", "beritasatu.com",
    "idnfinancials.com", "emitennews.com", "stockwatch.id", "investing.com", "reuters.com", "bloomberg.com",
    "hukumonline.com", "sindonews.com", "topbusiness.id",
}
OFFICIAL = {"idx.co.id", "ojk.go.id", "ksei.co.id"}
SOCIAL = {"x.com", "twitter.com", "t.me", "telegram.me", "instagram.com", "facebook.com", "tiktok.com", "youtube.com",
          "stockbit.com", "whatsapp.com"}
VAGUE = re.compile(r"\b(dikabarkan|kabarnya|isu(nya)?|rumor|berpotensi|sumber dekat|disebut-sebut|diduga|bakal|"
                   r"santer|beredar|digadang|akan segera|siap-siap|incar|lirik)\b", re.I)
AMOUNT = re.compile(r"(rp\s?[\d.,]+|\d[\d.,]*\s?(miliar|triliun|juta|persen|%)|us\$\s?[\d.,]+)", re.I)
POSITIVE = re.compile(r"\b(naik|melonjak|tumbuh|laba|kontrak baru|ekspansi|investor|buyback|dividen|akuisisi|"
                      r"dicabut|dibuka kembali|kerja sama|kemitraan|rekor|meroket|tembus|right issue|rights issue|"
                      r"private placement|strategis|positif|pulih)\b", re.I)
NEGATIVE = re.compile(r"\b(gagal|sanksi|gugat|gugatan|pkpu|pailit|suspensi|turun|anjlok|phk|denda|peringatan|"
                      r"tunda|menolak|tolak|rugi|kerusakan|pencemaran|default|mogok|mundur)\b", re.I)
DISTRESS_CATS = {"Keuangan", "Hukum & Litigasi"}


def domain(url: str) -> str:
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        return ""
    host = host.lower().removeprefix("www.")
    parts = host.split(".")
    for n in (3, 2):
        cand = ".".join(parts[-n:])
        if cand in MAINSTREAM | OFFICIAL | SOCIAL:
            return cand
    return host


def source_type(row: pd.Series) -> str:
    d = domain(str(row.get("url", "")))
    sj = str(row.get("sumber_jenis", "")).lower()
    if d in OFFICIAL or sj in {"resmi", "idx"} or "keterbukaan informasi" in str(row.get("judul", "")).lower():
        return "IDX"
    if d in SOCIAL or sj in {"media sosial", "rumor"}:
        return "Media sosial"
    return "Media"


def sentiment(text: str) -> str:
    p, n = len(POSITIVE.findall(text)), len(NEGATIVE.findall(text))
    return "positif" if p > n else "negatif" if n > p else "netral"


def _item(status: str, teks: str) -> dict:
    return {"status": status, "teks": teks}


def score_one(news: pd.Series, frame: pd.DataFrame | None, float_info: dict, distress: pd.DataFrame,
              cfg: Config) -> dict:
    judul = str(news.get("judul", ""))
    kode = str(news.get("kode", "")).upper()
    tanggal = pd.Timestamp(news["tanggal"])
    jam = str(news.get("jam", "") or "").strip()
    stype = source_type(news)
    dom = domain(str(news.get("url", "")))
    sent = news.get("sentimen") or sentiment(judul)

    # 1. Sumber dan konfirmasi
    p1, f1 = 0, []
    if stype == "IDX":
        f1.append(_item("AMAN", "Bersumber dari keterbukaan informasi resmi"))
    else:
        p1 += 10
        f1.append(_item("FLAG", "Tidak ada keterbukaan informasi resmi yang dirujuk"))
    vague = sorted({m.group(0).lower() for m in VAGUE.finditer(judul)})
    if vague:
        p1 += 10
        f1.append(_item("FLAG", "Klaim samar: " + ", ".join(f'"{v}"' for v in vague)))
    if stype == "Media sosial":
        p1 += 5
        f1.append(_item("FLAG", "Beredar di media sosial atau grup investor"))
    elif stype == "Media" and dom in MAINSTREAM:
        f1.append(_item("AMAN", f"Dimuat media arus utama ({dom})"))
    elif stype == "Media":
        p1 += 5
        f1.append(_item("FLAG", f"Portal kecil atau tidak dikenal ({dom or 'tanpa tautan'})"))

    # 2. Waktu terbit
    p2, f2, ar_path, car05, car05_sig, pre, pre_t, t0 = 0, [], [], None, None, None, None, ""
    if frame is not None:
        r = run_event(frame, pd.Series({"id": str(news["id"]), "tanggal": tanggal, "jam": jam}),
                      Config(est_start=cfg.est_start, est_end=cfg.est_end, window=(-5, 5),
                             car_windows=((-5, -1), (0, 5), (-1, 1))), [])
        t0 = r.t0.date().isoformat() if r.t0 is not None else ""
        if r.status == "ok" and r.path is not None:
            ar_path = [{"t": int(p.rel_day), "ar": None if pd.isna(p.ar) else round(float(p.ar) * 100, 2)}
                       for p in r.path.itertuples() if -5 <= p.rel_day <= 2]
            c = r.cars.get(wname((-5, -1)))
            if c:
                pre, pre_t = c["car"], c["t"]
                same_dir = (sent == "positif" and pre > 0) or (sent == "negatif" and pre < 0) or sent == "netral"
                pct = f"{pre * 100:+.1f}%".replace(".", ",")
                if abs(pre_t) >= 2 and same_dir:
                    p2 += 15
                    f2.append(_item("FLAG", f"CAR t-5 s.d. t-1 sudah {pct} sebelum berita (t = {pre_t:.2f})"))
                elif abs(pre_t) >= 1.5 and same_dir:
                    p2 += 8
                    f2.append(_item("FLAG", f"Harga mulai bergerak sebelum berita: CAR t-5 s.d. t-1 {pct}"))
                else:
                    f2.append(_item("AMAN", f"Tidak ada gerakan abnormal sebelum berita (CAR t-5 s.d. t-1 {pct})"))
            c5 = r.cars.get(wname((0, 5)))
            if c5 and c5["lengkap"]:
                car05, car05_sig = c5["car"], c5["signifikan"]
        else:
            f2.append(_item("ISI", f"Reaksi harga tidak bisa diuji: {r.bacaan or r.status}"))
    else:
        f2.append(_item("ISI", "Tidak ada data harga untuk emiten ini"))
    if jam:
        if jam >= cfg.close_time or jam < "09:00":
            p2 += 10
            f2.append(_item("FLAG", f"Terbit di luar jam bursa ({jam} WIB)"))
        else:
            f2.append(_item("AMAN", f"Terbit saat jam bursa ({jam} WIB)"))
    else:
        f2.append(_item("ISI", "Jam terbit belum diketahui: tambahkan manual"))

    # 3. Siapa yang untung
    p3, f3 = 0, []
    fi = float_info.get(kode, {})
    ff = fi.get("free_float")
    if ff is not None and ff == ff:
        pct = f"{ff * 100:.0f}%"
        if ff < 0.15:
            p3 += 12
            f3.append(_item("FLAG", f"Free float hanya {pct}"))
        elif ff < 0.30:
            p3 += 6
            f3.append(_item("FLAG", f"Free float terbatas ({pct})"))
        else:
            f3.append(_item("AMAN", f"Free float {pct}"))
    else:
        f3.append(_item("ISI", "Free float tidak tersedia"))
    val = fi.get("nilai_median")
    if val is not None and val == val:
        if val < 1e9:
            p3 += 7
            f3.append(_item("FLAG", f"Saham kurang likuid: median transaksi Rp{val / 1e6:,.0f} juta/hari".replace(",", ".")))
        else:
            f3.append(_item("AMAN", f"Likuid: median transaksi Rp{val / 1e9:,.1f} miliar/hari".replace(".", ",")))
    f3.append(_item("ISI", "Konsentrasi broker: tambahkan manual"))
    f3.append(_item("ISI", "Transaksi orang dalam: tambahkan manual"))

    # 4. Kewajaran fundamental
    p4, f4 = 0, []
    if sent == "positif":
        if AMOUNT.search(judul):
            f4.append(_item("AMAN", "Nilai atau besaran disebut secara pasti"))
        else:
            p4 += 12
            f4.append(_item("FLAG", "Nilai atau besaran tidak disebut secara pasti"))
        d = distress[(distress["kode"] == kode) & (distress["tanggal"] <= tanggal)
                     & (distress["tanggal"] >= tanggal - pd.Timedelta(days=120))]
        if len(d):
            p4 += 13
            f4.append(_item("FLAG", f"Kabar baik di tengah masalah: {d.iloc[-1]['judul']}"))
        else:
            f4.append(_item("AMAN", "Tidak ada masalah keuangan atau hukum tercatat 120 hari terakhir"))
    else:
        f4.append(_item("AMAN", "Bukan klaim kabar baik; kewajaran fundamental tidak relevan"))

    total = min(100, p1 + p2 + p3 + p4)
    pengalihan = any("Kabar baik di tengah masalah" in x["teks"] for x in f4)
    if total < 30:
        label = "Informasi murni"
    elif sent == "positif" and p1 >= 15 and p2 >= 8:
        label = "Promosi / penggiringan"
    elif pengalihan:
        label = "Pengalihan isu"
    elif p1 >= 20:
        label = "Rumor"
    else:
        label = "Perlu dicek"

    flagged = [x["teks"] for x in f1 + f2 + f3 + f4 if x["status"] == "FLAG"]
    ringkasan = ("Tidak ada pola red flag yang menonjol." if not flagged
                 else "Pola yang ditemukan: " + "; ".join(flagged[:3]).rstrip(".") + ".")
    langkah = []
    if stype != "IDX":
        langkah.append("Tunggu konfirmasi lewat keterbukaan informasi IDX atau jawaban emiten atas pertanyaan bursa.")
    if p3 >= 6 or label == "Promosi / penggiringan":
        langkah.append("Pantau laporan kepemilikan ≥5% dan transaksi direksi 5 hari bursa ke depan.")
    if car05 is None:
        langkah.append("Bandingkan skor ini dengan CAR [0, +5] setelah datanya tersedia.")
    else:
        langkah.append("Cocokkan skor dengan reaksi harga setelah berita (CAR [0, +5]) di riwayat.")

    terbukti = None
    if car05 is not None and label in {"Promosi / penggiringan", "Pengalihan isu", "Rumor"}:
        terbukti = bool(car05 < 0)
    return {
        "id": str(news["id"]), "tanggal": tanggal.date().isoformat(), "jam": jam, "kode": kode, "judul": judul,
        "sumber": stype, "domain": dom, "url": str(news.get("url", "")), "sentimen": sent, "t0": t0,
        "skor": total, "skor_sumber": p1, "skor_waktu": p2, "skor_untung": p3, "skor_fundamental": p4,
        "label": label, "ringkasan": ringkasan,
        "flags_sumber": json.dumps(f1, ensure_ascii=False), "flags_waktu": json.dumps(f2, ensure_ascii=False),
        "flags_untung": json.dumps(f3, ensure_ascii=False), "flags_fundamental": json.dumps(f4, ensure_ascii=False),
        "langkah": json.dumps(langkah, ensure_ascii=False), "ar_path": json.dumps(ar_path),
        "car_pre": None if pre is None else round(pre * 100, 2), "car_0_5": None if car05 is None else round(car05 * 100, 2),
        "car_0_5_sig": car05_sig, "red_flag_terbukti": terbukti,
        "free_float": None if ff is None or ff != ff else round(ff * 100, 1),
    }


def fetch_float_info(codes: list[str]) -> dict:
    import yfinance as yf

    out = {}
    for k in codes:
        try:
            info = yf.Ticker(f"{k}.JK").info
            fs, so = info.get("floatShares"), info.get("sharesOutstanding")
            out[k] = {"free_float": fs / so if fs and so else np.nan}
        except Exception:  # noqa: BLE001
            out[k] = {"free_float": np.nan}
    return out


def score_all(news: pd.DataFrame, frames: dict, float_info: dict, distress: pd.DataFrame,
              cfg: Config | None = None) -> pd.DataFrame:
    cfg = cfg or Config()
    d = distress.copy()
    d["tanggal"] = pd.to_datetime(d["tanggal"])
    rows = [score_one(n, frames.get(str(n["kode"]).upper()), float_info, d, cfg) for _, n in news.iterrows()]
    return pd.DataFrame(rows).sort_values(["tanggal", "skor"], ascending=[False, False])
