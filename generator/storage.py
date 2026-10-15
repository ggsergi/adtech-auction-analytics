"""Reading and writing the daily-partitioned Parquet files.

Layout: <root>/<table>/dt=YYYY-MM-DD/part-<generation day>.parquet
The partition (dt) is the UTC date of each row's event column.
"""

import pandas as pd

# Column whose date decides the partition of each raw table.
EVENT_COLUMN = {
    "raw_ad_requests": "request_ts",
    "raw_bids": "bid_ts",
    "raw_impressions": "impression_ts",
    "raw_clicks": "click_ts",
    "raw_conversions": "conversion_ts",
    "raw_dsp_reported_delivery": "report_date",  # already a date, not a timestamp
}

# Optional helper column that overrides the partition (used for late-arriving rows).
# It is never written to disk.
PARTITION_OVERRIDE = "_partition_date"


def write_partitions(df, table, root, gen_day, counts, column_renames=None, load_columns=False):
    """Write one generated day of a table, split by partition date.

    Events can fall on a later date than the day they were generated
    (e.g. a click just after midnight), so one generated day can touch two partitions.
    column_renames = {"YYYY-MM-DD": {old: new}} renames columns in that partition only.
    load_columns=True adds dt (the partition date) and loaded_at (simulated delivery
    time of the daily file: next day 03:00 UTC), because bq load from a local file
    cannot read them from the folder name.
    Row counts are added to counts[table][date].
    """
    if PARTITION_OVERRIDE in df.columns:
        partition = df[PARTITION_OVERRIDE]
        df = df.drop(columns=PARTITION_OVERRIDE)
    else:
        event = df[EVENT_COLUMN[table]]
        partition = event.dt.date if pd.api.types.is_datetime64_any_dtype(event) else event

    for dt, part in df.groupby(partition, sort=True):
        renames = (column_renames or {}).get(str(dt))
        if renames:
            part = part.rename(columns=renames)
        if load_columns:
            loaded_at = pd.Timestamp(dt, tz="UTC") + pd.Timedelta(days=1, hours=3)
            part = part.assign(dt=dt, loaded_at=loaded_at).astype({"loaded_at": "datetime64[ms, UTC]"})
        path = root / table / f"dt={dt}" / f"part-{gen_day:%Y%m%d}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        part.to_parquet(path, index=False)
        counts[table][str(dt)] += len(part)


def read_generation_day(root, table, gen_day):
    """All rows of a table generated on gen_day (across partitions), or None if there are none."""
    files = sorted((root / table).glob(f"dt=*/part-{gen_day:%Y%m%d}.parquet"))
    if not files:
        return None
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
