"""Load data/<scale>/raw and the dimension CSVs into BigQuery dataset raw_adtech.

- Only the bq CLI, always with an explicit --project_id (no GCS, no Python client).
  Batch loads from local files are free.
- Raw event tables: one partition (dt) at a time, appended, with
  ALLOW_FIELD_ADDITION so the schema-drift day adds its renamed column.
- The first file of each table is loaded with --replace, so a re-run never duplicates rows.

Usage (PowerShell, from the repo root):
    python scripts/load_raw.py               # dev scale
    python scripts/load_raw.py --scale full
"""
import argparse
import shutil
import subprocess
from pathlib import Path

import pandas as pd

PROJECT = "adtech-auction-analytics"
DATASET = "raw_adtech"
LOCATION = "EU"
BQ = shutil.which("bq")

RAW_TABLES = ["raw_ad_requests", "raw_bids", "raw_impressions", "raw_clicks",
              "raw_conversions", "raw_dsp_reported_delivery"]


def bq(*args):
    """Run a bq command against this project only; stop on any error."""
    cmd = [BQ, f"--project_id={PROJECT}", f"--location={LOCATION}", *args]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def table_ref(table):
    return f"{PROJECT}:{DATASET}.{table}"


def csv_schema(path):
    """Explicit BigQuery schema for a dimension CSV (safer than autodetect)."""
    df = pd.read_csv(path)
    types = []
    for col, dtype in df.dtypes.items():
        if col.endswith("_date"):
            types.append(f"{col}:DATE")
        elif pd.api.types.is_integer_dtype(dtype):
            types.append(f"{col}:INTEGER")
        elif pd.api.types.is_float_dtype(dtype):
            types.append(f"{col}:FLOAT")
        else:
            types.append(f"{col}:STRING")
    return ",".join(types)


def load_dimensions(dim_dir):
    for path in sorted(dim_dir.glob("*.csv")):
        table = f"raw_{path.stem}"
        bq("load", "--replace", "--source_format=CSV", "--skip_leading_rows=1",
           table_ref(table), str(path), csv_schema(path))
        print(f"{table:<28} loaded")


def load_raw_table(raw_dir, table):
    files = sorted((raw_dir / table).glob("dt=*/*.parquet"))
    for i, path in enumerate(files):
        args = ["load", "--source_format=PARQUET"]
        if i == 0:  # the first file replaces whatever a previous run left
            args.append("--replace")
        else:  # later files are appended and may add columns (schema drift)
            args.append("--schema_update_option=ALLOW_FIELD_ADDITION")
        bq(*args, table_ref(table), str(path))
        print(f"{table:<28} {path.parent.name}/{path.name}")
    return sum(f.stat().st_size for f in files)


def main():
    parser = argparse.ArgumentParser(description="Load raw data into BigQuery with bq load.")
    parser.add_argument("--scale", default="dev")
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()
    out_dir = args.data / args.scale

    load_dimensions(out_dir / "dimensions")
    total_bytes = 0
    for table in RAW_TABLES:
        total_bytes += load_raw_table(out_dir / "raw", table)
    print(f"\nDone. Parquet bytes sent: {total_bytes / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
