"""Entities: persons (latent), private sellers, dealers, listings with their lifecycle,
promotions, ad units and marketplace campaigns.

Latent attributes (persona, appeal, market value, seller responsiveness) are used by
the simulation but never written to the observed tables.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import catalog
import pa_config as cfg

UTC = timezone.utc
WINDOW_START = datetime(cfg.START_DATE.year, cfg.START_DATE.month, cfg.START_DATE.day, tzinfo=UTC)


def day_to_ts(day_float):
    """Day index (float, 0 = 2026-08-01 00:00 UTC) -> pandas UTC timestamps (ms)."""
    ms = np.round(np.asarray(day_float, dtype="float64") * 86_400_000).astype("int64")
    return pd.to_datetime(ms, unit="ms", utc=True) + pd.Timedelta(WINDOW_START.timestamp(), unit="s")


def choice(rng, mapping, size):
    keys = list(mapping)
    p = np.array([mapping[k] for k in keys], dtype=float)
    return np.array(keys)[rng.choice(len(keys), size=size, p=p / p.sum())]


# ----------------------------------------------------------------------------- persons
def build_persons(rng, n, locations, models):
    personas = choice(rng, {k: v[0] for k, v in cfg.PERSONAS.items()}, n)
    device = choice(rng, cfg.DEVICE_SHARE, n)
    device[personas == "pro"] = np.where(rng.random((personas == "pro").sum()) < 0.7, "desktop", "mobile")
    device[personas == "bot"] = "desktop"
    platform = np.array([choice(rng, cfg.PLATFORM_SHARE[d], 1)[0] for d in device])
    platform[personas == "bot"] = "web"

    # Geography: mostly Spain (province by population), a few foreign users.
    foreign_p = sum(v[1] for v in cfg.FOREIGN_COUNTRIES.values())
    is_foreign = rng.random(n) < foreign_p
    country = np.full(n, "ES", dtype=object)
    fc = list(cfg.FOREIGN_COUNTRIES)
    fw = np.array([cfg.FOREIGN_COUNTRIES[c][1] for c in fc])
    country[is_foreign] = np.array(fc)[rng.choice(len(fc), size=is_foreign.sum(), p=fw / fw.sum())]
    province = np.array(locations["province_id"])[
        rng.choice(len(locations), size=n, p=locations["population_weight"] / locations["population_weight"].sum())]
    province = np.where(is_foreign, None, province)
    tz_by_prov = dict(zip(locations["province_id"], locations["timezone"]))
    tz = np.array([cfg.FOREIGN_COUNTRIES[c][0] if c != "ES" else tz_by_prov[p] for c, p in zip(country, province)])

    channels = dict(cfg.ACQUISITION_CHANNELS)
    web_channels = {k: v for k, v in channels.items() if k != "app_store"}
    acq = np.where(np.isin(platform, ["ios", "android"]) & (rng.random(n) < 0.35), "app_store",
                   choice(rng, web_channels, n))

    reg_rate = np.array([cfg.PERSONAS[p][2] for p in personas])
    registered = rng.random(n) < reg_rate
    internal = registered & (rng.random(n) < cfg.INTERNAL_SHARE)

    # Activity window (day indices, inclusive).
    weights = np.array([cfg.season_factor(d) * cfg.WEEKDAY_FACTOR[(cfg.START_DATE + timedelta(d)).weekday()]
                        for d in range(cfg.N_DAYS)])
    # Existing users started their journey before the window (otherwise day 0 would spike).
    existing = rng.random(n) < cfg.EXISTING_USER_SHARE
    journey_start = np.where(existing, -rng.uniform(0, 30, size=n).round(),
                             rng.choice(cfg.N_DAYS, size=n, p=weights / weights.sum())).astype(int)
    last_day = np.full(n, cfg.N_DAYS - 1)
    lo, hi = cfg.IN_MARKET_JOURNEY_DAYS
    im = personas == "in_market"
    journey = rng.integers(lo, hi + 1, size=n)
    last_day = np.where(im, journey_start + journey, last_day)
    casual = personas == "casual"
    last_day = np.where(casual, journey_start + rng.geometric(1 / cfg.CASUAL_MEAN_ACTIVE_DAYS, size=n), last_day)
    bot = personas == "bot"
    last_day = np.where(bot, np.maximum(journey_start, 0) + rng.integers(*cfg.BOT_ACTIVE_DAYS, size=n), last_day)
    last_day = np.minimum(last_day, cfg.N_DAYS - 1)
    first_day = np.maximum(journey_start, 0)

    # Buying preferences: a target model (drives make/segment/budget filters).
    pop = models["popularity"].to_numpy(float)
    target = rng.choice(len(models), size=n, p=pop / pop.sum())
    budget = (models["ref_new_price_eur"].to_numpy()[target] * rng.uniform(0.35, 0.9, size=n)).round(-3)

    # Second device for some registered persons.
    second = registered & ~bot & (rng.random(n) < cfg.SECOND_DEVICE_SHARE)
    second_device = np.where(device == "desktop", "mobile", "desktop")
    second_platform = np.array([choice(rng, cfg.PLATFORM_SHARE[d], 1)[0] for d in second_device])
    second_first_day = first_day + (rng.random(n) * (last_day - first_day + 1)).astype(int)

    return pd.DataFrame({
        "person_idx": np.arange(n), "persona": personas, "device": device, "platform": platform,
        "country": country, "province_id": province, "timezone": tz, "acquisition_channel": acq,
        "registered": registered, "is_internal": internal, "first_day": first_day, "last_day": last_day,
        "journey_start": journey_start,
        "target_model_idx": target, "budget_eur": budget, "has_second_device": second,
        "second_device": second_device, "second_platform": second_platform,
        "second_first_day": second_first_day,
    })


# ----------------------------------------------------------------------------- sellers
def build_sellers(rng, scale, locations):
    nd = cfg.N_DEALERS[scale]
    np_init = cfg.N_PRIVATE_SELLERS_INITIAL[scale]
    np_new = cfg.N_PRIVATE_SELLERS_NEW[scale]
    w = locations["population_weight"].to_numpy() ** 1.2          # dealers concentrate in big cities
    prov = locations["province_id"].to_numpy()
    tiers = choice(rng, cfg.DEALER_TIERS, nd)
    bands = choice(rng, {k: v[0] for k, v in cfg.DEALER_SIZE_BANDS.items()}, nd)
    dealers = pd.DataFrame({
        "seller_type": "dealer",
        "province_id": prov[rng.choice(len(prov), size=nd, p=w / w.sum())],
        "dealer_tier": tiers, "dealer_size_band": bands,
        "created_day": -rng.integers(200, 3000, size=nd).astype(float),
        "latent_responsiveness": rng.lognormal(0, 0.35, size=nd),
    })
    npriv = np_init + np_new
    private = pd.DataFrame({
        "seller_type": "private",
        "province_id": prov[rng.choice(len(prov), size=npriv,
                                       p=locations["population_weight"] / locations["population_weight"].sum())],
        "dealer_tier": None, "dealer_size_band": None,
        # initial private sellers published before the window; new ones during it
        "created_day": np.concatenate([-rng.uniform(1, 90, size=np_init),
                                       rng.uniform(0, cfg.N_DAYS - 1, size=np_new)]),
        "latent_responsiveness": rng.lognormal(0, 0.5, size=npriv),
    })
    sellers = pd.concat([dealers, private], ignore_index=True)
    sellers.insert(0, "seller_id", [f"sel_{i + 1:06d}" for i in range(len(sellers))])
    return sellers


# ----------------------------------------------------------------------------- listings
def _fuel_and_transmission(rng, models, model_idx, year):
    n = len(model_idx)
    pt = models["powertrain"].to_numpy()[model_idx]
    make = models["make"].to_numpy()[model_idx]
    seg = models["segment"].to_numpy()[model_idx]
    premium = models["is_premium"].to_numpy()[model_idx]
    diesel_share = np.clip(0.65 - 0.05 * np.maximum(year - 2015, 0), 0.12, 0.65)
    u = rng.random(n)
    fuel = np.where(u < diesel_share, "diesel", "gasoline").astype(object)
    fuel[(make == "Dacia") & (rng.random(n) < 0.15)] = "lpg"
    phev = (year >= 2021) & ((seg == "suv") | premium) & (rng.random(n) < 0.08)
    fuel[phev] = "phev"
    fuel[pt == "hybrid"] = np.where(rng.random((pt == "hybrid").sum()) < 0.85, "hybrid", "gasoline")
    fuel[pt == "electric"] = "electric"
    p_auto = np.where(premium, 0.85, np.where(seg == "suv", 0.45, 0.20)) + 0.02 * np.maximum(year - 2015, 0)
    p_auto = np.where(np.isin(fuel, ["hybrid", "electric", "phev"]), 1.0, np.clip(p_auto, 0, 0.95))
    transmission = np.where(rng.random(n) < p_auto, "automatic", "manual")
    return fuel, transmission


def build_listings(rng, scale, sellers, models):
    """One row per listing with its full lifecycle (latent columns prefixed with _)."""
    rows = []
    dealers = sellers[sellers["seller_type"] == "dealer"]
    stock_mean = dealers["dealer_size_band"].map({k: v[1] for k, v in cfg.DEALER_SIZE_BANDS.items()})
    stock = rng.poisson(stock_mean.to_numpy())
    # initial dealer stock (published in the 90 days before the window)
    for sid, k, mean in zip(dealers["seller_id"], stock, stock_mean):
        for _ in range(k):
            rows.append((sid, "dealer", -rng.uniform(0, 90)))
        # restocking during the window
        for _ in range(rng.poisson(mean * cfg.DEALER_NEW_LISTINGS_PER_STOCK_PER_DAY * cfg.N_DAYS)):
            rows.append((sid, "dealer", rng.uniform(0, cfg.N_DAYS - 1)))
    private = sellers[sellers["seller_type"] == "private"]
    for sid, created in zip(private["seller_id"], private["created_day"]):
        rows.append((sid, "private", created))
        if rng.random() < 0.10:                       # some private sellers list two vehicles
            rows.append((sid, "private", created + rng.uniform(0, 5)))
    lst = pd.DataFrame(rows, columns=["seller_id", "seller_type", "published_day"])
    n = len(lst)
    is_dealer = (lst["seller_type"] == "dealer").to_numpy()

    pop = models["popularity"].to_numpy(float)
    dealer_bias = np.where(models["segment"].to_numpy() == "suv", 1.3, 1.0)
    model_idx = np.where(is_dealer, rng.choice(len(models), size=n, p=(pop * dealer_bias) / (pop * dealer_bias).sum()),
                         rng.choice(len(models), size=n, p=pop / pop.sum()))
    age = np.where(is_dealer, np.clip(rng.gamma(2.0, 2.0, size=n), 0, 12), np.clip(rng.gamma(3.0, 3.0, size=n), 1, 20))
    age = np.floor(age).astype(int)
    year = 2026 - age
    km = np.where(age == 0, rng.uniform(0, 6000, size=n),
                  age * cfg.KM_PER_YEAR_MEDIAN * rng.lognormal(0, 0.35, size=n))
    km = (np.round(km / 100) * 100).astype(int)
    fuel, transmission = _fuel_and_transmission(rng, models, model_idx, year)
    seg = models["segment"].to_numpy()[model_idx]
    premium = models["is_premium"].to_numpy()[model_idx]
    base_hp = pd.Series(seg).map({"utilitario": 90, "compacto": 120, "berlina": 160, "suv": 140,
                                  "monovolumen": 130, "comercial": 110}).to_numpy()
    power_hp = np.round(base_hp * np.where(premium, 1.4, 1.0) * rng.lognormal(0, 0.15, size=n)).astype(int)
    ref = models["ref_new_price_eur"].to_numpy()[model_idx]
    market_value = ref * np.exp(-cfg.DEPRECIATION_PER_YEAR * age) * np.exp(-cfg.DEPRECIATION_PER_1000_KM * km / 1000) \
        * rng.lognormal(0, 0.08, size=n)
    markup = np.where(is_dealer, cfg.PRICE_MARKUP["dealer"], cfg.PRICE_MARKUP["private"])
    price = np.maximum(500, np.round(market_value * markup * rng.lognormal(0, 0.07, size=n) / 50) * 50)
    est = np.maximum(500, np.round(market_value * rng.lognormal(0, 0.04, size=n) / 50) * 50)
    photos = np.where(is_dealer, np.clip(rng.poisson(22, size=n), 5, 40), np.clip(rng.poisson(8, size=n), 1, 20))
    warranty = np.where(is_dealer & (rng.random(n) < 0.9), 12, 0)
    colours = np.array(["white", "black", "grey", "silver", "blue", "red", "green", "brown"])
    colour = colours[rng.choice(len(colours), size=n, p=[0.27, 0.18, 0.2, 0.12, 0.1, 0.08, 0.02, 0.03])]

    # Latent appeal: good price, photos, popularity, noise. Drives clicks, contacts and sales.
    appeal = (est / price) ** 3 * (photos / 15) ** 0.3 * (pop[model_idx] / pop.mean()) ** 0.3 \
        * rng.lognormal(0, 0.3, size=n)
    appeal = appeal / appeal.mean()

    # Lifecycle: sale hazard, private expiry (with optional renewal), private removal.
    pub = lst["published_day"].to_numpy()
    hazard = 0.012 * appeal * np.where(is_dealer, 1.0, 1.2)
    sale_day = pub + rng.exponential(1 / hazard)
    renewed = ~is_dealer & (rng.random(n) < 0.2)
    expiry_day = np.where(is_dealer, np.inf, pub + cfg.PRIVATE_LISTING_LIFETIME_DAYS * np.where(renewed, 2, 1))
    removal_day = np.where(~is_dealer & (rng.random(n) < 0.03), pub + rng.uniform(1, 40, size=n), np.inf)
    end_day = np.minimum.reduce([sale_day, expiry_day, removal_day])
    end_reason = np.select([end_day == sale_day, end_day == expiry_day], ["sold", "expired"], "removed")

    # Price drops (one per listing at most).
    drop = rng.random(n) < np.where(is_dealer, cfg.PRICE_DROP_SHARE["dealer"], cfg.PRICE_DROP_SHARE["private"])
    drop_day = np.where(drop, pub + rng.uniform(7, 40, size=n), np.inf)
    drop_day = np.where(drop_day < end_day, drop_day, np.inf)
    new_price = np.round(price * rng.uniform(0.92, 0.98, size=n) / 50) * 50

    lst = lst.assign(
        model_idx=model_idx, year=year, mileage_km=km, fuel=fuel, transmission=transmission,
        power_hp=power_hp, colour=colour, photos_count=photos, warranty_months=warranty,
        initial_price_eur=price.astype(int), price_after_drop_eur=new_price.astype(int),
        estimated_market_price_eur=est.astype(int), _appeal=appeal, _market_value=market_value,
        _drop_day=drop_day, _end_day=end_day, _end_reason=end_reason, _renewed=renewed,
    )
    # keep listings that are live at some point in the window (or published in it)
    lst = lst[(lst["_end_day"] > 0) & (lst["published_day"] < cfg.N_DAYS)].reset_index(drop=True)
    lst.insert(0, "listing_id", [f"lst_{i + 1:06d}" for i in range(len(lst))])
    return lst


def price_band(price, estimate):
    ratio = np.asarray(price) / np.asarray(estimate)
    return np.select([ratio < 0.95, ratio > 1.05], ["good", "high"], "fair")


# ----------------------------------------------------------------------------- promotions
def build_promotions(rng, listings, sellers):
    """Featured slots for dealer plans, pay-per-use products for private sellers.
    Selection bias on purpose: sellers promote listings that already look attractive."""
    rows = []
    tier = dict(zip(sellers["seller_id"], sellers["dealer_tier"]))
    for week_start in range(-7, cfg.N_DAYS, 7):
        live = listings[(listings["published_day"] <= week_start) & (listings["_end_day"] > week_start)]
        dealer_live = live[live["seller_type"] == "dealer"]
        for sid, grp in dealer_live.groupby("seller_id", sort=True):
            slots = cfg.DEALER_FEATURED_SLOTS.get(tier.get(sid), 0)
            if slots:
                top = grp.nlargest(slots, "_appeal")
                for lid in top["listing_id"]:
                    rows.append((lid, sid, "featured_7d", week_start, week_start + 7, 0.0, "dealer_plan"))
        priv_live = live[live["seller_type"] == "private"]
        k = rng.random(len(priv_live)) < 0.02
        for lid, sid in zip(priv_live["listing_id"][k], priv_live["seller_id"][k]):
            d = week_start + rng.uniform(0, 7)
            rows.append((lid, sid, "top_search_24h", d, d + 1, cfg.PROMOTION_PRICES_EUR["top_search_24h"], "pay_per_use"))
    priv = listings[listings["seller_type"] == "private"]
    p_feat = np.clip(0.10 * priv["_appeal"].to_numpy(), 0, 0.5)
    k = rng.random(len(priv)) < p_feat
    for lid, sid, d in zip(priv["listing_id"][k], priv["seller_id"][k], priv["published_day"][k]):
        rows.append((lid, sid, "featured_7d", d, d + 7, cfg.PROMOTION_PRICES_EUR["featured_7d"], "pay_per_use"))
    ren = priv[priv["_renewed"]]
    for lid, sid, d in zip(ren["listing_id"], ren["seller_id"], ren["published_day"] + cfg.PRIVATE_LISTING_LIFETIME_DAYS):
        rows.append((lid, sid, "renewal", d, d + cfg.PRIVATE_LISTING_LIFETIME_DAYS,
                     cfg.PROMOTION_PRICES_EUR["renewal"], "pay_per_use"))
    promo = pd.DataFrame(rows, columns=["listing_id", "seller_id", "product", "start_day", "end_day",
                                        "price_eur", "billing"])
    promo = promo[(promo["end_day"] > 0) & (promo["start_day"] < cfg.N_DAYS)]
    promo = promo.sort_values(["start_day", "listing_id", "product"], kind="stable").reset_index(drop=True)
    promo.insert(0, "promotion_id", [f"prm_{i + 1:06d}" for i in range(len(promo))])
    return promo


# ----------------------------------------------------------------------------- advertising dims
def build_ad_units():
    rows, k = [], cfg.FIRST_AD_UNIT_NUMBER
    for page, slot, position, above, sizes in cfg.AD_LAYOUT:
        for device in ["desktop", "mobile", "tablet"]:
            if device not in sizes:
                continue
            size = sizes[device]
            floor = cfg.FLOOR_BY_SIZE[size] * cfg.FLOOR_BY_DEVICE[device]
            rows.append({"ad_unit_id": f"au_{k:03d}", "publisher_id": "pub_06",
                         "ad_unit_name": f"pub_06_{page}_{slot}_{device}", "page_type": page,
                         "slot_name": slot, "slot_position": position, "is_above_fold": above,
                         "ad_size": size, "device_type": device, "country": "ES",
                         "floor_cpm_usd": round(round(floor / 0.05) * 0.05, 2)})
            k += 1
    return pd.DataFrame(rows)


def build_campaigns(rng, adtech_dims_dir, traffic_scale=1.0):
    """traffic_scale = n_persons / dev persons, so budgets bind the same way at every scale."""
    adv = pd.read_csv(Path(adtech_dims_dir) / "advertisers.csv")
    dsps = pd.read_csv(Path(adtech_dims_dir) / "dsps.csv")
    w = adv["industry"].map(cfg.INDUSTRY_WEIGHT) / adv["industry"].map(adv["industry"].value_counts())
    n = cfg.N_CAMPAIGNS
    adv_idx = rng.choice(len(adv), size=n, p=(w / w.sum()).to_numpy())
    start = np.where(rng.random(n) < 0.7, 0, rng.integers(0, 30, size=n))
    end = np.where(rng.random(n) < 0.7, cfg.N_DAYS - 1, np.minimum(cfg.N_DAYS - 1, start + rng.integers(10, 45, size=n)))
    camp = pd.DataFrame({
        "campaign_id": [f"cmp_{cfg.FIRST_CAMPAIGN_NUMBER + i:03d}" for i in range(n)],
        "advertiser_id": adv["advertiser_id"].to_numpy()[adv_idx],
        "dsp_id": dsps["dsp_id"].to_numpy()[rng.integers(0, len(dsps), size=n)],
        "start_date": [cfg.START_DATE + timedelta(int(d)) for d in start],
        "end_date": [cfg.START_DATE + timedelta(int(d)) for d in end],
        # sized so that even pacing binds for part of the campaign-days (checked after generation)
        "daily_budget_usd": np.round(rng.lognormal(np.log(2.6 * traffic_scale), 0.6, size=n), 2),
        "bid_multiplier": np.round(rng.lognormal(0, 0.15, size=n), 2),
        "pacing": "even",
    })
    camp.insert(1, "campaign_name", "Campaign " + camp["campaign_id"].str[-3:])
    camp["_industry"] = adv["industry"].to_numpy()[adv_idx]
    return camp
