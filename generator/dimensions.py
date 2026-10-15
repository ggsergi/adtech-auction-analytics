"""Dimension tables (publishers, ad units, SSPs, DSPs, advertisers, campaigns)
and the daily FX table used to convert EUR to USD.

All names are synthetic. IDs are short readable strings (pub_01, au_001, ...).
"""

from datetime import timedelta

import numpy as np
import pandas as pd

import config

# (country, IANA timezone) for each publisher, in order.
PUBLISHER_COUNTRIES = [
    ("ES", "Europe/Madrid"),
    ("DE", "Europe/Berlin"),
    ("FR", "Europe/Paris"),
    ("IT", "Europe/Rome"),
    ("GB", "Europe/London"),
]
VERTICALS = ["news", "sports", "tech", "lifestyle", "finance"]

# Realistic (size, device) combinations. Each publisher gets 8 of these 10.
AD_UNIT_FORMATS = [
    ("300x250", "desktop"), ("300x250", "mobile"), ("300x250", "tablet"),
    ("728x90", "desktop"), ("728x90", "tablet"), ("970x250", "desktop"),
    ("300x600", "desktop"), ("300x600", "tablet"),
    ("320x50", "mobile"), ("320x100", "mobile"),
]

# Floor price drivers (USD CPM): bigger formats and desktop are worth more.
FLOOR_BY_SIZE = {"300x250": 1.0, "728x90": 0.8, "970x250": 2.0,
                 "300x600": 1.5, "320x50": 0.4, "320x100": 0.6}
FLOOR_BY_DEVICE = {"desktop": 1.0, "tablet": 0.9, "mobile": 0.7}

INDUSTRIES = ["retail", "travel", "automotive", "finance", "telecom"]


def build_publishers():
    rows = []
    for i, (country, tz) in enumerate(PUBLISHER_COUNTRIES[: config.N_PUBLISHERS]):
        rows.append({
            "publisher_id": f"pub_{i + 1:02d}",
            "publisher_name": f"Publisher {i + 1:02d} ({VERTICALS[i]})",
            "vertical": VERTICALS[i],
            "country": country,
            "timezone": tz,
        })
    return pd.DataFrame(rows)


def build_ad_units(rng, publishers):
    rows = []
    for pub in publishers.itertuples():
        # Pick 8 distinct formats per publisher, kept in list order for readability.
        picks = sorted(rng.choice(len(AD_UNIT_FORMATS),
                                  size=config.AD_UNITS_PER_PUBLISHER, replace=False))
        for size, device in (AD_UNIT_FORMATS[k] for k in picks):
            base = FLOOR_BY_SIZE[size] * FLOOR_BY_DEVICE[device]
            # Small log-normal noise so floors differ between publishers;
            # rounded to 0.05 like a real floor rule.
            floor = max(0.10, round(base * rng.lognormal(0, 0.2) / 0.05) * 0.05)
            rows.append({
                "publisher_id": pub.publisher_id,
                "ad_size": size,
                "device_type": device,
                "country": pub.country,
                "floor_cpm_usd": round(floor, 2),
            })
    ad_units = pd.DataFrame(rows)
    ad_units.insert(0, "ad_unit_id", [f"au_{i + 1:03d}" for i in range(len(ad_units))])
    ad_units.insert(2, "ad_unit_name",
                    ad_units["publisher_id"] + "_" + ad_units["ad_size"] + "_" + ad_units["device_type"])
    return ad_units


def build_ssps():
    names = ["Alpha", "Beta", "Gamma", "Delta"]
    return pd.DataFrame({
        "ssp_id": [f"ssp_{i + 1:02d}" for i in range(config.N_SSPS)],
        "ssp_name": [f"SSP {names[i]}" for i in range(config.N_SSPS)],
    })


def build_dsps():
    ids = [f"dsp_{i + 1:02d}" for i in range(config.N_DSPS)]
    return pd.DataFrame({
        "dsp_id": ids,
        "dsp_name": [f"DSP {chr(ord('A') + i)}" for i in range(config.N_DSPS)],
        # One DSP reports in EUR; staging converts it with the FX table.
        "reporting_currency": ["EUR" if d == config.EUR_DSP_ID else "USD" for d in ids],
    })


def build_advertisers():
    n = config.N_ADVERTISERS
    industries = [INDUSTRIES[i % len(INDUSTRIES)] for i in range(n)]
    return pd.DataFrame({
        "advertiser_id": [f"adv_{i + 1:02d}" for i in range(n)],
        "advertiser_name": [f"Advertiser {i + 1:02d} ({ind})" for i, ind in enumerate(industries)],
        "industry": industries,
    })


def build_campaigns(rng, dsps, advertisers, n_days):
    rows = []
    for dsp_id in dsps["dsp_id"]:
        for _ in range(config.CAMPAIGNS_PER_DSP):
            # Most campaigns run the whole period; some start late or end early.
            start = 0 if rng.random() < 0.7 else int(rng.integers(0, n_days // 2))
            end = n_days - 1 if rng.random() < 0.7 else int(rng.integers(start + 3, n_days))
            rows.append({
                "advertiser_id": rng.choice(advertisers["advertiser_id"]),
                "dsp_id": dsp_id,
                "start_date": config.START_DATE + timedelta(days=start),
                "end_date": config.START_DATE + timedelta(days=end),
                "daily_budget_usd": round(rng.lognormal(np.log(500), 0.5), -1),
                # How aggressively this campaign bids vs. the market (1.0 = average).
                "bid_multiplier": round(rng.lognormal(0, 0.15), 2),
            })
    campaigns = pd.DataFrame(rows)
    campaigns.insert(0, "campaign_id", [f"cmp_{i + 1:03d}" for i in range(len(campaigns))])
    campaigns.insert(1, "campaign_name", "Campaign " + campaigns["campaign_id"].str[-3:])
    return campaigns


def build_fx_rates(rng, n_days):
    """Daily USD value of one unit of each currency. EUR follows a small random walk.

    Covers 2 extra days because late impressions can arrive up to 48 h after the period.
    """
    dates = [config.START_DATE + timedelta(days=d) for d in range(n_days + 2)]
    eur = 1.10 + np.cumsum(rng.normal(0, 0.003, size=len(dates)))
    usd_rows = pd.DataFrame({"rate_date": dates, "currency": "USD", "usd_per_unit": 1.0})
    eur_rows = pd.DataFrame({"rate_date": dates, "currency": "EUR", "usd_per_unit": eur.round(4)})
    return pd.concat([usd_rows, eur_rows], ignore_index=True)


def validate(dims):
    """Fail fast if a primary key is duplicated or a foreign key points nowhere."""
    primary_keys = {
        "publishers": "publisher_id", "ad_units": "ad_unit_id", "ssps": "ssp_id",
        "dsps": "dsp_id", "advertisers": "advertiser_id", "campaigns": "campaign_id",
    }
    for table, key in primary_keys.items():
        assert dims[table][key].is_unique, f"duplicate {key} in {table}"

    foreign_keys = [  # (child table, column, parent table)
        ("ad_units", "publisher_id", "publishers"),
        ("campaigns", "advertiser_id", "advertisers"),
        ("campaigns", "dsp_id", "dsps"),
    ]
    for child, col, parent in foreign_keys:
        missing = set(dims[child][col]) - set(dims[parent][col])
        assert not missing, f"{child}.{col} has values not in {parent}: {missing}"

    assert (dims["campaigns"]["start_date"] <= dims["campaigns"]["end_date"]).all()


def build_dimensions(seed, n_days):
    # Each generator step gets its own random stream ([seed, step]),
    # so changing a later step never changes the dimensions.
    rng = np.random.default_rng([seed, 1])

    publishers = build_publishers()
    dsps = build_dsps()
    advertisers = build_advertisers()
    dims = {
        "publishers": publishers,
        "ad_units": build_ad_units(rng, publishers),
        "ssps": build_ssps(),
        "dsps": dsps,
        "advertisers": advertisers,
        "campaigns": build_campaigns(rng, dsps, advertisers, n_days),
        "fx_rates": build_fx_rates(rng, n_days),
    }
    validate(dims)
    return dims
