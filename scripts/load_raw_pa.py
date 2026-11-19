"""Load data/pa/<scale>/raw into BigQuery dataset raw_product_analytics (Phase C).

DEFAULT = PLAN ONLY: prints the exact bq commands and touches nothing.
--execute needs Sergi's explicit approval of the write plan.

- Only the bq CLI, always with an explicit --project_id (no Python client: ADC quota project).
- Region EU (cross-dataset joins with raw_adtech need the same location).
- Event tables: partitioned by dt (DAY) and clustered. Consecutive dt partitions are merged
  into chunks of at most ~90 MB (source Parquet size), so each table needs only a few load
  jobs; BigQuery routes each row to its partition from the dt column. 90 MB keeps every file
  below the only documented local-file limit (100 MB, Google Cloud console).
- Only raw/ is read. Paths containing "sealed" are refused.

Usage (PowerShell, repo root):
    python scripts/load_raw_pa.py --scale dev            # plan only
    python scripts/load_raw_pa.py --scale dev --execute  # after approval
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

PROJECT = "adtech-auction-analytics"
DATASET = "raw_product_analytics"
LOCATION = "EU"
EVENT_TABLES = {  # table -> clustering fields
    "raw_events": "event_name,anonymous_id",
    "raw_experiment_assignments": "experiment_id,unit_id",
    "raw_ad_requests": "page_type,ad_unit_id",
    "raw_ad_bids": "auction_id",
    "raw_ad_impressions": "auction_id",
    "raw_ad_clicks": "",
}
SNAPSHOT_TABLES = ["raw_locations", "raw_vehicle_models", "raw_users", "raw_sellers", "raw_listings",
                   "raw_listing_promotions", "raw_experiments", "raw_publishers", "raw_ad_units", "raw_ad_campaigns"]


def bq_base():
    exe = shutil.which("bq") or "bq"
    return [exe, f"--project_id={PROJECT}", f"--location={LOCATION}"]


CHUNK_BYTES = 90_000_000


def chunks(parts):
    """Group consecutive dt folders until the source Parquet bytes reach CHUNK_BYTES."""
    out, cur, size = [], [], 0
    for part in parts:
        files = sorted(part.glob("*.parquet"))
        s = sum(f.stat().st_size for f in files)
        if cur and size + s > CHUNK_BYTES:
            out.append(cur)
            cur, size = [], 0
        cur += files
        size += s
    if cur:
        out.append(cur)
    return out


def plan(raw_dir, load_dir):
    cmds = [bq_base() + ["mk", "--dataset", "--description",
                         "Synthetic used-vehicle marketplace (pub_06) - Product Analytics lab (generator_pa)",
                         f"{PROJECT}:{DATASET}"]]
    merges = []
    for table, cluster in EVENT_TABLES.items():
        parts = sorted((raw_dir / table).glob("dt=*"))
        for i, files in enumerate(chunks(parts)):
            target = load_dir / table / f"chunk_{i + 1:02d}.parquet"
            merges.append((files, target))
            args = ["load", "--source_format=PARQUET", "--time_partitioning_field=dt", "--time_partitioning_type=DAY"]
            if cluster:
                args.append(f"--clustering_fields={cluster}")
            args.append("--replace" if i == 0 else "--noreplace")
            cmds.append(bq_base() + args + [f"{PROJECT}:{DATASET}.{table}", str(target)])
    for table in SNAPSHOT_TABLES:
        src = raw_dir / table / "part-snapshot.parquet"
        cmds.append(bq_base() + ["load", "--source_format=PARQUET", "--replace", f"{PROJECT}:{DATASET}.{table}", str(src)])
    return cmds, merges


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", default="dev")
    ap.add_argument("--data", type=Path, default=Path("data/pa"))
    ap.add_argument("--execute", action="store_true", help="run the plan (needs explicit approval)")
    ap.add_argument("--prepare", action="store_true", help="only build the merged local files (no bq call)")
    args = ap.parse_args()
    raw_dir = args.data / args.scale / "raw"
    load_dir = args.data / args.scale / "load"
    if "sealed" in str(raw_dir).lower():
        sys.exit("Refusing a sealed path.")
    cmds, merges = plan(raw_dir, load_dir)
    print(f"# {len(merges)} merged partition files -> {load_dir}")
    print(f"# {len(cmds)} bq commands ({len(cmds) - 1} load jobs + 1 dataset creation)\n")
    for c in cmds:
        print(" ".join(f'"{x}"' if " " in x else x for x in c))
    if not (args.execute or args.prepare):
        print("\nPLAN ONLY. Nothing was created or loaded.")
        return
    # Local step: one file per (table, dt), all with the table's unified schema. A text column that
    # is entirely empty in a small partition is typed "null" by Parquet; unify_schemas promotes it.
    schemas = {}
    for table in EVENT_TABLES:
        files = sorted((raw_dir / table).rglob("*.parquet"))
        schemas[table] = pa.unify_schemas([pq.read_schema(f) for f in files])
    for files, target in merges:
        table = target.parent.name
        target.parent.mkdir(parents=True, exist_ok=True)
        tables = [pq.read_table(f).cast(schemas[table].remove_metadata()) for f in files]
        pq.write_table(pa.concat_tables(tables), target)
    if args.prepare:
        print(f"\nPREPARED {len(merges)} merged files locally. No bq command was run.")
        return
    for c in cmds:
        subprocess.run(c, check=True, stdout=subprocess.DEVNULL)
        print("ok:", " ".join(c[3:6]))


if __name__ == "__main__":
    main()
