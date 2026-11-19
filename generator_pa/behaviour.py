"""Daily behaviour: sessions -> page views -> client and server events, plus
server-side experiment assignments.

One Python loop per session, driven by random.Random seeded per (seed, day), so a
run is fully reproducible. Timestamps are kept as integer epoch milliseconds (UTC)
inside the loop and converted to timestamps at the end of each day.
"""

import hashlib
import json
import math
import random
from datetime import timedelta

import numpy as np
import pandas as pd

import pa_config as cfg
from entities import price_band

DAY_MS = 86_400_000
WINDOW_START_MS = int(pd.Timestamp(cfg.START_DATE, tz="UTC").timestamp() * 1000)
# UTC offsets valid for the whole window (2026-08-01..09-29: summer time everywhere).
TZ_OFFSET_H = {"Europe/Madrid": 2, "Atlantic/Canary": 1, "Europe/Lisbon": 1, "Europe/London": 1,
               "Europe/Paris": 2, "Europe/Berlin": 2}
CONTINUE_BY_PERSONA = {"casual": 0.8, "in_market": 1.0, "comparer": 1.1, "pro": 0.9, "bot": 1.0}
DEVICE_CONTACT = {"desktop": 1.1, "mobile": 1.0, "tablet": 0.9}
DEVICE_DWELL = {"desktop": 1.1, "mobile": 0.85, "tablet": 1.0}
RESULTS_PER_PAGE = 20


def unit_bucket(salt, unit_id):
    """Deterministic assignment bucket in [0, 1) for an experiment unit."""
    h = hashlib.sha256(f"{salt}:{unit_id}".encode()).hexdigest()
    return int(h[:8], 16) / 0x100000000


def pick_variant(exp, unit_id):
    u, acc = unit_bucket(exp["salt"], unit_id), 0.0
    for variant_id, _, share in exp["variants"]:
        acc += share
        if u < acc:
            return variant_id
    return exp["variants"][-1][0]


class ListingIndex:
    """Vectorised access to listings for search and recommendations."""

    def __init__(self, listings, models, sellers, promos):
        self.ids = listings["listing_id"].to_numpy()
        self.pub = listings["published_day"].to_numpy(float)
        self.end = listings["_end_day"].to_numpy(float)
        self.model = listings["model_idx"].to_numpy()
        make_codes = pd.factorize(models["make"])[0]
        self.model_make = make_codes                  # make code per model index
        self.make = make_codes[self.model]
        self.make_names = models["make"].to_numpy()
        self.model_names = models["model"].to_numpy()
        self.segments = models["segment"].to_numpy()
        self.segment = self.segments[self.model]
        self.price0 = listings["initial_price_eur"].to_numpy()
        self.price1 = listings["price_after_drop_eur"].to_numpy()
        self.drop = listings["_drop_day"].to_numpy(float)
        self.est = listings["estimated_market_price_eur"].to_numpy()
        self.km = listings["mileage_km"].to_numpy()
        self.year = listings["year"].to_numpy()
        self.fuel = listings["fuel"].to_numpy()
        self.trans = listings["transmission"].to_numpy()
        self.appeal = listings["_appeal"].to_numpy()
        s = sellers.set_index("seller_id")
        self.seller = listings["seller_id"].to_numpy()
        self.seller_type = listings["seller_type"].to_numpy()
        self.province = s.loc[self.seller, "province_id"].to_numpy()
        tier = s.loc[self.seller, "dealer_tier"].to_numpy()
        self.tier = np.where(self.seller_type == "private", "private", tier)
        self.responsiveness = s.loc[self.seller, "latent_responsiveness"].to_numpy()
        pos = {lid: i for i, lid in enumerate(self.ids)}
        self.promo_idx = promos["listing_id"].map(pos).to_numpy()
        self.promo_product = promos["product"].to_numpy()
        self.promo_start = promos["start_day"].to_numpy(float)
        self.promo_end = promos["end_day"].to_numpy(float)

    def prepare_day(self, d, rng):
        self.active = np.flatnonzero((self.pub < d + 1) & (self.end > d))
        n = len(self.ids)
        live = (self.promo_start < d + 1) & (self.promo_end > d)
        self.featured = np.zeros(n, bool)
        self.top = np.zeros(n, bool)
        self.featured[self.promo_idx[live & (self.promo_product == "featured_7d")]] = True
        self.top[self.promo_idx[live & (self.promo_product == "top_search_24h")]] = True
        age_days = np.maximum(d - self.pub, 0)
        self.relevance = self.appeal * np.exp(-0.01 * age_days) * np.where(self.top, 1.6, 1.0) \
            * np.where(self.featured, 1.3, 1.0) * rng.lognormal(0, 0.2, size=n)
        a = self.active
        self.by_make = self._group(a, self.make[a])
        self.by_model = self._group(a, self.model[a])
        self.by_segment = self._group(a, self.segment[a])

    @staticmethod
    def _group(idx, keys):
        order = np.argsort(keys, kind="stable")
        k, start = np.unique(keys[order], return_index=True)
        parts = np.split(idx[order], start[1:])
        return dict(zip(k, parts))

    def price_now(self, i, tday):
        return np.where(self.drop[i] <= tday, self.price1[i], self.price0[i])

    def is_live(self, i, tday):
        return self.pub[i] <= tday < self.end[i]

    def search(self, f, tday, sort, page):
        if f.get("model_idx") is not None:
            pool = self.by_model.get(f["model_idx"], np.empty(0, int))
        elif f.get("make_idx") is not None:
            pool = self.by_make.get(f["make_idx"], np.empty(0, int))
        else:
            pool = self.active
        m = (self.pub[pool] <= tday) & (self.end[pool] > tday)
        price = self.price_now(pool, tday)
        if f.get("price_max"):
            m &= price <= f["price_max"]
        if f.get("km_max"):
            m &= self.km[pool] <= f["km_max"]
        if f.get("year_min"):
            m &= self.year[pool] >= f["year_min"]
        if f.get("fuel"):
            m &= self.fuel[pool] == f["fuel"]
        if f.get("transmission"):
            m &= self.trans[pool] == f["transmission"]
        if f.get("province_id"):
            m &= self.province[pool] == f["province_id"]
        cand = pool[m]
        count = len(cand)
        if count == 0:
            return cand, 0
        if sort == "relevance":
            key = -self.relevance[cand]
        elif sort == "price_asc":
            key = price[m].astype(float)
        elif sort == "newest":
            key = -self.pub[cand]
        else:  # km_asc
            key = self.km[cand].astype(float)
        k = min(count, page * RESULTS_PER_PAGE)
        part = np.argpartition(key, k - 1)[:k] if k < count else np.arange(count)
        order = part[np.argsort(key[part], kind="stable")]
        return cand[order[(page - 1) * RESULTS_PER_PAGE: page * RESULTS_PER_PAGE]], count


class Simulator:
    """Holds cross-day state (identities, accounts, favourites) and runs one day at a time."""

    def __init__(self, seed, persons, listings_idx, models, params, existing_user_ids, next_user_number):
        self.seed = seed
        self.p = persons
        self.L = listings_idx
        self.models = models
        self.params = params                      # sealed experiment parameters
        self.n_persons = len(persons)
        self.persona = persons["persona"].to_numpy()
        self.user_id = [existing_user_ids.get(i) for i in range(self.n_persons)]
        self.next_user_number = next_user_number
        self.devices = {}          # (person, slot) -> current anon id
        self.anon = {}             # anon id -> dict of identity attributes
        self.anon_counter = 0
        self.favourites = {}       # person -> set of listing idx
        self.compare = {}          # person -> list of listing idx
        self.contacted = {}        # person -> set of listing idx
        self.assignments = {}      # (experiment_id, anon id) -> variant
        self.new_users = []        # signups during the window
        self.lead_counter = 0
        self.attempt_counter = 0
        self.search_counter = 0
        self.exp_by_id = {e["experiment_id"]: e for e in cfg.EXPERIMENTS}
        self.consent_anons = set()  # used only by the anomaly step (decided at identity creation)

    # ------------------------------------------------------------------ identities
    def _new_anon(self, person, device, platform, day, rnd):
        self.anon_counter += 1
        aid = f"anon_{self.anon_counter:07d}"
        if platform == "ios":
            os_, browser = "iOS", None
        elif platform == "android":
            os_, browser = "Android", None
        elif self.persona[person] == "bot":
            os_, browser = "Linux", "Chrome"
        elif device == "desktop":
            os_ = "Windows" if rnd.random() < 0.75 else "macOS"
            browser = rnd.choices(["Chrome", "Edge", "Firefox"], [0.7, 0.2, 0.1])[0] if os_ == "Windows" \
                else ("Safari" if rnd.random() < 0.5 else "Chrome")
        else:
            ios_share = 0.45 if device == "mobile" else 0.7
            os_ = "iOS" if rnd.random() < ios_share else "Android"
            browser = ("Safari" if rnd.random() < 0.85 else "Chrome") if os_ == "iOS" else "Chrome"
        has_account = self.user_id[person] is not None
        self.anon[aid] = {"person": person, "device": device, "platform": platform, "os": os_,
                          "browser": browser, "version_lag": rnd.randint(0, 10),
                          "logged_in": has_account and rnd.random() < 0.55, "last_day": day,
                          "first_day": day}
        return aid

    def _identity(self, person, slot, day, rnd):
        if slot == 0:
            device, platform = self.p_device[person], self.p_platform[person]
        else:
            device, platform = self.p_second_device[person], self.p_second_platform[person]
        key = (person, slot)
        aid = self.devices.get(key)
        if aid is None:
            aid = self._new_anon(person, device, platform, day, rnd)
        else:
            st = self.anon[aid]
            churn = (st["platform"] == "web" and st["browser"] == "Safari"
                     and day - st["last_day"] > cfg.COOKIE_CHURN_GAP_DAYS and rnd.random() < cfg.COOKIE_CHURN_PROB)
            if churn:
                aid = self._new_anon(person, device, platform, day, rnd)
                self.anon[aid]["logged_in"] = False
        self.devices[key] = aid
        self.anon[aid]["last_day"] = day
        return aid

    def app_version(self, aid, day):
        st = self.anon[aid]
        plat = st["platform"]
        if plat not in cfg.APP_VERSIONS:
            return None
        version = cfg.APP_VERSIONS[plat][0]
        for v, rel in zip(cfg.APP_VERSIONS[plat], cfg.APP_VERSION_RELEASE_DAY[plat]):
            if day >= rel + st["version_lag"]:
                version = v
        return version

    def _create_user(self, person, ts_ms, platform):
        uid = f"usr_{self.next_user_number:06d}"
        self.next_user_number += 1
        self.user_id[person] = uid
        p = self.p
        utype = "dealer_staff" if self.persona[person] == "pro" else "buyer"
        self.new_users.append((uid, ts_ms, platform, p["province_id"].iat[person], p["country"].iat[person],
                               p["acquisition_channel"].iat[person], utype, bool(p["is_internal"].iat[person])))
        return uid

    # ------------------------------------------------------------------ one day
    def run_day(self, d):
        rnd = random.Random(self.seed * 100_003 + d)
        rng = np.random.default_rng([self.seed, 300, d])
        self.L.prepare_day(d, np.random.default_rng([self.seed, 301, d]))
        p = self.p
        if not hasattr(self, "p_device"):
            self.p_device = p["device"].to_numpy()
            self.p_platform = p["platform"].to_numpy()
            self.p_second_device = p["second_device"].to_numpy()
            self.p_second_platform = p["second_platform"].to_numpy()
            self.p_tz = p["timezone"].to_numpy()
            self.p_country = p["country"].to_numpy()
            self.p_province = p["province_id"].to_numpy()
            self.p_internal = p["is_internal"].to_numpy()
            self.p_target = p["target_model_idx"].to_numpy()
            self.p_budget = p["budget_eur"].to_numpy()
            self.p_acq = p["acquisition_channel"].to_numpy()
            self.p_registered = p["registered"].to_numpy()

        # --- number of sessions per active person today
        date = cfg.START_DATE + timedelta(d)
        day_f = cfg.season_factor(d) * cfg.WEEKDAY_FACTOR[date.weekday()]
        first, last = p["first_day"].to_numpy(), p["last_day"].to_numpy()
        start = p["journey_start"].to_numpy()
        active = np.flatnonzero((first <= d) & (last >= d))
        persona = self.persona[active]
        rate = np.array([cfg.PERSONAS[x][1] for x in persona]) * day_f
        span = np.maximum(last[active] - start[active] + 1, 1)
        progress = (d - start[active] + 0.5) / span
        rate = np.where(persona == "in_market", rate * (0.6 + 0.8 * np.sin(math.pi * progress)), rate)
        rate = np.where((persona == "pro") & (date.weekday() >= 5), rate * 0.2, rate)
        n_sess = rng.poisson(rate)
        who = np.repeat(active, n_sess)
        # device slot for each session
        second_ok = p["has_second_device"].to_numpy()[who] & (p["second_first_day"].to_numpy()[who] <= d)
        slot = np.where(second_ok & (rng.random(len(who)) < 0.35), 1, 0)
        dev = np.where(slot == 1, self.p_second_device[who], self.p_device[who])
        hours = np.empty(len(who), dtype=int)
        for dv, prof in cfg.HOUR_PROFILE.items():
            k = dev == dv
            pr = np.array(prof, float)
            hours[k] = rng.choice(24, size=k.sum(), p=pr / pr.sum())
        local_s = hours * 3600 + rng.integers(0, 3600, size=len(who))
        offset_h = np.array([TZ_OFFSET_H[t] for t in self.p_tz[who]])
        start_ms = WINDOW_START_MS + d * DAY_MS + local_s * 1000 - offset_h * 3_600_000
        start_ms = np.maximum(start_ms, WINDOW_START_MS + d * DAY_MS - 3_600_000 * 2)
        start_ms = np.maximum(start_ms, WINDOW_START_MS)
        order = np.lexsort((who, start_ms))

        out = DayOutput(d)
        for k in order:
            self._session(int(who[k]), int(slot[k]), int(start_ms[k]), int(offset_h[k]), d, rnd, out)
        return out

    # ------------------------------------------------------------------ one session
    def _session(self, person, slot, t, offset_h, d, rnd, out):
        persona = self.persona[person]
        aid = self._identity(person, slot, d, rnd)
        st = self.anon[aid]
        # One device never has two sessions at once: a new session starts at least 30 minutes
        # after the previous one ended (the client session rule), so sessions never overlap.
        last_end = st.get("last_end_ms")
        if last_end is not None and t < last_end + 1_800_000:
            t = last_end + 1_800_000 + rnd.randint(0, 3_600_000)
        device, platform = st["device"], st["platform"]
        sid = out.next_session_id()
        ctx = SessionCtx(self, out, person, aid, sid, d, platform, device, offset_h)
        bot = persona == "bot"
        landing = "srp" if bot else rnd.choices(list(cfg.LANDING_PAGE), list(cfg.LANDING_PAGE.values()))[0]
        ctx.emit("session_started", t, {"landing_page_type": landing, "traffic_source": self.p_acq[person]})
        if not bot and self.user_id[person] is None and self.p_registered[person] and rnd.random() < 0.3:
            self._create_user(person, t + 30_000, platform)          # registers during the window
            st["logged_in"] = True
            ctx.server("user_signed_up", t + 30_000, {"signup_method": rnd.choice(["email", "google", "apple"])})
        elif (not bot and self.user_id[person] is not None and not st["logged_in"] and rnd.random() < 0.15):
            st["logged_in"] = True
            ctx.server("user_logged_in", t + 2_000, {"login_method": rnd.choice(["email", "google", "apple"])})
        max_pages = rnd.randint(*cfg.BOT_PAGES_PER_SESSION) if bot else 40
        cont = CONTINUE_BY_PERSONA[persona]
        page, listing, search, referrer = landing, None, None, None
        new_search = False
        if landing == "listing_detail":
            listing = self._recommend(person, d, rnd, t)
            ctx.next_source = "external"
        for _ in range(max_pages):
            if page == "listing_detail" and (listing is None or not self.L.is_live(listing, (t - WINDOW_START_MS) / DAY_MS)):
                page = "srp"                      # listing gone: the user lands on results instead
            pv = out.next_page_view_id()
            dwell = (rnd.uniform(1, 4) if bot else
                     rnd.lognormvariate(math.log(cfg.DWELL_MEDIAN_S[page] * DEVICE_DWELL[device]), 0.6))
            ctx.page = (pv, page)
            layout = "default"
            if page == "srp":
                # a new search is submitted on the results page it produces (same page_view_id)
                if search is None or new_search or (bot and rnd.random() < 0.5):
                    search = self._new_search(person, rnd, bot)
                    ctx.emit("search_submitted", t, dict(search["props"]))
                new_search = False
                ctx.emit("page_viewed", t + 50, {"page_type": page, "referrer_page_type": referrer})
                clicked, nxt = self._srp(ctx, person, search, t, dwell, rnd, bot, cont)
                if nxt == "listing_detail":
                    listing = clicked
                    ctx.next_source = "search"
            elif page == "listing_detail":
                ctx.emit("page_viewed", t, {"page_type": page, "referrer_page_type": referrer})
                _, layout, nxt = self._ldp(ctx, person, listing, search, t, dwell, rnd, bot, cont)
                if nxt == "listing_detail":
                    listing = ctx.pending_listing
            else:
                ctx.emit("page_viewed", t, {"page_type": page, "referrer_page_type": referrer})
                _, nxt = self._other_page(ctx, person, page, t, rnd, cont, d)
                if nxt == "listing_detail":
                    listing = ctx.pending_listing
            local_hour = int(((t - WINDOW_START_MS) / 3_600_000 + offset_h) % 24)
            out.page_views.append((pv, t, aid, page, device, platform, self.p_country[person], dwell,
                                   layout, local_hour))
            referrer = page
            t += int(dwell * 1000) + rnd.randint(500, 4000)
            if bot:                               # scrapers alternate results and detail pages
                nxt = "srp" if page == "listing_detail" else "listing_detail"
                if nxt == "listing_detail":
                    listing = self._random_live(rnd, t)
                    ctx.next_source = "external"
            if nxt is None:
                break
            if nxt == "new_search":
                new_search = True
                nxt = "srp"
            elif nxt == "next_results_page":
                search["page"] += 1
                nxt = "srp"
            page = nxt
        st["last_end_ms"] = t                     # end of this session (used by the no-overlap rule)

    # ------------------------------------------------------------------ helpers
    def _random_live(self, rnd, t):
        a = self.L.active
        for _ in range(5):
            i = int(a[rnd.randrange(len(a))])
            if self.L.is_live(i, (t - WINDOW_START_MS) / DAY_MS):
                return i
        return None

    def _recommend(self, person, d, rnd, t):
        seg = self.L.segments[self.p_target[person]]
        pool = self.L.by_segment.get(seg)
        if pool is None or len(pool) == 0:
            return self._random_live(rnd, t)
        # recommendations: 30 random candidates of the person's target segment, weighted by appeal
        cand = [int(pool[int(rnd.random() * len(pool))]) for _ in range(30)]
        live = [i for i in cand if self.L.is_live(i, (t - WINDOW_START_MS) / DAY_MS)]
        if not live:
            return None
        return rnd.choices(live, [self.L.appeal[i] for i in live])[0]

    def _new_search(self, person, rnd, bot):
        self.search_counter += 1
        persona = self.persona[person]
        target = self.p_target[person]
        f, props = {}, {}
        p_make = {"casual": 0.3, "in_market": 0.55, "comparer": 0.65, "pro": 0.4, "bot": 0.5}[persona]
        if rnd.random() < p_make:
            midx = target if not bot else rnd.randrange(len(self.models))
            f["make_idx"] = int(self.L.model_make[midx])
            props["make"] = self.L.make_names[midx]
            if rnd.random() < 0.35:
                f["model_idx"] = int(midx)
                props["model"] = self.L.model_names[midx]
        if rnd.random() < 0.6:
            f["price_max"] = int(self.p_budget[person] * rnd.uniform(1.0, 1.2) // 500 * 500)
            props["price_max_eur"] = f["price_max"]
        if rnd.random() < 0.3:
            f["km_max"] = rnd.choice([50_000, 100_000, 150_000])
            props["km_max"] = f["km_max"]
        if rnd.random() < 0.25:
            f["year_min"] = rnd.choice([2015, 2017, 2019, 2021])
            props["year_min"] = f["year_min"]
        if rnd.random() < 0.2:
            f["fuel"] = rnd.choices(["gasoline", "diesel", "hybrid", "electric"], [0.4, 0.3, 0.2, 0.1])[0]
            props["fuel"] = f["fuel"]
        if rnd.random() < 0.12:
            f["transmission"] = "automatic"
            props["transmission"] = "automatic"
        if self.p_province[person] is not None and rnd.random() < 0.35:
            f["province_id"] = self.p_province[person]
            props["province_id"] = f["province_id"]
        sort = rnd.choices(["relevance", "price_asc", "newest", "km_asc"], [0.7, 0.18, 0.08, 0.04])[0]
        props["sort"] = sort
        sid = f"srch_{self.search_counter:08d}"
        props["search_id"] = sid
        props["filters_count"] = sum(1 for k in props if k not in ("sort", "search_id"))
        return {"id": sid, "filters": f, "sort": sort, "props": props, "page": 1}

    def _exp_variant(self, ctx, exp_id, t, d):
        """Server-side triggered assignment: returns the variant if the experiment is live."""
        exp = self.exp_by_id[exp_id]
        day_of_event = (t - WINDOW_START_MS) // DAY_MS       # the window is checked on the event time
        if not (exp["start_day"] <= day_of_event <= exp["end_day"]):
            return None
        person = ctx.person
        if self.p_internal[person]:
            return None
        key = (exp_id, ctx.aid)
        v = self.assignments.get(key)
        if v is None:
            v = pick_variant(exp, ctx.aid)
            self.assignments[key] = v
            ctx.out.assignments.append((exp_id, v, ctx.aid, self.user_id[person] if self.anon[ctx.aid]["logged_in"] else None,
                                        t, ctx.platform, ctx.device))
        if exp_id not in ctx.exposed:
            ctx.exposed.add(exp_id)
            ctx.emit("experiment_viewed", t + 400, {"experiment_id": exp_id, "variant_id": v})
        return v

    def _srp(self, ctx, person, search, t, dwell, rnd, bot, cont):
        tday = (t - WINDOW_START_MS) / DAY_MS
        res, count = self.L.search(search["filters"], tday, search["sort"], search["page"])
        v2 = self._exp_variant(ctx, "exp_002_srp_filters_sort", t, ctx.d)
        props = {"search_id": search["id"], "results_count": int(count), "page_number": search["page"],
                 "sort": search["sort"], "result_listing_ids": [self.L.ids[i] for i in res],
                 "featured_listing_ids": [self.L.ids[i] for i in res if self.L.featured[i] or self.L.top[i]]}
        if v2 is not None:
            props["experiments"] = [{"experiment_id": "exp_002_srp_filters_sort", "variant_id": v2}]
        ctx.emit("search_results_viewed", t + 400, props)
        if len(res) == 0:
            return None, ("new_search" if rnd.random() < 0.4 * cont else None)
        p_click = 0.9 if bot else cfg.CARD_CLICK_BASE * min(cont, 1.1)
        if v2 == "B":
            p_click *= self.params["exp002"]["card_click_mult"]
        if rnd.random() < min(p_click, 0.97):
            w = [(1 / (1 + cfg.POSITION_DECAY * j)) * self.L.appeal[i]
                 * (cfg.FEATURED_CLICK_BOOST if (self.L.featured[i] or self.L.top[i]) else 1.0)
                 for j, i in enumerate(res)]
            j = rnd.choices(range(len(res)), w)[0]
            ctx.emit("listing_card_clicked", t + int(dwell * 1000 * rnd.uniform(0.3, 0.9)),
                     {"listing_id": self.L.ids[res[j]], "search_id": search["id"], "position": j + 1 + (search["page"] - 1) * RESULTS_PER_PAGE,
                      "page_number": search["page"], "is_featured": bool(self.L.featured[res[j]] or self.L.top[res[j]])})
            return int(res[j]), "listing_detail"
        r = rnd.random()
        if r < 0.18 * cont and count > search["page"] * RESULTS_PER_PAGE:
            return None, "next_results_page"
        if r < 0.30 * cont:
            return None, "new_search"
        return None, None

    def _ldp(self, ctx, person, i, search, t, dwell, rnd, bot, cont):
        L, persona, device = self.L, self.persona[person], ctx.device
        d = ctx.d
        tday = (t - WINDOW_START_MS) / DAY_MS
        v1 = self._exp_variant(ctx, "exp_001_ldp_contact_redesign", t, d)
        v3 = self._exp_variant(ctx, "exp_003_ldp_market_price_badge", t, d)
        n_slots = 2 if v1 == "C" else 3
        layout = v1 if v1 is not None else "default"
        price = int(L.price_now(i, tday))
        band = str(price_band(price, L.est[i]))
        exps = [{"experiment_id": e, "variant_id": v} for e, v in
                (("exp_001_ldp_contact_redesign", v1), ("exp_003_ldp_market_price_badge", v3)) if v is not None]
        props = {"listing_id": L.ids[i], "make": L.make_names[L.model[i]], "model": L.model_names[L.model[i]],
                 "segment": L.segment[i], "price_eur": price, "year": int(L.year[i]), "mileage_km": int(L.km[i]),
                 "fuel": L.fuel[i], "seller_id": L.seller[i], "seller_type": L.seller_type[i],
                 "source": ctx.next_source or "external",
                 "search_id": search["id"] if (search is not None and ctx.next_source == "search") else None}
        if v3 == "B":
            props["price_badge"] = band
        if exps:
            props["experiments"] = exps
        ctx.next_source = None
        ctx.emit("listing_detail_viewed", t + 300, props)
        if bot:
            return n_slots, layout, None
        fav = self.favourites.setdefault(person, set())
        cmp_ = self.compare.setdefault(person, [])
        fav_p, cmp_p = cfg.PERSONAS[persona][4], cfg.PERSONAS[persona][5]
        t_act = t + int(dwell * 1000 * rnd.uniform(0.2, 0.6))
        if i in fav and rnd.random() < 0.1:
            fav.discard(i)
            ctx.emit("favourite_removed", t_act, {"listing_id": L.ids[i], "source_page_type": "listing_detail"})
        elif i not in fav and rnd.random() < fav_p * L.appeal[i] ** 0.5:
            fav.add(i)
            ctx.emit("favourite_added", t_act, {"listing_id": L.ids[i], "source_page_type": "listing_detail"})
        if i not in cmp_ and rnd.random() < cmp_p:
            if len(cmp_) >= 4:
                old = cmp_.pop(0)
                ctx.emit("compare_removed", t_act + 300, {"listing_id": L.ids[old]})
            cmp_.append(i)
            ctx.emit("compare_added", t_act + 600, {"listing_id": L.ids[i]})

        # --- contact intent (the experiment levers act here)
        contacted = self.contacted.setdefault(person, set())
        prm = self.params
        p = (cfg.PERSONAS[persona][3] * L.appeal[i] ** 0.7 * cfg.PRICE_BAND_CONTACT[band]
             * DEVICE_CONTACT[device] * (1 - cfg.AD_DENSITY_CONTACT_PER_SLOT * (n_slots - 3)))
        treated_cta = v1 in ("B", "C")
        if treated_cta:
            p *= prm["exp001"]["cta_contact_mult"][device]
        if v3 == "B":
            p *= prm["exp003"]["badge_contact_mult"][band]
        if treated_cta and v3 == "B":
            p *= prm["interaction"]["contact_mult"]
        if i in contacted:
            p *= 0.2
        after_contact = False
        if rnd.random() < min(p, 0.6):
            after_contact = self._contact(ctx, person, i, t, dwell, rnd, treated_cta)
        # --- next page
        density_cont = 1 - cfg.AD_DENSITY_CONTINUE_PER_SLOT * (n_slots - 3)
        if after_contact and rnd.random() < 0.5:
            return n_slots, layout, "messages"
        r = rnd.random()
        c = cont * density_cont
        if search is not None and r < 0.42 * c:
            return n_slots, layout, "srp"
        r2 = rnd.random()
        if r2 < 0.10 * c:
            ctx.pending_listing = self._similar(i, rnd, t)
            ctx.next_source = "similar"
            return n_slots, layout, ("listing_detail" if ctx.pending_listing is not None else None)
        if len(cmp_) >= 2 and r2 < 0.22 * c:
            return n_slots, layout, "compare"
        if fav and r2 < 0.25 * c:
            return n_slots, layout, "favourites"
        return n_slots, layout, None

    def _contact(self, ctx, person, i, t, dwell, rnd, treated_cta):
        L = self.L
        t_c = t + int(dwell * 1000 * rnd.uniform(0.4, 0.95))
        ch = cfg.CONTACT_CHANNEL[ctx.device]
        channel = rnd.choices(list(ch), list(ch.values()))[0]
        self.attempt_counter += 1
        attempt = f"cat_{self.attempt_counter:08d}"
        cta_position = "sticky" if treated_cta else "inline"
        base = {"listing_id": L.ids[i], "seller_id": L.seller[i], "contact_attempt_id": attempt,
                "channel": channel, "cta_position": cta_position}
        if channel == "phone":
            ctx.emit("phone_revealed", t_c, base)
            self.contacted[person].add(i)
            return False
        ctx.emit("contact_started", t_c, base)
        p_submit = cfg.CONTACT_SUBMIT_PROB * (self.params["exp001"]["cta_submit_mult"] if treated_cta else 1.0)
        if rnd.random() >= min(p_submit, 0.98):
            return False
        st = self.anon[ctx.aid]
        if self.user_id[person] is None:
            if rnd.random() >= cfg.ACCOUNT_CREATION_AT_CONTACT:   # does not want an account: abandons
                return False
            self._create_user(person, t_c + 20_000, ctx.platform)
            st["logged_in"] = True
            ctx.server("user_signed_up", t_c + 20_000, {"signup_method": rnd.choice(["email", "google", "apple"])})
        elif not st["logged_in"]:
            st["logged_in"] = True
            ctx.server("user_logged_in", t_c + 15_000, {"login_method": rnd.choice(["email", "google", "apple"])})
        self.lead_counter += 1
        lead = f"lead_{self.lead_counter:07d}"
        first = i not in self.contacted[person]
        self.contacted[person].add(i)
        t_s = t_c + rnd.randint(40_000, 120_000)
        ctx.server("contact_submitted", t_s, {"lead_id": lead, "listing_id": L.ids[i], "seller_id": L.seller[i],
                                              "channel": channel, "contact_attempt_id": attempt,
                                              "is_first_contact_for_listing": first})
        tier = L.tier[i]
        resp = L.responsiveness[i]
        if rnd.random() < min(0.98, cfg.SELLER_RESPONSE_PROB[tier] * resp ** 0.3):
            hours = rnd.lognormvariate(math.log(cfg.SELLER_RESPONSE_MEDIAN_H[tier] / resp), 0.8)
            t_r = t_s + int(hours * 3_600_000)
            if t_r < WINDOW_START_MS + cfg.N_DAYS * DAY_MS:      # right-censored at the window end
                ctx.server("seller_response_received", t_r, {"lead_id": lead, "listing_id": L.ids[i],
                                                             "seller_id": L.seller[i],
                                                             "response_time_s": int((t_r - t_s) / 1000)})
        return True

    def _similar(self, i, rnd, t):
        pool = self.L.by_segment.get(self.L.segment[i])
        if pool is None:
            return None
        target = self.L.price0[i]
        for _ in range(6):
            j = int(pool[int(rnd.random() * len(pool))])
            if j != i and abs(self.L.price0[j] - target) < 0.3 * target and self.L.is_live(j, (t - WINDOW_START_MS) / DAY_MS):
                return j
        return None

    def _other_page(self, ctx, person, page, t, rnd, cont, d):
        L = self.L
        if page == "home":
            r = rnd.random()
            if r < 0.62 * cont:
                return None, "new_search"
            if r < 0.70 * cont:
                ctx.next_source = "home"
                ctx.pending_listing = self._recommend(person, d, rnd, t)
                return None, ("listing_detail" if ctx.pending_listing is not None else None)
            return None, None
        if page == "compare":
            live = [j for j in self.compare.get(person, []) if L.is_live(j, (t - WINDOW_START_MS) / DAY_MS)]
            ctx.emit("comparison_viewed", t + 300, {"compare_listing_ids": [L.ids[j] for j in live]})
            if live and rnd.random() < 0.45:
                ctx.next_source = "compare"
                ctx.pending_listing = rnd.choice(live)
                return None, "listing_detail"
            return None, None
        if page == "favourites":
            live = [j for j in self.favourites.get(person, set()) if L.is_live(j, (t - WINDOW_START_MS) / DAY_MS)]
            if live and rnd.random() < 0.5:
                ctx.next_source = "favourites"
                ctx.pending_listing = rnd.choice(sorted(live))
                return None, "listing_detail"
            return None, None
        if page == "messages":
            return None, None
        return None, None


class SessionCtx:
    """Per-session helper that stamps the common event envelope."""

    def __init__(self, sim, out, person, aid, sid, d, platform, device, offset_h):
        self.sim, self.out, self.person, self.aid, self.sid, self.d = sim, out, person, aid, sid, d
        self.platform, self.device = platform, device
        self.page = (None, None)
        self.exposed = set()
        self.next_source = None
        self.pending_listing = None

    def emit(self, name, ts, props):
        st = self.sim.anon[self.aid]
        uid = self.sim.user_id[self.person] if st["logged_in"] else None
        self.out.events.append((name, st["platform"], ts, self.aid, uid, self.sid, self.page[0], st["platform"],
                                self.sim.app_version(self.aid, self.d), st["device"], st["os"], st["browser"],
                                self.sim.p_country[self.person], self.sim.p_tz[self.person], props))

    def server(self, name, ts, props):
        self.out.events.append((name, "server", ts, self.aid, self.sim.user_id[self.person], None, None,
                                self.platform, None, None, None, None, None, None, props))


class DayOutput:
    def __init__(self, d):
        self.d = d
        self.events, self.page_views, self.assignments = [], [], []
        self.session_n = self.pv_n = 0
        self.tag = (cfg.START_DATE + timedelta(d)).strftime("%Y%m%d")

    def next_session_id(self):
        self.session_n += 1
        return f"ses_{self.tag}_{self.session_n:07d}"

    def next_page_view_id(self):
        self.pv_n += 1
        return f"pv_{self.tag}_{self.pv_n:08d}"


EVENT_COLUMNS = ["event_name", "event_source", "event_ts_ms", "anonymous_id", "user_id", "session_id",
                 "page_view_id", "platform", "app_version", "device_type", "os", "browser", "country",
                 "timezone", "properties"]


def events_frame(rows):
    df = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    df["properties"] = [json.dumps({k: v for k, v in p.items() if v is not None}, sort_keys=True,
                                   ensure_ascii=False, default=_json_default) for p in df["properties"]]
    return df


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return str(o)
