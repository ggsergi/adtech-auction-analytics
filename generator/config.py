"""Generator settings: scales, date range and dimension sizes.

Everything that shapes the synthetic universe lives here, so a reviewer
can see the assumptions in one place (details in docs/assumptions.md).
"""

from datetime import date

# Fixed start date (not "today") so the output is reproducible.
START_DATE = date(2026, 8, 1)

# Scale = how many days and how many ad requests per day.
SCALES = {
    "dev": {"n_days": 14, "requests_per_day": 72_000},    # ~1M requests
    "full": {"n_days": 60, "requests_per_day": 335_000},  # ~20M requests
}

# Dimension sizes are the same at every scale.
N_PUBLISHERS = 5
AD_UNITS_PER_PUBLISHER = 8
N_SSPS = 3
N_DSPS = 6
N_ADVERTISERS = 15
CAMPAIGNS_PER_DSP = 5

# The one DSP that reports spend in EUR (all others report in USD).
EUR_DSP_ID = "dsp_04"

# --- Auction flow (S1.3). Values and sources are listed in docs/assumptions.md. ---

# Target share of ad requests per device (European web: mostly mobile).
DEVICE_TRAFFIC_SHARE = {"mobile": 0.55, "desktop": 0.35, "tablet": 0.10}

# Saturday and Sunday get a bit less traffic.
WEEKEND_TRAFFIC_FACTOR = 0.9

# Relative traffic per UTC hour (quiet nights, evening peak). Normalised in code.
HOURLY_TRAFFIC = [2, 1, 1, 1, 1, 2, 3, 4, 5, 5, 5, 5,
                  6, 6, 5, 5, 5, 6, 7, 8, 8, 7, 5, 3]

# Average number of bids per request (Poisson mean). Mobile gets fewer bidders.
BIDS_PER_REQUEST = {"desktop": 3.5, "tablet": 3.0, "mobile": 2.5}

# Share of bids that arrive through each SSP (ssp_01, ssp_02, ssp_03).
SSP_SHARE = [0.5, 0.3, 0.2]

# Median bid (USD CPM) = size x device x country x campaign bid_multiplier,
# then log-normal noise with this sigma.
BID_MEDIAN_BY_SIZE = {"300x250": 1.3, "728x90": 1.0, "970x250": 2.6,
                      "300x600": 2.0, "320x50": 0.5, "320x100": 0.8}
BID_BY_DEVICE = {"desktop": 1.0, "tablet": 0.9, "mobile": 0.7}
BID_BY_COUNTRY = {"GB": 1.2, "DE": 1.1, "FR": 1.0, "IT": 0.85, "ES": 0.8}
BID_PRICE_SIGMA = 0.6

# Second-price auction: winner pays max(second bid, floor) + increment, capped at its own bid.
AUCTION_INCREMENT_CPM = 0.01

# Funnel rates after the auction.
RENDER_RATE = 0.95  # share of won auctions that actually render an impression
VIEWABILITY_BY_DEVICE = {"desktop": 0.62, "tablet": 0.60, "mobile": 0.55}
CTR_BY_DEVICE = {"desktop": 0.0007, "tablet": 0.0009, "mobile": 0.0012}
POST_CLICK_CVR = 0.04
CONVERSION_DELAY_MEAN_HOURS = 6
CONVERSION_VALUE_MEDIAN_USD = 40

# DSP delivery report: the DSP counts wins (not rendered impressions),
# with small counting noise (normal, this standard deviation) per campaign x day.
DSP_REPORT_NOISE_SD = 0.01

# --- Scenario events (always on) ---

# The publisher raises one ad unit's floor mid-period (day_index 7 = 2026-08-08).
# This is what reveals the floor-sensitive pattern below: with the pattern on,
# fill collapses; with it off, fill only drops a little.
FLOOR_CHANGES = [
    {"ad_unit_id": "au_017", "from_day_index": 7, "multiplier": 1.5},
]

# --- Planted patterns (S1.4) ---
# Each one is a property of the generator, not a real-market finding.
# Switch one off here ("enabled": False) or per run with --disable-pattern NAME.
PATTERNS = {
    # Demand for this ad unit is concentrated just above its original floor,
    # so a higher floor leaves almost no bids above it.
    "floor_sensitive_ad_unit": {
        "enabled": True,
        "ad_unit_id": "au_017",
        "demand_median_vs_floor": 1.25,  # median bid = 1.25 x original floor
        "demand_sigma": 0.15,            # narrow spread (market default is BID_PRICE_SIGMA)
    },
    # This DSP bids well above what it needs to win (no bid shading).
    "overbidding_dsp": {
        "enabled": True,
        "dsp_id": "dsp_03",
        "bid_factor": 1.6,
    },
    # This campaign's creative often fails to render (heavy creative / timeouts).
    # The DSP counts wins, the ad server counts rendered impressions -> discrepancy (S1.5).
    "discrepancy_campaign": {
        "enabled": True,
        "campaign_id": "cmp_024",
        "render_rate": 0.80,  # vs RENDER_RATE for everyone else
    },
}

# --- Injected defects (S1.6) ---
# Applied by defects.py to a copy of the clean universe, as the generator's last step.
# Where each one is, how to detect it and how to fix it: docs/defect_catalog.md.
DEFECTS = {
    "duplicate_bids": {"tables": ["raw_bids"], "rate": 0.003},
    "late_impressions": {"tables": ["raw_impressions"], "rate": 0.01, "max_delay_days": 2},
    "null_device_type": {"tables": ["raw_ad_requests"], "rate": 0.02},
    "local_time_publisher": {"tables": ["raw_ad_requests", "raw_impressions"], "publisher_id": "pub_01"},
    "eur_reporting_dsp": {"tables": ["raw_dsp_reported_delivery"], "dsp_id": EUR_DSP_ID},
    "clearing_above_winning_bid": {"tables": ["raw_impressions"], "rate": 0.0005},
    "orphan_impressions": {"tables": ["raw_impressions"], "rate": 0.001},
    "schema_drift": {"tables": ["raw_impressions"], "date": "2026-08-10",
                     "rename": {"clearing_price_cpm": "clearing_price"}},
    "per_impression_pricing": {"tables": ["raw_bids"], "ssp_id": "ssp_03"},
}
