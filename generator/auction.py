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


def rng_for(seed, step, day_index=None):
    key = [seed, step] if day_index is None else [seed, step, day_index]
    return np.random.default_rng(key)


def make_ids(prefix, day, n):
    """Readable, sortable IDs like auc_20260801_00000001."""
    numbers = pd.Series(np.arange(1, n + 1)).astype(str).str.zfill(8)
    return (f"{prefix}_{day:%Y%m%d}_" + numbers).to_numpy()


def ad_unit_traffic_weights(seed, n_ad_units):
    """Share of traffic per ad unit. Fixed for the whole period (some units are much bigger)."""
    return rng_for(seed, STEP_REQUESTS).dirichlet(np.full(n_ad_units, 2.0))


def simulate_requests(rng, ad_units, day, traffic_weights, requests_per_day):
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
    requests = pd.DataFrame({
        "request_ts": request_ts.astype("datetime64[ms, UTC]"),
        "publisher_id": units["publisher_id"],
        "ad_unit_id": units["ad_unit_id"],
        "ad_size": units["ad_size"],
        "device_type": units["device_type"],
        "country": units["country"],
        "floor_cpm_usd": units["floor_cpm_usd"],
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
    bids["bid_price_cpm"] = (median * rng.lognormal(0, config.BID_PRICE_SIGMA, size=n)).round(4)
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


def simulate_day(dims, seed, requests_per_day, day_index, day, traffic_weights):
    requests = simulate_requests(rng_for(seed, STEP_REQUESTS, day_index), dims["ad_units"],
                                 day, traffic_weights, requests_per_day)
    bids = simulate_bids(rng_for(seed, STEP_BIDS, day_index), dims, day, requests)
    bids, winners = resolve_auctions(bids, day)

    bid_columns = ["bid_id", "auction_id", "bid_ts", "ssp_id", "dsp_id",
                   "campaign_id", "bid_price_cpm", "bid_status"]
    return {
        "raw_ad_requests": requests,
        "raw_bids": bids[bid_columns],
    }
