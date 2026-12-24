"""Smart Money Swing Tool – web app lokal.

Lokal:      python app.py   lalu buka http://127.0.0.1:5000
Produksi:   gunicorn app:app  (port dari $PORT; set DASHBOARD_PASSWORD untuk login)
Alat bantu analisis pribadi, BUKAN rekomendasi beli/jual.
"""
import io
import base64
import math
import os
import secrets
import threading
import webbrowser

import numpy as np
import pandas as pd
from flask import Flask, Response, jsonify, request, send_from_directory

from core import backtest, broker, db, ingest, settings
from core import sinyal as sg

BASE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(settings.DATA_DIR, "inbox")
app = Flask(__name__, static_folder="static", static_url_path="/static")
app.json.sort_keys = False  # pertahankan urutan kriteria & kurva broker
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("SMW_MAX_UPLOAD_MB", 50)) * 1024 * 1024

# Login untuk deploy publik: set DASHBOARD_PASSWORD (dan DASHBOARD_USER, bawaan "admin").
# Tanpa password, siapa pun yang tahu URL bisa melihat dan mengubah data Anda.
AUTH_USER = os.environ.get("DASHBOARD_USER", "admin")
AUTH_PASS = os.environ.get("DASHBOARD_PASSWORD", "")
PUBLIC_PATHS = {"/healthz"}


@app.before_request
def _cek_login():
    if not AUTH_PASS or request.path in PUBLIC_PATHS:
        return None
    hdr = request.headers.get("Authorization", "")
    if hdr.startswith("Basic "):
        try:
            user, _, pw = base64.b64decode(hdr[6:]).decode("utf-8").partition(":")
        except Exception:  # noqa: BLE001
            user, pw = "", ""
        if secrets.compare_digest(user, AUTH_USER) and secrets.compare_digest(pw, AUTH_PASS):
            return None
    return Response("Butuh login", 401, {"WWW-Authenticate": 'Basic realm="Smart Money Swing Tool"'})


@app.after_request
def _header_aman(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")  # boleh disematkan di dashboard (asal sama)
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp


@app.errorhandler(413)
def _terlalu_besar(_e):
    return jsonify({"error": "File terlalu besar"}), 413

_cache = {"key": None, "df": None}
_lock = threading.Lock()


# ---------------------------------------------------------------- util
def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else f
    return o


def ok(data):
    return jsonify(_clean(data))


def panel():
    """Seluruh riwayat + sinyal, di-cache sampai data atau pengaturan berubah."""
    s = settings.load()
    with db.connect() as con:
        meta = con.execute("SELECT COUNT(*), MAX(tanggal) FROM ringkasan").fetchone()
    key = (meta[0], meta[1], repr(sorted(s.items())))
    with _lock:
        if _cache["key"] != key:
            raw = db.query_df("SELECT * FROM ringkasan")
            _cache["df"] = sg.hitung_sinyal(raw, s) if len(raw) else pd.DataFrame()
            _cache["key"] = key
        return _cache["df"], s


def daftar_tanggal():
    return db.query_df("SELECT DISTINCT tanggal FROM ringkasan ORDER BY tanggal")["tanggal"].tolist()


# ---------------------------------------------------------------- halaman
@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.route("/")
def index():
    return send_from_directory(os.path.join(BASE, "static"), "index.html")


# ---------------------------------------------------------------- berita dari dashboard
# Bila dipasang di dalam dashboard Event Impact Tracker, SMW_BERITA_DIR menunjuk ke folder data/ dashboard.
BERITA_DIR = os.environ.get("SMW_BERITA_DIR", "")
_SUMBER_LUAR = [  # (berkas, label sumber, kolom label)
    ("isu_publik.csv", "Isu publik", "tingkat"),
    ("berita_positif.csv", "Berita", "sumber_jenis"),
    ("berita_whatsapp.csv", "WhatsApp", "sumber_jenis"),
]


def berita_luar(kode, n=15):
    if not BERITA_DIR:
        return []
    out = []
    for nama, sumber, kol_label in _SUMBER_LUAR:
        p = os.path.join(BERITA_DIR, nama)
        if not os.path.exists(p):
            continue
        try:
            b = pd.read_csv(p, dtype=str).fillna("")
        except Exception:  # noqa: BLE001
            continue
        if "kode" not in b:
            continue
        cocok = b["kode"].str.upper().str.split(r"[,;\s]+").apply(lambda ks: kode in ks)
        if "terdampak" in b:
            cocok |= b["terdampak"].str.upper().str.contains(rf"\b{kode}\b", regex=True)
        for r in b[cocok].to_dict("records"):
            out.append({"tanggal": r.get("tanggal", ""), "judul": r.get("judul", ""), "url": r.get("url") or r.get("sumber", ""),
                        "sentimen": r.get("sentimen", ""), "sumber": sumber, "label": r.get(kol_label, "")})
    out.sort(key=lambda r: r["tanggal"], reverse=True)
    return out[:n]


# ---------------------------------------------------------------- data
@app.get("/api/status")
def api_status():
    s = settings.load()
    tgl = daftar_tanggal()
    nb = db.query_df("SELECT COUNT(*) n, COUNT(DISTINCT kode) k FROM broker").iloc[0]
    return ok({
        "jumlah_hari": len(tgl), "dari": tgl[0] if tgl else None, "sampai": tgl[-1] if tgl else None,
        "tanggal": tgl[-60:],
        "bolong": ingest.cek_data_bolong(tgl, s.get("hari_libur", [])),
        "broker_baris": int(nb["n"]), "broker_saham": int(nb["k"]), "dashboard": bool(BERITA_DIR),
        "inbox": sorted(f for f in os.listdir(INBOX) if os.path.isfile(os.path.join(INBOX, f)))
        if os.path.isdir(INBOX) else [],
    })


@app.post("/api/impor")
def api_impor():
    jenis = request.form.get("jenis", "ringkasan")
    hasil = []
    for f in request.files.getlist("file"):
        buf = io.BytesIO(f.read())
        try:
            r = ingest.impor_broker(buf, f.filename) if jenis == "broker" else ingest.impor_ringkasan(buf, f.filename)
            hasil.append({**r, "ok": True})
        except Exception as e:  # noqa: BLE001
            hasil.append({"file": f.filename, "ok": False, "error": str(e)})
    return ok(hasil)


@app.post("/api/impor-inbox")
def api_impor_inbox():
    return ok(ingest.impor_folder(INBOX))


# ---------------------------------------------------------------- alarm / screener
KOLOM_TABEL = ["kode", "nama", "grup", "close", "chg", "net_rp", "net_pct_vol", "z_asing", "pos_close",
               "rp_trx", "trx_rel", "nego_pct", "skor_harian", "skor_multi", "skor", "konsisten_p",
               "cum_net_p", "cum_net_m", "akum_ratio", "avg_asing_p", "avg_asing_m", "vs_avg_asing",
               "box_status", "alarm", "serap_panik", "kapitulasi", "nego_cek", "nego_dominan", "lonjakan",
               "averaging_up", "pasif", "likuid", "n_hist", "nilai"]


@app.get("/api/alarm")
def api_alarm():
    df, s = panel()
    if df.empty:
        return ok({"tanggal": None, "baris": []})
    tgl = request.args.get("tanggal") or df["tanggal"].max()
    mode = request.args.get("mode", "alarm")  # alarm | likuid | semua
    hari = df[df["tanggal"] == tgl].copy()
    status = sg.status_alarm(df, tgl)
    beruntun = sg.hari_alarm_beruntun(df, tgl)
    hari["status"] = hari["kode"].map(status).fillna("")
    hari["beruntun"] = hari["kode"].map(beruntun).fillna(0)
    if mode == "alarm":
        sub = hari[hari["alarm"] | (hari["status"] == "keluar")]
    elif mode == "likuid":
        sub = hari[hari["likuid"]]
    else:
        sub = hari
    sub = sub.sort_values(["alarm", "skor", "z_asing"], ascending=[False, False, False])
    sub["peringkat_grup"] = sub.groupby("grup").cumcount() + 1
    beritanya = db.query_df("SELECT kode, dampak, COUNT(*) n FROM berita WHERE kode IS NOT NULL AND kode<>'' "
                            "GROUP BY kode, dampak")
    berita_map = {}
    for r in beritanya.itertuples():
        berita_map.setdefault(r.kode, {})[r.dampak] = r.n
    rows = []
    for r in sub[KOLOM_TABEL + ["status", "beruntun", "peringkat_grup"]].to_dict("records"):
        r["berita"] = berita_map.get(r["kode"], {})
        rows.append(r)
    ringkas = {
        "likuid": int(hari["likuid"].sum()),
        "likuid_asing_beli": int((hari["likuid"] & (hari["net_rp"] > 0)).sum()),
        "alarm": int(hari["alarm"].sum()),
        "baru": sum(1 for v in status.values() if v == "baru"),
        "keluar": sum(1 for v in status.values() if v == "keluar"),
        "breadth_bigcap": float(hari["breadth_bigcap"].iloc[0]) if len(hari) else None,
        "pasif": bool(hari["pasif"].any()) if len(hari) else False,
    }
    return ok({"tanggal": tgl, "ringkas": ringkas, "baris": rows, "ambang": s["alarm_skor_min"]})


@app.get("/api/saham/<kode>")
def api_saham(kode):
    df, s = panel()
    kode = kode.upper()
    d = df[df["kode"] == kode].sort_values("tanggal")
    if d.empty:
        return ok({"error": f"{kode} tidak ada di data"}), 404
    tgl = request.args.get("tanggal") or d["tanggal"].max()
    last = d[d["tanggal"] <= tgl].iloc[-1].to_dict()
    detail = {k: last.get(k) for k in KOLOM_TABEL}
    detail["kriteria"] = {c: bool(last[c]) for c in sg.KRIT_HARIAN + sg.KRIT_MULTI}
    detail["label"] = sg.LABEL
    detail["alasan"] = sg.alasan(last)
    detail["penyeimbang"] = sg.penyeimbang(last)
    detail["box"] = {"hi": last.get("box_hi"), "lo": last.get("box_lo"), "status": last.get("box_status")}

    candles = [{"time": r.tanggal, "open": r.open, "high": r.high, "low": r.low, "close": r.close}
               for r in d.itertuples()]
    vol = [{"time": r.tanggal, "value": r.volume / 100,
            "color": "rgba(76,175,80,.45)" if r.close >= r.sebelumnya else "rgba(235,87,87,.45)"}
           for r in d.itertuples()]
    net = [{"time": r.tanggal, "value": r.net_rp / 1e9,
            "color": "#4caf50" if r.net_rp >= 0 else "#eb5757"} for r in d.itertuples()]
    cum = d["net_org"].cumsum() / 1e9
    cum_line = [{"time": t, "value": v} for t, v in zip(d["tanggal"], cum)]
    avg_m = [{"time": t, "value": v} for t, v in zip(d["tanggal"], d["avg_asing_m"]) if pd.notna(v)]
    avg_p = [{"time": t, "value": v} for t, v in zip(d["tanggal"], d["avg_asing_p"]) if pd.notna(v)]
    markers = []
    for r in d.itertuples():
        if r.nego_cek:
            markers.append({"time": r.tanggal, "position": "aboveBar", "color": "#f2c94c", "shape": "circle",
                            "text": f"N {r.nego_pct:.0%}"})
        if r.serap_panik:
            markers.append({"time": r.tanggal, "position": "belowBar", "color": "#4caf50", "shape": "arrowUp",
                            "text": "Serap"})
        if r.kapitulasi:
            markers.append({"time": r.tanggal, "position": "aboveBar", "color": "#eb5757", "shape": "arrowDown",
                            "text": "Kapit"})
        if r.alarm:
            markers.append({"time": r.tanggal, "position": "belowBar", "color": "#f2994a", "shape": "square",
                            "text": "A"})
        if r.lonjakan:
            markers.append({"time": r.tanggal, "position": "aboveBar", "color": "#9b51e0", "shape": "circle",
                            "text": "5x"})
    markers.sort(key=lambda m: m["time"])

    dari = request.args.get("broker_dari") or d["tanggal"].iloc[max(0, len(d) - int(s["horizon_menengah"]))]
    br = broker.analisis(kode, dari, tgl)

    # heatmap konsistensi: net asing organik per minggu (4) dan per hari (5), dinormalisasi thd rata2 nilai harian
    d2 = d[d["tanggal"] <= tgl].tail(20).copy()
    avg_nilai = d[d["tanggal"] <= tgl].tail(20)["nilai"].mean() or 1
    d2["norm"] = d2["net_org"] / avg_nilai
    harian = [{"tanggal": r.tanggal, "nilai": r.norm} for r in d2.tail(5).itertuples()]
    mingguan = []
    for i in range(4):
        blk = d2.iloc[len(d2) - 5 * (i + 1): len(d2) - 5 * i] if len(d2) >= 5 * (i + 1) else None
        if blk is not None and len(blk):
            mingguan.append({"minggu": f"{blk['tanggal'].iloc[0]} – {blk['tanggal'].iloc[-1]}",
                             "nilai": float(blk["norm"].sum())})
    mingguan.reverse()

    berita = db.query_df("SELECT * FROM berita WHERE kode=? ORDER BY tanggal DESC LIMIT 10", [kode])
    return ok({
        "kode": kode, "nama": last.get("nama"), "tanggal": tgl, "detail": detail,
        "candles": candles, "volume": vol, "net": net, "cum": cum_line, "avg_m": avg_m, "avg_p": avg_p,
        "markers": markers, "broker": br, "broker_dari": dari,
        "heatmap": {"harian": harian, "mingguan": mingguan},
        "berita": berita.to_dict("records"),
        "dashboard": bool(BERITA_DIR), "berita_luar": berita_luar(kode),
    })


@app.get("/api/kode")
def api_kode():
    return ok(db.query_df("SELECT DISTINCT kode FROM ringkasan ORDER BY kode")["kode"].tolist())


@app.get("/api/backtest")
def api_backtest():
    df, s = panel()
    if df.empty:
        return ok({"error": "Belum ada data"})
    return ok(backtest.jalankan(df, s))


# ---------------------------------------------------------------- pengaturan
@app.get("/api/pengaturan")
def api_get_pengaturan():
    return ok({"nilai": settings.load(), "default": settings.DEFAULT})


@app.post("/api/pengaturan")
def api_set_pengaturan():
    body = request.get_json(force=True)
    if body.get("reset"):
        if os.path.exists(settings.SETTINGS_PATH):
            os.remove(settings.SETTINGS_PATH)
        return ok(settings.load())
    return ok(settings.save(body))


# ---------------------------------------------------------------- CRUD berita / watchlist / jurnal
TABEL_CRUD = {
    "berita": ["tanggal", "sektor", "kode", "judul", "sumber", "url", "dampak", "status", "catatan"],
    "jurnal": ["kode", "tgl_masuk", "harga_masuk", "lot", "stop", "target1", "target2", "tgl_keluar",
               "harga_keluar", "patuh_stop", "dari_alarm", "catatan"],
}


@app.get("/api/<tabel>")
def api_list(tabel):
    if tabel == "watchlist":
        wl = db.query_df("SELECT * FROM watchlist ORDER BY ditambah DESC")
        df, _ = panel()
        if not df.empty and len(wl):
            last = df[df["tanggal"] == df["tanggal"].max()].set_index("kode")
            for c in ["close", "chg", "skor", "alarm", "avg_asing_m", "vs_avg_asing"]:
                wl[c] = wl["kode"].map(last[c]) if c in last else None
        return ok(wl.replace({np.nan: None}).to_dict("records"))
    if tabel not in TABEL_CRUD:
        return ok({"error": "tabel tidak dikenal"}), 404
    order = "tanggal DESC" if tabel == "berita" else "tgl_masuk DESC"
    return ok(db.query_df(f"SELECT * FROM {tabel} ORDER BY {order}, id DESC").replace({np.nan: None}).to_dict("records"))


@app.post("/api/<tabel>")
def api_add(tabel):
    b = request.get_json(force=True)
    if tabel == "watchlist":
        db.execute("INSERT OR REPLACE INTO watchlist (kode, ditambah, alasan, titik_batal) VALUES (?,?,?,?)",
                   (b["kode"].upper(), b.get("ditambah") or pd.Timestamp.today().date().isoformat(),
                    b.get("alasan", ""), b.get("titik_batal") or None))
        return ok({"ok": True})
    if tabel not in TABEL_CRUD:
        return ok({"error": "tabel tidak dikenal"}), 404
    cols = TABEL_CRUD[tabel]
    vals = [(b.get(c) if b.get(c) != "" else None) for c in cols]
    if b.get("id"):
        db.execute(f"UPDATE {tabel} SET {','.join(c + '=?' for c in cols)} WHERE id=?", (*vals, b["id"]))
        return ok({"id": b["id"]})
    return ok({"id": db.execute(f"INSERT INTO {tabel} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)})


@app.delete("/api/<tabel>/<key>")
def api_del(tabel, key):
    if tabel == "watchlist":
        db.execute("DELETE FROM watchlist WHERE kode=?", (key.upper(),))
    elif tabel in TABEL_CRUD:
        db.execute(f"DELETE FROM {tabel} WHERE id=?", (int(key),))
    return ok({"ok": True})


@app.get("/api/sentimen")
def api_sentimen():
    """Sentimen per sektor. Rumor/kabar grup TIDAK dihitung. Wacana diberi bobot 0,5."""
    b = db.query_df("SELECT sektor, dampak, status FROM berita")
    if b.empty:
        return ok([])
    b = b[b["status"] != "Rumor"]
    b["bobot"] = b["status"].map({"Fakta": 1.0, "Analisis": 0.75, "Wacana": 0.5}).fillna(0.5)
    b["skor"] = b["dampak"].map({"positif": 1, "negatif": -1}).fillna(0) * b["bobot"]
    g = b.groupby("sektor").agg(skor=("skor", "sum"), n=("skor", "size"),
                                pos=("dampak", lambda x: (x == "positif").sum()),
                                neg=("dampak", lambda x: (x == "negatif").sum()))
    g["indeks"] = g["skor"] / g["n"]
    return ok(g.reset_index().sort_values("indeks", ascending=False).to_dict("records"))


def buka_browser():
    webbrowser.open("http://127.0.0.1:5000")


def siapkan_data():
    """Impor isi inbox. Bila SMW_DEMO=1 dan database masih kosong, isi dengan data contoh sintetis."""
    os.makedirs(INBOX, exist_ok=True)
    if os.environ.get("SMW_DEMO") == "1":
        with db.connect() as con:
            kosong = con.execute("SELECT COUNT(*) FROM ringkasan").fetchone()[0] == 0
        if kosong:
            from tools import buat_data_contoh
            buat_data_contoh.main(["--out", INBOX, "--hari", os.environ.get("SMW_DEMO_HARI", "90")])
    hasil = ingest.impor_folder(INBOX)
    for h in hasil:
        print(("OK   " if h["ok"] else "GAGAL"), h["file"], h.get("error", ""), flush=True)
    return hasil


if __name__ == "__main__":
    siapkan_data()
    port = int(os.environ.get("PORT") or os.environ.get("SMW_PORT", 5000))
    server = bool(os.environ.get("PORT"))  # di hosting: dengar di semua antarmuka, tanpa buka browser
    if not server and os.environ.get("SMW_NO_BROWSER") != "1":
        threading.Timer(1.2, buka_browser).start()
    app.run(host="0.0.0.0" if server else "127.0.0.1", port=port, debug=False)
