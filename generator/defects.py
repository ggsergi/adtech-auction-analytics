"""Defect injection: the final, separate step of the generator.

Reads the clean universe (data/<scale>/clean) one generation day at a time and
writes the raw tables we load into BigQuery (data/<scale>/raw) with the defects
from config.DEFECTS. Each defect has its own function and its own random stream
([seed, step, day]) and returns how many rows it touched (saved in the manifest).
The clean universe is never modified, so it stays the ground truth.
"""

from datetime import timedelta

import numpy as np
import pandas as pd

import config
from storage import EVENT_COLUMN, PARTITION_OVERRIDE, read_generation_day, write_partitions

STEP_DEFECTS = 20  # defect number k uses random stream step 20 + k


def sample_rows(rng, n, rate):
    """Positions of round(n * rate) distinct rows, in order."""
    return np.sort(rng.choice(n, size=int(round(n * rate)), replace=False))


def local_time_publisher(rng, tables, dims, day):
    """One publisher's ad server writes local time but labels it UTC."""
    settings = config.DEFECTS["local_time_publisher"]
    publisher = settings["publisher_id"]
    tz = dims["publishers"].set_index("publisher_id").loc[publisher, "timezone"]
    affected = 0
    for table in settings["tables"]:
        df, col = tables[table], EVENT_COLUMN[table]
        hit = df["publisher_id"] == publisher
        local = df.loc[hit, col].dt.tz_convert(tz).dt.tz_localize(None).dt.tz_localize("UTC")
        df[col] = df[col].where(~hit, local).astype("datetime64[ms, UTC]")
        affected += int(hit.sum())
    return affected


def null_device_type(rng, tables, dims, day):
    df = tables["raw_ad_requests"]
    rows = sample_rows(rng, len(df), config.DEFECTS["null_device_type"]["rate"])
    df.loc[rows, "device_type"] = None
    return len(rows)


def clearing_above_winning_bid(rng, tables, dims, day):
    """Clearing price above the winning bid (impossible in a second-price auction)."""
    imps = tables["raw_impressions"]
    rows = sample_rows(rng, len(imps), config.DEFECTS["clearing_above_winning_bid"]["rate"])
    winning_bid = imps["bid_id"].iloc[rows].map(tables["raw_bids"].set_index("bid_id")["bid_price_cpm"])
    imps.loc[rows, "clearing_price_cpm"] = (winning_bid * rng.uniform(1.05, 1.5, size=len(rows))).round(4)
    return len(rows)


def per_impression_pricing(rng, tables, dims, day):
    """One SSP sends the price per single impression instead of per thousand (CPM)."""
    bids = tables["raw_bids"]
    hit = bids["ssp_id"] == config.DEFECTS["per_impression_pricing"]["ssp_id"]
    bids.loc[hit, "bid_price_cpm"] = (bids.loc[hit, "bid_price_cpm"] / 1000).round(7)
    return int(hit.sum())


def duplicate_bids(rng, tables, dims, day):
    """Exact copies of some bids (same bid_id), next to the original."""
    bids = tables["raw_bids"]
    rows = sample_rows(rng, len(bids), config.DEFECTS["duplicate_bids"]["rate"])
    tables["raw_bids"] = (pd.concat([bids, bids.iloc[rows]])
                          .sort_values("bid_id", kind="stable").reset_index(drop=True))
    return len(rows)


def orphan_impressions(rng, tables, dims, day):
    """Impressions whose auction_id has no ad request (and no winning bid)."""
    imps = tables["raw_impressions"]
    rows = sample_rows(rng, len(imps), config.DEFECTS["orphan_impressions"]["rate"])
    orphans = imps.iloc[rows].copy()
    # Auction numbers starting with 9 never exist in raw_ad_requests.
    numbers = pd.Series(np.arange(1, len(rows) + 1)).astype(str).str.zfill(7).to_numpy()
    orphans["auction_id"] = f"auc_{day:%Y%m%d}_9" + numbers
    orphans["impression_id"] = f"imp_{day:%Y%m%d}_9" + numbers
    orphans["bid_id"] = None
    tables["raw_impressions"] = pd.concat([imps, orphans], ignore_index=True)
    return len(rows)


def late_impressions(rng, tables, dims, day):
    """Some impressions arrive 1-2 days late: they land in a later partition
    than their impression_ts says (as if the file for that later day carried them)."""
    settings = config.DEFECTS["late_impressions"]
    imps = tables["raw_impressions"]
    rows = sample_rows(rng, len(imps), settings["rate"])
    delay = np.zeros(len(imps), dtype="int64")
    delay[rows] = rng.integers(1, settings["max_delay_days"] + 1, size=len(rows))
    event_date = imps["impression_ts"].dt.tz_localize(None).dt.normalize()
    imps[PARTITION_OVERRIDE] = (event_date + pd.to_timedelta(delay, unit="D")).dt.date
    return len(rows)


def eur_reporting_dsp(rng, tables, dims, day):
    """One DSP reports spend in EUR instead of USD (converted with that day's FX rate)."""
    report = tables["raw_dsp_reported_delivery"]
    hit = report["dsp_id"] == config.DEFECTS["eur_reporting_dsp"]["dsp_id"]
    fx = dims["fx_rates"]
    eur_in_usd = fx[(fx["currency"] == "EUR") & (fx["rate_date"] == day)]["usd_per_unit"].iloc[0]
    report.loc[hit, "reported_spend"] = (report.loc[hit, "reported_spend"] / eur_in_usd).round(2)
    report.loc[hit, "currency"] = "EUR"
    return int(hit.sum())


# Order matters: the clearing price defect reads the clean CPM bids, so it runs
# before per-impression pricing and duplicates; orphans are added before the late
# shift so a few orphans can also arrive late. schema_drift is applied while writing.
DEFECT_FUNCTIONS = {
    "local_time_publisher": local_time_publisher,
    "null_device_type": null_device_type,
    "clearing_above_winning_bid": clearing_above_winning_bid,
    "per_impression_pricing": per_impression_pricing,
    "duplicate_bids": duplicate_bids,
    "orphan_impressions": orphan_impressions,
    "late_impressions": late_impressions,
    "eur_reporting_dsp": eur_reporting_dsp,
}


def inject_defects(clean_dir, raw_dir, dims, seed, n_days, counts):
    """Copy the clean universe into raw_dir with all defects. Returns rows affected per defect."""
    affected = {name: 0 for name in config.DEFECTS}
    drift = config.DEFECTS["schema_drift"]
    drift_table = drift["tables"][0]

    for day_index in range(n_days):
        day = config.START_DATE + timedelta(days=day_index)
        tables = {t: read_generation_day(clean_dir, t, day) for t in EVENT_COLUMN}
        tables = {t: df for t, df in tables.items() if df is not None}

        for k, (name, inject) in enumerate(DEFECT_FUNCTIONS.items(), start=1):
            rng = np.random.default_rng([seed, STEP_DEFECTS + k, day_index])
            affected[name] += inject(rng, tables, dims, day)

        for table, df in tables.items():
            renames = {drift["date"]: drift["rename"]} if table == drift_table else None
            write_partitions(df, table, raw_dir, day, counts, column_renames=renames, load_columns=True)

    # Schema drift touches every row written to that table on that date.
    affected["schema_drift"] = counts[drift_table][drift["date"]]
    return affected
