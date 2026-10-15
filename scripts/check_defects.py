"""Detect each injected defect in data/<scale>/raw and compare with manifest.json.

Detection uses only the raw data (plus dimensions), the way a staging test would,
so a match with the manifest proves each defect is really there and visible.

Usage (from the repo root):
    python scripts/check_defects.py            # defaults to data/dev
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "generator")
import config  # noqa: E402

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/dev")
raw = out / "raw"
manifest = json.loads((out / "manifest.json").read_text())
publishers = pd.read_csv(out / "dimensions" / "publishers.csv")


def load(table):
    """Read file by file (schemas can differ after drift) and keep the partition date."""
    frames, schemas = [], {}
    for f in sorted((raw / table).glob("dt=*/*.parquet")):
        df = pd.read_parquet(f)
        dt = f.parent.name[3:]
        schemas[(dt, f.name)] = tuple(df.columns)
        frames.append(df.assign(dt=dt))
    return pd.concat(frames, ignore_index=True), schemas


req, _ = load("raw_ad_requests")
bids, _ = load("raw_bids")
imp, imp_schemas = load("raw_impressions")
dsp, _ = load("raw_dsp_reported_delivery")
results = []  # (defect, detected rows, evidence)

# 1. Duplicate bids: same bid_id more than once.
dups = bids.bid_id.duplicated()
results.append(("duplicate_bids", dups.sum(), f"{bids.bid_id.nunique():,} unique bid_id for {len(bids):,} rows"))

# 2. Late impressions: partition date later than the impression's own date.
late = pd.to_datetime(imp.dt).dt.date > imp.impression_ts.dt.date
lag = (pd.to_datetime(imp.dt[late]) - imp.impression_ts[late].dt.tz_localize(None).dt.normalize()).dt.days
results.append(("late_impressions", late.sum(), f"land {lag.min()}-{lag.max()} days after impression_ts date"))

# 3. Null device_type.
nulls = req.device_type.isna()
results.append(("null_device_type", nulls.sum(), f"{nulls.mean():.2%} of requests"))

# 4. Local-time publisher: its requests happen ~2 h AFTER their own bids.
pub = config.DEFECTS["local_time_publisher"]["publisher_id"]
first_bid = bids.groupby("auction_id").bid_ts.min()
r = req.set_index("auction_id").join(first_bid, how="inner")
gap_h = (r.bid_ts - r.request_ts).dt.total_seconds() / 3600
gap_by_pub = gap_h.groupby(r.publisher_id).median()
shifted_pubs = gap_by_pub[gap_by_pub.abs() > 0.5].index.tolist()
# Orphan copies of this publisher's impressions are counted under orphan_impressions.
has_request = imp.auction_id.isin(req.auction_id)
n_local = req.publisher_id.isin(shifted_pubs).sum() + (imp.publisher_id.isin(shifted_pubs) & has_request).sum()
results.append(("local_time_publisher", n_local,
                f"{shifted_pubs}: bid_ts - request_ts median {gap_by_pub[pub]:+.2f} h (others {gap_by_pub.drop(pub).abs().max():+.4f} h)"))

# 5. EUR reporting DSP: currency other than USD.
eur = dsp.currency != "USD"
results.append(("eur_reporting_dsp", eur.sum(), f"{dsp[eur].dsp_id.unique().tolist()} report in {dsp[eur].currency.unique().tolist()}"))

# 6. Clearing price above winning bid. Needs the other fixes first (staging order):
#    dedupe bids, CPM for the per-impression SSP, coalesce the drifted column.
ssp = config.DEFECTS["per_impression_pricing"]["ssp_id"]
b = bids.drop_duplicates("bid_id").set_index("bid_id")
bid_cpm = b.bid_price_cpm.where(b.ssp_id != ssp, b.bid_price_cpm * 1000)
clearing = imp.clearing_price_cpm.fillna(imp.get("clearing_price"))
above = clearing > imp.bid_id.map(bid_cpm) + 1e-6
results.append(("clearing_above_winning_bid", above.sum(), "detected only after dedupe + CPM fix + column coalesce"))

# 7. Orphan impressions: no matching ad request.
orphans = ~imp.auction_id.isin(req.auction_id)
results.append(("orphan_impressions", orphans.sum(), f"{orphans.mean():.2%} of impressions, bid_id null: {imp.bid_id[orphans].isna().all()}"))

# 8. Schema drift: files whose columns differ from the usual schema.
usual = pd.Series(list(imp_schemas.values())).mode()[0]
drift_files = [k for k, cols in imp_schemas.items() if cols != usual]
drift_rows = imp[imp.dt.isin({dt for dt, _ in drift_files})].shape[0]
renamed = set(imp_schemas[drift_files[0]]) ^ set(usual) if drift_files else set()
results.append(("schema_drift", drift_rows, f"dt={sorted({dt for dt, _ in drift_files})}: {sorted(renamed)}"))

# 9. Per-impression pricing: an SSP whose median bid is ~1000x below the others.
med = bids.drop_duplicates("bid_id").groupby("ssp_id").bid_price_cpm.median()
low = med[med < med.max() / 100].index.tolist()
results.append(("per_impression_pricing", bids.ssp_id.isin(low).sum() - dups[bids.ssp_id.isin(low)].sum(),
                f"{low}: median {med[low].iloc[0]:.5f} vs others {med.drop(low).min():.2f}-{med.drop(low).max():.2f}"))

print(f"{'defect':<28} {'injected':>9} {'detected':>9}  match  evidence")
all_ok = True
for name, detected, evidence in results:
    injected = manifest["defects"][name]["rows_affected"]
    ok = injected == detected
    all_ok &= ok
    print(f"{name:<28} {injected:>9,} {detected:>9,}  {'OK ' if ok else 'DIFF'}   {evidence}")
print("\nAll defects detected as injected." if all_ok else "\nSome counts differ: see DIFF rows.")
