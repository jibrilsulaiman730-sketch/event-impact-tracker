import io

import pandas as pd
import pytest

from eit import smart_money as sm

BULAN_ID = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agt", "Sep", "Okt", "Nov", "Des"]


def ringkasan(tgl: pd.Timestamp, asing_akum: float = 3e6, lonjak: float = 1.0) -> pd.DataFrame:
    """Tiruan file Ringkasan Saham BEI: AKUM diakumulasi asing, JUAL dilepas asing, TIPIS tidak likuid."""
    rows = []
    for kode, close, fb, fs, nr_val in [
        ("AKUM", 1000, asing_akum + 2e6, 2e6, 2e9),
        ("JUAL", 2000, 1e6, 6e6, 0),
        ("TIPIS", 500, 5e6, 0, 0),
    ]:
        vol = 2e7 if kode != "TIPIS" else 1e5
        if kode == "AKUM":
            vol *= lonjak  # volume & nilai per transaksi naik pada frekuensi sama
        rows.append({
            "No": len(rows) + 1, "Kode Saham": kode, "Nama Perusahaan": f"PT {kode} Tbk",
            "Sebelumnya": close, "Tertinggi": close * 1.02, "Terendah": close * 0.99, "Penutupan": close * 1.015,
            "Volume": vol, "Nilai": vol * close, "Frekuensi": 3000 if kode != "TIPIS" else 20,
            "Foreign Sell": fs, "Foreign Buy": fb, "Non Regular Volume": nr_val / close,
            "Non Regular Value": nr_val, "Non Regular Frequency": 2 if nr_val else 0,
            "Tanggal Perdagangan Terakhir": f"{tgl.day:02d} {BULAN_ID[tgl.month - 1]} {tgl.year}",
        })
    return pd.DataFrame(rows)


def xlsx(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def test_muat_file_tanggal_indonesia():
    df = sm.muat_file(xlsx(ringkasan(pd.Timestamp("2026-12-11"))))
    assert df.tanggal.iloc[0] == pd.Timestamp("2026-12-11")
    assert set(df.kode) == {"AKUM", "JUAL", "TIPIS"}


def test_muat_file_bukan_ringkasan():
    with pytest.raises(ValueError, match="Kode Saham"):
        sm.muat_file(xlsx(pd.DataFrame({"a": [1]})))


def test_saring_harian_dan_multi(tmp_path):
    path = tmp_path / "riw.csv"
    hari = pd.bdate_range("2026-12-01", periods=6)
    for t in hari[:4]:
        riw = sm.perbarui_riwayat([sm.muat_file(xlsx(ringkasan(t)))], path)
    h = sm.saring(riw)
    assert list(h["harian"].kode) == ["AKUM"]          # JUAL net jual, TIPIS tidak likuid
    assert "asing_beli" in h["harian"].kriteria.iloc[0] and "ada_nego" in h["harian"].kriteria.iloc[0]
    assert h["multi"] is None and h["n_hari"] == 4

    # unggah ulang hari yang sama tidak menggandakan
    riw = sm.perbarui_riwayat([sm.muat_file(xlsx(ringkasan(hari[3])))], path)
    assert riw.tanggal.nunique() == 4 and len(riw) == 12

    for t in hari[4:]:
        riw = sm.perbarui_riwayat([sm.muat_file(xlsx(ringkasan(t, lonjak=1.6 if t == hari[-1] else 1.0)))], path)
    h = sm.saring(riw)
    assert h["n_hari"] == 6 and "AKUM" in set(h["multi"].kode)
    assert "asing_konsisten" in h["multi"].set_index("kode").loc["AKUM", "kriteria"]
    # saring hari sebelumnya
    assert sm.saring(riw, "2026-12-04")["n_hari"] == 4
    assert sm.ke_excel(h)[:2] == b"PK"


def test_riwayat_kosong(tmp_path):
    h = sm.saring(sm.muat_riwayat(tmp_path / "x.csv"))
    assert h["tanggal"] is None and h["harian"].empty


def test_api_smart_money(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from web import server

    if server.smw is not None:  # penyimpanan bersama dengan Swing Tool: database SQLite sementara
        monkeypatch.setattr(server.smw.db, "DB_PATH", str(tmp_path / "smw.db"))
    else:
        monkeypatch.setattr(server.smart_money, "RIWAYAT", tmp_path / "riw.csv")
    c = TestClient(server.app)
    assert c.get("/api/smart-money").json()["tanggal"] is None
    assert c.get("/api/smart-money/unduh").status_code == 404
    assert c.post("/api/smart-money/unggah", content=b"bukan excel").status_code == 400

    r = c.post("/api/smart-money/unggah?nama=a.xlsx", content=xlsx(ringkasan(pd.Timestamp("2026-12-11"))),
               headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200 and r.json()["saham"] == 3
    j = c.get("/api/smart-money").json()
    assert j["tanggal"].startswith("2026-12-11") and j["harian"][0]["kode"] == "AKUM" and j["multi"] is None
    d = c.get("/api/smart-money/unduh")
    assert d.status_code == 200 and "kandidat_20261211.xlsx" in d.headers["content-disposition"]
