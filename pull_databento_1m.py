#!/usr/bin/env python3
"""Pull 1-minute OHLCV bars from Databento's historical API.

Usage:
    export DATABENTO_API_KEY=db-...
    python pull_databento_1m.py                       # ES front month, last 30 days
    python pull_databento_1m.py --dataset XNAS.ITCH --symbols AAPL MSFT \
        --stype raw_symbol --start 2026-01-01 --end 2026-06-01 --out aapl_msft.parquet

The estimated cost is printed before anything is downloaded. Pass --yes to skip
the confirmation prompt (e.g. in scripts).
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

import databento as db


def parse_args() -> argparse.Namespace:
    today = datetime.now(timezone.utc).date()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset", default="GLBX.MDP3", help="Databento dataset (default: GLBX.MDP3, CME Globex)")
    p.add_argument("--symbols", nargs="+", default=["ES.c.0"], help="Symbols (default: ES.c.0, ES continuous front month)")
    p.add_argument("--stype", default="continuous", help="Input symbology type: continuous, raw_symbol, parent, ... (default: continuous)")
    p.add_argument("--start", default=str(today - timedelta(days=30)), help="Start date/time, ISO 8601 (default: 30 days ago)")
    p.add_argument("--end", default=str(today), help="End date/time, exclusive, ISO 8601 (default: today)")
    p.add_argument("--out", default="ohlcv_1m.parquet", help="Output file; .parquet or .csv (default: ohlcv_1m.parquet)")
    p.add_argument("--yes", action="store_true", help="Download without asking for confirmation after the cost estimate")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if not os.environ.get("DATABENTO_API_KEY"):
        print("DATABENTO_API_KEY is not set.", file=sys.stderr)
        return 1

    client = db.Historical()  # reads DATABENTO_API_KEY
    query = dict(
        dataset=args.dataset,
        symbols=args.symbols,
        stype_in=args.stype,
        schema="ohlcv-1m",
        start=args.start,
        end=args.end,
    )

    cost = client.metadata.get_cost(**query)
    size = client.metadata.get_billable_size(**query)
    print(f"{args.dataset} {' '.join(args.symbols)} ohlcv-1m {args.start} -> {args.end}")
    print(f"Estimated cost: ${cost:,.4f}  ({size / 1e6:,.2f} MB billable)")
    if not args.yes and cost > 0:
        if input("Download? [y/N] ").strip().lower() != "y":
            print("Cancelled.")
            return 0

    data = client.timeseries.get_range(**query)
    df = data.to_df()  # indexed by ts_event (UTC), prices as floats
    if df.empty:
        print("No rows returned.")
        return 0

    if args.out.endswith(".csv"):
        df.to_csv(args.out)
    else:
        df.to_parquet(args.out)
    print(f"Wrote {len(df):,} rows to {args.out} ({df.index.min()} -> {df.index.max()})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
