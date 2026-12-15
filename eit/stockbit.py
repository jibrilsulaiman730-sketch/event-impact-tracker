"""Ambil postingan Stockbit dari tautannya dan ubah menjadi baris berita atau peristiwa.

Halaman postingan publik Stockbit (https://stockbit.com/post/<id>) memuat isi postingan di
data `__NEXT_DATA__`, jadi tidak perlu login. Kode saham diambil dari tag cashtag ($BBRI) dan,
bila daftar saham BEI diberikan, dari kode dalam kurung, mis. "(DEWA)", yang memang tercatat.

Pemakaian CLI:
    python -m eit.stockbit https://stockbit.com/post/37906257
    python -m eit.stockbit URL --append data/berita_positif.csv
    python -m eit.stockbit URL --events data/events_ADHI.csv --kategori regulasi
"""
from __future__ import annotations

import argparse
import html as htmllib
import json
import re
import sys
import urllib.request
from pathlib import Path

import pandas as pd

from .news_filter import VAGUE, sentiment

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
POST_URL = re.compile(r"^(?:https?://)?(?:www\.)?stockbit\.com/post/(\d+)", re.I)
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
CASHTAG = re.compile(r"\$([A-Z]{4})\b")
BARE_CODE = re.compile(r"\(([A-Z]{4})\)")  # gaya media: "Darma Henwa (DEWA)"
SOURCE = re.compile(r"\[\s*sumber\s*:\s*([^\]]+)\]", re.I)
NEWS_COLS = ["id", "kode", "tanggal", "jam", "judul", "sentimen", "sumber_jenis", "url"]
EVENT_COLS = ["id", "tanggal", "jam", "judul", "kategori", "sumber_jenis", "sentimen", "url"]
ROOT = Path(__file__).resolve().parent.parent


def post_id(url: str) -> str:
    """ID postingan dari tautan Stockbit; ValueError bila bukan tautan postingan."""
    m = POST_URL.match(url.strip())
    if not m:
        raise ValueError(f"Bukan tautan postingan Stockbit: {url!r} (contoh: https://stockbit.com/post/37906257)")
    return m.group(1)


def fetch_html(url: str, timeout: float = 20) -> str:
    req = urllib.request.Request(f"https://stockbit.com/post/{post_id(url)}",
                                 headers={"User-Agent": UA, "Accept-Language": "id,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - host tetap stockbit.com
        return r.read().decode("utf-8", errors="replace")


def load_codes(path: str | Path | None = None) -> set[str]:
    """Kode saham BEI dari data/universe_idx.csv (kolom symbol, mis. BBRI.JK)."""
    path = Path(path) if path else ROOT / "data" / "universe_idx.csv"
    if not path.exists():
        return set()
    sym = pd.read_csv(path)["symbol"].astype(str)
    return {s.removesuffix(".JK").upper() for s in sym}


def find_tickers(text: str, codes: set[str] | None = None) -> list[str]:
    """Kode saham dalam teks: cashtag ($BBRI) dan kode dalam kurung ((BBRI)); bila `codes` diberikan,
    hanya kode yang tercatat di BEI."""
    found = list(dict.fromkeys(CASHTAG.findall(text)))
    if codes:
        found = [k for k in found if k in codes] + [
            k for k in dict.fromkeys(BARE_CODE.findall(text)) if k in codes and k not in found]
    return found


def _plain(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return htmllib.unescape(text).strip()


def _headline(content: str) -> str:
    for line in content.splitlines():
        line = re.sub(r"^[\W_]+", "", line).strip()  # buang emoji dan bullet di depan
        if line:
            return line[:200]
    return ""


def parse_post(page: str, url: str = "", codes: set[str] | None = None) -> dict:
    """Ubah HTML halaman postingan menjadi dict ringkas."""
    m = NEXT_DATA.search(page)
    if not m:
        raise ValueError("Data postingan tidak ditemukan di halaman (format Stockbit mungkin berubah)")
    props = json.loads(m.group(1)).get("props", {}).get("pageProps", {})
    p = props.get("post")
    if not p or p.get("is_unavailable"):
        raise ValueError("Postingan tidak tersedia (dihapus, privat, atau perlu login)")
    content = _plain(p.get("content_original") or p.get("content") or "")
    created = pd.Timestamp(p["created"]) if p.get("created") else None
    src = SOURCE.search(content)
    pid = str(p.get("postid") or (post_id(url) if url else ""))
    return {
        "postid": pid,
        "url": f"https://stockbit.com/post/{pid}",
        "username": p.get("username", ""),
        "nama": p.get("fullname", ""),
        "resmi": bool(p.get("official")),
        "tanggal": created.date().isoformat() if created is not None else "",
        "jam": created.strftime("%H:%M") if created is not None else "",
        "judul": _plain(p.get("title", "")) or _headline(content),
        "isi": content,
        "kode": find_tickers(content, codes),
        "sumber_asli": src.group(1).strip() if src else "",
        "sentimen": sentiment(content),
        "klaim_samar": sorted({v.group(0).lower() for v in VAGUE.finditer(content)}),
        "likes": int(p.get("likes") or 0),
        "balasan": int(p.get("replies") or 0),
        "gambar": [str(i) for i in (p.get("images") or [])],
    }


def fetch_post(url: str, codes: set[str] | None = None) -> dict:
    """Ambil dan uraikan satu postingan Stockbit dari tautannya."""
    return parse_post(fetch_html(url), url, codes if codes is not None else load_codes())


def to_news_rows(post: dict, kode: list[str] | None = None) -> pd.DataFrame:
    """Baris format data/berita_positif.csv: satu baris per kode saham (kode kosong bila tidak ada)."""
    kode = kode if kode is not None else post["kode"]
    return pd.DataFrame([{
        "id": f"SB{post['postid']}" + (f"-{k}" if k else ""), "kode": k, "tanggal": post["tanggal"],
        "jam": post["jam"], "judul": post["judul"], "sentimen": post["sentimen"],
        "sumber_jenis": "media sosial", "url": post["url"],
    } for k in (kode or [""])], columns=NEWS_COLS)


def to_event_row(post: dict, kategori: str = "") -> pd.DataFrame:
    """Baris format data/events_<KODE>.csv."""
    return pd.DataFrame([{
        "id": f"SB{post['postid']}", "tanggal": post["tanggal"], "jam": post["jam"], "judul": post["judul"],
        "kategori": kategori or "stockbit", "sumber_jenis": "media sosial", "sentimen": post["sentimen"],
        "url": post["url"],
    }], columns=EVENT_COLS)


def append_csv(rows: pd.DataFrame, path: str | Path) -> int:
    """Tambahkan baris ke CSV (id yang sudah ada dilewati). Kembalikan jumlah baris baru."""
    path = Path(path)
    if path.exists():
        old = pd.read_csv(path, dtype=str, keep_default_na=False)
        rows = rows[~rows["id"].isin(old["id"])]
        out = pd.concat([rows.astype(str), old], ignore_index=True)[list(old.columns)]
    else:
        out = rows
    if len(rows):
        out.to_csv(path, index=False)
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ambil postingan Stockbit dari tautan")
    ap.add_argument("url", nargs="+")
    ap.add_argument("--kode", help="kode saham, pisahkan dengan koma (bawaan: dari isi postingan)")
    ap.add_argument("--append", metavar="CSV", help="tambahkan ke CSV berita (format berita_positif.csv)")
    ap.add_argument("--events", metavar="CSV", help="tambahkan ke CSV peristiwa (format events_<KODE>.csv)")
    ap.add_argument("--kategori", default="", help="kategori untuk --events")
    ap.add_argument("--json", action="store_true", help="cetak hasil lengkap sebagai JSON")
    args = ap.parse_args(argv)

    codes = load_codes()
    kode = [k.strip().upper() for k in args.kode.split(",")] if args.kode else None
    for url in args.url:
        try:
            post = fetch_post(url, codes)
        except Exception as e:  # noqa: BLE001
            print(f"Gagal mengambil {url}: {e}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(post, ensure_ascii=False, indent=2))
        else:
            print(f"{post['nama']} (@{post['username']}{', resmi' if post['resmi'] else ''}) · "
                  f"{post['tanggal']} {post['jam']} WIB · {post['likes']} likes · {post['balasan']} balasan")
            print(f"Judul    : {post['judul']}")
            print(f"Kode     : {', '.join(post['kode']) or '(tidak ada)'}")
            print(f"Sentimen : {post['sentimen']}" + (f" · sumber asli: {post['sumber_asli']}" if post['sumber_asli'] else ""))
            if post["klaim_samar"]:
                print(f"Klaim samar: {', '.join(post['klaim_samar'])}")
            print("\n" + post["isi"] + "\n")
        if args.append:
            n = append_csv(to_news_rows(post, kode), args.append)
            print(f"{n} baris ditambahkan ke {args.append}")
        if args.events:
            n = append_csv(to_event_row(post, args.kategori), args.events)
            print(f"{n} baris ditambahkan ke {args.events}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
