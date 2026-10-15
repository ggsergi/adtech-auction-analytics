"""Entry point for the synthetic data generator.

Usage (PowerShell, from the repo root, with .venv active):
    python generator/generate.py --scale dev --seed 42

Output (under data/<scale>/):
    dimensions/<table>.csv
    raw/<table>/dt=YYYY-MM-DD/part-<generation day>.parquet   (partitioned by event date, UTC)
    manifest.json   row counts per table and per day, used later to check the load
"""

import argparse
import json
import shutil
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import pandas as pd

import config
from auction import ad_unit_traffic_weights, simulate_day
from dimensions import build_dimensions

# Column whose UTC date decides the partition of each raw table.
EVENT_TS_COLUMN = {
    "raw_ad_requests": "request_ts",
    "raw_bids": "bid_ts",
    "raw_impressions": "impression_ts",
    "raw_clicks": "click_ts",
    "raw_conversions": "conversion_ts",
    "raw_dsp_reported_delivery": "report_date",  # already a date, not a timestamp
}


def write_csv(df, path):
    # Fixed line endings so files are byte-identical on Windows and Linux.
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, lineterminator="\n")


def write_partitions(df, table, raw_dir, day, counts):
    """Write one generated day of a table, split by event date.

    Events can fall on a later date than the day they were generated
    (e.g. a click just after midnight), so one generated day can touch two partitions.
    """
    event = df[EVENT_TS_COLUMN[table]]
    event_date = event.dt.date if pd.api.types.is_datetime64_any_dtype(event) else event
    for dt, part in df.groupby(event_date, sort=True):
        path = raw_dir / table / f"dt={dt}" / f"part-{day:%Y%m%d}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        part.to_parquet(path, index=False)
        counts[table][str(dt)] += len(part)


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic ad auction data.")
    parser.add_argument("--scale", choices=config.SCALES, default="dev")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument("--disable-pattern", action="append", default=[], choices=config.PATTERNS,
                        help="switch off a planted pattern for this run (repeatable)")
    args = parser.parse_args()

    # Per-run override of config.PATTERNS (the simulation reads it from there).
    for name in args.disable_pattern:
        config.PATTERNS[name]["enabled"] = False

    scale = config.SCALES[args.scale]
    out_dir = args.out / args.scale
    raw_dir = out_dir / "raw"
    # Start clean so files from a previous run never mix with this one.
    if raw_dir.exists():
        shutil.rmtree(raw_dir)

    # 1. Dimensions
    dims = build_dimensions(args.seed, scale["n_days"])
    for name, df in dims.items():
        write_csv(df, out_dir / "dimensions" / f"{name}.csv")

    # 2. Auction flow, one day at a time (keeps memory low at full scale)
    weights = ad_unit_traffic_weights(args.seed, dims["ad_units"])
    counts = defaultdict(lambda: defaultdict(int))
    for day_index in range(scale["n_days"]):
        day = config.START_DATE + timedelta(days=day_index)
        tables = simulate_day(dims, args.seed, scale["requests_per_day"], day_index, day, weights)
        for table, df in tables.items():
            write_partitions(df, table, raw_dir, day, counts)
        print(f"{day}  requests={len(tables['raw_ad_requests']):,}")

    # 3. Manifest: the ground truth for the load check (S1.8)
    manifest = {
        "scale": args.scale,
        "seed": args.seed,
        "start_date": str(config.START_DATE),
        "n_days": scale["n_days"],
        "patterns": {name: p["enabled"] for name, p in config.PATTERNS.items()},
        "floor_changes": config.FLOOR_CHANGES,
        "dimensions": {name: len(df) for name, df in dims.items()},
        "raw": {
            table: {"total": sum(by_day.values()), "by_date": dict(sorted(by_day.items()))}
            for table, by_day in counts.items()
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    for table, info in manifest["raw"].items():
        print(f"{table:<18} {info['total']:>10,} rows")
    print(f"Written to {out_dir}")


if __name__ == "__main__":
    main()
