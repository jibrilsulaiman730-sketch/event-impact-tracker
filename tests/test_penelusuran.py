import numpy as np
import pandas as pd

from eit import penelusuran as P

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Tokyu Bidik 25% Saham DGIK - Kontan</title><link>https://news.google.com/a</link>
<pubDate>Wed, 04 Nov 2026 08:00:00 GMT</pubDate><source url="https://investasi.kontan.co.id">Kontan</source></item>
<item><title>DGIK Kedatangan Investor Jepang - Bloomberg Technoz</title><link>https://news.google.com/b</link>
<pubDate>Wed, 04 Nov 2026 03:15:00 GMT</pubDate><source url="https://www.bloombergtechnoz.com">Bloomberg Technoz</source></item>
<item><title>Tokyu Masuk DGIK - Reuters</title><link>https://news.google.com/c</link>
<pubDate>Thu, 05 Nov 2026 02:00:10 GMT</pubDate><source url="https://www.reuters.com">Reuters</source></item>
</channel></rss>"""


def test_parse_rss_and_timeline():
    df = P.parse_rss(RSS)
    assert list(df["media"]) == ["Bloomberg Technoz", "Kontan", "Reuters"]
    assert df.loc[0, "terbit"] == pd.Timestamp("2026-11-04 10:15")  # WIB
    assert df.loc[1, "presisi"] == "tanggal" and df.loc[0, "presisi"] == "jam"
    assert df.loc[1, "judul"] == "Tokyu Bidik 25% Saham DGIK"
    lini = P.linimasa(df)
    assert lini["pertama"]["media"] == "Bloomberg Technoz"
    assert not lini["pertama"]["pasti"]  # Kontan di hari yang sama tanpa jam
    assert lini["pola"].startswith("Berantai")


def test_access_classes():
    assert P.info_sumber("https://www.reuters.com/x")[1] == "judul"
    assert P.info_sumber("https://investasi.kontan.co.id/news/x")[1] == "teks"
    assert P.info_sumber("market.bisnis.com")[1] == "judul"
    assert P.info_sumber("https://sipp.pn-jakartapusat.go.id/x")[1] == "manual"
    assert P.info_sumber("https://portalkecil.id/x")[1] == "judul"


def test_text_analysis():
    named = P.analisis_teks('"Kami masih negosiasi," ujar Budi Santoso, Direktur Utama perseroan. '
                            "Tidak ada informasi material yang belum diungkapkan.")
    assert named["dasar"] == "narasumber bernama" and "Budi Santoso" in named["narasumber"]
    assert named["bantahan_lunak"]
    anon = P.analisis_teks("Menurut sumber yang mengetahui rencana itu, transaksi senilai Rp 199 per saham.")
    assert anon["dasar"] == "sumber anonim" and anon["harga_transaksi"] == [199.0]
    cite = P.analisis_teks("Seperti dilansir Bloomberg, perusahaan Jepang itu mengincar saham DGIK.")
    assert cite["dasar"] == "hanya mengutip media lain" and "Bloomberg" in cite["mengutip"]


def test_soft_denial_keeps_issue_open():
    b = P.baca_bantahan([P.analisis_teks("Perseroan menyatakan belum ada kesepakatan dan masih dalam tahap penjajakan.")])
    assert b["status"].startswith("TERBUKA")
    assert P.baca_bantahan([P.analisis_teks("Manajemen membantah kabar itu.")])["status"].startswith("DIBANTAH")


def test_slug_candidates_and_title_match():
    urls = P.tebak_url("emitennews.com", "Pengendali Borong 14,02% Saham DGIK")
    assert "https://emitennews.com/news/pengendali-borong-1402-saham-dgik" in urls
    assert P.cocok_judul("Pengendali Borong 14,02% Saham DGIK", "Pengendali Borong 14,02% Saham DGIK Rp107,8M")
    assert not P.cocok_judul("Emitennews.com - Berita Emiten", "Pengendali Borong 14,02% Saham DGIK")


def test_volume_spike_before_first_report():
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2026-01-01", periods=200)
    m = pd.Series(1000 * np.cumprod(1 + rng.normal(0, 0.01, 200)), idx)
    vol = pd.Series(1e6, idx)
    vol.iloc[180:183] = 8e6  # lonjakan 3 hari sebelum berita
    ret = rng.normal(0, 0.01, 200)
    ret[181] = 0.15
    close = pd.Series(100 * np.cumprod(1 + ret), idx)
    v = P.cek_volume(close, vol, m, idx[185])
    assert v["status"] == "ok"
    assert any("Volume" in t for t in v["temuan"]) and any("Abnormal" in t for t in v["temuan"])
    untung = P.siapa_untung(pd.DataFrame(), None, v, [], idx[185], ["Pengendali Lepas 25% Saham di Harga Rp 199 Per Saham"])
    harga = next(u for u in untung if "harga transaksi" in u["pertanyaan"])
    assert harga["status"] in {"FLAG", "CATAT"} and "Rp199" in harga["bukti"][0]
