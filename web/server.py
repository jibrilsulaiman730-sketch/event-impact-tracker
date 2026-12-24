"""Dashboard web Event Impact Tracker (FastAPI).

Jalankan dari akar repo:
    uvicorn web.server:app --reload
lalu buka http://127.0.0.1:8000

API memanggil modul yang sudah ada (eit.*, analisis/bbm_kenaikan.py) tanpa mengubahnya.
"""
from __future__ import annotations

import base64
import importlib.util
import io
import math
import os
import secrets
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from eit import data, penelusuran, smart_money, stockbit, whatsapp
from eit.event_study import Config, aggregate_by, results_table, run_study

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="Event Impact Tracker Saham IDX", version="1.0")

# Password opsional untuk deploy publik: set DASHBOARD_PASSWORD (dan DASHBOARD_USER, bawaan "admin").
# Tanpa variabel itu dashboard terbuka, seperti saat dijalankan lokal.
AUTH_USER = os.environ.get("DASHBOARD_USER", "admin")
AUTH_PASS = os.environ.get("DASHBOARD_PASSWORD", "")
PUBLIC_PATHS = {"/healthz"}


@app.middleware("http")
async def basic_auth(request: Request, call_next):
    if not AUTH_PASS or request.url.path in PUBLIC_PATHS:
        return await call_next(request)
    header = request.headers.get("authorization", "")
    if header.lower().startswith("basic "):
        try:
            user, _, pw = base64.b64decode(header[6:]).decode("utf-8").partition(":")
        except (ValueError, UnicodeDecodeError):
            user, pw = "", ""
        if secrets.compare_digest(user, AUTH_USER) and secrets.compare_digest(pw, AUTH_PASS):
            return await call_next(request)
    return Response("Butuh login", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Event Impact Tracker"'})


@app.get("/healthz", include_in_schema=False)
def healthz() -> JSONResponse:
    """Untuk health check layanan cloud (tidak butuh login)."""
    return JSONResponse({"status": "ok"})


# ---------- utilitas ----------
def clean(x: Any) -> Any:
    """Ubah objek pandas/numpy menjadi JSON: NaN -> None, tanggal -> ISO."""
    if isinstance(x, pd.DataFrame):
        return [clean(r) for r in x.to_dict(orient="records")]
    if isinstance(x, pd.Series):
        return clean(x.to_dict())
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [clean(v) for v in x]
    if isinstance(x, (pd.Timestamp, datetime)):
        return None if pd.isna(x) else x.isoformat()
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    if x is pd.NaT:
        return None
    return x


@lru_cache(maxsize=64)
def harga_yf(symbol: str, start: str) -> pd.DataFrame:
    return data.load_yfinance(symbol, start)


def _fail(e: Exception, code: int = 502) -> HTTPException:
    return HTTPException(status_code=code, detail=f"{type(e).__name__}: {e}")


# ---------- ringkasan dan data ----------
@app.get("/api/ringkasan")
def ringkasan() -> dict:
    ev_files = sorted(p.stem.split("_", 1)[1] for p in DATA.glob("events_*.csv"))
    isu = pd.read_csv(DATA / "isu_publik.csv", dtype=str).fillna("") if (DATA / "isu_publik.csv").exists() else pd.DataFrame()
    berita = (pd.concat([pd.read_csv(p, dtype=str).fillna("") for p in DATA.glob("berita*.csv")], ignore_index=True)
              if list(DATA.glob("berita*.csv")) else pd.DataFrame())
    uni = DATA / "universe_idx.csv"
    return {
        "emiten_dengan_peristiwa": ev_files,
        "jumlah_saham_bei": int(len(pd.read_csv(uni))) if uni.exists() else 0,
        "jumlah_isu": int(len(isu)),
        "isu_terbuka": int((isu.get("status", pd.Series(dtype=str)) != "Selesai").sum()) if len(isu) else 0,
        "jumlah_berita": int(len(berita)),
        "laporan": sorted(p.name for p in (ROOT / "laporan").glob("*.md")),
    }


@app.get("/api/isu")
def isu() -> dict:
    p = DATA / "isu_publik.csv"
    df = pd.read_csv(p, dtype=str).fillna("") if p.exists() else pd.DataFrame()
    filt = ROOT / "output" / "filter_berita.csv"
    return {"isu": clean(df), "filter_berita": clean(pd.read_csv(filt)) if filt.exists() else []}


@app.get("/api/berita")
def berita() -> list:
    frames = [pd.read_csv(p, dtype=str).fillna("") for p in sorted(DATA.glob("berita*.csv"))]
    return clean(pd.concat(frames, ignore_index=True)) if frames else []


@app.get("/api/laporan/{nama}")
def laporan(nama: str) -> dict:
    p = (ROOT / "laporan" / nama).resolve()
    if p.parent != (ROOT / "laporan").resolve() or p.suffix != ".md" or not p.exists():
        raise HTTPException(404, "Laporan tidak ditemukan")
    return {"nama": nama, "isi": p.read_text(encoding="utf-8")}


# ---------- event study ----------
class EventStudyReq(BaseModel):
    ticker: str = "ADHI"
    events_csv: str | None = Field(None, description="isi CSV peristiwa; kosong = data/events_<KODE>.csv")
    stockbit_urls: list[str] = []
    est: tuple[int, int] = (-130, -11)
    window: tuple[int, int] = (-10, 10)
    alpha: float = 0.05


def _events_for(req: EventStudyReq) -> pd.DataFrame:
    parts = []
    if req.events_csv and req.events_csv.strip():
        parts.append(pd.read_csv(io.StringIO(req.events_csv), dtype=str).fillna(""))
    else:
        f = DATA / f"events_{req.ticker}.csv"
        if f.exists():
            parts.append(pd.read_csv(f, dtype=str).fillna(""))
    for u in req.stockbit_urls:
        try:
            parts.append(stockbit.to_event_row(stockbit.fetch_post(u)))
        except Exception as e:  # noqa: BLE001
            raise _fail(e, 400) from e
    if not parts:
        raise HTTPException(400, f"Tidak ada peristiwa: isi CSV, simpan data/events_{req.ticker}.csv, atau tambahkan tautan Stockbit")
    gab = pd.concat(parts, ignore_index=True).drop_duplicates("id", keep="first")
    return data.load_events(io.StringIO(gab.to_csv(index=False)))


def event_study(req: EventStudyReq, stock: pd.DataFrame, market: pd.DataFrame) -> dict:
    events = _events_for(req)
    prices = data.merge_prices(stock, market)
    cfg = Config(est_start=req.est[0], est_end=req.est[1], window=tuple(req.window), alpha=req.alpha)
    results = run_study(prices, events, cfg)
    tbl = results_table(results, events)
    detail = {}
    for r in results:
        detail[r.id] = {
            "status": r.status, "alpha": r.alpha, "beta": r.beta, "sigma": r.sigma, "n_est": r.n_est,
            "bacaan": r.bacaan, "flags": r.flags,
            "cars": [{"jendela": k[4:].replace("m", "-").replace("_", " s.d. "), **v} for k, v in r.cars.items()],
            "path": clean(r.path[["rel_day", "date", "ar", "car"]]) if r.path is not None else [],
        }
    hist = prices.reset_index().rename(columns={prices.index.name or "index": "date"})
    return clean({
        "ticker": req.ticker,
        "harga": hist[["date", "close", "volume"]],
        "peristiwa": tbl,
        "detail": detail,
        "per_kategori": aggregate_by(results, events, "kategori", (-1, 1), cfg),
    })


@app.post("/api/event-study")
def api_event_study(req: EventStudyReq) -> dict:
    req.ticker = req.ticker.strip().upper()
    events = _events_for(req)
    start = (events["tanggal"].min() - pd.Timedelta(days=400)).date().isoformat()
    try:
        stock, market = harga_yf(req.ticker, start), harga_yf(data.BENCHMARK, start)
    except Exception as e:  # noqa: BLE001
        raise _fail(e) from e
    return event_study(req, stock, market)


# ---------- Stockbit ----------
@app.get("/api/stockbit")
def api_stockbit(url: str) -> dict:
    try:
        stockbit.post_id(url)
    except ValueError as e:
        raise _fail(e, 400) from e
    try:
        post = stockbit.fetch_post(url)
    except Exception as e:  # noqa: BLE001
        raise _fail(e) from e
    return clean({**post, "baris_berita": stockbit.to_news_rows(post), "baris_peristiwa": stockbit.to_event_row(post)})


# ---------- penelusuran rumor ----------
class RumorReq(BaseModel):
    kode: str
    nama: str = ""
    kata: str = ""
    tanggal: str | None = None
    urls: list[str] = []
    dengan_harga: bool = True


def hasil_rumor(h: penelusuran.Hasil) -> dict:
    lini = dict(h.lini)
    ph = lini.pop("per_hari", pd.DataFrame())
    vol = dict(h.volume)
    tabel = vol.pop("tabel", pd.DataFrame())
    return clean({
        "kode": h.kode, "query": h.query, "berita": h.berita.drop(columns=["tautan"], errors="ignore"),
        "linimasa": lini,
        "per_hari": ph.reset_index().rename(columns={"terbit": "tanggal"}) if len(ph) else [],
        "artikel": [{"url": a.url, "judul": a.judul, "terbit": a.terbit, "penulis": a.penulis, "media": i[0], **an}
                    for a, an, i in h.artikel],
        "bantahan": h.bantahan,
        "kepemilikan_judul": h.kepemilikan_judul,
        "keterbukaan": h.keterbukaan if h.keterbukaan is not None else [],
        "volume": {**vol, "tabel": tabel.reset_index().rename(columns={"index": "tanggal", "Date": "tanggal"})
                   if len(tabel) else []},
        "siapa_untung": h.untung,
        "markdown": penelusuran.laporan_md(h),
    })


@app.post("/api/rumor")
def api_rumor(req: RumorReq) -> dict:
    kode = req.kode.strip().upper()
    harga = None
    if req.dengan_harga:
        start = (pd.Timestamp(req.tanggal or pd.Timestamp.today()) - pd.Timedelta(days=400)).date().isoformat()
        try:
            s, m = harga_yf(kode, start), harga_yf(data.BENCHMARK, start)
            harga = (s["close"], s["volume"], m["close"])
        except Exception:  # noqa: BLE001 - laporan tetap jalan tanpa harga
            harga = None
    ket = DATA / f"keterbukaan_{kode}.csv"
    try:
        h = penelusuran.telusuri(kode, req.nama, req.kata, req.tanggal, req.urls,
                                 str(ket) if ket.exists() else None, harga)
    except Exception as e:  # noqa: BLE001
        raise _fail(e) from e
    return hasil_rumor(h)


# ---------- dampak BBM ----------
def _bbm_module():
    spec = importlib.util.spec_from_file_location("bbm_kenaikan", ROOT / "analisis" / "bbm_kenaikan.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@app.get("/api/bbm")
def api_bbm(unduh: bool = False) -> dict:
    """Event study portofolio kenaikan BBM 2013/2014/2022. Memakai cache output/bbm; unduh=true untuk mengunduh bila belum ada."""
    mod = _bbm_module()
    cache = ROOT / "output" / "bbm"
    if not (cache / "close.csv").exists() and not unduh:
        raise HTTPException(409, "Data harga BBM belum diunduh. Klik 'Unduh data' (sekitar 1 menit).")
    cache.mkdir(parents=True, exist_ok=True)
    try:
        close, vol, market = mod.unduh(cache)
        porto = mod.per_portofolio(close, vol, market)
    except Exception as e:  # noqa: BLE001
        raise _fail(e) from e
    intr = sorted(cache.glob("intraday_*.csv"))
    return clean({
        "kelompok": mod.KELOMPOK, "peristiwa": [{"id": a, "tanggal": b, "jam": c, "keterangan": d} for a, b, c, d in mod.PERISTIWA],
        "portofolio": porto,
        "intraday": {"tanggal": intr[-1].stem.split("_", 1)[1], "data": pd.read_csv(intr[-1])} if intr else None,
    })


# ---------- WhatsApp (salin-tempel) ----------
class WaReq(BaseModel):
    saluran: str
    teks: str
    waktu: str | None = Field(None, description="waktu bila tempelan tanpa cap waktu, mis. 2026-12-17T09:15")


WA_CSV = DATA / "berita_whatsapp.csv"


@app.get("/api/whatsapp/saluran")
def wa_saluran() -> list:
    return [{"kunci": k, "nama": n, "url": u, "jenis": j, "catatan": c} for k, (n, u, j, c) in whatsapp.SALURAN.items()]


def _wa(req: WaReq) -> pd.DataFrame:
    if not req.teks.strip():
        raise HTTPException(400, "Tempel teks pesan terlebih dahulu")
    return whatsapp.urai(req.teks, req.saluran, pd.Timestamp(req.waktu) if req.waktu else None)


@app.post("/api/whatsapp/urai")
def wa_urai(req: WaReq) -> dict:
    df = _wa(req)
    return clean({"pesan": df, "berita": whatsapp.ke_berita(df)})


@app.post("/api/whatsapp/simpan")
def wa_simpan(req: WaReq) -> dict:
    df = _wa(req)
    n = stockbit.append_csv(whatsapp.ke_berita(df), WA_CSV)
    return {"ditambahkan": n, "berkas": f"data/{WA_CSV.name}"}


# ---------- Smart Money (file Ringkasan Saham BEI) ----------
# Satu penyimpanan untuk dua tampilan: penyaring cepat di tab ini dan Smart Money Swing Tool lengkap
# (folder smart-money-web/, dipasang di /smart-money). Semua file Ringkasan Saham masuk ke database
# SQLite milik Swing Tool; penyaring cepat membaca dari situ.
SM_MAX_BYTES = 20 * 1024 * 1024
SMW_DIR = ROOT / "smart-money-web"
smw = None  # modul app Swing Tool, bila tersedia


def _muat_smw():
    """Muat Flask app Smart Money Swing Tool sebagai modul 'smw_app' (namanya bentrok dengan app.py di akar)."""
    import importlib.util
    import sys

    if not (SMW_DIR / "app.py").exists():
        return None
    os.environ.setdefault("SMW_BERITA_DIR", str(DATA))  # berita & isu dashboard ikut tampil di chart Swing Tool
    if str(SMW_DIR) not in sys.path:
        sys.path.append(str(SMW_DIR))
    spec = importlib.util.spec_from_file_location("smw_app", SMW_DIR / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["smw_app"] = mod
    spec.loader.exec_module(mod)
    mod.AUTH_PASS = ""  # login sudah ditangani middleware dashboard
    mod.siapkan_data()
    return mod


try:
    smw = _muat_smw()
except Exception as e:  # noqa: BLE001 - dashboard tetap jalan tanpa Swing Tool
    print("Smart Money Swing Tool tidak dimuat:", e, flush=True)

_SM_KOLOM_DB = {"sebelumnya": "prev", "frekuensi": "frek", "foreign_sell": "f_sell", "foreign_buy": "f_buy",
                "nonreg_volume": "nr_vol", "nonreg_nilai": "nr_val", "nonreg_frek": "nr_frek"}


def _sm_riwayat() -> pd.DataFrame:
    if smw is None:
        return smart_money.muat_riwayat(smart_money.RIWAYAT)
    df = smw.db.query_df("SELECT * FROM ringkasan")
    if df.empty:
        return pd.DataFrame(columns=["tanggal", *smart_money.KOLOM.values()])
    df = df.rename(columns=_SM_KOLOM_DB)
    df["tanggal"] = pd.to_datetime(df["tanggal"])
    return df[["tanggal", *smart_money.KOLOM.values()]].sort_values(["kode", "tanggal"]).reset_index(drop=True)


def _sm_hasil(tanggal: str | None) -> dict:
    riw = _sm_riwayat()
    try:
        h = smart_money.saring(riw, tanggal)
    except Exception as e:  # noqa: BLE001
        raise _fail(e, 400) from e
    return h


@app.get("/api/smart-money")
def sm_hasil(tanggal: str | None = None) -> dict:
    h = _sm_hasil(tanggal)
    return clean({
        "tanggal": h["tanggal"], "hari": h["hari"], "n_hari": h["n_hari"],
        "min_hari_multi": smart_money.MIN_HARI_MULTI,
        "harian": h["harian"], "multi": h["multi"],
        "kriteria_harian": smart_money.KRITERIA_HARIAN, "kriteria_multi": smart_money.KRITERIA_MULTI,
        "parameter": {"min_nilai": smart_money.MIN_NILAI, "min_frek": smart_money.MIN_FREK,
                      "min_harga": smart_money.MIN_HARGA},
    })


@app.post("/api/smart-money/unggah")
async def sm_unggah(request: Request, nama: str = "") -> dict:
    """Body = isi file xlsx mentah (Content-Type application/octet-stream)."""
    isi = await request.body()
    if not isi:
        raise HTTPException(400, "File kosong")
    if len(isi) > SM_MAX_BYTES:
        raise HTTPException(413, "File terlalu besar (maks. 20 MB)")
    try:
        if smw is not None:
            if not nama.lower().endswith((".xlsx", ".xls", ".csv")):
                nama = (nama or "Ringkasan Saham") + ".xlsx"
            r = smw.ingest.impor_ringkasan(io.BytesIO(isi), nama)
            tgl, n = r["tanggal"], r["baris"]
        else:
            df = smart_money.muat_file(isi)
            smart_money.perbarui_riwayat([df], smart_money.RIWAYAT)
            tgl, n = df.tanggal.iloc[0], len(df)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"{nama or 'File'}: {e}") from e
    return clean({"nama": nama, "tanggal": str(tgl)[:10], "saham": n,
                  "hari_riwayat": int(_sm_riwayat()["tanggal"].nunique())})


@app.get("/api/smart-money/unduh")
def sm_unduh(tanggal: str | None = None) -> Response:
    h = _sm_hasil(tanggal)
    if h["tanggal"] is None:
        raise HTTPException(404, "Belum ada riwayat; unggah file Ringkasan Saham dulu")
    nama = f"kandidat_{h['tanggal']:%Y%m%d}.xlsx"
    return Response(smart_money.ke_excel(h), headers={"Content-Disposition": f'attachment; filename="{nama}"'},
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------- halaman ----------
@app.get("/vendor/plotly.min.js", include_in_schema=False)
def plotly_js() -> FileResponse:
    """plotly.js dari paket Python plotly (sudah di requirements), jadi dashboard tidak butuh CDN."""
    import plotly

    return FileResponse(Path(plotly.__file__).parent / "package_data" / "plotly.min.js", media_type="text/javascript")


app.mount("/static", StaticFiles(directory=STATIC), name="static")

if smw is not None:
    from a2wsgi import WSGIMiddleware

    @app.get("/smart-money", include_in_schema=False)
    def smw_slash() -> Response:
        return Response(status_code=307, headers={"Location": "/smart-money/"})

    app.mount("/smart-money", WSGIMiddleware(smw.app), name="smart-money")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")
