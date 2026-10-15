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
