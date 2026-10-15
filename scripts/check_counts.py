"""Compare row counts in BigQuery (raw_adtech) with manifest.json. Exits 1 on any mismatch.

Raw event tables are compared per partition date (dt); dimensions in total.
Only the bq CLI with an explicit --project_id. Queries run with a 1 GB
maximum_bytes_billed safety cap, and a dry run first prints the bytes they will scan.

Usage (PowerShell, from the repo root):
    python scripts/check_counts.py               # dev scale
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT = "adtech-auction-analytics"
DATASET = "raw_adtech"
BQ = shutil.which("bq")
MAX_BYTES_BILLED = 1_000_000_000  # 1 GB: far below the free tier, stops any surprise


def bq_query(sql, dry_run=False):
    cmd = [BQ, f"--project_id={PROJECT}", "--location=EU", "--format=json", "query",
           "--nouse_legacy_sql", f"--maximum_bytes_billed={MAX_BYTES_BILLED}"]
    if dry_run:
        cmd.append("--dry_run")
    result = subprocess.run(cmd + [sql], check=True, capture_output=True, text=True)
    return result.stdout if dry_run else json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", default="dev")
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()
    manifest = json.loads((args.data / args.scale / "manifest.json").read_text())

    # One query for all raw tables: rows per table and dt.
    # Single line on purpose: bq.cmd on Windows cuts arguments at newlines.
    raw_sql = " UNION ALL ".join(
        f"SELECT '{t}' AS table_name, CAST(dt AS STRING) AS dt, COUNT(*) AS n "
        f"FROM `{PROJECT}.{DATASET}.{t}` GROUP BY dt"
        for t in manifest["raw"])
    dim_sql = " UNION ALL ".join(
        f"SELECT 'raw_{d}' AS table_name, COUNT(*) AS n FROM `{PROJECT}.{DATASET}.raw_{d}`"
        for d in manifest["dimensions"])
    for name, sql in [("raw tables", raw_sql), ("dimensions", dim_sql)]:
        dry = json.loads(bq_query(sql, dry_run=True))
        print(f"Dry run ({name}): {int(dry['statistics']['totalBytesProcessed']) / 1e6:.1f} MB to scan")

    actual = {}
    for row in bq_query(raw_sql):
        actual.setdefault(row["table_name"], {})[row["dt"]] = int(row["n"])
    dims_actual = {row["table_name"]: int(row["n"]) for row in bq_query(dim_sql)}

    ok = True
    print(f"\n{'table':<28} {'manifest':>10} {'bigquery':>10}  dates  result")
    for table, info in manifest["raw"].items():
        got = actual.get(table, {})
        same = got == info["by_date"]
        ok &= same
        print(f"{table:<28} {info['total']:>10,} {sum(got.values()):>10,}  "
              f"{len(got):>5}  {'OK' if same else 'MISMATCH'}")
    for dim, expected in manifest["dimensions"].items():
        table = f"raw_{dim}"
        same = dims_actual.get(table) == expected
        ok &= same
        print(f"{table:<28} {expected:>10,} {dims_actual.get(table, 0):>10,}  {'-':>5}  "
              f"{'OK' if same else 'MISMATCH'}")

    print("\nAll counts match the manifest." if ok else "\nCounts differ from the manifest.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
