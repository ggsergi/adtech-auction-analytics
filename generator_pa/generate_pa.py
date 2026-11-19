"""Entry point: synthetic used-vehicle marketplace (pub_06) for raw_product_analytics.

Usage (PowerShell, repo root, .venv active):
    python generator_pa/generate_pa.py --scale dev --seed 42

Output under data/pa/<scale>/ (git-ignored):
    clean/<table>/...      ground truth before anomalies
    raw/<table>/...        what gets loaded to BigQuery (anomalies injected)
    manifest.json          row counts per table and dt, rows affected per anomaly (no outcomes)
    sealed/ground_truth.json   sealed: never printed, never loaded
Requires data/pa/sealed/experiment_params.json (sealed) and data/dev/dimensions/*.csv
(raw_adtech dimensions: advertisers, dsps, ssps) for the cross-dataset keys.
"""

import argparse
import json
import random
import shutil
import sys
import time
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import anomalies  # noqa: E402
import ads  # noqa: E402
import behaviour  # noqa: E402
import catalog  # noqa: E402
import entities  # noqa: E402
import pa_config as cfg  # noqa: E402
import sealed  # noqa: E402
from storage_pa import write_event_table, write_snapshot  # noqa: E402

DAY_MS = behaviour.DAY_MS
WSTART = behaviour.WINDOW_START_MS


def day_ms(day_float):
    return (WSTART + np.round(np.asarray(day_float, float) * DAY_MS)).astype("int64")


def stamp_transport(ev, rng):
    """sent_at / received_at: client batching delay; server events are logged on arrival."""
    n = len(ev)
    client = (ev["event_source"] != "server").to_numpy()
    app = ev["event_source"].isin(["ios", "android"]).to_numpy()
    batch = np.where(app, rng.uniform(2_000, 60_000, size=n), rng.uniform(200, 3_000, size=n)).astype("int64")
    ts = ev["event_ts_ms"].to_numpy("int64")
    sent = np.where(client, ts + batch, -1)
    recv = np.where(client, sent + rng.integers(50, 500, size=n), ts + rng.integers(50, 2_000, size=n))
    ev["sent_at_ms"] = pd.array(np.where(client, sent, 0), dtype="Int64")
    ev.loc[~client, "sent_at_ms"] = pd.NA
    ev["received_at_ms"] = recv.astype("int64")
    return ev


def lifecycle_events(listings, sellers, promos, seller_user, models):
    """Server events of the supply side (listing lifecycle, promotions, seller signups)."""
    rows = []
    mk, md = models["make"].to_numpy(), models["model"].to_numpy()
    prov = dict(zip(sellers["seller_id"], sellers["province_id"]))
    # itertuples renames columns that start with "_", so expose the latent lifecycle columns first
    lst = listings.rename(columns={"_drop_day": "drop_day", "_end_day": "end_day", "_end_reason": "end_reason"})
    for r in lst.itertuples():
        uid = seller_user.get(r.seller_id)
        if 0 <= r.published_day < cfg.N_DAYS:
            rows.append(("listing_created", r.published_day, uid, {
                "listing_id": r.listing_id, "seller_id": r.seller_id, "make": mk[r.model_idx], "model": md[r.model_idx],
                "year": int(r.year), "mileage_km": int(r.mileage_km), "price_eur": int(r.initial_price_eur),
                "fuel": r.fuel, "province_id": prov[r.seller_id], "photos_count": int(r.photos_count)}))
        if 0 <= r.drop_day < cfg.N_DAYS:
            rows.append(("listing_updated", r.drop_day, uid, {
                "listing_id": r.listing_id, "seller_id": r.seller_id, "changed_fields": ["price"],
                "old_price_eur": int(r.initial_price_eur), "new_price_eur": int(r.price_after_drop_eur)}))
        if 0 <= r.end_day < cfg.N_DAYS:
            rows.append((f"listing_{r.end_reason}", r.end_day, uid,
                         {"listing_id": r.listing_id, "seller_id": r.seller_id}))
    for r in promos[promos["billing"] == "pay_per_use"].itertuples():
        if 0 <= r.start_day < cfg.N_DAYS:
            rows.append(("promotion_purchased", r.start_day, seller_user.get(r.seller_id), {
                "promotion_id": r.promotion_id, "listing_id": r.listing_id, "seller_id": r.seller_id,
                "product": r.product, "price_eur": float(r.price_eur)}))
    new_priv = sellers[(sellers["seller_type"] == "private") & (sellers["created_day"] >= 0)]
    for r in new_priv.itertuples():
        rows.append(("user_signed_up", r.created_day - 0.02, seller_user[r.seller_id], {"signup_method": "email"}))
    ev = pd.DataFrame(rows, columns=["event_name", "day", "user_id", "properties"])
    ev["gen_day"] = np.floor(ev["day"]).astype(int)
    ev["event_ts_ms"] = day_ms(ev["day"])
    return ev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", choices=cfg.SCALES, default="dev")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=Path("data/pa"))
    ap.add_argument("--adtech-dims", type=Path, default=Path("data/dev/dimensions"))
    args = ap.parse_args()
    t0 = time.time()
    params, params_hash = sealed.load_params(args.out)
    out_dir = args.out / args.scale
    clean_dir, raw_dir = out_dir / "clean", out_dir / "raw"
    for folder in (clean_dir, raw_dir):
        if folder.exists():
            shutil.rmtree(folder)

    # ---------------------------------------------------------------- entities
    rng = lambda step: np.random.default_rng([args.seed, step])
    locations = catalog.locations_table()
    models = catalog.models_table()
    persons = entities.build_persons(rng(101), cfg.SCALES[args.scale]["n_persons"], locations, models)
    sellers = entities.build_sellers(rng(102), args.scale, locations)
    listings = entities.build_listings(rng(103), args.scale, sellers, models)
    promos = entities.build_promotions(rng(104), listings, sellers)
    ad_units = entities.build_ad_units()
    campaigns = entities.build_campaigns(rng(105), args.adtech_dims,
                                         cfg.SCALES[args.scale]["n_persons"] / cfg.SCALES["dev"]["n_persons"])
    print(f"entities: persons={len(persons):,} sellers={len(sellers):,} listings={len(listings):,} "
          f"promotions={len(promos):,}  ({time.time() - t0:.0f}s)")

    # accounts: existing buyer accounts, then private-seller accounts
    r_acc = rng(106)
    reg = persons[persons["registered"]]
    existing = reg[r_acc.random(len(reg)) < 0.6]
    users, existing_ids, k = [], {}, 1
    for r in existing.itertuples():
        uid = f"usr_{k:06d}"
        k += 1
        existing_ids[r.person_idx] = uid
        signup_day = -float(r_acc.uniform(1, 1200))
        users.append((uid, int(day_ms(signup_day)), r.platform, r.province_id, r.country, r.acquisition_channel,
                      "dealer_staff" if r.persona == "pro" else "buyer", bool(r.is_internal)))
    seller_user = {}
    priv = sellers[sellers["seller_type"] == "private"]
    for r in priv.itertuples():
        uid = f"usr_{k:06d}"
        k += 1
        seller_user[r.seller_id] = uid
        signup_day = r.created_day - (0.02 if r.created_day >= 0 else float(r_acc.uniform(1, 900)))
        users.append((uid, int(day_ms(signup_day)), "web", r.province_id, "ES",
                      r_acc.choice(["organic_search", "direct", "paid_search"]), "private_seller", False))
    sellers["user_id"] = sellers["seller_id"].map(seller_user)

    L = behaviour.ListingIndex(listings, models, sellers, promos)
    sim = behaviour.Simulator(args.seed, persons, L, models, params, existing_ids, k)
    life = lifecycle_events(listings, sellers, promos, seller_user, models)
    bot_persons = set(persons.index[persons["persona"] == "bot"])
    ident = anomalies.IdentityAnomalies(args.seed, bot_anons=set())
    anomaly_counts = defaultdict(int)
    clean_counts, raw_counts = defaultdict(dict), defaultdict(dict)

    # ---------------------------------------------------------------- daily loop
    for d in range(cfg.N_DAYS):
        tag = (cfg.START_DATE + timedelta(d)).strftime("%Y%m%d")
        out = sim.run_day(d)
        ident.bot_anons = {a for a, st in sim.anon.items() if st["person"] in bot_persons}
        ev = behaviour.events_frame(out.events)
        lev = life[life["gen_day"] == d]
        if len(lev):
            extra = pd.DataFrame({c: None for c in behaviour.EVENT_COLUMNS}, index=range(len(lev)))
            extra["event_name"] = lev["event_name"].to_numpy()
            extra["event_source"] = "server"
            extra["event_ts_ms"] = lev["event_ts_ms"].to_numpy()
            extra["user_id"] = lev["user_id"].to_numpy()
            extra["properties"] = [json.dumps(p, sort_keys=True, ensure_ascii=False) for p in lev["properties"]]
            ev = pd.concat([ev, extra], ignore_index=True)
        ev["event_ts_ms"] = ev["event_ts_ms"].astype("int64")
        ev = ev.sort_values("event_ts_ms", kind="stable").reset_index(drop=True)
        ev.insert(0, "event_id", [f"evt_{tag}_{i + 1:08d}" for i in range(len(ev))])
        ev = stamp_transport(ev, np.random.default_rng([args.seed, 400, d]))
        exp_props = [json.loads(p) if n == "experiment_viewed" else {} for n, p in zip(ev["event_name"], ev["properties"])]
        ev["_exp_id"] = [p.get("experiment_id") for p in exp_props]
        ev["_variant"] = [p.get("variant_id") for p in exp_props]
        cols = ["event_id", "event_name", "event_source", "event_ts_ms", "sent_at_ms", "received_at_ms",
                "anonymous_id", "user_id", "session_id", "page_view_id", "platform", "app_version",
                "device_type", "os", "browser", "country", "timezone", "properties"]
        write_event_table(ev[cols], "raw_events", clean_dir, tag, clean_counts)
        raw_ev = anomalies.inject_events(ev, d, np.random.default_rng([args.seed, 500, d]), ident, anomaly_counts)
        write_event_table(raw_ev[cols], "raw_events", raw_dir, tag, raw_counts)

        asg = pd.DataFrame(out.assignments, columns=["experiment_id", "variant_id", "unit_id", "user_id_at_assignment",
                                                     "assigned_ts_ms", "platform", "device_type"])
        asg.insert(2, "unit_type", "anonymous_id")
        write_event_table(asg, "raw_experiment_assignments", clean_dir, tag, clean_counts)
        write_event_table(asg, "raw_experiment_assignments", raw_dir, tag, raw_counts)

        req = ads.build_requests(out.page_views, ad_units, d, np.random.default_rng([args.seed, 600, d]))
        ad_tables = ads.simulate_ads(req, campaigns, d, np.random.default_rng([args.seed, 601, d]))
        for table, df in ad_tables.items():
            write_event_table(df, table, clean_dir, tag, clean_counts)
            write_event_table(df, table, raw_dir, tag, raw_counts)
        if d % 10 == 0 or d == cfg.N_DAYS - 1:
            print(f"{cfg.START_DATE + timedelta(d)}  events={len(ev):,} page_views={len(out.page_views):,} "
                  f"ad_requests={len(req):,}  ({time.time() - t0:.0f}s)")

    # ---------------------------------------------------------------- snapshot tables
    end = cfg.N_DAYS
    snap_ts = entities.day_to_ts([end])[0]
    users_all = users + sim.new_users
    users_df = pd.DataFrame(users_all, columns=["user_id", "signup_ts_ms", "signup_platform", "province_id", "country",
                                                "acquisition_channel", "user_type", "is_internal"])
    users_df["signup_ts"] = pd.to_datetime(users_df["signup_ts_ms"], unit="ms", utc=True).astype("datetime64[ms, UTC]")
    users_df = users_df.drop(columns="signup_ts_ms").assign(snapshot_at=snap_ts).sort_values("user_id").reset_index(drop=True)

    sellers_out = sellers.assign(
        created_ts=entities.day_to_ts(sellers["created_day"]).astype("datetime64[ms, UTC]"), snapshot_at=snap_ts
    )[["seller_id", "seller_type", "user_id", "province_id", "dealer_tier", "dealer_size_band", "created_ts", "snapshot_at"]]

    prov = dict(zip(sellers["seller_id"], sellers["province_id"]))
    status = np.where(listings["_end_day"] >= end, "active", listings["_end_reason"])
    listings_out = pd.DataFrame({
        "listing_id": listings["listing_id"], "seller_id": listings["seller_id"],
        "model_id": models["model_id"].to_numpy()[listings["model_idx"]],
        "make": models["make"].to_numpy()[listings["model_idx"]], "model": models["model"].to_numpy()[listings["model_idx"]],
        "year": listings["year"], "mileage_km": listings["mileage_km"], "fuel": listings["fuel"],
        "transmission": listings["transmission"], "body_type": models["body_type"].to_numpy()[listings["model_idx"]],
        "power_hp": listings["power_hp"], "colour": listings["colour"],
        "price_eur": np.where(listings["_drop_day"] < end, listings["price_after_drop_eur"], listings["initial_price_eur"]),
        "estimated_market_price_eur": listings["estimated_market_price_eur"],
        "photos_count": listings["photos_count"], "warranty_months": listings["warranty_months"],
        "province_id": listings["seller_id"].map(prov),
        "published_ts": entities.day_to_ts(listings["published_day"]).astype("datetime64[ms, UTC]"),
        "status": status,
        "status_updated_ts": entities.day_to_ts(np.where(listings["_end_day"] >= end, listings["published_day"],
                                                         listings["_end_day"])).astype("datetime64[ms, UTC]"),
        "snapshot_at": snap_ts,
    })
    listings_out.loc[listings_out["status"] == "active", "status_updated_ts"] = pd.NaT
    promos_out = promos.assign(
        start_ts=entities.day_to_ts(promos["start_day"]).astype("datetime64[ms, UTC]"),
        end_ts=entities.day_to_ts(promos["end_day"]).astype("datetime64[ms, UTC]"),
    )[["promotion_id", "listing_id", "seller_id", "product", "start_ts", "end_ts", "price_eur", "billing"]]
    experiments_out = pd.DataFrame([
        {"experiment_id": e["experiment_id"], "experiment_name": e["experiment_name"], "surface": e["surface"],
         "variant_id": v, "variant_name": name, "allocation_pct": round(share * 100, 2), "unit_type": "anonymous_id",
         "start_ts": entities.day_to_ts([e["start_day"]])[0],
         "end_ts": entities.day_to_ts([e["end_day"] + 1])[0], "hypothesis": e["hypothesis"],
         "primary_metric": e["primary_metric"]}
        for e in cfg.EXPERIMENTS for v, name, share in e["variants"]])
    for c in ["start_ts", "end_ts"]:
        experiments_out[c] = experiments_out[c].astype("datetime64[ms, UTC]")
    models_out = models.drop(columns=["popularity", "powertrain"])
    campaigns_out = campaigns.drop(columns="_industry")
    publishers_out = pd.DataFrame([cfg.PUBLISHER])

    snapshots = {"raw_locations": locations, "raw_vehicle_models": models_out, "raw_users": users_df,
                 "raw_sellers": sellers_out, "raw_listing_promotions": promos_out, "raw_experiments": experiments_out,
                 "raw_publishers": publishers_out, "raw_ad_units": ad_units, "raw_ad_campaigns": campaigns_out}
    for name, df in snapshots.items():
        write_snapshot(df, name, clean_dir, clean_counts)
        write_snapshot(df, name, raw_dir, raw_counts)
    write_snapshot(listings_out, "raw_listings", clean_dir, clean_counts)
    raw_listings, typo_ids, repost_ids = anomalies.inject_listings(
        listings_out.assign(seller_type_internal=listings["seller_type"].to_numpy()),
        np.random.default_rng([args.seed, 700]), anomaly_counts)
    write_snapshot(raw_listings.drop(columns="seller_type_internal"), "raw_listings", raw_dir, raw_counts)

    # ---------------------------------------------------------------- manifest and sealed truth
    def summary(counts):
        return {t: {"total": sum(v.values()), "by_partition": dict(sorted(v.items()))} for t, v in sorted(counts.items())}

    manifest = {"scale": args.scale, "seed": args.seed, "start_date": str(cfg.START_DATE), "n_days": cfg.N_DAYS,
                "sealed_params_sha256": params_hash, "clean": summary(clean_counts), "raw": summary(raw_counts),
                "anomalies": dict(sorted(anomaly_counts.items())),
                "experiments_units_assigned": {e: int(sum(1 for (x, _) in sim.assignments if x == e))
                                               for e in sorted(sim.exp_by_id)}}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    bot_anons = sorted(a for a, st in sim.anon.items() if st["person"] in bot_persons)
    sealed.write_ground_truth(out_dir, {
        "experiment_params": params, "experiment_params_sha256": params_hash,
        "bot_anonymous_ids": bot_anons,
        "consent_rejected_anonymous_ids": sorted(a for a, v in ident.consent.items() if v),
        "clock_skew_anonymous_ids_ms": {a: v for a, v in sorted(ident.skew.items()) if v},
        "listing_value_typo_ids": sorted(typo_ids), "dealer_repost_listing_ids": sorted(repost_ids),
        "anomaly_rows": dict(sorted(anomaly_counts.items())),
        "note": "Sealed. Do not open before the pre-analysis memo is committed.",
    })
    print(f"\nDone in {time.time() - t0:.0f}s. Output: {out_dir}")
    for t in sorted(raw_counts):
        print(f"  {t:<28} clean={sum(clean_counts[t].values()):>11,}  raw={sum(raw_counts[t].values()):>11,}")
    print("anomalies:", dict(sorted(anomaly_counts.items())))


if __name__ == "__main__":
    main()
