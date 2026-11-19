"""Controlled data-quality anomalies (raw only).

Each anomaly is a separate function with a documented mechanism and a row count that
goes to the manifest. Identity-level choices use a deterministic hash, so they are the
same on every day. Assignment variants, server conversion events and ad revenue rows
are never altered, so every analytical scenario stays recoverable.
"""

import hashlib
import json

import numpy as np
import pandas as pd

import pa_config as cfg

A = cfg.ANOMALIES


def _bucket(salt, key):
    return int(hashlib.sha256(f"{salt}:{key}".encode()).hexdigest()[:8], 16) / 0x100000000


class IdentityAnomalies:
    """Identity-level anomaly membership (consent rejection, client clock skew)."""

    def __init__(self, seed, bot_anons):
        self.seed = seed
        self.bot_anons = bot_anons
        self.consent, self.skew = {}, {}

    def consent_rejected(self, aid):
        if aid not in self.consent:
            self.consent[aid] = (aid not in self.bot_anons and
                                 _bucket(f"consent{self.seed}", aid) < A["q10_consent_rejected"]["identity_rate"])
        return self.consent[aid]

    def skew_ms(self, aid):
        if aid not in self.skew:
            u = _bucket(f"skew{self.seed}", aid)
            if u < A["q04_client_clock_skew"]["identity_rate"]:
                hours = 2 + (_bucket(f"skewh{self.seed}", aid) * (A["q04_client_clock_skew"]["max_offset_h"] - 2))
                sign = 1 if _bucket(f"skews{self.seed}", aid) < 0.5 else -1
                self.skew[aid] = int(sign * hours * 3_600_000)
            else:
                self.skew[aid] = 0
        return self.skew[aid]


def inject_events(ev, d, rng, ident, counts):
    """ev: one generation day of clean events (with ms columns). Returns the raw version."""
    ev = ev.copy()
    client = ev["event_source"] != "server"

    # Q10: consent rejected -> no client analytics events for that identity (server events stay)
    rej = client & ev["anonymous_id"].map(lambda a: ident.consent_rejected(a) if isinstance(a, str) else False)
    counts["q10_consent_rejected"] += int(rej.sum())
    ev = ev[~rej].reset_index(drop=True)
    client = ev["event_source"] != "server"

    # Q09: lost client exposure events, more often in EXP-001 arm C (an ad-layout script error)
    q9 = A["q09_missing_exposure_events"]
    is_exp = ev["event_name"] == "experiment_viewed"
    loss = np.where((ev["_exp_id"] == "exp_001_ldp_contact_redesign") & (ev["_variant"] == "C"),
                    q9["loss_rate_c"], q9["loss_rate_other"])
    drop9 = is_exp & (rng.random(len(ev)) < loss)
    counts["q09_missing_exposure_events"] += int(drop9.sum())
    ev = ev[~drop9].reset_index(drop=True)

    # Q05: Android 5.2.0 sends listing_detail_viewed without listing_id for one week
    q5 = A["q05_missing_listing_id"]
    if q5["from_day"] <= d <= q5["to_day"]:
        k = (ev["event_name"] == "listing_detail_viewed") & (ev["app_version"] == q5["app_version"])
        ev.loc[k, "properties"] = [json.dumps({kk: vv for kk, vv in json.loads(p).items() if kk != "listing_id"},
                                              sort_keys=True, ensure_ascii=False) for p in ev.loc[k, "properties"]]
        counts["q05_missing_listing_id"] += int(k.sum())

    # Q06: one web release emits the event name in the wrong casing for three days
    q6 = A["q06_event_name_casing"]
    if q6["from_day"] <= d <= q6["to_day"]:
        k = (ev["event_name"] == "listing_detail_viewed") & (ev["event_source"] == "web")
        ev.loc[k, "event_name"] = q6["bad_name"]
        counts["q06_event_name_casing"] += int(k.sum())

    # Q04: client clock skew (event_ts and sent_at shifted; received_at is the server clock)
    client = ev["event_source"] != "server"
    skew = np.where(client, ev["anonymous_id"].map(lambda a: ident.skew_ms(a) if isinstance(a, str) else 0), 0)
    k = skew != 0
    ev.loc[k, "event_ts_ms"] = ev.loc[k, "event_ts_ms"] + skew[k]
    ev.loc[k, "sent_at_ms"] = ev.loc[k, "sent_at_ms"] + skew[k]
    counts["q04_client_clock_skew"] += int(k.sum())

    # Q03: app events batched offline arrive 1-72 h late (sent_at and received_at shift together)
    app = ev["event_source"].isin(["ios", "android"])
    late = app & (rng.random(len(ev)) < A["q03_late_app_events"]["rate"])
    delay = (rng.uniform(1, A["q03_late_app_events"]["max_delay_h"], size=len(ev)) * 3_600_000).astype("int64")
    ev.loc[late, "sent_at_ms"] = ev.loc[late, "sent_at_ms"] + delay[late]
    ev.loc[late, "received_at_ms"] = ev.loc[late, "received_at_ms"] + delay[late]
    counts["q03_late_app_events"] += int(late.sum())

    # Q02: iOS 4.8.0 fires favourite_added twice (new event_id, < 1 s apart)
    k = (ev["event_name"] == "favourite_added") & (ev["app_version"] == A["q02_ios_double_favourite"]["app_version"])
    dup2 = ev[k].copy()
    dup2["event_id"] = dup2["event_id"] + "_r"
    shift = rng.integers(200, 800, size=len(dup2))
    for c in ["event_ts_ms", "sent_at_ms", "received_at_ms"]:
        dup2[c] = dup2[c] + shift
    counts["q02_ios_double_favourite"] += len(dup2)

    # Q01: client retries: exact duplicates of some client events (same event_id), received again later
    client = ev["event_source"] != "server"
    k = client & (rng.random(len(ev)) < A["q01_duplicate_events"]["rate"])
    dup1 = ev[k].copy()
    dup1["received_at_ms"] = dup1["received_at_ms"] + rng.integers(1_000, 30_000, size=len(dup1))
    counts["q01_duplicate_events"] += len(dup1)

    return pd.concat([ev, dup2, dup1], ignore_index=True)


def inject_listings(listings, rng, counts):
    """Q07 typos in mileage/price; Q08 dealer reposts of the same vehicle under a new listing_id."""
    lst = listings.copy()
    q7 = A["q07_listing_value_typos"]
    n = len(lst)
    km_bad = rng.random(n) < q7["km_rate"]
    lst.loc[km_bad, "mileage_km"] = np.where(lst.loc[km_bad, "year"] <= 2024, 0, lst.loc[km_bad, "mileage_km"] * 10)
    price_bad = rng.random(n) < q7["price_rate"]
    lst.loc[price_bad, "price_eur"] = np.where(rng.random(price_bad.sum()) < 0.5,
                                              np.maximum(1, lst.loc[price_bad, "price_eur"] // 1000),
                                              lst.loc[price_bad, "price_eur"] * 10)
    counts["q07_listing_value_typos"] += int(km_bad.sum() + price_bad.sum())
    # Reposts: a dealer re-uploads a vehicle that is still for sale. Only listings active at the
    # snapshot qualify, the copy stays active and is published before the end of the window.
    dealer = lst[(lst["seller_type_internal"] == "dealer") & (lst["status"] == "active")]
    rep = dealer[rng.random(len(dealer)) < A["q08_dealer_reposts"]["rate"]].copy()
    start = len(listings) + 1
    rep["listing_id"] = [f"lst_{start + i:06d}" for i in range(len(rep))]
    latest = rep["snapshot_at"] - pd.Timedelta(hours=1)
    shifted = rep["published_ts"] + pd.to_timedelta(rng.integers(1, 20, size=len(rep)), unit="D")
    rep["published_ts"] = shifted.where(shifted < latest, latest)
    rep["status_updated_ts"] = pd.NaT
    counts["q08_dealer_reposts"] += len(rep)
    return pd.concat([lst, rep], ignore_index=True), set(lst.loc[km_bad | price_bad, "listing_id"]), set(rep["listing_id"])
