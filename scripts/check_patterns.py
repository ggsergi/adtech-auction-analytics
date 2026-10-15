"""Show how each planted pattern looks in the generated raw data.

Usage (from the repo root):
    python scripts/check_patterns.py               # defaults to data/dev
    python scripts/check_patterns.py <output dir>  # e.g. a run with --disable-pattern
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "generator")
import config  # noqa: E402  (pattern IDs come from the generator config)

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/dev")
raw = out / "clean"  # patterns are properties of the clean universe
manifest = json.loads((out / "manifest.json").read_text())
print(f"Patterns enabled in this run: {manifest['patterns']}\n")

req = pd.read_parquet(raw / "raw_ad_requests", columns=["auction_id", "request_ts", "ad_unit_id", "floor_cpm_usd"])
bids = pd.read_parquet(raw / "raw_bids", columns=["bid_id", "auction_id", "dsp_id", "campaign_id",
                                                  "bid_price_cpm", "bid_status"])
imp = pd.read_parquet(raw / "raw_impressions", columns=["auction_id", "bid_id", "campaign_id", "clearing_price_cpm"])

# 1. Floor-sensitive ad unit: fill rate before vs after the floor change.
change = config.FLOOR_CHANGES[0]
unit = change["ad_unit_id"]
change_day = pd.Timestamp(config.START_DATE, tz="UTC") + pd.Timedelta(days=change["from_day_index"])
r = req[req.ad_unit_id == unit].assign(period=lambda d: (d.request_ts >= change_day).map(
    {False: "1_before", True: "2_after"}))
r["filled"] = r.auction_id.isin(imp.auction_id)
b = bids.merge(r[["auction_id", "period"]], on="auction_id")
i = imp.merge(r[["auction_id", "period"]], on="auction_id")
t = pd.DataFrame({
    "floor": r.groupby("period").floor_cpm_usd.first(),
    "requests": r.groupby("period").size(),
    "fill_rate": r.groupby("period").filled.mean().round(3),
    "median_bid": b.groupby("period").bid_price_cpm.median().round(2),
    "ecpm": i.groupby("period").clearing_price_cpm.mean().round(2),
    "rpm": (i.groupby("period").clearing_price_cpm.sum() / r.groupby("period").size()).round(2),
})
print(f"1) Floor-sensitive ad unit {unit} (floor x{change['multiplier']} from day {change['from_day_index']}):")
print(t.to_string(), "\n")

# 2. Overbidding DSP: win rate and how far the winning bid is above the clearing price.
won = imp.merge(bids[["bid_id", "dsp_id", "bid_price_cpm"]], on="bid_id")
won["bid_to_clearing"] = won.bid_price_cpm / won.clearing_price_cpm
t = pd.DataFrame({
    "bids": bids.groupby("dsp_id").size(),
    "win_rate": bids.groupby("dsp_id").bid_status.apply(lambda s: (s == "won").mean()).round(3),
    "median_bid": bids.groupby("dsp_id").bid_price_cpm.median().round(2),
    "median_bid_to_clearing": won.groupby("dsp_id").bid_to_clearing.median().round(2),
})
print(f"2) Overbidding DSP {config.PATTERNS['overbidding_dsp']['dsp_id']}:")
print(t.to_string(), "\n")

# 3. Discrepancy campaign: DSP-reported impressions vs ad server impressions, per campaign x day.
campaign = config.PATTERNS["discrepancy_campaign"]["campaign_id"]
dsp = pd.read_parquet(raw / "raw_dsp_reported_delivery")
dsp["report_date"] = pd.to_datetime(dsp.report_date).dt.date
imp_ts = pd.read_parquet(raw / "raw_impressions", columns=["auction_id", "campaign_id"]).merge(
    req[["auction_id", "request_ts"]], on="auction_id")
imp_ts["report_date"] = imp_ts.request_ts.dt.date  # same day definition as the DSP report
ad_server = imp_ts.groupby(["campaign_id", "report_date"]).size().rename("ad_server_impressions")
t = dsp.merge(ad_server.reset_index(), on=["campaign_id", "report_date"], how="left")
t["gap"] = (t.reported_impressions - t.ad_server_impressions) / t.ad_server_impressions
flag = 0.10
mine, others = t[t.campaign_id == campaign], t[t.campaign_id != campaign]
print(f"3) Discrepancy campaign {campaign} (DSP report vs ad server, per campaign x day, threshold {flag:.0%}):")
print(f"   {campaign}: {len(mine)} days, gap {mine.gap.min():.1%} to {mine.gap.max():.1%}, "
      f"flagged {(mine.gap.abs() > flag).sum()}/{len(mine)}")
print(f"   others : {len(others)} campaign-days, gap {others.gap.min():.1%} to {others.gap.max():.1%}, "
      f"flagged {(others.gap.abs() > flag).sum()}/{len(others)}")
