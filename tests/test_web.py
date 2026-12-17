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
