"""Ekspor hasil: spreadsheet validasi (rumus Excel), CSV, dan JSON untuk dashboard."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from .event_study import Config, EventResult, aggregate_by, results_table


def validation_workbook(prices: pd.DataFrame, results: list[EventResult], cfg: Config, path: Path) -> None:
    """Satu sheet per peristiwa. Excel menghitung ulang alpha, beta, sigma, AR, CAR dan t
    dengan rumus INTERCEPT/SLOPE/STEYX, berdampingan dengan angka dari Python (Gate 1)."""
    wb = Workbook()
    wb.remove(wb.active)
    bold = Font(bold=True)
    for r in results:
        if r.status != "ok":
            continue
        ws = wb.create_sheet(r.id[:31])
        t0 = prices.index.get_loc(r.t0)
        est = prices.iloc[t0 + cfg.est_start: t0 + cfg.est_end + 1]
        est = est[est["ada_data"] & ~est["setelah_jeda"]].dropna(subset=["ret", "m_ret"])
        ws.append(["Periode estimasi", "", "", "Parameter", "Excel", "Python"])
        ws.append(["tanggal", "R_saham", "R_IHSG"])
        for c in ws[1] + ws[2]:
            c.font = bold
        start = 3
        for d, row in est.iterrows():
            ws.append([d.date().isoformat(), float(row["ret"]), float(row["m_ret"])])
        end = start + len(est) - 1
        rng_y, rng_x = f"B{start}:B{end}", f"C{start}:C{end}"
        ws["D3"], ws["E3"], ws["F3"] = "alpha", f"=INTERCEPT({rng_y},{rng_x})", r.alpha
        ws["D4"], ws["E4"], ws["F4"] = "beta", f"=SLOPE({rng_y},{rng_x})", r.beta
        ws["D5"], ws["E5"], ws["F5"] = "sigma", f"=STEYX({rng_y},{rng_x})", r.sigma
        ws["D6"], ws["E6"] = "n", f"=COUNT({rng_y})"

        ws["H1"] = "Jendela peristiwa"; ws["H1"].font = bold
        head = ["t", "tanggal", "R_saham", "R_IHSG", "E(R) Excel", "AR Excel", "CAR Excel", "AR Python", "CAR Python", "penanda"]
        for j, h in enumerate(head):
            c = ws.cell(row=2, column=8 + j, value=h); c.font = bold
        for i, p in enumerate(r.path.itertuples(), start=3):
            ws.cell(row=i, column=8, value=int(p.rel_day))
            ws.cell(row=i, column=9, value=pd.Timestamp(p.date).date().isoformat())
            ws.cell(row=i, column=10, value=None if pd.isna(p.ret) else float(p.ret))
            ws.cell(row=i, column=11, value=float(p.m_ret))
            ws.cell(row=i, column=12, value=f"=$E$3+$E$4*K{i}")
            ws.cell(row=i, column=13, value=f'=IF(J{i}="","",J{i}-L{i})')
            ws.cell(row=i, column=14, value=f'=IF(M{i}="","",SUM($M$3:M{i}))')
            ws.cell(row=i, column=15, value=None if pd.isna(p.ar) else float(p.ar))
            ws.cell(row=i, column=16, value=None if pd.isna(p.car) else float(p.car))
            ws.cell(row=i, column=17, value=p.flags)
        last = 2 + len(r.path)
        row = last + 2
        ws.cell(row=row, column=8, value="Jendela CAR").font = bold
        for j, h in enumerate(["CAR Excel", "t Excel", "CAR Python", "t Python"]):
            ws.cell(row=row, column=9 + j, value=h).font = bold
        for k, (name, c) in enumerate(r.cars.items(), start=1):
            lo, hi = [int(x.replace("m", "-")) for x in name[4:].split("_")]
            rr = row + k
            cond = f'$H$3:$H${last},">={lo}",$H$3:$H${last},"<={hi}"'
            ws.cell(row=rr, column=8, value=f"[{lo}, {hi}]")
            ws.cell(row=rr, column=9, value=f"=SUMIFS($M$3:$M${last},{cond})")
            ws.cell(row=rr, column=10, value=f"=I{rr}/($E$5*SQRT(SUMPRODUCT(($H$3:$H${last}>={lo})*($H$3:$H${last}<={hi})*ISNUMBER($M$3:$M${last}))))")
            ws.cell(row=rr, column=11, value=c["car"])
            ws.cell(row=rr, column=12, value=c["t"])
    if not wb.sheetnames:
        wb.create_sheet("kosong")["A1"] = "Tidak ada peristiwa yang bisa dihitung."
    wb.save(path)


def _clean(v):
    if isinstance(v, (np.floating, float)):
        return None if not np.isfinite(v) else round(float(v), 8)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, pd.Timestamp):
        return v.date().isoformat()
    return v


def _rows(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean(v) for k, v in rec.items()} for rec in df.to_dict("records")]


def dashboard_files(ticker: str, prices: pd.DataFrame, events: pd.DataFrame, results: list[EventResult],
                    cfg: Config, out_dir: Path, code_files: list[Path], inputs: list[str]) -> dict[str, Path]:
    """Tiga file JSON {rows, meta}: harga, peristiwa (AR/CAR per berita), jalur AR/CAR harian.
    meta memuat kode sumber mesin agar hasil bisa diperiksa dan diulang."""
    out_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = [{"label": "Dibuat", "value": now}, {"label": "Emiten", "value": ticker},
            {"label": "Benchmark", "value": "IHSG (^JKSE)"},
            {"label": "Periode estimasi", "value": f"t{cfg.est_start} s.d. t{cfg.est_end}"},
            {"label": "Jendela", "value": f"t{cfg.window[0]} s.d. t+{cfg.window[1]}"}]
    meta += [{"label": "Input", "value": i} for i in inputs]
    meta += [{"label": p.name, "value": p.read_text(), "type": "code", "lang": "python"} for p in code_files]

    harga = prices.reset_index().rename(columns={prices.index.name or "index": "date"})
    harga = harga.rename(columns={harga.columns[0]: "date"})
    harga = harga[["date", "close", "volume", "ret", "m_close", "m_ret", "ada_data"]]
    tbl = results_table(results, events)
    paths = []
    for r in results:
        if r.path is not None:
            p = r.path.copy()
            p.insert(0, "event_id", r.id)
            paths.append(p)
    jalur = pd.concat(paths) if paths else pd.DataFrame(columns=["event_id", "date", "rel_day", "ar", "car", "t_ar", "flags"])
    agg = aggregate_by(results, events, "kategori", (-1, 1), cfg)

    files = {}
    for name, df in (("harga", harga), ("peristiwa", tbl), ("jalur_ar", jalur), ("caar_kategori", agg)):
        p = out_dir / f"{ticker}_{name}.json"
        p.write_text(json.dumps({"rows": _rows(df), "meta": meta}, ensure_ascii=False))
        files[name] = p
    return files
