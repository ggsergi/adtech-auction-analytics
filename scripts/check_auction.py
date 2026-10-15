"""Sanity checks on the generated raw data: row counts, funnel rates and auction rules.

Usage (from the repo root):
    python scripts/check_auction.py               # defaults to data/dev/clean
    python scripts/check_auction.py data/dev/raw
"""
import sys
from pathlib import Path

import pandas as pd

raw = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/dev/clean")


def load(table):
    path = raw / table
    return pd.read_parquet(path) if path.exists() else None


req = load("raw_ad_requests")
bids = load("raw_bids")
imp = load("raw_impressions")
clk = load("raw_clicks")
cnv = load("raw_conversions")

for name, df in [("raw_ad_requests", req), ("raw_bids", bids), ("raw_impressions", imp),
                 ("raw_clicks", clk), ("raw_conversions", cnv)]:
    if df is not None:
        print(f"{name:<18} {len(df):>10,}")

n_req = len(req)
won = bids[bids.bid_status == "won"]
print(f"\nbid density (bids/request): {len(bids) / n_req:.2f}")
print(f"requests with 0 bids:       {1 - bids.auction_id.nunique() / n_req:.2%}")
print("bid_status share:", bids.bid_status.value_counts(normalize=True).round(3).to_dict())
print(f"auction fill (won/requests): {len(won) / n_req:.2%}")
print(f"one winner max per auction:  {won.auction_id.is_unique}")
print(f"median bid CPM: {bids.bid_price_cpm.median():.2f}  p95: {bids.bid_price_cpm.quantile(.95):.2f}")

if imp is not None:
    rev = imp.clearing_price_cpm.sum() / 1000
    print(f"\nfill rate (impressions/requests): {len(imp) / n_req:.2%}")
    print(f"eCPM (revenue/impressions*1000): {imp.clearing_price_cpm.mean():.3f} USD")
    print(f"RPM  (revenue/requests*1000):    {rev / n_req * 1000:.3f} USD")
    print(f"revenue total: {rev:,.0f} USD")
    print(f"viewability: {imp.is_viewable.mean():.2%}")
    m = imp.merge(bids[["bid_id", "bid_price_cpm"]], on="bid_id", how="left")
    print(f"impressions without winning bid: {m.bid_price_cpm.isna().sum()}")
    print(f"clearing <= winning bid: {(m.clearing_price_cpm <= m.bid_price_cpm).all()} "
          f"(violations: {(m.clearing_price_cpm > m.bid_price_cpm).sum()})")
    print(f"clearing / winning bid (median): {(m.clearing_price_cpm / m.bid_price_cpm).median():.2f}")
    floor = req.set_index("auction_id").floor_cpm_usd
    print(f"clearing >= floor: {(m.clearing_price_cpm.values >= floor.loc[m.auction_id].values).all()}")
    print("\nby device:")
    d = imp.merge(req[["auction_id", "device_type"]], on="auction_id")
    by = pd.DataFrame({
        "requests": req.device_type.value_counts(),
        "impressions": d.device_type.value_counts(),
        "ecpm": d.groupby("device_type").clearing_price_cpm.mean().round(3),
        "viewability": d.groupby("device_type").is_viewable.mean().round(3),
    })
    by["fill_rate"] = (by.impressions / by.requests).round(3)
    print(by)
    print("\nfill rate by country:")
    c = req.merge(imp[["auction_id"]].assign(f=1), on="auction_id", how="left")
    print(c.groupby("country").f.count().div(c.groupby("country").size()).round(3).to_dict())
    print("\nwin rate by DSP (wins/bids):")
    print(bids.groupby("dsp_id").bid_status.apply(lambda s: (s == "won").mean()).round(3).to_dict())

if clk is not None:
    print(f"\nCTR (clicks/impressions): {len(clk) / len(imp):.4%}")
    print(f"clicks without impression: {(~clk.impression_id.isin(imp.impression_id)).sum()}")
if cnv is not None:
    print(f"CVR (conversions/clicks): {len(cnv) / len(clk):.2%}")
    print(f"conversions without click: {(~cnv.click_id.isin(clk.click_id)).sum()}")
    print(f"conversion value median: {cnv.conversion_value_usd.median():.1f} USD")

for name, df, col in [("requests", req, "request_ts"), ("bids", bids, "bid_ts"),
                      ("impressions", imp, "impression_ts"), ("clicks", clk, "click_ts"),
                      ("conversions", cnv, "conversion_ts")]:
    if df is not None:
        print(f"{name:<12} ts range: {df[col].min()} -> {df[col].max()}  dtype={df[col].dtype}")
