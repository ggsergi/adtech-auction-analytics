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
