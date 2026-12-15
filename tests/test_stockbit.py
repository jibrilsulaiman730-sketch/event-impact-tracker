import json

import pandas as pd
import pytest

from eit import stockbit


def page(post):
    data = {"props": {"pageProps": {"post": post, "postid": post.get("postid"), "isLoggedInServer": False}}}
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></body></html>'


POST = {
    "postid": 123, "title": "", "username": "Stockbit", "fullname": "Stockbit", "official": 1,
    "created": "2026-12-15 16:30:11", "likes": 5, "replies": "7", "images": [],
    "content_original": "📰 Darma Henwa (DEWA) raih kontrak Rp4,19 triliun\n\n• Kabarnya $PTBA dan $ABCD ikut. "
                        "Sementara (BUMN) bukan kode.\n\n[Sumber: Bisnis]",
}


@pytest.mark.parametrize("url", ["https://stockbit.com/post/37906257", "stockbit.com/post/37906257?x=1",
                                 "https://www.stockbit.com/post/37906257/"])
def test_post_id(url):
    assert stockbit.post_id(url) == "37906257"


def test_post_id_rejects_other_links():
    with pytest.raises(ValueError):
        stockbit.post_id("https://stockbit.com/symbol/BBRI")


def test_parse_post():
    p = stockbit.parse_post(page(POST), codes={"DEWA", "PTBA", "BBRI"})
    assert p["url"] == "https://stockbit.com/post/123"
    assert p["judul"] == "Darma Henwa (DEWA) raih kontrak Rp4,19 triliun"
    assert p["tanggal"] == "2026-12-15" and p["jam"] == "16:30"
    assert p["kode"] == ["PTBA", "DEWA"]  # ABCD dan BUMN tidak tercatat
    assert p["sumber_asli"] == "Bisnis"
    assert p["resmi"] and p["balasan"] == 7
    assert "kabarnya" in p["klaim_samar"]


def test_tickers_without_universe_keep_cashtags_only():
    assert stockbit.find_tickers("Beli $BBRI, (DEWA) dan $BBRI lagi") == ["BBRI"]


def test_unavailable_post():
    with pytest.raises(ValueError):
        stockbit.parse_post(page({**POST, "is_unavailable": True}))
    with pytest.raises(ValueError):
        stockbit.parse_post("<html></html>")


def test_rows_and_append(tmp_path):
    p = stockbit.parse_post(page(POST), codes={"DEWA", "PTBA"})
    news = stockbit.to_news_rows(p)
    assert list(news["id"]) == ["SB123-PTBA", "SB123-DEWA"]
    assert list(news.columns) == stockbit.NEWS_COLS
    assert list(stockbit.to_news_rows({**p, "kode": []})["kode"]) == [""]

    f = tmp_path / "events.csv"
    pd.DataFrame([{"id": "X-01", "tanggal": "2026-01-02", "jam": "", "judul": "lama", "kategori": "k",
                   "sumber_jenis": "media", "sentimen": "netral", "url": ""}]).to_csv(f, index=False)
    ev = stockbit.to_event_row(p, "kontrak")
    assert stockbit.append_csv(ev, f) == 1
    assert stockbit.append_csv(ev, f) == 0  # id sama dilewati
    out = pd.read_csv(f, dtype=str)
    assert list(out["id"]) == ["SB123", "X-01"] and out.loc[0, "kategori"] == "kontrak"
