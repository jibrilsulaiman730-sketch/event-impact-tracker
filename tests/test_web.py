import numpy as np
import pandas as pd
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from eit import penelusuran  # noqa: E402
from web import server  # noqa: E402

client = TestClient(server.app)


def fake_prices(symbol, start):
    rng = np.random.default_rng(abs(hash(symbol)) % 2**32)
    idx = pd.bdate_range("2025-06-01", "2026-12-31")
    close = 1000 * np.cumprod(1 + rng.normal(0, 0.01, len(idx)))
    return pd.DataFrame({"close": close, "volume": 1e6}, index=idx)


def test_index_and_static():
    r = client.get("/")
    assert r.status_code == 200 and "Event Impact" in r.text
    assert client.get("/static/app.js").status_code == 200


def test_ringkasan_isu_laporan():
    r = client.get("/api/ringkasan").json()
    assert "ADHI" in r["emiten_dengan_peristiwa"] and r["jumlah_isu"] > 0
    assert client.get("/api/isu").json()["isu"]
    assert client.get("/api/berita").status_code == 200
    nama = r["laporan"][0]
    assert client.get(f"/api/laporan/{nama}").json()["isi"].startswith("#")
    assert client.get("/api/laporan/..%2Fapp.py").status_code == 404


def test_event_study(monkeypatch):
    monkeypatch.setattr(server, "harga_yf", fake_prices)
    r = client.post("/api/event-study", json={"ticker": "adhi"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ticker"] == "ADHI" and len(body["harga"]) > 100
    ids = [p["id"] for p in body["peristiwa"]]
    assert ids and set(ids) == set(body["detail"])
    ok = [d for d in body["detail"].values() if d["status"] == "ok"]
    assert ok and ok[0]["cars"] and ok[0]["path"]


def test_event_study_custom_csv_and_errors(monkeypatch):
    monkeypatch.setattr(server, "harga_yf", fake_prices)
    csv = "id,tanggal,judul\nX1,2026-10-01,Contoh\n"
    r = client.post("/api/event-study", json={"ticker": "ZZZZ", "events_csv": csv})
    assert r.status_code == 200 and r.json()["peristiwa"][0]["id"] == "X1"
    assert client.post("/api/event-study", json={"ticker": "ZZZZ"}).status_code == 400


def test_stockbit(monkeypatch):
    post = {"postid": "1", "url": "https://stockbit.com/post/1", "username": "u", "nama": "U", "resmi": False,
            "tanggal": "2026-12-15", "jam": "12:05", "judul": "Judul", "isi": "Isi", "kode": ["BBRI"],
            "sumber_asli": "", "sentimen": "netral", "klaim_samar": [], "likes": 1, "balasan": 0, "gambar": []}
    monkeypatch.setattr(server.stockbit, "fetch_post", lambda url: post)
    r = client.get("/api/stockbit", params={"url": "https://stockbit.com/post/1"}).json()
    assert r["baris_berita"][0]["id"] == "SB1-BBRI" and r["baris_peristiwa"][0]["id"] == "SB1"
    assert client.get("/api/stockbit", params={"url": "https://example.com"}).status_code == 400


def test_rumor(monkeypatch):
    news = penelusuran.parse_rss(
        "<rss><item><title>Tokyu Masuk DGIK - Kontan</title><link>x</link><pubDate>Wed, 04 Nov 2026 03:15:00 GMT</pubDate>"
        '<source url="https://investasi.kontan.co.id">Kontan</source></item></rss>')
    monkeypatch.setattr(penelusuran, "google_news", lambda q: news)
    monkeypatch.setattr(penelusuran, "ambil_artikel", lambda u: penelusuran.Artikel(url=u, galat="offline"))
    monkeypatch.setattr(server, "harga_yf", fake_prices)
    r = client.post("/api/rumor", json={"kode": "dgik", "kata": "Tokyu", "tanggal": "2026-11-04"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["linimasa"]["pertama"]["media"] == "Kontan"
    assert b["volume"]["status"] == "ok" and b["siapa_untung"] and b["markdown"].startswith("# Penelusuran")


def test_healthz_and_optional_password(monkeypatch):
    assert client.get("/healthz").json() == {"status": "ok"}
    monkeypatch.setattr(server, "AUTH_PASS", "rahasia")
    assert client.get("/api/ringkasan").status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/api/ringkasan", auth=("admin", "salah")).status_code == 401
    assert client.get("/api/ringkasan", auth=("admin", "rahasia")).status_code == 200


def test_whatsapp_api(monkeypatch, tmp_path):
    assert len(client.get("/api/whatsapp/saluran").json()) == 4
    body = {"saluran": "stockbit", "teks": "[17/12/26 09.15] Stockbit: $BBRI bagikan dividen"}
    r = client.post("/api/whatsapp/urai", json=body).json()
    assert r["pesan"][0]["kode"] == "BBRI" and r["berita"][0]["id"].endswith("-BBRI")
    monkeypatch.setattr(server, "WA_CSV", tmp_path / "berita_whatsapp.csv")
    assert client.post("/api/whatsapp/simpan", json=body).json()["ditambahkan"] == 1
    assert client.post("/api/whatsapp/simpan", json=body).json()["ditambahkan"] == 0
    assert client.post("/api/whatsapp/urai", json={"saluran": "stockbit", "teks": " "}).status_code == 400


# ---------- Smart Money: penyaring cepat & Swing Tool lengkap memakai data yang sama ----------
def _ringkasan_xlsx(tgl: str, n: int = 30) -> bytes:
    import io

    rng = np.random.default_rng(int(tgl.replace("-", "")) % 1000)
    harga = rng.uniform(200, 5000, n).round()
    vol = rng.uniform(5e6, 5e7, n).round(-2)
    df = pd.DataFrame({
        "No": range(1, n + 1), "Kode Saham": [f"ZT{i:02d}" for i in range(n)],
        "Nama Perusahaan": [f"PT Uji {i} Tbk" for i in range(n)],
        "Sebelumnya": harga, "Open Price": harga, "Tanggal Perdagangan Terakhir": pd.Timestamp(tgl).strftime("%d %b %Y"),
        "Tertinggi": harga * 1.02, "Terendah": harga * 0.98, "Penutupan": harga * 1.01,
        "Volume": vol, "Nilai": vol * harga, "Frekuensi": 1000, "Listed Shares": 1e10,
        "Foreign Sell": vol * 0.1, "Foreign Buy": vol * 0.3,
        "Non Regular Volume": 0, "Non Regular Value": 0, "Non Regular Frequency": 0,
    })
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()


def test_smart_money_terpasang_dan_satu_data():
    if server.smw is None:
        pytest.skip("smart-money-web tidak tersedia")
    assert client.get("/smart-money", follow_redirects=False).status_code == 307
    r = client.get("/smart-money/")
    assert r.status_code == 200 and 'src="static/app.js"' in r.text
    assert client.get("/smart-money/static/app.js").status_code == 200

    r = client.post("/api/smart-money/unggah?nama=Ringkasan%20Saham-20261210.xlsx",
                    content=_ringkasan_xlsx("2026-12-10"), headers={"Content-Type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    assert r.json()["tanggal"] == "2026-12-10"

    st = client.get("/smart-money/api/status").json()  # Swing Tool melihat file yang diunggah lewat tab dashboard
    assert "2026-12-10" in st["tanggal"] and st["dashboard"] is True
    h = client.get("/api/smart-money").json()
    assert h["tanggal"].startswith("2026-12-10") and len(h["harian"]) > 0

    s = client.get("/smart-money/api/saham/ZT00").json()
    assert s["kode"] == "ZT00" and "berita_luar" in s
