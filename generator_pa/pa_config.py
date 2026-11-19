"""Settings for the vehicle-marketplace (pub_06) generator.

Everything here is a *visible* modelling assumption (the "laws of the world").
The real experiment parameters are NOT here: they live in a sealed, git-ignored
file (see sealed.py and docs/product_analytics_design.md, section "Ground truth").

Named pa_config (not config) on purpose: generator/auction.py imports a module
called `config`, and the two must not collide on sys.path.
"""

from datetime import date

# --- Calendar -------------------------------------------------------------------
START_DATE = date(2026, 8, 1)          # same start as raw_adtech (14-day overlap)
N_DAYS = 60                            # 2026-08-01 .. 2026-09-29 (UTC)

# Scale = number of persons simulated. Everything else follows from behaviour.
SCALES = {
    "small": {"n_persons": 12_000},    # quick local test
    "dev": {"n_persons": 200_000},     # sized for the experiments' exposure targets (validated with validate_pa.py)
}

# Seasonality: traffic multiplier by period (Spain: August holidays, September recovery).
def season_factor(day_index):
    if day_index < 15:      # 1-15 Aug: holiday dip
        return 0.85
    if day_index < 31:      # 16-31 Aug
        return 0.92
    return 1.05             # September

# Day-of-week multiplier (Monday=0). Browsing peaks on Sunday.
WEEKDAY_FACTOR = [1.0, 1.0, 1.0, 0.98, 0.92, 0.95, 1.12]

# Local-hour profiles (relative weights, 24 values) per device type.
HOUR_PROFILE = {
    "mobile":  [2, 1, 1, 1, 1, 1, 2, 4, 5, 5, 5, 6, 6, 6, 5, 5, 5, 6, 7, 8, 9, 9, 7, 4],
    "desktop": [1, 1, 1, 1, 1, 1, 1, 3, 6, 8, 9, 9, 7, 6, 7, 8, 8, 7, 6, 6, 6, 5, 3, 2],
    "tablet":  [1, 1, 1, 1, 1, 1, 1, 2, 3, 4, 4, 4, 4, 4, 4, 4, 4, 5, 6, 8, 9, 9, 6, 3],
}

# --- Persons and identities -----------------------------------------------------
# Personas of browsing persons are latent (never written to the data).
# Private sellers are accounts with server-side listing events, not browsing personas.
PERSONAS = {
    #             share  sessions/active day  registered  contact base  favourite  compare
    "casual":     (0.495, 0.08, 0.25, 0.012, 0.010, 0.002),
    "in_market":  (0.345, 0.20, 0.55, 0.100, 0.040, 0.030),
    "comparer":   (0.125, 0.25, 0.70, 0.050, 0.060, 0.120),
    "pro":        (0.030, 0.35, 0.95, 0.002, 0.005, 0.010),
    "bot":        (0.005, 2.00, 0.00, 0.000, 0.000, 0.000),
}
BOT_ACTIVE_DAYS = (2, 6)
BOT_PAGES_PER_SESSION = (25, 70)
EXISTING_USER_SHARE = 0.35        # persons already active on day 0 (returning base)
IN_MARKET_JOURNEY_DAYS = (14, 45) # uniform range; ends with an off-platform purchase
IN_MARKET_PURCHASE_PROB = 0.45
CASUAL_MEAN_ACTIVE_DAYS = 12
INTERNAL_SHARE = 0.003            # employees / test accounts among registered persons
SECOND_DEVICE_SHARE = 0.18        # registered persons who also use a second device
COOKIE_CHURN_GAP_DAYS = 7         # iOS mobile-web cookies reset after 7 idle days...
COOKIE_CHURN_PROB = 0.7           # ...with this probability

DEVICE_SHARE = {"mobile": 0.62, "desktop": 0.33, "tablet": 0.05}
PLATFORM_SHARE = {  # per device type
    "mobile": {"web": 0.55, "ios": 0.20, "android": 0.25},
    "desktop": {"web": 1.0},
    "tablet": {"web": 0.60, "ios": 0.30, "android": 0.10},
}
APP_VERSIONS = {"ios": ["4.7.0", "4.8.0", "4.9.0"], "android": ["5.1.0", "5.2.0", "5.3.0"]}
# Day index from which each version starts rolling out (per identity, a random lag is added).
APP_VERSION_RELEASE_DAY = {"ios": [0, 18, 41], "android": [0, 28, 47]}
ACQUISITION_CHANNELS = {"organic_search": 0.38, "direct": 0.22, "paid_search": 0.16,
                        "social": 0.10, "referral": 0.06, "app_store": 0.08}
FOREIGN_COUNTRIES = {"PT": ("Europe/Lisbon", 0.010), "FR": ("Europe/Paris", 0.008),
                     "GB": ("Europe/London", 0.006), "DE": ("Europe/Berlin", 0.006)}

# --- Supply: sellers and listings -----------------------------------------------
N_DEALERS = {"small": 300, "dev": 2_500}
N_PRIVATE_SELLERS_INITIAL = {"small": 2_200, "dev": 18_000}
N_PRIVATE_SELLERS_NEW = {"small": 900, "dev": 7_000}
DEALER_TIERS = {"basic": 0.50, "pro": 0.35, "premium": 0.15}
DEALER_SIZE_BANDS = {"small": (0.60, 8), "medium": (0.30, 22), "large": (0.10, 55)}  # share, mean stock
DEALER_NEW_LISTINGS_PER_STOCK_PER_DAY = 0.012   # restocking rate during the window
PRICE_MARKUP = {"dealer": 1.06, "private": 0.98}
DEPRECIATION_PER_YEAR = 0.15                     # value = new price * exp(-0.15 * age) * ...
DEPRECIATION_PER_1000_KM = 0.0035
KM_PER_YEAR_MEDIAN = 13_000
PRIVATE_LISTING_LIFETIME_DAYS = 60               # private listings expire unless renewed
PRICE_DROP_SHARE = {"dealer": 0.15, "private": 0.25}

# Promotions (second revenue line, EUR).
PROMOTION_PRICES_EUR = {"featured_7d": 9.95, "top_search_24h": 4.95, "renewal": 2.95}
DEALER_FEATURED_SLOTS = {"basic": 0, "pro": 2, "premium": 5}

# --- Behaviour inside a session (shared by every experiment arm) ----------------
LANDING_PAGE = {"srp": 0.55, "home": 0.25, "listing_detail": 0.20}
DWELL_MEDIAN_S = {"home": 15, "srp": 25, "listing_detail": 45, "compare": 40,
                  "favourites": 20, "messages": 50, "account": 60}
CARD_CLICK_BASE = 0.55             # P(a results page leads to a card click)
POSITION_DECAY = 0.12              # card weight = 1 / (1 + 0.12 * position)
FEATURED_CLICK_BOOST = 1.3
CONTACT_CHANNEL = {"mobile": {"phone": 0.40, "form": 0.40, "chat": 0.20},
                   "desktop": {"phone": 0.15, "form": 0.60, "chat": 0.25},
                   "tablet": {"phone": 0.25, "form": 0.50, "chat": 0.25}}
CONTACT_SUBMIT_PROB = 0.78         # contact_started -> contact_submitted (form / chat)
ACCOUNT_CREATION_AT_CONTACT = 0.7  # users without an account who accept to create one to send the message
PRICE_BAND_CONTACT = {"good": 1.35, "fair": 1.0, "high": 0.70}
# Ad density (law of the world): every ad slot on the LDP lowers contact intent and
# the chance of continuing to browse a little. This is how ad layout affects UX.
AD_DENSITY_CONTACT_PER_SLOT = 0.035
AD_DENSITY_CONTINUE_PER_SLOT = 0.02
SELLER_RESPONSE_PROB = {"premium": 0.90, "pro": 0.80, "basic": 0.65, "private": 0.55}
SELLER_RESPONSE_MEDIAN_H = {"premium": 1.5, "pro": 2.5, "basic": 5.0, "private": 7.0}

# --- Advertising (pub_06) -------------------------------------------------------
PUBLISHER = {"publisher_id": "pub_06", "publisher_name": "Publisher 06 (classifieds - vehicles)",
             "vertical": "classifieds_vehicles", "country": "ES", "timezone": "Europe/Madrid"}
FIRST_AD_UNIT_NUMBER = 41          # au_041+ (raw_adtech uses au_001..au_040)
FIRST_CAMPAIGN_NUMBER = 31         # cmp_031+ (raw_adtech uses cmp_001..cmp_030)
N_CAMPAIGNS = 45
# (page_type, slot_name, position, above_fold) -> size per device
AD_LAYOUT = [
    ("home", "top", 1, True, {"desktop": "970x250", "mobile": "320x100", "tablet": "728x90"}),
    ("srp", "top", 1, True, {"desktop": "728x90", "mobile": "320x50", "tablet": "728x90"}),
    ("srp", "infeed", 2, False, {"desktop": "300x250", "mobile": "300x250", "tablet": "300x250"}),
    ("listing_detail", "top", 1, True, {"desktop": "728x90", "mobile": "320x50", "tablet": "728x90"}),
    ("listing_detail", "mid", 2, False, {"desktop": "300x250", "mobile": "300x250", "tablet": "300x250"}),
    ("listing_detail", "side", 3, True, {"desktop": "300x600", "tablet": "300x600"}),
    ("listing_detail", "bottom", 3, True, {"mobile": "320x100"}),
    ("compare", "top", 1, True, {"desktop": "728x90", "mobile": "320x50", "tablet": "728x90"}),
]
FLOOR_BY_SIZE = {"300x250": 0.9, "728x90": 0.7, "970x250": 1.6, "300x600": 1.3,
                 "320x50": 0.35, "320x100": 0.5}
FLOOR_BY_DEVICE = {"desktop": 1.0, "tablet": 0.9, "mobile": 0.75}
BIDS_PER_REQUEST = {"desktop": 3.2, "tablet": 2.8, "mobile": 2.4}
PAGE_BID_FACTOR = {"listing_detail": 1.1, "srp": 1.0, "home": 0.9, "compare": 0.9}
BID_MEDIAN_BY_SIZE = {"300x250": 1.3, "728x90": 1.0, "970x250": 2.6, "300x600": 2.0,
                      "320x50": 0.5, "320x100": 0.8}
BID_BY_DEVICE = {"desktop": 1.0, "tablet": 0.9, "mobile": 0.7}
BID_BY_COUNTRY = {"ES": 0.8, "PT": 0.7, "FR": 1.0, "GB": 1.2, "DE": 1.1}  # PT added for pub_06
BID_PRICE_SIGMA = 0.6
CONTEXTUAL_PREMIUM = {  # advertiser industry -> page_type -> multiplier
    "automotive": {"listing_detail": 1.35, "srp": 1.25},
    "finance": {"listing_detail": 1.15, "srp": 1.05},
}
POSITION_BID_FACTOR = {True: 1.08, False: 0.95}   # above the fold vs below
EVENING_BID_FACTOR = 1.08                          # 18-23 local
SSP_BEHAVIOUR = {  # share of bids, price factor, median response ms
    "ssp_01": (0.45, 1.00, 250),
    "ssp_02": (0.33, 0.97, 320),
    "ssp_03": (0.22, 1.08, 520),
}
SSP_LATENCY_SIGMA = 0.5
BID_TIMEOUT_MS = 800
RENDER_RATE = {"web": 0.95, "ios": 0.93, "android": 0.93}
VIEWABILITY = {("top", True): 0.70, ("mid", False): 0.60, ("side", True): 0.65,
               ("bottom", True): 0.80, ("infeed", False): 0.55}
CTR_VIEWABLE = {"mobile": 0.0020, "desktop": 0.0011, "tablet": 0.0015}
CTR_NOT_VIEWABLE_FACTOR = 0.1
STICKY_ACCIDENTAL_CLICK = 1.5
INDUSTRY_WEIGHT = {"automotive": 0.40, "finance": 0.25, "telecom": 0.15, "retail": 0.12, "travel": 0.08}
PACING_BLOCKS = 4                   # even pacing re-evaluated 4 times per day

# --- Experiments (public definition only; effects are sealed) -------------------
EXPERIMENTS = [
    {"experiment_id": "exp_001_ldp_contact_redesign", "experiment_name": "LDP contact redesign",
     "surface": "listing_detail", "start_day": 14, "end_day": 41,       # 2026-08-15 .. 09-11
     "variants": [("A", "control", 1 / 3), ("B", "improved_cta", 1 / 3), ("C", "improved_cta_one_less_ad", 1 / 3)],
     "hypothesis": "A clearer contact CTA and form increase contacts; removing the mid ad slot may add to that at a cost in ad inventory.",
     "primary_metric": "contact_submission_rate_per_unit", "salt": "exp001"},
    {"experiment_id": "exp_002_srp_filters_sort", "experiment_name": "SRP quick filters and default sort",
     "surface": "srp", "start_day": 21, "end_day": 41,                   # 2026-08-22 .. 09-11
     "variants": [("A", "control", 0.5), ("B", "quick_filters", 0.5)],
     "hypothesis": "Quick filters and relevance as default sort increase result clicks.",
     "primary_metric": "searcher_card_click_rate", "salt": "exp002"},
    {"experiment_id": "exp_003_ldp_market_price_badge", "experiment_name": "LDP market price badge",
     "surface": "listing_detail", "start_day": 21, "end_day": 52,       # 2026-08-22 .. 09-22
     "variants": [("A", "control", 0.5), ("B", "price_badge", 0.5)],
     "hypothesis": "Showing a market price indicator changes contact behaviour.",
     "primary_metric": "contact_submission_rate_per_unit", "salt": "exp003"},
]

# --- Data-quality anomalies (raw only; clean/ keeps the ground truth) ------------
ANOMALIES = {
    "q01_duplicate_events": {"rate": 0.005},
    "q02_ios_double_favourite": {"app_version": "4.8.0"},
    "q03_late_app_events": {"rate": 0.03, "max_delay_h": 72},
    "q04_client_clock_skew": {"identity_rate": 0.003, "max_offset_h": 48},
    "q05_missing_listing_id": {"app_version": "5.2.0", "from_day": 31, "to_day": 37},
    "q06_event_name_casing": {"bad_name": "ListingDetailViewed", "from_day": 23, "to_day": 25},
    "q07_listing_value_typos": {"km_rate": 0.004, "price_rate": 0.002},
    "q08_dealer_reposts": {"rate": 0.015},
    "q09_missing_exposure_events": {"loss_rate_c": 0.06, "loss_rate_other": 0.02},
    "q10_consent_rejected": {"identity_rate": 0.08},
}
