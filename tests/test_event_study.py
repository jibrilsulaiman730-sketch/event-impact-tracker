import math

import numpy as np
import pandas as pd
import pytest

from eit.data import merge_prices
from eit.event_study import Config, aggregate_by, event_t0, market_model, run_study


def make_prices(n=300, alpha=0.0005, beta=1.2, noise=0.01, shock_at=None, shock=0.0, seed=1, gap=None):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-01", periods=n)
    rm = rng.normal(0.0003, 0.01, n)
    rs = alpha + beta * rm + rng.normal(0, noise, n)
    if shock_at is not None:
        rs[shock_at] += shock
    m_close = 7000 * np.cumprod(1 + rm)
    s_close = 1000 * np.cumprod(1 + rs)
    market = pd.DataFrame({"close": m_close}, index=dates)
    stock = pd.DataFrame({"close": s_close, "volume": 1_000_000.0}, index=dates)
    if gap:
        stock = stock.drop(dates[gap[0]:gap[1]])
    return merge_prices(stock, market), dates


def ev(rows):
    df = pd.DataFrame(rows)
    df["tanggal"] = pd.to_datetime(df["tanggal"])
    for c in ("jam", "kategori", "sumber_jenis", "sentimen", "url", "judul"):
        if c not in df:
            df[c] = ""
    return df


def manual(prices, t0, cfg):
    """Perhitungan manual yang ditulis terpisah, langkah demi langkah seperti di spreadsheet."""
    est = prices.iloc[t0 + cfg.est_start: t0 + cfg.est_end + 1]
    x, y = list(est["m_ret"]), list(est["ret"])
    n = len(x)
    mx, my = sum(x) / n, sum(y) / n
    beta = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y)) / sum((xi - mx) ** 2 for xi in x)
    alpha = my - beta * mx
    sigma = math.sqrt(sum((yi - alpha - beta * xi) ** 2 for xi, yi in zip(x, y)) / (n - 2))
    out = {}
    for lo, hi in cfg.car_windows:
        seg = prices.iloc[t0 + lo: t0 + hi + 1]
        car = sum(r - (alpha + beta * m) for r, m in zip(seg["ret"], seg["m_ret"]))
        out[(lo, hi)] = (car, car / (sigma * math.sqrt(hi - lo + 1)))
    return alpha, beta, sigma, out


def test_market_model_recovers_parameters():
    rng = np.random.default_rng(0)
    rm = rng.normal(0, 0.01, 500)
    rs = 0.001 + 0.8 * rm
    a, b, s = market_model(rs, rm)
    assert a == pytest.approx(0.001, abs=1e-12)
    assert b == pytest.approx(0.8, abs=1e-10)
    assert s == pytest.approx(0, abs=1e-12)


def test_matches_manual_calculation():
    prices, dates = make_prices(shock_at=200, shock=0.08)
    cfg = Config()
    res = run_study(prices, ev([{"id": "E1", "tanggal": prices.index[200]}]), cfg)[0]
    assert res.status == "ok"
    t0 = prices.index.get_loc(res.t0)
    a, b, s, cars = manual(prices, t0, cfg)
    assert res.alpha == pytest.approx(a, rel=1e-9)
    assert res.beta == pytest.approx(b, rel=1e-9)
    assert res.sigma == pytest.approx(s, rel=1e-9)
    for (lo, hi), (car, t) in cars.items():
        name = f"car_{lo}_{hi}".replace("-", "m")
        assert res.cars[name]["car"] == pytest.approx(car, rel=1e-9)
        assert res.cars[name]["t"] == pytest.approx(t, rel=1e-9)


def test_detects_injected_shock():
    prices, _ = make_prices(shock_at=200, shock=0.08, noise=0.01)
    res = run_study(prices, ev([{"id": "E1", "tanggal": prices.index[200]}]))[0]
    assert res.cars["car_m1_1"]["signifikan"]
    assert res.cars["car_m1_1"]["car"] == pytest.approx(0.08, abs=0.04)
    assert res.bacaan == "Diserap cepat di sekitar t=0"


def test_no_shock_usually_not_significant():
    prices, _ = make_prices(seed=5)
    res = run_study(prices, ev([{"id": "E1", "tanggal": prices.index[200]}]))[0]
    assert not res.cars["car_m1_1"]["signifikan"]


def test_t0_after_close_moves_to_next_day():
    dates = pd.bdate_range("2026-01-05", periods=10)
    assert event_t0(dates, dates[2], "15:00", "16:00") == 2
    assert event_t0(dates, dates[2], "17:30", "16:00") == 3
    # berita di akhir pekan -> hari bursa berikutnya
    assert event_t0(dates, pd.Timestamp("2026-01-10"), "", "16:00") == 5


def test_suspension_gap_flagged_and_excluded():
    prices, dates = make_prices(gap=(198, 203))
    assert not prices["ada_data"].iloc[197:202].any()
    res = run_study(prices, ev([{"id": "E1", "tanggal": dates[196]}]))[0]
    assert res.status == "ok"
    assert any("suspensi" in f for f in res.flags)
    assert any("dibuka setelah jeda" in f for f in res.flags)
    w = res.path.set_index("rel_day")
    assert w["ar"].isna().sum() == 5


def test_short_history_reported():
    prices, _ = make_prices(n=100)
    res = run_study(prices, ev([{"id": "E1", "tanggal": prices.index[50]}]))[0]
    assert res.status != "ok"


def test_clustered_events_flagged_and_aggregate():
    prices, _ = make_prices(n=400, shock_at=250, shock=0.1)
    events = ev([
        {"id": "A", "tanggal": prices.index[250], "kategori": "hukum"},
        {"id": "B", "tanggal": prices.index[251], "kategori": "hukum"},
        {"id": "C", "tanggal": prices.index[330], "kategori": "earnings"},
    ])
    res = run_study(prices, events)
    assert "peristiwa bertumpuk" in res[0].flags and "peristiwa bertumpuk" in res[1].flags
    assert "peristiwa bertumpuk" not in res[2].flags
    agg = aggregate_by(res, events, "kategori").set_index("grup")
    assert agg.loc["hukum", "n"] == 2
    assert agg.loc["earnings", "n"] == 1 and math.isnan(agg.loc["earnings", "t"])


def test_event_during_suspension_not_assessed():
    prices, dates = make_prices(gap=(198, 210))
    res = run_study(prices, ev([{"id": "E1", "tanggal": dates[200]}]))[0]
    assert res.bacaan.startswith("Tidak bisa dinilai")


def test_zero_volume_days_treated_as_suspension():
    rng = np.random.default_rng(2)
    dates = pd.bdate_range("2025-01-01", periods=260)
    rm = rng.normal(0, 0.01, 260)
    close = 1000 * np.cumprod(1 + 1.1 * rm + rng.normal(0, 0.01, 260))
    vol = np.full(260, 1e6)
    close[240:], vol[240:] = close[239], 0  # suspensi diisi harga datar, volume 0
    stock = pd.DataFrame({"close": close, "volume": vol}, index=dates)
    market = pd.DataFrame({"close": 7000 * np.cumprod(1 + rm)}, index=dates)
    prices = merge_prices(stock, market)
    assert not prices["ada_data"].iloc[-15:].any()
    res = run_study(prices, ev([{"id": "E1", "tanggal": dates[245]}]))[0]
    assert res.bacaan.startswith("Tidak bisa dinilai")
