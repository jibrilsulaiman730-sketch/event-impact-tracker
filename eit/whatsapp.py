"""Impor pesan Saluran WhatsApp lewat salin-tempel, lalu ubah menjadi baris berita.

WhatsApp tidak menyediakan API resmi untuk membaca Saluran, dan library tidak resmi (login memakai
nomor HP) melanggar Ketentuan WhatsApp. Jadi pesan disalin dari aplikasi dan ditempel ke sini.

Format yang dikenali:
- satu pesan (teks saja): tanggal dan jam diisi manual atau dianggap sekarang
- beberapa pesan yang disalin sekaligus: "[17/12/26 09.15] Stockbit: ..." (Android)
  atau "[17/12/26, 09.15.33] Stockbit: ..." (iPhone)
- ekspor obrolan: "17/12/26, 09.15 - Nama: ..." (pesan saluran yang diteruskan ke obrolan)

python -m eit.whatsapp --saluran stockbit --file pesan.txt [--append data/berita_whatsapp.csv]
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

from .news_filter import VAGUE, sentiment
from .stockbit import NEWS_COLS, SOURCE, append_csv, find_tickers, load_codes

# kunci -> nama, tautan, jenis, catatan kredibilitas
SALURAN = {
    "bri-danareksa": ("BRI Danareksa Sekuritas", "https://whatsapp.com/channel/0029VbAjdnb60eBhwVdJxj1c",
                      "sekuritas", "Riset/rekomendasi perusahaan efek. Cek apakah sekuritas juga penjamin emisi atau "
                                   "broker aktif di saham yang direkomendasikan (konflik kepentingan)."),
    "stockbit": ("Stockbit", "https://whatsapp.com/channel/0029VaJDufYFXUuWbmbWR20f",
                 "platform", "Platform investasi; ringkasan berita biasanya menyebut sumber asli (mis. [Sumber: Reuters])."),
    "sindonews": ("SINDOnews", "https://whatsapp.com/channel/0029Va9lDjk90x30mpm5Vy14",
                  "media", "Media nasional; cocokkan dengan artikel di situsnya."),
    "saham-impian": ("Saham Impian", "https://whatsapp.com/channel/0029VaiVh2eDZ4LZdqZygG1d",
                     "komunitas", "Akun komunitas yang belum terverifikasi sebagai media atau perusahaan efek berizin. "
                                  "Perlakukan rekomendasi sebagai klaim yang perlu dicek."),
}

_TS = r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4}),?\s+(\d{1,2})[.:](\d{2})(?:[.:]\d{2})?(?:\s*([AaPp][Mm]))?"
LINE_BRACKET = re.compile(rf"^\[{_TS}\]\s*([^:\n]{{1,60}}):\s?(.*)$")
LINE_EXPORT = re.compile(rf"^{_TS}\s+-\s+([^:\n]{{1,60}}):\s?(.*)$")
URL = re.compile(r"https?://\S+")
HASHTAG_CODE = re.compile(r"[#$]([A-Z]{4})\b")
SAHAM_CODE = re.compile(r"\b(?i:saham|emiten|kode)\s+([A-Z]{4})\b")
BARE_CODE = re.compile(r"(?<![A-Za-z$#])([A-Z]{4})(?![A-Za-z])")
# Kata yang juga kode saham BEI; hanya dikenali bila ditulis $KODE, #KODE, (KODE) atau "saham KODE".
KATA_UMUM = {"AKSI", "AMAN", "ARTA", "BAIK", "BANK", "BELI", "BEST", "BOLA", "BUKA", "CITY", "CUAN", "DATA", "DAYA",
             "DIVA", "ENAK", "FAST", "GEMS", "GOOD", "KOTA", "LABA", "LAND", "LIFE", "LINK", "MAIN", "MAXI", "MEGA",
             "NICE", "SOHO", "STAR", "SURE", "TOBA", "TRUE", "WIFI", "ZONE", "JUAL", "HOLD", "SELL", "INFO", "NEWS"}
RECO = re.compile(r"\b(buy|sell|hold|accumulate|akumulasi|beli|jual|entry|take profit|TP\d?|stop ?loss|SL|"
                  r"target(?: harga)?|support|resist(?:ance)?|cuan|to the moon|terbang|ARA|haka|swing|"
                  r"trading buy|spec(?:ulative)? buy|rekomendasi|rekom)\b", re.I)
HYPE = re.compile(r"(🚀|💎|🔥|💰|\bpasti (?:naik|cuan|ara)\b|\bjangan sampai ketinggalan\b|\bmumpung murah\b|"
                  r"\bsegera\b|\bbandar\b|\bgorengan\b|\bmultibagger\b|\bcuan besar\b)", re.I)


def _ts(d, m, y, hh, mm, ampm) -> pd.Timestamp | None:
    y = int(y) + (2000 if len(y) == 2 else 0)
    h = int(hh)
    if ampm:
        h = h % 12 + (12 if ampm.lower() == "pm" else 0)
    try:
        return pd.Timestamp(year=y, month=int(m), day=int(d), hour=h, minute=int(mm))
    except ValueError:
        return None


def pisah_pesan(teks: str, waktu: pd.Timestamp | None = None, pengirim: str = "") -> list[dict]:
    """Pecah teks tempelan menjadi pesan. Baris tanpa cap waktu digabung ke pesan sebelumnya."""
    teks = teks.replace("\r\n", "\n").replace("\u200e", "").replace("\u202f", " ").strip()
    msgs: list[dict] = []
    for line in teks.split("\n"):
        m = LINE_BRACKET.match(line) or LINE_EXPORT.match(line)
        if m:
            g = m.groups()
            msgs.append({"waktu": _ts(*g[:6]), "pengirim": g[6].strip(), "teks": g[7]})
        elif msgs:
            msgs[-1]["teks"] += "\n" + line
        else:
            msgs.append({"waktu": waktu, "pengirim": pengirim, "teks": line})
    for x in msgs:
        x["teks"] = x["teks"].strip()
        if x["waktu"] is None:
            x["waktu"] = waktu
    return [x for x in msgs if x["teks"] and x["teks"] not in {"<Media omitted>", "<Media tidak disertakan>"}]


def kode_saham(teks: str, codes: set[str]) -> list[str]:
    found = find_tickers(teks, codes)
    extra = [k for k in HASHTAG_CODE.findall(teks) + SAHAM_CODE.findall(teks) if k in codes]
    bare = [k for k in BARE_CODE.findall(teks) if k in codes and k not in KATA_UMUM]
    return list(dict.fromkeys(found + extra + bare))


def _judul(teks: str) -> str:
    for line in teks.splitlines():
        line = re.sub(r"^[\W_]+", "", line).strip("*_~ ")
        if len(line) > 3:
            return line[:200]
    return teks[:200]


def urai(teks: str, saluran: str, waktu: pd.Timestamp | None = None, codes: set[str] | None = None) -> pd.DataFrame:
    """Uraikan tempelan pesan dari satu saluran menjadi tabel analisis."""
    nama, url, jenis, _ = SALURAN.get(saluran, (saluran, "", "lainnya", ""))
    codes = codes if codes is not None else load_codes()
    waktu = waktu or pd.Timestamp.now(tz="Asia/Jakarta").tz_localize(None).floor("min")
    rows = []
    for i, m in enumerate(pisah_pesan(teks, waktu, nama)):
        t = m["teks"]
        reko = sorted({x.group(0).lower() for x in RECO.finditer(t)})
        hype = sorted({x.group(0).lower() for x in HYPE.finditer(t)})
        samar = sorted({x.group(0).lower() for x in VAGUE.finditer(t)})
        src = SOURCE.search(t)
        tanda = []
        if reko:
            tanda.append("rekomendasi/ajakan transaksi")
        if hype:
            tanda.append("bahasa promosi")
        if samar:
            tanda.append("klaim samar")
        if jenis in {"komunitas", "lainnya"} and reko:
            tanda.append("rekomendasi dari akun tak terverifikasi")
        ts = m["waktu"]
        rows.append({
            "id": f"WA-{saluran}-{ts:%Y%m%d%H%M}-{i}", "saluran": nama, "jenis_saluran": jenis,
            "pengirim": m["pengirim"], "tanggal": ts.date().isoformat(), "jam": ts.strftime("%H:%M"),
            "judul": _judul(t), "teks": t, "kode": ";".join(kode_saham(t, codes)), "sentimen": sentiment(t),
            "sumber_asli": src.group(1).strip() if src else "", "tautan": ";".join(URL.findall(t)),
            "rekomendasi": ", ".join(reko), "promosi": ", ".join(hype), "klaim_samar": ", ".join(samar),
            "tanda": "; ".join(tanda), "url_saluran": url,
        })
    return pd.DataFrame(rows)


def ke_berita(df: pd.DataFrame) -> pd.DataFrame:
    """Format data/berita*.csv (dibaca run_all.py untuk filter berita): satu baris per kode saham."""
    out = []
    for r in df.itertuples():
        url = r.tautan.split(";")[0] if r.tautan else r.url_saluran
        for k in (r.kode.split(";") if r.kode else [""]):
            out.append({"id": r.id + (f"-{k}" if k else ""), "kode": k, "tanggal": r.tanggal, "jam": r.jam,
                        "judul": f"[{r.saluran}] {r.judul}", "sentimen": r.sentimen,
                        "sumber_jenis": "media sosial", "url": url})
    return pd.DataFrame(out, columns=NEWS_COLS)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Impor pesan Saluran WhatsApp (salin-tempel)")
    ap.add_argument("--saluran", required=True, help="kunci saluran: " + ", ".join(SALURAN))
    ap.add_argument("--file", help="berkas teks berisi tempelan pesan (bawaan: stdin)")
    ap.add_argument("--waktu", help="waktu pesan bila tidak ada cap waktu, mis. '2026-12-17 09:15'")
    ap.add_argument("--append", metavar="CSV", help="tambahkan ke CSV berita, mis. data/berita_whatsapp.csv")
    args = ap.parse_args(argv)
    teks = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    df = urai(teks, args.saluran, pd.Timestamp(args.waktu) if args.waktu else None)
    if df.empty:
        print("Tidak ada pesan.", file=sys.stderr)
        return 1
    with pd.option_context("display.width", 200, "display.max_colwidth", 60):
        print(df[["tanggal", "jam", "kode", "sentimen", "tanda", "judul"]].to_string(index=False))
    if args.append:
        print(f"{append_csv(ke_berita(df), args.append)} baris ditambahkan ke {args.append}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
