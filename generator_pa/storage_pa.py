"""Parquet writers for the vehicle-marketplace generator.

Event-like tables:  <root>/<table>/dt=YYYY-MM-DD/part-<generation day>.parquet
Snapshot tables:    <root>/<table>/part-snapshot.parquet
dt is the partition (ingestion) date; loaded_at simulates the next-day 03:00 UTC delivery,
the same convention as raw_adtech.
"""

from pathlib import Path

import pandas as pd

TS_COLUMNS = {  # ms column -> output timestamp column
    "event_ts_ms": "event_ts", "sent_at_ms": "sent_at", "received_at_ms": "received_at",
    "assigned_ts_ms": "assigned_ts", "request_ts_ms": "request_ts", "bid_ts_ms": "bid_ts",
    "impression_ts_ms": "impression_ts", "click_ts_ms": "click_ts",
}
PARTITION_SOURCE = {  # table -> ms column whose UTC date is the partition date
    "raw_events": "received_at_ms", "raw_experiment_assignments": "assigned_ts_ms",
    "raw_ad_requests": "request_ts_ms", "raw_ad_bids": "bid_ts_ms",
    "raw_ad_impressions": "impression_ts_ms", "raw_ad_clicks": "click_ts_ms",
}


def ms_to_ts(ms):
    return pd.to_datetime(pd.Series(ms, dtype="Int64"), unit="ms", utc=True).astype("datetime64[ms, UTC]")


def finalise_timestamps(df):
    for ms_col, ts_col in TS_COLUMNS.items():
        if ms_col in df.columns:
            df[ts_col] = ms_to_ts(df[ms_col]).to_numpy()
    return df.drop(columns=[c for c in TS_COLUMNS if c in df.columns])


def write_event_table(df, table, root, gen_tag, counts):
    if df is None or len(df) == 0:
        return
    part_ms = df[PARTITION_SOURCE[table]]
    dt = pd.to_datetime(part_ms, unit="ms", utc=True).dt.date
    out = finalise_timestamps(df.copy())
    out["dt"] = dt.to_numpy()
    for d, part in out.groupby("dt", sort=True):
        part = part.copy()
        part["loaded_at"] = pd.Timestamp(d, tz="UTC") + pd.Timedelta(days=1, hours=3)
        part["loaded_at"] = part["loaded_at"].astype("datetime64[ms, UTC]")
        path = Path(root) / table / f"dt={d}" / f"part-{gen_tag}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        part.to_parquet(path, index=False)
        counts[table][str(d)] = counts[table].get(str(d), 0) + len(part)


def write_snapshot(df, table, root, counts):
    path = Path(root) / table / "part-snapshot.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    counts[table]["snapshot"] = len(df)
