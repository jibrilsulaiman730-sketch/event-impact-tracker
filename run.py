"""CLI: python run.py --ticker ADHI --events data/events_ADHI.csv [--source yfinance|csv]

Dengan --source csv: --stock-csv harga_saham.csv --market-csv harga_ihsg.csv
"""
from __future__ import annotations

import argparse
from pathlib import Path

from eit import data
from eit.event_study import Config, aggregate_by, results_table, run_study
from eit.export import dashboard_files, validation_workbook

ROOT = Path(__file__).parent


def main() -> None:
    ap = argparse.ArgumentParser(description="Event study harga saham IDX")
    ap.add_argument("--ticker", required=True)
    ap.add_argument("--events", required=True)
    ap.add_argument("--source", choices=["yfinance", "csv"], default="yfinance")
    ap.add_argument("--start", default=None, help="tanggal awal harga (bawaan: 1 tahun sebelum peristiwa pertama)")
    ap.add_argument("--stock-csv")
    ap.add_argument("--market-csv")
    ap.add_argument("--out", default=str(ROOT / "output"))
    args = ap.parse_args()

    events = data.load_events(args.events)
    start = args.start or (events["tanggal"].min() - __import__("pandas").Timedelta(days=270)).date().isoformat()
    if args.source == "yfinance":
        stock = data.load_yfinance(args.ticker, start)
        market = data.load_yfinance(data.BENCHMARK, start)
        inputs = [f"Yahoo Finance {args.ticker}.JK dan ^JKSE sejak {start} (harga disesuaikan)", Path(args.events).name]
    else:
        stock, market = data.load_csv(args.stock_csv), data.load_csv(args.market_csv)
        inputs = [Path(args.stock_csv).name, Path(args.market_csv).name, Path(args.events).name]
    prices = data.merge_prices(stock, market)

    cfg = Config()
    results = run_study(prices, events, cfg)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tbl = results_table(results, events)
    tbl.to_csv(out / f"{args.ticker}_hasil.csv", index=False)
    validation_workbook(prices, results, cfg, out / f"{args.ticker}_validasi.xlsx")
    code = [ROOT / "eit" / f for f in ("data.py", "event_study.py", "idx_rules.py")]
    dashboard_files(args.ticker, prices, events, results, cfg, out / "dashboard", code, inputs)

    cols = ["id", "t0", "status", "car_m1_1", "t_m1_1", "sig_m1_1", "bacaan", "flags"]
    print(tbl[[c for c in cols if c in tbl.columns]].to_string(index=False))
    print("\nCAAR [-1,+1] per kategori:")
    print(aggregate_by(results, events, "kategori").to_string(index=False))
    print(f"\nHasil di {out}")


if __name__ == "__main__":
    main()
