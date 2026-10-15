"""Entry point for the synthetic data generator.

Usage (PowerShell, from the repo root, with .venv active):
    python generator/generate.py --scale dev --seed 42

Output (under data/<scale>/):
    dimensions/<table>.csv
    clean/<table>/dt=YYYY-MM-DD/part-<generation day>.parquet   clean universe (ground truth)
    raw/<table>/dt=YYYY-MM-DD/part-<generation day>.parquet     same data + defects (loaded to BigQuery)
    manifest.json   row counts per table and day (clean and raw) and rows affected per defect
"""

import argparse
import json
import shutil
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import config
from auction import ad_unit_traffic_weights, simulate_day
from defects import inject_defects
from dimensions import build_dimensions
from storage import write_partitions


def write_csv(df, path):
    # Fixed line endings so files are byte-identical on Windows and Linux.
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, lineterminator="\n")


def summarise(counts):
    return {table: {"total": sum(by_day.values()), "by_date": dict(sorted(by_day.items()))}
            for table, by_day in sorted(counts.items())}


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
    clean_dir, raw_dir = out_dir / "clean", out_dir / "raw"
    # Start clean so files from a previous run never mix with this one.
    for folder in (clean_dir, raw_dir):
        if folder.exists():
            shutil.rmtree(folder)

    # 1. Dimensions
    dims = build_dimensions(args.seed, scale["n_days"])
    for name, df in dims.items():
        write_csv(df, out_dir / "dimensions" / f"{name}.csv")

    # 2. Clean auction universe, one day at a time (keeps memory low at full scale)
    weights = ad_unit_traffic_weights(args.seed, dims["ad_units"])
    clean_counts = defaultdict(lambda: defaultdict(int))
    for day_index in range(scale["n_days"]):
        day = config.START_DATE + timedelta(days=day_index)
        tables = simulate_day(dims, args.seed, scale["requests_per_day"], day_index, day, weights)
        for table, df in tables.items():
            write_partitions(df, table, clean_dir, day, clean_counts)
        print(f"{day}  requests={len(tables['raw_ad_requests']):,}")

    # 3. Final, separate step: copy the clean universe into raw/ with the defects
    raw_counts = defaultdict(lambda: defaultdict(int))
    affected = inject_defects(clean_dir, raw_dir, dims, args.seed, scale["n_days"], raw_counts)

    # 4. Manifest: ground truth for the load check (S1.8) and the defect tests (Sprint 2)
    manifest = {
        "scale": args.scale,
        "seed": args.seed,
        "start_date": str(config.START_DATE),
        "n_days": scale["n_days"],
        "patterns": {name: p["enabled"] for name, p in config.PATTERNS.items()},
        "floor_changes": config.FLOOR_CHANGES,
        "dimensions": {name: len(df) for name, df in dims.items()},
        "clean": summarise(clean_counts),
        "raw": summarise(raw_counts),
        "defects": {name: {"tables": config.DEFECTS[name]["tables"], "rows_affected": int(n)}
                    for name, n in affected.items()},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")

    print(f"\n{'table':<26} {'clean':>10} {'raw':>10}")
    for table in manifest["clean"]:
        print(f"{table:<26} {manifest['clean'][table]['total']:>10,} {manifest['raw'][table]['total']:>10,}")
    print("\nrows affected per defect:")
    for name, info in manifest["defects"].items():
        print(f"  {name:<28} {info['rows_affected']:>8,}")
    print(f"Written to {out_dir}")


if __name__ == "__main__":
    main()
