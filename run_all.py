"""Seluruh saham IHSG: screener abnormal return dan uji efek berganda isu.

python run_all.py [--refresh] [--issues data/isu_publik.csv]
--refresh mengunduh ulang daftar saham dan harga dari Yahoo Finance.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from eit import data
from eit.export import _rows
from eit.news_filter import DISTRESS_CATS, fetch_float_info, score_all
from eit.screener import caar, multiplier_study, screen, stock_frame
from eit.universe import download_panel, fetch_universe

ROOT = Path(__file__).parent
OUT = ROOT / "output"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--issues", default=str(ROOT / "data" / "isu_publik.csv"))
    ap.add_argument("--start", default="2025-01-01")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    uni_path = ROOT / "data" / "universe_idx.csv"
    if args.refresh or not uni_path.exists():
        uni = fetch_universe(uni_path)
    else:
        uni = pd.read_csv(uni_path)
    pc, pv, pm = OUT / "panel_close.csv.gz", OUT / "panel_volume.csv.gz", OUT / "ihsg.csv"
    if args.refresh or not pc.exists():
        close, vol = download_panel(list(uni["symbol"]), args.start)
        market = data.load_yfinance(data.BENCHMARK, args.start)
        close.to_csv(pc); vol.to_csv(pv); market.to_csv(pm)
    close = pd.read_csv(pc, index_col=0, parse_dates=True)
    vol = pd.read_csv(pv, index_col=0, parse_dates=True)
    market = pd.read_csv(pm, index_col=0, parse_dates=True)
    names = {s.replace(".JK", ""): n for s, n in zip(uni["symbol"], uni["nama"])}

    issues = pd.read_csv(args.issues, dtype=str).fillna("")
    known = issues[["kode", "tanggal", "judul"]]
    # Screener Yahoo melewatkan sebagian saham (mis. yang disuspensi): unduh terpisah emiten di isu.
    needed = {k.strip().upper() for k in issues["kode"]} | {k.strip().upper() for t in issues["terdampak"] for k in t.split(";") if k.strip()}
    missing = sorted(needed - set(close.columns))
    if missing:
        mc, mv = download_panel([f"{k}.JK" for k in missing], args.start)
        close, vol = close.join(mc, how="left"), vol.join(mv, how="left")
        close.to_csv(pc); vol.to_csv(pv)
        print("Diunduh terpisah:", ", ".join(mc.columns), "| tidak ditemukan:", ", ".join(sorted(set(missing) - set(mc.columns))) or "-")

    hits, summary = screen(close, vol, market, names, known)
    multi = multiplier_study(close, vol, market, issues)
    ok = multi[multi["status"] == "ok"]
    agg = pd.concat([
        caar(ok, "peran").assign(dimensi="peran"),
        caar(ok[ok["peran"] == "terdampak"], "saluran").assign(dimensi="saluran (terdampak)"),
        caar(ok[ok["peran"] == "terdampak"], "skor_efek").assign(dimensi="skor efek (terdampak)"),
    ], ignore_index=True)

    # Filter berita: isu publik + berkas berita tambahan (data/berita*.csv, data/events_*.csv)
    news = issues[["id", "kode", "tanggal", "judul"]].assign(url=issues["sumber"], jam="", sumber_jenis="", sentimen="")
    extra = [pd.read_csv(p, dtype=str).fillna("") for p in sorted((ROOT / "data").glob("berita*.csv"))]
    for p in sorted((ROOT / "data").glob("events_*.csv")):
        e = pd.read_csv(p, dtype=str).fillna("")
        e["kode"] = p.stem.split("_", 1)[1].upper()
        extra.append(e)
    if extra:
        news = pd.concat([news] + [e.reindex(columns=news.columns, fill_value="") for e in extra], ignore_index=True)
    # Berita yang sama dari dua berkas (emiten dan tanggal sama): simpan yang pertama (isu publik).
    news = news.drop_duplicates(subset=["kode", "tanggal"])
    news["sentimen"] = news["sentimen"].replace({"netral": ""}) if "sentimen" in news else ""
    codes = sorted({k.upper() for k in news["kode"] if k})
    frames = {k: stock_frame(close, vol, market, k) if k in close.columns else None for k in codes}
    fcache = OUT / "float_info.json"
    finfo = json.loads(fcache.read_text()) if fcache.exists() and not args.refresh else {}
    todo = [k for k in codes if k not in finfo]
    if todo:
        finfo.update({k: {kk: (None if vv != vv else vv) for kk, vv in v.items()} for k, v in fetch_float_info(todo).items()})
        fcache.write_text(json.dumps(finfo))
    med = dict(zip(summary["kode"], summary["nilai_median"]))
    for k in codes:
        f = frames.get(k)
        v = med.get(k)
        if v is None and f is not None:
            v = float((f["close"] * f["volume"]).iloc[-150:-20].median())
        finfo.setdefault(k, {})["nilai_median"] = v
        if finfo[k].get("free_float") is None:
            finfo[k]["free_float"] = float("nan")
    distress = issues[issues["kategori"].isin(DISTRESS_CATS)][["kode", "tanggal", "judul"]]
    berita = score_all(news, frames, finfo, distress)
    berita.to_csv(OUT / "filter_berita.csv", index=False)

    hits.to_csv(OUT / "screener_abnormal.csv", index=False)
    summary.to_csv(OUT / "screener_ringkasan.csv", index=False)
    multi.to_csv(OUT / "efek_berganda.csv", index=False)
    agg.to_csv(OUT / "efek_berganda_caar.csv", index=False)

    last = close.index.max().date().isoformat()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    code = [ROOT / "eit" / f for f in ("data.py", "event_study.py", "idx_rules.py", "screener.py", "news_filter.py")]
    meta = [{"label": "Dibuat", "value": now}, {"label": "Harga sampai", "value": last},
            {"label": "Input", "value": f"Yahoo Finance: {close.shape[1]} saham JKT dan ^JKSE sejak {args.start} (harga disesuaikan)"},
            {"label": "Input", "value": Path(args.issues).name}]
    meta += [{"label": p.name, "value": p.read_text(), "type": "code", "lang": "python"} for p in code]
    meta.append({"label": "run_all.py", "value": Path(__file__).read_text(), "type": "code", "lang": "python"})
    dash = OUT / "dashboard"; dash.mkdir(exist_ok=True)
    for name, df in (("screener_abnormal", hits), ("screener_ringkasan", summary), ("efek_berganda", multi),
                     ("efek_berganda_caar", agg), ("filter_berita", berita)):
        (dash / f"{name}.json").write_text(json.dumps({"rows": _rows(df), "meta": meta}, ensure_ascii=False))

    print(f"Harga sampai {last}; {len(summary)} saham lolos filter likuiditas dari {close.shape[1]}.")
    print(f"Gerakan abnormal |t|>=3 dalam 10 hari bursa terakhir: {len(hits)} (tanpa berita tercatat: {(hits['berita_tercatat'] == '').sum() if len(hits) else 0})")
    print(hits.head(12)[["kode", "tanggal", "ret", "ar", "t", "berita_tercatat", "penanda"]].to_string(index=False) if len(hits) else "")
    print("\nFilter berita:")
    print(berita[["tanggal", "kode", "sumber", "skor", "label", "car_pre", "car_0_5", "judul"]].to_string(index=False, max_colwidth=50))
    print("\nEfek berganda:", multi["status"].value_counts().to_dict())
    print(agg.to_string(index=False))


if __name__ == "__main__":
    main()
