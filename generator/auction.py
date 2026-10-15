"""Auction flow: ad request -> bids -> second-price winner -> impression -> click -> conversion.

simulate_day() returns one day of raw tables. Each step uses its own random
stream ([seed, step, day]), so changing one step never changes the others.
"""

import numpy as np
import pandas as pd

import config

# Step numbers for the random streams (1 = dimensions, see dimensions.py).
STEP_REQUESTS = 2
STEP_BIDS = 3
STEP_IMPRESSIONS = 4
STEP_CLICKS = 5
STEP_CONVERSIONS = 6
STEP_DSP_REPORT = 7


def rng_for(seed, step, day_index=None):
    key = [seed, step] if day_index is None else [seed, step, day_index]
    return np.random.default_rng(key)


def active_pattern(name):
    """The pattern's settings if it is enabled in config.PATTERNS, else None."""
    settings = config.PATTERNS[name]
    return settings if settings["enabled"] else None


def round_floor(value):
    """Floors move in 0.05 steps, like a real price rule."""
    return ((value / 0.05).round() * 0.05).round(2)


def make_ids(prefix, day, n):
    """Readable, sortable IDs like auc_20260801_00000001."""
    numbers = pd.Series(np.arange(1, n + 1)).astype(str).str.zfill(8)
    return (f"{prefix}_{day:%Y%m%d}_" + numbers).to_numpy()


def ad_unit_traffic_weights(seed, ad_units):
    """Share of traffic per ad unit, fixed for the whole period.

    Random sizes per unit (some are much bigger), rescaled so each device
    gets its target share of total traffic.
    """
    raw = rng_for(seed, STEP_REQUESTS).dirichlet(np.full(len(ad_units), 2.0))
    device = ad_units["device_type"]
    device_total = pd.Series(raw).groupby(device.to_numpy()).transform("sum").to_numpy()
    weights = raw / device_total * device.map(config.DEVICE_TRAFFIC_SHARE).to_numpy()
    return weights / weights.sum()


def simulate_requests(rng, ad_units, day_index, day, traffic_weights, requests_per_day):
    # Daily volume: base x weekend factor, with a little Poisson noise.
    weekend = config.WEEKEND_TRAFFIC_FACTOR if day.weekday() >= 5 else 1.0
    n = int(rng.poisson(requests_per_day * weekend))

    # Which ad unit and when (hour from the daily profile, then a random millisecond).
    unit_idx = rng.choice(len(ad_units), size=n, p=traffic_weights)
    hourly = np.array(config.HOURLY_TRAFFIC) / sum(config.HOURLY_TRAFFIC)
    hours = rng.choice(24, size=n, p=hourly)
    millis = hours * 3_600_000 + rng.integers(0, 3_600_000, size=n)
    request_ts = pd.Timestamp(day, tz="UTC") + pd.to_timedelta(millis, unit="ms")

    units = ad_units.iloc[unit_idx].reset_index(drop=True)

    # The floor applied to each request: the ad unit's floor, unless a floor change is live.
    floor = units["floor_cpm_usd"].copy()
    for change in config.FLOOR_CHANGES:
        if day_index >= change["from_day_index"]:
            hit = units["ad_unit_id"] == change["ad_unit_id"]
            floor[hit] = round_floor(floor[hit] * change["multiplier"])

    requests = pd.DataFrame({
        "request_ts": request_ts.astype("datetime64[ms, UTC]"),
        "publisher_id": units["publisher_id"],
        "ad_unit_id": units["ad_unit_id"],
        "ad_size": units["ad_size"],
        "device_type": units["device_type"],
        "country": units["country"],
        "floor_cpm_usd": floor,
    })
    # IDs follow time order, so auction IDs sort chronologically.
    requests = requests.sort_values("request_ts", kind="stable").reset_index(drop=True)
    requests.insert(0, "auction_id", make_ids("auc", day, n))
    return requests


def simulate_bids(rng, dims, day, requests):
    campaigns = dims["campaigns"]

    # How many bids each request gets (0..N), depending on device.
    lam = requests["device_type"].map(config.BIDS_PER_REQUEST).to_numpy()
    n_bids = rng.poisson(lam)
    req_idx = np.repeat(np.arange(len(requests)), n_bids)

    # Only campaigns live today can bid; bigger budgets bid more often.
    active = campaigns[(campaigns["start_date"] <= day) & (campaigns["end_date"] >= day)]
    budget_share = (active["daily_budget_usd"] / active["daily_budget_usd"].sum()).to_numpy()
    camp_idx = rng.choice(len(active), size=len(req_idx), p=budget_share)

    bids = pd.DataFrame({
        "req_idx": req_idx,  # helper column, dropped before writing
        "campaign_id": active["campaign_id"].to_numpy()[camp_idx],
        "dsp_id": active["dsp_id"].to_numpy()[camp_idx],
        "bid_multiplier": active["bid_multiplier"].to_numpy()[camp_idx],
    })
    # A campaign bids at most once per auction.
    bids = bids.drop_duplicates(["req_idx", "campaign_id"]).reset_index(drop=True)
    n = len(bids)

    req = requests.iloc[bids["req_idx"]].reset_index(drop=True)
    bids["auction_id"] = req["auction_id"]
    bids["ssp_id"] = rng.choice(dims["ssps"]["ssp_id"].to_numpy(), size=n, p=config.SSP_SHARE)

    # Log-normal CPM around a median driven by size, device, country and campaign.
    median = (req["ad_size"].map(config.BID_MEDIAN_BY_SIZE)
              * req["device_type"].map(config.BID_BY_DEVICE)
              * req["country"].map(config.BID_BY_COUNTRY)
              * bids["bid_multiplier"])
    sigma = np.full(n, config.BID_PRICE_SIGMA)

    # Pattern: one DSP systematically bids above what it needs to win.
    pattern = active_pattern("overbidding_dsp")
    if pattern:
        median = median * np.where(bids["dsp_id"] == pattern["dsp_id"], pattern["bid_factor"], 1.0)

    # Pattern: narrow demand just above the ad unit's original floor.
    # Applied last so it replaces every other driver (incl. the overbidding DSP)
    # and the two patterns stay independent.
    pattern = active_pattern("floor_sensitive_ad_unit")
    if pattern:
        hit = (req["ad_unit_id"] == pattern["ad_unit_id"]).to_numpy()
        original_floor = dims["ad_units"].set_index("ad_unit_id").loc[pattern["ad_unit_id"], "floor_cpm_usd"]
        median = median.where(~hit, original_floor * pattern["demand_median_vs_floor"])
        sigma[hit] = pattern["demand_sigma"]

    bids["bid_price_cpm"] = (median * rng.lognormal(0, sigma)).round(4)
    bids["bid_ts"] = req["request_ts"] + pd.to_timedelta(rng.integers(50, 800, size=n), unit="ms")
    bids["floor_cpm_usd"] = req["floor_cpm_usd"]  # helper column for the auction
    return bids


def resolve_auctions(bids, day):
    """Second-price auction with floor. Adds bid_id and bid_status; returns (bids, winners).

    Winner = highest bid >= floor. It pays max(second eligible bid, floor) + increment,
    never more than its own bid. No eligible bid -> the request stays unfilled.
    """
    bids = bids.sort_values(["req_idx", "bid_price_cpm"], ascending=[True, False],
                            kind="stable").reset_index(drop=True)
    bids.insert(0, "bid_id", make_ids("bid", day, len(bids)))
    rank = bids.groupby("req_idx").cumcount()  # 0 = highest bid in the auction
    eligible = bids["bid_price_cpm"] >= bids["floor_cpm_usd"]
    is_winner = (rank == 0) & eligible
    is_runner_up = (rank == 1) & eligible

    bids["bid_status"] = np.select([is_winner, ~eligible], ["won", "below_floor"], "lost")

    winners = bids[is_winner].set_index("req_idx")
    second_price = bids[is_runner_up].set_index("req_idx")["bid_price_cpm"]
    second_price = second_price.reindex(winners.index).fillna(0)
    clearing = np.maximum(second_price, winners["floor_cpm_usd"]) + config.AUCTION_INCREMENT_CPM
    winners["clearing_price_cpm"] = np.minimum(clearing, winners["bid_price_cpm"]).round(4)
    return bids, winners.reset_index()


def derived_ids(auction_ids, prefix):
    """impression/click/conversion IDs reuse the auction number: auc_X -> imp_X."""
    return (prefix + pd.Series(auction_ids).str[3:]).to_numpy()


def simulate_impressions(rng, winners, requests):
    # Not every won auction renders (timeouts, ad blockers, page left early).
    render_rate = np.full(len(winners), config.RENDER_RATE)

    # Pattern: one campaign's creative fails to render much more often.
    pattern = active_pattern("discrepancy_campaign")
    if pattern:
        render_rate[(winners["campaign_id"] == pattern["campaign_id"]).to_numpy()] = pattern["render_rate"]

    rendered = winners[rng.random(len(winners)) < render_rate].reset_index(drop=True)
    n = len(rendered)
    req = requests.iloc[rendered["req_idx"]].reset_index(drop=True)

    impressions = pd.DataFrame({
        "impression_id": derived_ids(rendered["auction_id"], "imp"),
        "auction_id": rendered["auction_id"],
        "bid_id": rendered["bid_id"],
        "impression_ts": req["request_ts"] + pd.to_timedelta(rng.integers(100, 1500, size=n), unit="ms"),
        "publisher_id": req["publisher_id"],
        "ad_unit_id": req["ad_unit_id"],
        "ssp_id": rendered["ssp_id"],
        "dsp_id": rendered["dsp_id"],
        "campaign_id": rendered["campaign_id"],
        "clearing_price_cpm": rendered["clearing_price_cpm"],
        "is_viewable": rng.random(n) < req["device_type"].map(config.VIEWABILITY_BY_DEVICE),
    })
    # Device is needed for CTR in the next step but is not an impression column.
    return impressions, req["device_type"]


def simulate_clicks(rng, impressions, device_type):
    clicked = rng.random(len(impressions)) < device_type.map(config.CTR_BY_DEVICE).to_numpy()
    imp = impressions[clicked].reset_index(drop=True)
    # Clicks happen a few seconds after the impression (exponential delay, mean 20 s).
    delay_ms = rng.exponential(20_000, size=len(imp)).astype("int64")
    return pd.DataFrame({
        "click_id": derived_ids(imp["auction_id"], "clk"),
        "impression_id": imp["impression_id"],
        "auction_id": imp["auction_id"],
        "click_ts": imp["impression_ts"] + pd.to_timedelta(delay_ms, unit="ms"),
        "ad_unit_id": imp["ad_unit_id"],
        "campaign_id": imp["campaign_id"],
    })


def simulate_conversions(rng, clicks):
    converted = clicks[rng.random(len(clicks)) < config.POST_CLICK_CVR].reset_index(drop=True)
    n = len(converted)
    # Post-click conversions arrive hours later, so some land on the next day.
    delay_ms = rng.exponential(config.CONVERSION_DELAY_MEAN_HOURS * 3_600_000, size=n).astype("int64")
    value = rng.lognormal(np.log(config.CONVERSION_VALUE_MEDIAN_USD), 0.8, size=n).round(2)
    return pd.DataFrame({
        "conversion_id": derived_ids(converted["auction_id"], "cnv"),
        "click_id": converted["click_id"],
        "auction_id": converted["auction_id"],
        "campaign_id": converted["campaign_id"],
        "conversion_ts": converted["click_ts"] + pd.to_timedelta(delay_ms, unit="ms"),
        "conversion_value_usd": value,
    })


def simulate_dsp_report(rng, winners, day):
    """What each DSP reports per campaign and day: wins and spend (clean universe: USD).

    The DSP counts a win as an impression, so campaigns whose ads fail to
    render show more impressions here than in the ad server.
    """
    report = (winners.groupby(["dsp_id", "campaign_id"], sort=True)
              .agg(wins=("bid_id", "size"), spend=("clearing_price_cpm", "sum"))
              .reset_index())
    # Small counting differences between systems (same factor for impressions and spend).
    noise = 1 + rng.normal(0, config.DSP_REPORT_NOISE_SD, size=len(report))
    return pd.DataFrame({
        "report_date": day,
        "dsp_id": report["dsp_id"],
        "campaign_id": report["campaign_id"],
        "reported_impressions": (report["wins"] * noise).round().astype("int64"),
        "reported_spend": (report["spend"] / 1000 * noise).round(2),
        "currency": "USD",
    })


def simulate_day(dims, seed, requests_per_day, day_index, day, traffic_weights):
    requests = simulate_requests(rng_for(seed, STEP_REQUESTS, day_index), dims["ad_units"],
                                 day_index, day, traffic_weights, requests_per_day)
    bids = simulate_bids(rng_for(seed, STEP_BIDS, day_index), dims, day, requests)
    bids, winners = resolve_auctions(bids, day)
    impressions, device_type = simulate_impressions(
        rng_for(seed, STEP_IMPRESSIONS, day_index), winners, requests)
    clicks = simulate_clicks(rng_for(seed, STEP_CLICKS, day_index), impressions, device_type)
    conversions = simulate_conversions(rng_for(seed, STEP_CONVERSIONS, day_index), clicks)
    dsp_report = simulate_dsp_report(rng_for(seed, STEP_DSP_REPORT, day_index), winners, day)

    bid_columns = ["bid_id", "auction_id", "bid_ts", "ssp_id", "dsp_id",
                   "campaign_id", "bid_price_cpm", "bid_status"]
    return {
        "raw_ad_requests": requests,
        "raw_bids": bids[bid_columns],
        "raw_impressions": impressions,
        "raw_clicks": clicks,
        "raw_conversions": conversions,
        "raw_dsp_reported_delivery": dsp_report,
    }
