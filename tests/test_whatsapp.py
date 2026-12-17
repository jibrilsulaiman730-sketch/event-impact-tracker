import pandas as pd

from eit import whatsapp as W

CODES = {"BBRI", "TLKM", "DEWA", "GOTO"}
MULTI = """[17/12/26 09.15] Stockbit: 📰 Darma Henwa (DEWA) raih kontrak Rp4,19 triliun
lanjutan baris kedua
[Sumber: Bisnis]
[17/12/26, 13.02.10] Stockbit: $BBRI bagikan dividen interim"""


def test_split_multi_message_copy():
    m = W.pisah_pesan(MULTI)
    assert len(m) == 2
    assert m[0]["waktu"] == pd.Timestamp("2026-12-17 09:15") and "lanjutan" in m[0]["teks"]
    assert m[1]["waktu"] == pd.Timestamp("2026-12-17 13:02") and m[1]["pengirim"] == "Stockbit"


def test_split_chat_export_and_single_message():
    exp = "17/12/26, 08.30 - Andi: Saham GOTO dikabarkan akan merger\n17/12/26, 08.31 - Andi: <Media omitted>"
    m = W.pisah_pesan(exp)
    assert len(m) == 1 and m[0]["pengirim"] == "Andi"
    one = W.pisah_pesan("Teks tanpa cap waktu", pd.Timestamp("2026-12-17 10:00"), "SINDOnews")
    assert one == [{"waktu": pd.Timestamp("2026-12-17 10:00"), "pengirim": "SINDOnews", "teks": "Teks tanpa cap waktu"}]


def test_parse_flags_and_codes():
    df = W.urai(MULTI, "stockbit", codes=CODES)
    assert list(df["kode"]) == ["DEWA", "BBRI"]
    assert df.loc[0, "sumber_asli"] == "Bisnis" and df.loc[0, "judul"].startswith("Darma Henwa")
    promo = W.urai("Beli #TLKM sekarang 🚀 target harga 5000, pasti cuan!", "saham-impian",
                   pd.Timestamp("2026-12-17 11:00"), codes=CODES)
    r = promo.iloc[0]
    assert r["kode"] == "TLKM"
    assert "rekomendasi dari akun tak terverifikasi" in r["tanda"] and "bahasa promosi" in r["tanda"]


def test_to_news_rows():
    df = W.urai(MULTI, "stockbit", codes=CODES)
    b = W.ke_berita(df)
    assert list(b.columns) == ["id", "kode", "tanggal", "jam", "judul", "sentimen", "sumber_jenis", "url"]
    assert b.loc[0, "judul"].startswith("[Stockbit]") and b.loc[0, "url"].startswith("https://whatsapp.com/channel/")
    assert set(b["sumber_jenis"]) == {"media sosial"}


def test_channels_registered():
    assert set(W.SALURAN) == {"bri-danareksa", "stockbit", "sindonews", "saham-impian"}


def test_bare_codes_skip_common_words():
    codes = CODES | {"CUAN", "BELI"}
    assert W.kode_saham("Kabarnya BBRI dan TLKM naik, BELI sekarang biar CUAN", codes) == ["BBRI", "TLKM"]
    assert W.kode_saham("Saham CUAN melonjak, $BELI juga", codes) == ["BELI", "CUAN"]
