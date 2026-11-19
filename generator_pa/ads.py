"""Advertising for pub_06.

page views -> ad slots (layout x device x experiment arm) -> ad requests (lazy loading)
-> bids (SSP behaviour, contextual premium, pacing) -> second-price auction
(generator/auction.py, imported unchanged) -> impressions (render, viewability) -> clicks.

Revenue is never assigned to an experiment arm: it only follows from slots and auctions.
"""

import sys
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "generator"))
from auction import resolve_auctions  # noqa: E402  (raw_adtech second-price rule, unchanged)

import pa_config as cfg  # noqa: E402

DAY_MS = 86_400_000
WINDOW_START_MS = int(pd.Timestamp(cfg.START_DATE, tz="UTC").timestamp() * 1000)
PV_COLUMNS = ["page_view_id", "pv_ts_ms", "anonymous_id", "page_type", "device_type", "platform",
              "country", "dwell_s", "layout_version", "local_hour"]
AD_PAGES = ["home", "srp", "listing_detail", "compare"]


def build_requests(page_views, ad_units, d, rng):
    """One row per requested ad slot (= one auction)."""
    pv = pd.DataFrame(page_views, columns=PV_COLUMNS)
    pv = pv[pv["page_type"].isin(AD_PAGES)]
    units = ad_units[["ad_unit_id", "page_type", "device_type", "slot_name", "slot_position", "is_above_fold",
                      "ad_size", "floor_cpm_usd"]]
    req = pv.merge(units, on=["page_type", "device_type"], how="inner")   # one row per slot in the layout
    # EXP-001 arm C: the LDP has one ad slot less (the mid-content slot).
    req = req[~((req["page_type"] == "listing_detail") & (req["layout_version"] == "C") & (req["slot_name"] == "mid"))]
    req = req.sort_values(["pv_ts_ms", "page_view_id", "slot_position"], kind="stable").reset_index(drop=True)
    # Lazy loading: below-the-fold slots are requested only if the user scrolls to them.
    above = req["is_above_fold"].to_numpy()
    dwell = req["dwell_s"].to_numpy()
    p_req = np.where(above, 1.0, 1 - np.exp(-dwell / 30))
    keep = rng.random(len(req)) < p_req
    req = req[keep].reset_index(drop=True)
    above, dwell = above[keep], dwell[keep]
    delay = np.where(above, rng.integers(200, 900, size=len(req)), dwell * 1000 * rng.uniform(0.3, 0.9, size=len(req)))
    req["request_ts_ms"] = (req["pv_ts_ms"] + delay).astype("int64")
    req = req.sort_values(["request_ts_ms", "page_view_id", "slot_position"], kind="stable").reset_index(drop=True)
    tag = (cfg.START_DATE + timedelta(d)).strftime("%Y%m%d")
    req["auction_id"] = [f"auc_p06_{tag}_{i + 1:08d}" for i in range(len(req))]
    return req


def _bid_prices(rng, req_rows, camp_rows, ssp_ids):
    median = (req_rows["ad_size"].map(cfg.BID_MEDIAN_BY_SIZE).to_numpy()
              * req_rows["device_type"].map(cfg.BID_BY_DEVICE).to_numpy()
              * req_rows["country"].map(cfg.BID_BY_COUNTRY).fillna(1.0).to_numpy()
              * camp_rows["bid_multiplier"].to_numpy())
    page = req_rows["page_type"].to_numpy()
    industry = camp_rows["_industry"].to_numpy()
    ctx = np.ones(len(median))
    for ind, by_page in cfg.CONTEXTUAL_PREMIUM.items():
        for pg, mult in by_page.items():
            ctx[(industry == ind) & (page == pg)] = mult
    pos = np.where(req_rows["is_above_fold"].to_numpy(), cfg.POSITION_BID_FACTOR[True], cfg.POSITION_BID_FACTOR[False])
    evening = np.where(req_rows["local_hour"].to_numpy() >= 18, cfg.EVENING_BID_FACTOR, 1.0)
    ssp_factor = pd.Series(ssp_ids).map({k: v[1] for k, v in cfg.SSP_BEHAVIOUR.items()}).to_numpy()
    return (median * ctx * pos * evening * ssp_factor * rng.lognormal(0, cfg.BID_PRICE_SIGMA, size=len(median))).round(4)


def simulate_ads(req, campaigns, d, rng):
    """Bids, auctions, impressions and clicks for one generation day, with even pacing."""
    day = cfg.START_DATE + timedelta(d)
    live = campaigns[(campaigns["start_date"] <= day) & (campaigns["end_date"] >= day)].reset_index(drop=True)
    budget = live["daily_budget_usd"].to_numpy()
    spent = np.zeros(len(live))
    hour = np.clip((req["request_ts_ms"].to_numpy() - WINDOW_START_MS - d * DAY_MS) // 3_600_000, 0, 23)
    block = (hour * cfg.PACING_BLOCKS // 24).astype(int)
    ssps = list(cfg.SSP_BEHAVIOUR)
    ssp_share = np.array([cfg.SSP_BEHAVIOUR[s][0] for s in ssps])
    all_bids, all_imps = [], []

    for b in range(cfg.PACING_BLOCKS):
        r = req[block == b]
        if len(r) == 0:
            continue
        # even pacing: campaigns ahead of their pro-rata budget bid less often
        allowance = budget * (b + 1) / cfg.PACING_BLOCKS - spent
        throttle = np.clip(allowance / (budget / cfg.PACING_BLOCKS), 0, 1)
        w = budget * throttle
        if w.sum() <= 0:
            continue
        lam = r["device_type"].map(cfg.BIDS_PER_REQUEST).to_numpy() * r["page_type"].map(cfg.PAGE_BID_FACTOR).to_numpy()
        n_bids = rng.poisson(lam)
        ridx = np.repeat(r.index.to_numpy(), n_bids)
        cidx = rng.choice(len(live), size=len(ridx), p=w / w.sum())
        bids = pd.DataFrame({"req_idx": ridx, "camp": cidx}).drop_duplicates(["req_idx", "camp"])  # one bid per campaign
        rr = req.loc[bids["req_idx"]].reset_index(drop=True)
        cc = live.iloc[bids["camp"].to_numpy()].reset_index(drop=True)
        ssp = np.array(ssps)[rng.choice(len(ssps), size=len(bids), p=ssp_share / ssp_share.sum())]
        latency_median = pd.Series(ssp).map({k: v[2] for k, v in cfg.SSP_BEHAVIOUR.items()}).to_numpy()
        response_ms = np.round(latency_median * rng.lognormal(0, cfg.SSP_LATENCY_SIGMA, size=len(bids))).astype(int)
        bids = pd.DataFrame({
            "req_idx": bids["req_idx"].to_numpy(), "camp": bids["camp"].to_numpy(),
            "campaign_id": cc["campaign_id"].to_numpy(), "dsp_id": cc["dsp_id"].to_numpy(), "ssp_id": ssp,
            "bid_price_cpm": _bid_prices(rng, rr, cc, ssp), "floor_cpm_usd": rr["floor_cpm_usd"].to_numpy(),
            "response_ms": response_ms,
            "bid_ts_ms": rr["request_ts_ms"].to_numpy() + response_ms,
        })
        timed_out = bids["response_ms"] > cfg.BID_TIMEOUT_MS
        late = bids[timed_out].copy()
        late["bid_status"] = "timeout"
        on_time = bids[~timed_out].reset_index(drop=True)
        if len(on_time):
            resolved, winners = resolve_auctions(on_time, day)
            resolved = resolved.drop(columns="bid_id")
            winners = winners.drop(columns="bid_id")
        else:
            resolved, winners = on_time.assign(bid_status=pd.Series(dtype=str)), on_time.iloc[0:0]
        all_bids.append(pd.concat([resolved, late], ignore_index=True))
        # impressions: render, viewability (position + dwell), spend for pacing
        if len(winners):
            w_req = req.loc[winners["req_idx"]].reset_index(drop=True)
            p_render = w_req["platform"].map(cfg.RENDER_RATE).to_numpy()
            rendered = rng.random(len(winners)) < p_render
            imps = winners[rendered].reset_index(drop=True)
            ir = w_req[rendered].reset_index(drop=True)
            base_view = np.array([cfg.VIEWABILITY[(s, a)] for s, a in zip(ir["slot_name"], ir["is_above_fold"])])
            p_view = base_view * (1 - np.exp(-ir["dwell_s"].to_numpy() / 6))
            viewable = rng.random(len(imps)) < p_view
            in_view = np.where(viewable, np.minimum(ir["dwell_s"].to_numpy() * 1000,
                                                    rng.lognormal(np.log(8000), 0.8, size=len(imps))), np.nan)
            imps = imps.assign(is_viewable=viewable, in_view_ms=np.round(in_view),
                               impression_ts_ms=ir["request_ts_ms"].to_numpy() + rng.integers(100, 1500, size=len(imps)))
            all_imps.append(imps)
            spend = np.bincount(imps["camp"].to_numpy(), weights=imps["clearing_price_cpm"].to_numpy() / 1000,
                                minlength=len(live))
            spent += spend

    bids = pd.concat(all_bids, ignore_index=True) if all_bids else pd.DataFrame()
    imps = pd.concat(all_imps, ignore_index=True) if all_imps else pd.DataFrame()
    return _finalise(req, bids, imps, d, rng)


def _finalise(req, bids, imps, d, rng):
    tag = (cfg.START_DATE + timedelta(d)).strftime("%Y%m%d")
    status_order = bids["bid_status"].map({"won": 0, "lost": 1, "below_floor": 2, "timeout": 3})
    bids = bids.assign(_o=status_order).sort_values(["req_idx", "_o", "bid_price_cpm"], ascending=[True, True, False],
                                                   kind="stable").reset_index(drop=True)
    bids["bid_id"] = [f"bid_p06_{tag}_{i + 1:08d}" for i in range(len(bids))]
    bids["auction_id"] = req["auction_id"].to_numpy()[bids["req_idx"].to_numpy()]
    win_ids = bids[bids["bid_status"] == "won"].set_index("req_idx")["bid_id"]

    requests = req.rename(columns={"request_ts_ms": "request_ts_ms"})
    requests = requests.assign(publisher_id="pub_06")[[
        "auction_id", "request_ts_ms", "publisher_id", "ad_unit_id", "ad_size", "device_type", "country",
        "floor_cpm_usd", "page_view_id", "anonymous_id", "page_type", "slot_name", "slot_position",
        "is_above_fold", "layout_version"]]
    out_bids = bids[["bid_id", "auction_id", "bid_ts_ms", "ssp_id", "dsp_id", "campaign_id", "bid_price_cpm",
                     "bid_status", "response_ms"]]
    if len(imps):
        r = req.loc[imps["req_idx"]].reset_index(drop=True)
        impressions = pd.DataFrame({
            "impression_id": "imp_p06" + r["auction_id"].str[7:].to_numpy(),
            "auction_id": r["auction_id"].to_numpy(),
            "bid_id": win_ids.loc[imps["req_idx"]].to_numpy(),
            "impression_ts_ms": imps["impression_ts_ms"].to_numpy(),
            "publisher_id": "pub_06", "ad_unit_id": r["ad_unit_id"].to_numpy(),
            "ssp_id": imps["ssp_id"].to_numpy(), "dsp_id": imps["dsp_id"].to_numpy(),
            "campaign_id": imps["campaign_id"].to_numpy(),
            "clearing_price_cpm": imps["clearing_price_cpm"].to_numpy(),
            "is_viewable": imps["is_viewable"].to_numpy(), "in_view_ms": imps["in_view_ms"].to_numpy(),
        }).sort_values("auction_id").reset_index(drop=True)
        # clicks: depend on viewability, device and the sticky mobile slot (accidental clicks)
        r2 = req.set_index("auction_id").loc[impressions["auction_id"]].reset_index()
        p_click = r2["device_type"].map(cfg.CTR_VIEWABLE).to_numpy() \
            * np.where(impressions["is_viewable"].to_numpy(), 1.0, cfg.CTR_NOT_VIEWABLE_FACTOR) \
            * np.where(r2["slot_name"].to_numpy() == "bottom", cfg.STICKY_ACCIDENTAL_CLICK, 1.0)
        clicked = rng.random(len(impressions)) < p_click
        ci = impressions[clicked].reset_index(drop=True)
        clicks = pd.DataFrame({
            "click_id": "clk_p06" + ci["auction_id"].str[7:],
            "impression_id": ci["impression_id"], "auction_id": ci["auction_id"],
            "click_ts_ms": ci["impression_ts_ms"] + rng.exponential(20_000, size=len(ci)).astype("int64"),
            "ad_unit_id": ci["ad_unit_id"], "campaign_id": ci["campaign_id"],
        })
    else:
        impressions = pd.DataFrame()
        clicks = pd.DataFrame()
    return {"raw_ad_requests": requests, "raw_ad_bids": out_bids,
            "raw_ad_impressions": impressions, "raw_ad_clicks": clicks}
