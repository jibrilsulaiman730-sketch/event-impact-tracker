"""Penelusuran rumor emiten: siapa yang pertama memberitakan, adakah narasumbernya, apakah media
hanya saling kutip, bagaimana kepemilikan dan volume bergerak, dan siapa yang diuntungkan.

Sumber dan cara aksesnya (lihat SUMBER):
- teks   : artikel diunduh dan dianalisis (narasumber, kutipan, bantahan)
- judul  : hanya judul, media dan waktu terbit lewat Google News (paywall atau blokir anti-bot)
- manual : isi sendiri lewat CSV (keterbukaan informasi BEI, UMA, SIPP pengadilan niaga)

Alat bantu analisis berbasis pola, bukan bukti niat atau tuduhan, dan bukan rekomendasi.

python -m eit.penelusuran --kode DGIK --nama "Nusa Konstruksi" --kata Tokyu --tanggal 2026-11-04 \\
    [--url URL ...] [--keterbukaan data/keterbukaan_DGIK.csv] [--out laporan/rumor_DGIK.md]
"""
from __future__ import annotations

import argparse
import email.utils
import html as htmllib
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
WIB = "Asia/Jakarta"

# domain -> (nama, akses, jenis)
SUMBER = {
    "emitennews.com": ("EmitenNews", "teks", "media pasar modal"),
    "stockwatch.id": ("Stockwatch", "judul", "media pasar modal"),
    "iqplus.info": ("IQPlus", "teks", "media pasar modal"),
    "pefindo.com": ("Pefindo", "judul", "pemeringkat"),
    "fitchratings.com": ("Fitch Ratings", "judul", "pemeringkat"),
    "pn-jakartapusat.go.id": ("SIPP PN Jakarta Pusat (Niaga)", "manual", "pengadilan"),
    "pn-surabaya.go.id": ("SIPP PN Surabaya (Niaga)", "manual", "pengadilan"),
    "pn-semarang.go.id": ("SIPP PN Semarang (Niaga)", "manual", "pengadilan"),
    "pn-medan.go.id": ("SIPP PN Medan (Niaga)", "manual", "pengadilan"),
    "pn-makassar.go.id": ("SIPP PN Makassar (Niaga)", "manual", "pengadilan"),
    "idx.co.id": ("BEI (keterbukaan informasi, UMA)", "manual", "resmi"),
    "bloomberg.com": ("Bloomberg", "judul", "media internasional"),
    "reuters.com": ("Reuters", "judul", "media internasional"),
    "dealstreetasia.com": ("DealStreetAsia", "judul", "media internasional"),
    "bisnis.com": ("Bisnis.com", "judul", "media nasional"),
    "bloombergtechnoz.com": ("Bloomberg Technoz", "teks", "media nasional"),
    "kontan.co.id": ("Kontan", "teks", "media nasional"),
    "insight.kontan.co.id": ("Kontan Insight", "teks", "media nasional"),
}
ORIGINAL_MEDIA = {"Reuters", "Bloomberg", "DealStreetAsia", "Nikkei", "The Edge", "Financial Times", "Kontan",
                  "Bisnis", "Bisnis.com", "CNBC Indonesia", "Investor Daily", "Investor.id", "Stockwatch", "EmitenNews",
                  "Bloomberg Technoz", "IDX Channel", "Detik", "Kompas", "Tempo", "Katadata", "IQPlus"}

# --- pola teks ------------------------------------------------------------------------------
CITE = re.compile(r"\b(?:mengutip|dikutip dari|seperti dikutip|melansir|dilansir(?: dari)?|sebagaimana dilansir|"
                  r"seperti diberitakan|sebagaimana diberitakan|berdasarkan laporan|menurut laporan|dalam laporan|"
                  r"seperti dilaporkan)\s+(?:oleh\s+)?(?:situs\s+|laman\s+|media\s+|kantor berita\s+)?"
                  r"([A-Z][\w.&\-]*(?:\s+[A-Z][\w.&\-]*){0,3})")
CITE_VERB = re.compile(r"\b(Reuters|Bloomberg|DealStreetAsia|Nikkei|Kontan|Bisnis(?:\.com)?|CNBC Indonesia|"
                       r"Investor Daily|Stockwatch)\s+(?:melaporkan|memberitakan|mewartakan|menulis|menyebut)")
SPEECH = r"(?:ujar|kata|ungkap|jelas|tutur|terang|sebut|papar|tegas|imbuh|tambah|katanya|ujarnya|ungkapnya|jelasnya)"
NAMED = re.compile(rf"[\"”]\s*,?\s*{SPEECH}\s+([A-Z][a-z]+(?:\s+[A-Z][a-z.]+){{0,3}})"
                   rf"|\b(?:menurut|kata|ujar)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z.]+){{1,3}})")
ROLE = re.compile(r"\b(Direktur(?: Utama)?|Presiden Direktur|Komisaris|Sekretaris Perusahaan|Corporate Secretary|"
                  r"Kepala|Ketua|Menteri|Analis|Head of|CEO|CFO|Juru Bicara)\b")
ANON = re.compile(r"\b(sumber (?:yang )?(?:dekat|mengetahui|enggan disebut|tidak mau disebut|internal)|"
                  r"orang yang mengetahui|pihak yang mengetahui|narasumber yang enggan|sumber anonim|"
                  r"people familiar|according to (?:people|sources)|sources said|kabarnya|dikabarkan|"
                  r"santer terdengar|beredar kabar|rumor(?:nya)?)\b", re.I)
OFFICIAL_DOC = re.compile(r"\b(keterbukaan informasi|laporan (?:kepada|ke) (?:BEI|OJK|Bursa)|prospektus|"
                          r"surat (?:kepada|ke) (?:BEI|OJK)|Rapat Umum Pemegang Saham|RUPS(?:LB)?|"
                          r"laporan kepemilikan|penjelasan atas (?:pertanyaan|pemberitaan)|public expose|"
                          r"paparan publik|siaran pers|press release)\b", re.I)
DENY_HARD = re.compile(r"\b(tidak benar|membantah|bantahan|hoaks|hoax|tidak pernah (?:ada|melakukan|menerima)|"
                       r"tidak ada rencana)\b", re.I)
DENY_SOFT = re.compile(r"\b(tidak (?:terdapat|ada) informasi(?: atau fakta)? material(?: yang belum diungkapkan)?|"
                       r"belum ada kesepakatan|belum (?:final|mencapai kesepakatan|ada keputusan|diputuskan)|"
                       r"masih (?:dalam tahap|dikaji|dijajaki|tahap penjajakan|pembicaraan|negosiasi|dalam kajian)|"
                       r"sedang (?:dikaji|dijajaki|dalam pembahasan)|tidak dapat berkomentar|no comment|"
                       r"akan (?:disampaikan|diumumkan) sesuai (?:ketentuan|peraturan)|menghormati proses|"
                       r"tidak mengetahui|di luar pengetahuan)\b", re.I)
OWN_UP = re.compile(r"\b(borong|tambah(?:kan)? (?:kepemilikan|porsi)|serap|beli \d|membeli|akuisisi|caplok|"
                    r"kuasai|masuk|genggam|ambil alih)\b", re.I)
OWN_DOWN = re.compile(r"\b(lepas|jual|melepas|menjual|divestasi|kurangi|lego|obral|alihkan|pengalihan)\b", re.I)
DEAL_PRICE = re.compile(r"(?:harga|seharga|senilai)\s+(?:pelaksanaan\s+|transaksi\s+)?Rp\s?([\d.]+(?:,\d+)?)\s*(?:per|/)\s*saham", re.I)
CORP_ACTION = re.compile(r"\b(right issue|rights issue|HMETD|private placement|PMTHMETD|waran|warrant|"
                         r"tender offer|penawaran tender|go private|backdoor listing|obligasi konversi|"
                         r"stock split|buyback)\b", re.I)


# --- pengambilan ---------------------------------------------------------------------------
def _get(url: str, timeout: float = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "id,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return r.read().decode("utf-8", errors="replace")


def domain(url: str) -> str:
    host = (urllib.parse.urlparse(url).hostname or "").lower().removeprefix("www.")
    for n in (3, 2):
        cand = ".".join(host.split(".")[-n:])
        if cand in SUMBER:
            return cand
    return host


def info_sumber(url_or_domain: str) -> tuple[str, str, str]:
    d = domain(url_or_domain) if "/" in url_or_domain else url_or_domain.removeprefix("www.")
    if d.startswith("sipp."):
        d = d.removeprefix("sipp.")
    if d.endswith("kontan.co.id") and d != "insight.kontan.co.id":
        d = "kontan.co.id"
    if d.endswith("bisnis.com"):
        d = "bisnis.com"
    return SUMBER.get(d, (d, "judul", "lainnya"))


def parse_rss(xml: str) -> pd.DataFrame:
    """Item RSS Google News -> DataFrame. Jam 00:00/07:00/08:00/17:00 UTC tepat dianggap hanya tanggal
    (Google memakai jam itu bila media tidak mencantumkan jam terbit)."""
    rows = []
    for it in re.findall(r"<item>(.*?)</item>", xml, re.S):
        def tag(name):
            m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", it, re.S)
            return htmllib.unescape(m.group(1)).strip() if m else ""
        src = re.search(r'<source url="([^"]+)">(.*?)</source>', it, re.S)
        when = email.utils.parsedate_to_datetime(tag("pubDate")) if tag("pubDate") else None
        if when is None:
            continue
        ts = pd.Timestamp(when).tz_convert("UTC")
        media = htmllib.unescape(src.group(2)).strip() if src else ""
        judul = tag("title")
        if media and judul.endswith(f" - {media}"):
            judul = judul[: -len(media) - 3]
        presisi = "tanggal" if (ts.minute == 0 and ts.second == 0 and ts.hour in (0, 7, 8, 16, 17)) else "jam"
        rows.append({"terbit": ts.tz_convert(WIB).tz_localize(None), "presisi": presisi, "media": media,
                     "domain": domain(src.group(1)) if src else "", "judul": judul, "tautan": tag("link")})
    df = pd.DataFrame(rows, columns=["terbit", "presisi", "media", "domain", "judul", "tautan"])
    return df.sort_values("terbit").reset_index(drop=True)


def google_news(query: str) -> pd.DataFrame:
    q = urllib.parse.quote(query)
    return parse_rss(_get(f"https://news.google.com/rss/search?q={q}&hl=id&gl=ID&ceid=ID:id"))


def slug(text: str, persen: str = "", desimal: str = "-") -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"(\d)[.,](\d)", rf"\1{desimal}\2", t).replace("%", f" {persen} ")
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def _slugs(judul: str) -> list[str]:
    return list(dict.fromkeys(slug(judul, p, d) for p in ("", "persen") for d in ("-", "")))


def tebak_url(media_domain: str, judul: str) -> list[str]:
    """Tautan kandidat dari judul untuk situs yang memakai slug judul (EmitenNews, Kontan).
    Kandidat yang salah biasanya 404 atau halaman depan; ambil_artikel menolaknya lewat cocok_judul."""
    base = {"emitennews.com": "https://emitennews.com/news/", "kontan.co.id": "https://investasi.kontan.co.id/news/",
            "insight.kontan.co.id": "https://insight.kontan.co.id/news/"}.get(media_domain)
    return [base + s for s in _slugs(judul)] if base else []


def cocok_judul(a: str, b: str, ambang: float = 0.6) -> bool:
    ta, tb = set(slug(a).split("-")), set(slug(b).split("-"))
    return bool(ta and tb) and len(ta & tb) / min(len(ta), len(tb)) >= ambang


@dataclass
class Artikel:
    url: str
    judul: str = ""
    terbit: pd.Timestamp | None = None
    penulis: str = ""
    teks: str = ""
    galat: str = ""


def parse_artikel(page: str, url: str = "") -> Artikel:
    a = Artikel(url=url)
    for blk in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(blk.strip())
        except ValueError:
            continue
        for d in data if isinstance(data, list) else data.get("@graph", [data]):
            if not isinstance(d, dict) or "Article" not in str(d.get("@type", "")):
                continue
            a.judul = a.judul or str(d.get("headline", ""))
            if d.get("datePublished") and a.terbit is None:
                ts = pd.Timestamp(d["datePublished"])
                a.terbit = (ts.tz_convert(WIB).tz_localize(None) if ts.tzinfo else ts)
            au = d.get("author")
            if au and not a.penulis:
                au = au[0] if isinstance(au, list) else au
                a.penulis = au.get("name", "") if isinstance(au, dict) else str(au)
            a.teks = a.teks or htmllib.unescape(str(d.get("articleBody", "")))
    if not a.judul:
        m = re.search(r'<meta property="og:title" content="([^"]*)"', page) or re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
        a.judul = htmllib.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip() if m else ""
    if a.terbit is None:
        m = re.search(r'<meta[^>]+(?:article:published_time|pubdate|publishdate)"?\s+content="([^"]+)"', page, re.I)
        if m:
            ts = pd.Timestamp(m.group(1))
            a.terbit = ts.tz_convert(WIB).tz_localize(None) if ts.tzinfo else ts
    if len(a.teks) < 200:
        body = re.sub(r"<(script|style|figure|aside)[^>]*>.*?</\1>", " ", page, flags=re.S | re.I)
        paras = [re.sub(r"<[^>]+>", "", p) for p in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S | re.I)]
        paras = [htmllib.unescape(p).strip() for p in paras if len(p.strip()) > 40]
        a.teks = "\n".join(paras)
    a.teks = re.sub(r"[ \t]+", " ", a.teks).strip()
    return a


def ambil_artikel(url: str) -> Artikel:
    try:
        a = parse_artikel(_get(url), url)
        if not a.teks:
            a.galat = "teks kosong"
        return a
    except Exception as e:  # noqa: BLE001
        return Artikel(url=url, galat=str(e)[:120])


# --- analisis teks -------------------------------------------------------------------------
def analisis_teks(teks: str) -> dict:
    """Narasumber bernama, anonim, dokumen resmi, kutipan media lain, dan bantahan dalam satu artikel."""
    kutip = sorted({m.group(1).strip(" .,") for m in CITE.finditer(teks)} | set(CITE_VERB.findall(teks)))
    kutip = [k for k in kutip if len(k) > 2 and k.lower() not in {"data", "dia", "ia"}]
    named = sorted({(m.group(1) or m.group(2)).strip() for m in NAMED.finditer(teks)})
    roles = sorted(set(ROLE.findall(teks)))
    anon = sorted({m.group(0).lower() for m in ANON.finditer(teks)})
    resmi = sorted({m.group(0).lower() for m in OFFICIAL_DOC.finditer(teks)})
    keras = sorted({m.group(0).lower() for m in DENY_HARD.finditer(teks)})
    lunak = sorted({m.group(0).lower() for m in DENY_SOFT.finditer(teks)})
    if named or (roles and re.search(SPEECH, teks)):
        dasar = "narasumber bernama"
    elif resmi:
        dasar = "dokumen resmi"
    elif anon:
        dasar = "sumber anonim"
    elif kutip:
        dasar = "hanya mengutip media lain"
    else:
        dasar = "tidak jelas"
    return {"dasar": dasar, "narasumber": named, "jabatan": roles, "anonim": anon, "dokumen_resmi": resmi,
            "mengutip": kutip, "bantahan_tegas": keras, "bantahan_lunak": lunak,
            "aksi_korporasi": sorted({m.group(0).lower() for m in CORP_ACTION.finditer(teks)}),
            "harga_transaksi": sorted({_num(m.group(1)) for m in DEAL_PRICE.finditer(teks)})}


def _num(x: str) -> float:
    return float(x.replace(".", "").replace(",", "."))


def baca_bantahan(analisis: list[dict]) -> dict:
    """Bantahan bukan akhir cerita: 'tidak ada informasi material' atau 'belum final' berarti isu tetap terbuka."""
    keras = sorted({x for a in analisis for x in a["bantahan_tegas"]})
    lunak = sorted({x for a in analisis for x in a["bantahan_lunak"]})
    if lunak:
        status = "TERBUKA: bantahan lunak"
        teks = ("Jawaban seperti " + ", ".join(f'"{x}"' for x in lunak[:3]) + " tidak menyangkal isu; sering berarti "
                "negosiasi belum final. Pantau keterbukaan informasi, RUPS, laporan kepemilikan, dan permintaan "
                "penjelasan BEI berikutnya.")
    elif keras:
        status = "DIBANTAH tegas (tetap pantau)"
        teks = ("Ada bantahan tegas (" + ", ".join(keras[:3]) + "). Catat tanggal dan pihak yang membantah; bila aksi "
                "korporasi muncul kemudian, bantahan ini menjadi temuan penting.")
    else:
        status = "Belum ada bantahan"
        teks = "Belum ada tanggapan emiten di teks yang terbaca. Cek penjelasan atas pertanyaan BEI secara manual."
    return {"status": status, "teks": teks, "tegas": keras, "lunak": lunak}


# --- linimasa dan pola saling kutip --------------------------------------------------------
def linimasa(news: pd.DataFrame, mulai: pd.Timestamp | None = None) -> dict:
    """Siapa yang pertama, dan apakah pemberitaan serentak (rilis/keterbukaan) atau berantai (saling kutip)."""
    d = news if mulai is None else news[news["terbit"] >= mulai - pd.Timedelta(days=60)]
    if d.empty:
        return {"pertama": None, "hari_pertama": [], "pola": "tidak ada pemberitaan", "per_hari": pd.DataFrame()}
    first_day = d["terbit"].dt.normalize().min()
    day1 = d[d["terbit"].dt.normalize() == first_day]
    timed = day1[day1["presisi"] == "jam"]
    pertama = (timed.iloc[0] if len(timed) else day1.iloc[0]).to_dict()
    pertama["pasti"] = len(day1) == 1 or (len(timed) > 0 and (timed["terbit"].iloc[0] < day1["terbit"].min()
                                                                or len(day1[day1["presisi"] == "tanggal"]) == 0))
    per_hari = d.groupby(d["terbit"].dt.normalize()).agg(jumlah=("media", "size"),
                                                         media=("media", lambda s: ", ".join(dict.fromkeys(s))))
    n1 = day1["media"].nunique()
    if n1 >= 3:
        pola = (f"Serentak: {n1} media memberitakan pada hari pertama ({first_day.date()}). Biasanya berasal dari "
                "keterbukaan informasi, rilis, atau paparan yang sama, bukan saling kutip.")
    elif len(per_hari) > 1:
        pola = (f"Berantai: hari pertama hanya {n1} media, lalu menyebar ke "
                f"{d['media'].nunique() - n1} media lain di hari berikutnya. Periksa apakah media berikutnya punya "
                "narasumber sendiri atau hanya mengutip.")
    else:
        pola = f"Hanya {n1} media."
    return {"pertama": pertama, "hari_pertama": sorted(day1["media"].unique()), "pola": pola, "per_hari": per_hari}


def kepemilikan_dari_judul(news: pd.DataFrame, kode: str) -> pd.DataFrame:
    """Petunjuk perubahan kepemilikan dari judul berita (bukan pengganti laporan kepemilikan resmi)."""
    rows = []
    for _, r in news.iterrows():
        j = r["judul"]
        if not re.search(rf"\b{kode}\b|saham", j, re.I):
            continue
        up, down = OWN_UP.search(j), OWN_DOWN.search(j)
        if not (up or down):
            continue
        pct = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:%|persen)", j)
        rows.append({"tanggal": r["terbit"].date(), "media": r["media"], "judul": j,
                     "arah": "naik" if up and not down else "turun" if down and not up else "naik/turun",
                     "persen": pct.group(1) if pct else ""})
    return pd.DataFrame(rows)


# --- volume dan harga ----------------------------------------------------------------------
def cek_volume(close: pd.Series, volume: pd.Series, market: pd.Series, tanggal: pd.Timestamp,
               sebelum: int = 10, sesudah: int = 5) -> dict:
    """Rasio volume terhadap median 60 hari dan abnormal return di sekitar tanggal pertama diberitakan.
    Lonjakan volume atau harga SEBELUM berita pertama = tanda informasi bocor atau penggiringan."""
    df = pd.DataFrame({"close": close, "volume": volume}).join(market.rename("m"), how="inner").dropna(subset=["close"])
    df["ret"], df["m_ret"] = df["close"].pct_change(), df["m"].pct_change()
    if df.empty or tanggal > df.index.max():
        return {"status": "tidak ada data harga sesudah tanggal berita", "tabel": pd.DataFrame()}
    pos = int(df.index.searchsorted(tanggal))
    est = df.iloc[max(0, pos - 130):max(0, pos - 20)].dropna()
    if len(est) < 40:
        return {"status": "data harga sebelum berita kurang", "tabel": pd.DataFrame()}
    b, a = np.polyfit(est["m_ret"], est["ret"], 1)
    sigma = float((est["ret"] - (a + b * est["m_ret"])).std(ddof=2))
    med = float(est["volume"].median())
    win = df.iloc[max(0, pos - sebelum):pos + sesudah + 1].copy()
    win["hari"] = np.arange(len(win)) - min(sebelum, pos)
    win["rasio_volume"] = win["volume"] / med if med > 0 else np.nan
    win["ar"] = win["ret"] - (a + b * win["m_ret"])
    win["t_ar"] = win["ar"] / sigma
    pre = win[win["hari"] < 0]
    lonjak_vol = pre[pre["rasio_volume"] >= 3]
    lonjak_ar = pre[pre["t_ar"].abs() >= 2.5]
    car_pre = float(pre["ar"].sum())
    t_pre = car_pre / (sigma * np.sqrt(len(pre))) if len(pre) else np.nan
    temuan = []
    if len(lonjak_vol):
        temuan.append(f"Volume ≥3× median pada {len(lonjak_vol)} hari sebelum berita pertama "
                      f"(tertinggi {lonjak_vol['rasio_volume'].max():.1f}× pada {lonjak_vol['rasio_volume'].idxmax().date()})")
    if len(lonjak_ar):
        temuan.append(f"Abnormal return |t| ≥ 2,5 pada {len(lonjak_ar)} hari sebelum berita pertama")
    if abs(t_pre) >= 2:
        temuan.append(f"CAR sebelum berita {car_pre * 100:+.1f}% (t = {t_pre:.2f})")
    harga_sebelum = float(df["close"].iloc[pos - 1]) if pos > 0 else np.nan
    return {"status": "ok", "beta": b, "median_volume": med, "harga_sebelum": harga_sebelum, "car_pre": car_pre, "t_pre": t_pre,
            "temuan": temuan or ["Tidak ada lonjakan volume atau harga yang menonjol sebelum berita pertama"],
            "tabel": win[["hari", "close", "volume", "rasio_volume", "ret", "ar", "t_ar"]]}


# --- siapa yang diuntungkan ----------------------------------------------------------------
def siapa_untung(own_news: pd.DataFrame, keterbukaan: pd.DataFrame | None, vol: dict, analisis: list[dict],
                 tanggal: pd.Timestamp, judul: list[str] | None = None) -> list[dict]:
    """Daftar pertanyaan 'siapa diuntungkan bila rumor menyebar', diisi bukti yang tersedia."""
    out = []
    aksi = sorted({x for a in analisis for x in a["aksi_korporasi"]})
    k = keterbukaan if keterbukaan is not None else pd.DataFrame()
    t0 = pd.Timestamp(tanggal).date()

    def bukti_own(arah, sebelum=False):
        rows = []
        if len(own_news):
            rows += [f"{r.tanggal} {r.media}: {r.judul}" for r in own_news.itertuples()
                     if arah in r.arah and (not sebelum or r.tanggal < t0)]
        if len(k) and "arah" in k:
            rows += [f"{r.tanggal} {r.pihak}: {r.arah} ({r.sumber})" for r in k.itertuples()
                     if arah in str(r.arah) and (not sebelum or r.tanggal < t0)]
        return rows
    naik, turun = bukti_own("naik", sebelum=True), bukti_own("turun")
    naik_dulu = vol.get("t_pre", 0) >= 1.5 or any("Volume" in t for t in vol.get("temuan", []))
    out.append({"pertanyaan": "Pemegang saham yang MENJUAL setelah harga naik karena rumor?",
                "bukti": (turun + ([] if naik_dulu else ["Harga tidak naik abnormal sebelum berita, jadi penjualan ini "
                                                          "tidak menunggang kenaikan harga"]))
                if turun else ["Belum ada data penjualan; cek laporan kepemilikan ≥5% dan transaksi direksi"],
                "status": "FLAG" if turun and naik_dulu else "CATAT" if turun else "ISI"})
    out.append({"pertanyaan": "Pihak yang MENAMBAH kepemilikan sebelum rumor beredar?",
                "bukti": naik or [f"Tidak ada petunjuk pembelian sebelum {t0} di judul berita atau keterbukaan yang diisi"],
                "status": "FLAG" if naik else "ISI"})
    pre_flags = [t for t in vol.get("temuan", []) if "sebelum" in t and not t.startswith("Tidak ada")]
    out.append({"pertanyaan": "Siapa yang bertransaksi saat volume melonjak sebelum berita pertama?",
                "bukti": pre_flags or ["Tidak ada lonjakan sebelum berita"] + ["Konsentrasi broker: isi manual"],
                "status": "FLAG" if pre_flags else "AMAN"})
    out.append({"pertanyaan": "Apakah emiten butuh harga tinggi untuk aksi korporasi (rights issue, private placement, "
                              "waran, tender offer)?",
                "bukti": [f"Disebut di artikel: {', '.join(aksi)}"] if aksi else ["Tidak disebut di artikel yang terbaca"],
                "status": "FLAG" if aksi else "ISI"})
    harga_tx = sorted({x for a in analisis for x in a.get("harga_transaksi", [])}
                      | {_num(m.group(1)) for j in (judul or []) for m in DEAL_PRICE.finditer(j)}
                      | {_num(m.group(1)) for j in (judul or []) for m in re.finditer(r"di harga Rp\s?([\d.]+)", j, re.I)})
    px = vol.get("harga_sebelum")
    if harga_tx and px:
        b = [f"Harga transaksi Rp{h:,.0f}/saham vs harga pasar sebelum berita Rp{px:,.0f} "
             f"({(h / px - 1) * 100:+.0f}%)".replace(",", ".") for h in harga_tx]
        prem = max(h / px - 1 for h in harga_tx)
        b.append("Premi besar: penjual (pengendali) mendapat harga jauh di atas pasar; pemegang saham publik tidak ikut "
                 "menikmati kecuali ada penawaran tender" if prem > 0.2 else
                 "Diskon: pembeli masuk di bawah harga pasar; cek siapa pembelinya" if prem < -0.1 else
                 "Harga transaksi dekat harga pasar")
        st = "FLAG" if abs(prem) > 0.2 else "CATAT"
    else:
        b, st = ["Bandingkan harga transaksi yang diumumkan dengan harga pasar sebelum rumor"], "ISI"
    out.append({"pertanyaan": "Siapa yang diuntungkan oleh harga transaksi (penjual, pembeli, pemegang saham publik)?",
                "bukti": b, "status": st})
    out.append({"pertanyaan": "Akun atau media yang pertama menyebarkan punya kepentingan (afiliasi, promosi berbayar)?",
                "bukti": ["Telusuri media pertama dan akun media sosial yang mengamplifikasi"], "status": "ISI"})
    return out


# --- laporan -------------------------------------------------------------------------------
@dataclass
class Hasil:
    kode: str
    query: str
    berita: pd.DataFrame
    lini: dict
    artikel: list = field(default_factory=list)  # (Artikel, analisis, info sumber)
    bantahan: dict = field(default_factory=dict)
    kepemilikan_judul: pd.DataFrame = field(default_factory=pd.DataFrame)
    keterbukaan: pd.DataFrame | None = None
    volume: dict = field(default_factory=dict)
    untung: list = field(default_factory=list)


def load_keterbukaan(path: str | Path | None) -> pd.DataFrame | None:
    """CSV manual: tanggal, jenis (kepemilikan/UMA/penjelasan/keterbukaan/SIPP/peringkat), pihak, arah
    (naik/turun/-), sebelum, sesudah, ringkasan, sumber (URL)."""
    if not path or not Path(path).exists():
        return None
    k = pd.read_csv(path, dtype=str).fillna("")
    k["tanggal"] = pd.to_datetime(k["tanggal"]).dt.date
    return k.sort_values("tanggal")


def telusuri(kode: str, nama: str = "", kata: str = "", tanggal: str | None = None, urls: list[str] | None = None,
             keterbukaan: str | None = None, harga: tuple | None = None, maks_artikel: int = 12) -> Hasil:
    kode = kode.upper()
    query = " ".join(x for x in [f'"{nama}"' if nama else kode, kata] if x)
    news = google_news(query)
    if kata:
        news = news[news["judul"].str.contains("|".join(map(re.escape, kata.split())), case=False, regex=True)
                    | news["judul"].str.contains(kode)]
    mulai = pd.Timestamp(tanggal) if tanggal else None
    if mulai is not None:
        news = news[(news["terbit"] >= mulai - pd.Timedelta(days=60))]
    news = news.reset_index(drop=True)
    news["akses"] = [info_sumber(d)[1] for d in news["domain"]]
    lini = linimasa(news)

    arts = []
    for u in dict.fromkeys(urls or []):
        a = ambil_artikel(u)
        if not a.galat and a.teks:
            arts.append((a, analisis_teks(a.teks), info_sumber(u)))
    for r in news.itertuples():
        if len(arts) >= maks_artikel:
            break
        if r.akses != "teks":
            continue
        for u in tebak_url(r.domain, r.judul):
            a = ambil_artikel(u)
            if not a.galat and a.teks and cocok_judul(a.judul, r.judul):
                arts.append((a, analisis_teks(a.teks), info_sumber(u)))
                break
    ket = load_keterbukaan(keterbukaan)
    own = kepemilikan_dari_judul(news, kode)
    vol = {}
    if harga is not None and lini["pertama"] is not None:
        close, volume, market = harga
        vol = cek_volume(close, volume, market, pd.Timestamp(lini["pertama"]["terbit"]).normalize())
    an = [x[1] for x in arts]
    return Hasil(kode=kode, query=query, berita=news, lini=lini, artikel=arts, bantahan=baca_bantahan(an),
                 kepemilikan_judul=own, keterbukaan=ket, volume=vol,
                 untung=siapa_untung(own, ket, vol, an,
                                     lini["pertama"]["terbit"] if lini["pertama"] is not None else (mulai or pd.Timestamp.today()),
                                     list(news["judul"])))


def harga_yahoo(kode: str, start: str) -> tuple[pd.Series, pd.Series, pd.Series]:
    from . import data

    s = data.load_yfinance(kode, start)
    m = data.load_yfinance(data.BENCHMARK, start)
    return s["close"], s["volume"], m["close"]


def _md_table(df: pd.DataFrame) -> str:
    if df is None or df.empty:
        return "_(tidak ada)_\n"
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]).replace("|", "/").replace("\n", " ") for c in cols) + " |")
    return "\n".join(lines) + "\n"


def laporan_md(h: Hasil) -> str:
    L = [f"# Penelusuran rumor {h.kode}", "",
         f"*Kueri Google News: `{h.query}` · alat bantu berbasis pola, bukan bukti niat atau tuduhan, bukan rekomendasi.*", ""]
    p = h.lini["pertama"]
    L += ["## 1. Siapa yang pertama memberitakan", ""]
    if p is None:
        L += ["Tidak ada pemberitaan yang ditemukan.", ""]
    else:
        waktu = p["terbit"].strftime("%d %b %Y %H:%M WIB") if p["presisi"] == "jam" else p["terbit"].strftime("%d %b %Y") + " (jam tidak tercatat)"
        L += [f"**{p['media']}**, {waktu}: {p['judul']}", ""]
        if not p.get("pasti"):
            L += [f"Pada hari yang sama juga: {', '.join(m for m in h.lini['hari_pertama'] if m != p['media'])}. "
                  "Urutan jam tidak bisa dipastikan karena Google News tidak mencatat jam terbit sebagian media.", ""]
        L += [h.lini["pola"], ""]
        ph = h.lini["per_hari"].reset_index()
        ph.columns = ["tanggal", "jumlah", "media"]
        ph["tanggal"] = ph["tanggal"].dt.date
        L += [_md_table(ph)]
    L += ["### Semua pemberitaan", ""]
    b = h.berita.copy()
    if len(b):
        b["terbit"] = [t.strftime("%Y-%m-%d %H:%M") if pr == "jam" else t.strftime("%Y-%m-%d") for t, pr in zip(b["terbit"], b["presisi"])]
        L += [_md_table(b[["terbit", "media", "judul", "akses"]])]
    L += ["## 2. Narasumber atau saling kutip", ""]
    if h.artikel:
        rows = [{"media": i[0], "terbit": a.terbit.strftime("%Y-%m-%d %H:%M") if a.terbit is not None else "",
                 "dasar": an["dasar"], "narasumber": ", ".join(an["narasumber"][:3]) or ", ".join(an["jabatan"][:3]),
                 "anonim": ", ".join(an["anonim"][:2]), "mengutip": ", ".join(an["mengutip"][:3]),
                 "judul": f"[{a.judul[:70]}]({a.url})"} for a, an, i in h.artikel]
        L += [_md_table(pd.DataFrame(rows))]
        dasar = pd.Series([r["dasar"] for r in rows]).value_counts()
        L += ["Ringkasan dasar pemberitaan: " + ", ".join(f"{k} {v}" for k, v in dasar.items()) + ".", ""]
    else:
        L += ["Tidak ada teks artikel yang terbaca otomatis. Tambahkan tautan dengan `--url`.", ""]
    akses = h.berita.groupby("akses")["media"].apply(lambda s: ", ".join(sorted(set(s)))) if len(h.berita) else {}
    if "judul" in akses:
        L += [f"Hanya judul (paywall/blokir, teks tidak dianalisis): {akses['judul']}.", ""]
    L += ["## 3. Bantahan", "", f"**{h.bantahan['status']}.** {h.bantahan['teks']}", ""]
    L += ["## 4. Perubahan kepemilikan", "", "Petunjuk dari judul berita:", "", _md_table(h.kepemilikan_judul)]
    if h.keterbukaan is not None:
        L += ["Keterbukaan informasi (input manual):", "", _md_table(h.keterbukaan)]
    else:
        L += ["Keterbukaan informasi BEI, UMA dan SIPP belum diisi: situs BEI memblokir akses otomatis. "
              "Isi `data/keterbukaan_<KODE>.csv` (kolom: tanggal, jenis, pihak, arah, sebelum, sesudah, ringkasan, sumber).", ""]
    L += ["## 5. Volume dan harga di sekitar berita pertama", ""]
    v = h.volume
    if v.get("status") == "ok":
        L += [f"β = {v['beta']:.2f}; median volume 60 hari sebelum: {v['median_volume']:,.0f} lembar.".replace(",", "."), ""]
        L += ["- " + t for t in v["temuan"]] + [""]
        t = v["tabel"].copy()
        t.index = t.index.date
        t = t.reset_index().rename(columns={"index": "tanggal"})
        for c in ("ret", "ar"):
            t[c] = (t[c] * 100).round(2)
        t["rasio_volume"] = t["rasio_volume"].round(1)
        t["t_ar"] = t["t_ar"].round(2)
        t["volume"] = t["volume"].map(lambda x: f"{x:,.0f}".replace(",", "."))
        L += [_md_table(t)]
    else:
        L += [f"_{v.get('status', 'harga tidak diambil')}_", ""]
    L += ["## 6. Siapa yang diuntungkan bila rumor menyebar", ""]
    for u in h.untung:
        L += [f"- **[{u['status']}] {u['pertanyaan']}**"] + [f"  - {x}" for x in u["bukti"]]
    L += ["", "## Cakupan sumber", ""]
    L += [_md_table(pd.DataFrame([{"sumber": n, "akses": a, "jenis": j} for n, a, j in SUMBER.values()]
                                 ).drop_duplicates("sumber"))]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Penelusuran rumor emiten")
    ap.add_argument("--kode", required=True)
    ap.add_argument("--nama", default="", help="nama emiten untuk pencarian, mis. 'Nusa Konstruksi'")
    ap.add_argument("--kata", default="", help="kata kunci rumor, mis. 'Tokyu'")
    ap.add_argument("--tanggal", help="perkiraan tanggal rumor (YYYY-MM-DD); berita >60 hari sebelumnya dibuang")
    ap.add_argument("--url", nargs="*", default=[], help="tautan artikel tambahan untuk dianalisis")
    ap.add_argument("--keterbukaan", help="CSV manual keterbukaan informasi/UMA/SIPP")
    ap.add_argument("--tanpa-harga", action="store_true")
    ap.add_argument("--out", help="tulis laporan Markdown ke berkas ini")
    args = ap.parse_args(argv)
    harga = None
    if not args.tanpa_harga:
        start = (pd.Timestamp(args.tanggal or pd.Timestamp.today()) - pd.Timedelta(days=400)).date().isoformat()
        try:
            harga = harga_yahoo(args.kode.upper(), start)
        except Exception as e:  # noqa: BLE001
            print(f"Harga tidak diambil: {e}", file=sys.stderr)
    h = telusuri(args.kode, args.nama, args.kata, args.tanggal, args.url, args.keterbukaan, harga)
    md = laporan_md(h)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"Laporan ditulis ke {args.out}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
