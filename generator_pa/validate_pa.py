"""Local validation of a generated run (no BigQuery).

Usage:  python generator_pa/validate_pa.py --scale dev
Prints PASS / FAIL / WARN per check and only overall aggregates: nothing is reported by
experiment arm. Arm-level clean metrics are written to the sealed ground truth, unprinted.
Exit code 1 if any check FAILs.
"""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pa_config as cfg  # noqa: E402
import sealed  # noqa: E402

RESULTS = []


def check(name, ok, detail="", warn=False):
    status = "PASS" if ok else ("WARN" if warn else "FAIL")
    RESULTS.append((status, name))
    print(f"[{status}] {name}{(' - ' + detail) if detail else ''}")


def read(root, table, columns=None):
    files = sorted((Path(root) / table).rglob("*.parquet"))
    return pd.concat([pq.read_table(f, columns=columns).to_pandas() for f in files], ignore_index=True)


def prop(series, key):
    """Extract a string property from the JSON column without parsing every row."""
    return series.str.extract(rf'"{key}": "([^"]*)"', expand=False)


def chi2_sf(stat, df):
    if df == 1:
        return math.erfc(math.sqrt(stat / 2))
    if df == 2:
        return math.exp(-stat / 2)
    xs = np.linspace(stat, stat + 400, 40001)
    pdf = xs ** (df / 2 - 1) * np.exp(-xs / 2) / (2 ** (df / 2) * math.gamma(df / 2))
    return float(np.trapezoid(pdf, xs))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", default="dev")
    ap.add_argument("--out", type=Path, default=Path("data/pa"))
    ap.add_argument("--adtech-dims", type=Path, default=Path("data/dev/dimensions"))
    args = ap.parse_args()
    base = args.out / args.scale
    clean, raw = base / "clean", base / "raw"
    manifest = json.loads((base / "manifest.json").read_text())
    A = manifest["anomalies"]
    win_start = pd.Timestamp(cfg.START_DATE, tz="UTC")
    win_end = win_start + pd.Timedelta(days=cfg.N_DAYS)

    print("== 1. Row counts vs manifest")
    for layer, root in (("clean", clean), ("raw", raw)):
        bad = []
        for t, info in manifest[layer].items():
            n = sum(pq.ParquetFile(f).metadata.num_rows for f in (root / t).rglob("*.parquet"))
            if n != info["total"]:
                bad.append(f"{t}: {n} vs {info['total']}")
        check(f"{layer}: every table matches the manifest ({len(manifest[layer])} tables)", not bad, "; ".join(bad))

    print("\n== 2. Primary keys (clean)")
    ev = read(clean, "raw_events", ["event_id", "event_name", "event_source", "event_ts", "sent_at", "received_at",
                                    "anonymous_id", "user_id", "session_id", "page_view_id", "app_version", "properties"])
    users, sellers, listings = read(clean, "raw_users"), read(clean, "raw_sellers"), read(clean, "raw_listings")
    models, locs, promos = read(clean, "raw_vehicle_models"), read(clean, "raw_locations"), read(clean, "raw_listing_promotions")
    asg, req, bids = read(clean, "raw_experiment_assignments"), read(clean, "raw_ad_requests"), read(clean, "raw_ad_bids")
    imps, clicks = read(clean, "raw_ad_impressions"), read(clean, "raw_ad_clicks")
    units, camps = read(clean, "raw_ad_units"), read(clean, "raw_ad_campaigns")
    for name, df, key in [("raw_events.event_id", ev, ["event_id"]), ("raw_users.user_id", users, ["user_id"]),
                          ("raw_sellers.seller_id", sellers, ["seller_id"]), ("raw_listings.listing_id", listings, ["listing_id"]),
                          ("raw_listing_promotions.promotion_id", promos, ["promotion_id"]),
                          ("raw_experiment_assignments (experiment_id, unit_id)", asg, ["experiment_id", "unit_id"]),
                          ("raw_ad_requests.auction_id", req, ["auction_id"]), ("raw_ad_bids.bid_id", bids, ["bid_id"]),
                          ("raw_ad_impressions.impression_id", imps, ["impression_id"]),
                          ("raw_ad_impressions.auction_id (<= 1 per auction)", imps, ["auction_id"]),
                          ("raw_ad_clicks.click_id", clicks, ["click_id"])]:
        check(f"unique {name}", not df.duplicated(key).any(), f"{len(df):,} rows")

    print("\n== 3. Referential integrity (clean)")
    lid = prop(ev["properties"], "listing_id")
    adv = pd.read_csv(args.adtech_dims / "advertisers.csv")
    dsps = pd.read_csv(args.adtech_dims / "dsps.csv")
    ssps = pd.read_csv(args.adtech_dims / "ssps.csv")
    pv_ids = ev.loc[ev["event_name"] == "page_viewed", "page_view_id"]
    fks = [
        ("raw_listings.seller_id -> raw_sellers", listings["seller_id"], sellers["seller_id"]),
        ("raw_listings.model_id -> raw_vehicle_models", listings["model_id"], models["model_id"]),
        ("raw_listings.province_id -> raw_locations", listings["province_id"], locs["province_id"]),
        ("raw_sellers.user_id -> raw_users", sellers["user_id"].dropna(), users["user_id"]),
        ("raw_users.province_id -> raw_locations", users["province_id"].dropna(), locs["province_id"]),
        ("raw_listing_promotions.listing_id -> raw_listings", promos["listing_id"], listings["listing_id"]),
        ("raw_events.user_id -> raw_users", ev["user_id"].dropna(), users["user_id"]),
        ("raw_events properties.listing_id -> raw_listings", lid.dropna(), listings["listing_id"]),
        ("raw_experiment_assignments.unit_id -> raw_events.anonymous_id", asg["unit_id"], ev["anonymous_id"].dropna()),
        ("raw_ad_requests.page_view_id -> page_viewed", req["page_view_id"], pv_ids),
        ("raw_ad_requests.ad_unit_id -> raw_ad_units", req["ad_unit_id"], units["ad_unit_id"]),
        ("raw_ad_bids.auction_id -> raw_ad_requests", bids["auction_id"], req["auction_id"]),
        ("raw_ad_bids.campaign_id -> raw_ad_campaigns", bids["campaign_id"], camps["campaign_id"]),
        ("raw_ad_bids.ssp_id -> raw_adtech.raw_ssps", bids["ssp_id"], ssps["ssp_id"]),
        ("raw_ad_impressions.bid_id -> raw_ad_bids (won)", imps["bid_id"], bids.loc[bids["bid_status"] == "won", "bid_id"]),
        ("raw_ad_clicks.impression_id -> raw_ad_impressions", clicks["impression_id"], imps["impression_id"]),
        ("raw_ad_campaigns.advertiser_id -> raw_adtech.raw_advertisers", camps["advertiser_id"], adv["advertiser_id"]),
        ("raw_ad_campaigns.dsp_id -> raw_adtech.raw_dsps", camps["dsp_id"], dsps["dsp_id"]),
    ]
    for name, child, parent in fks:
        missing = int((~child.isin(set(parent))).sum())
        check(name, missing == 0, f"{missing:,} orphans")

    print("\n== 4. Temporal coherence (clean)")
    check("events inside the window", bool(ev["event_ts"].between(win_start - pd.Timedelta(hours=3), win_end).all()))
    pv_ts = ev.loc[ev["event_name"] == "page_viewed"].set_index("page_view_id")["event_ts"]
    check("ad request after its page view", bool((req["request_ts"].to_numpy() >= pv_ts.reindex(req["page_view_id"]).to_numpy()).all()))
    b = bids.merge(req[["auction_id", "request_ts"]], on="auction_id")
    check("bid after its request", bool((b["bid_ts"] >= b["request_ts"]).all()))
    i = imps.merge(req[["auction_id", "request_ts"]], on="auction_id")
    check("impression after its request", bool((i["impression_ts"] >= i["request_ts"]).all()))
    c = clicks.merge(imps[["impression_id", "impression_ts"]], on="impression_id")
    check("click after its impression", bool((c["click_ts"] >= c["impression_ts"]).all()))
    cont = ev[ev["event_name"].isin(["contact_started", "contact_submitted", "seller_response_received"])].copy()
    cont["attempt"] = prop(cont["properties"], "contact_attempt_id")
    cont["lead"] = prop(cont["properties"], "lead_id")
    st = cont[cont["event_name"] == "contact_started"].set_index("attempt")["event_ts"]
    sb = cont[cont["event_name"] == "contact_submitted"]
    check("contact_submitted after its contact_started", bool((sb["event_ts"].to_numpy() >= st.reindex(sb["attempt"]).to_numpy()).all()))
    sub_ts = sb.set_index("lead")["event_ts"]
    rs = cont[cont["event_name"] == "seller_response_received"]
    check("seller response after contact_submitted", bool((rs["event_ts"].to_numpy() > sub_ts.reindex(rs["lead"]).to_numpy()).all()))
    ldp = ev["event_name"] == "listing_detail_viewed"
    lv = pd.DataFrame({"event_ts": ev.loc[ldp, "event_ts"], "listing_id": lid[ldp]}).merge(
        listings[["listing_id", "published_ts", "status_updated_ts"]], on="listing_id")
    ok_live = (lv["event_ts"] >= lv["published_ts"]) & (lv["status_updated_ts"].isna() | (lv["event_ts"] < lv["status_updated_ts"]))
    check("listings are viewed only while live", bool(ok_live.all()), f"{int((~ok_live).sum()):,} violations")
    cl = ev[ev["session_id"].notna()]
    span = cl.groupby("session_id").agg(anon=("anonymous_id", "first"), start=("event_ts", "min"), end=("event_ts", "max"))
    span = span.sort_values(["anon", "start"])
    prev_end = span.groupby("anon")["end"].shift()
    overlap = int((span["start"] < prev_end).sum())
    check("sessions of one device never overlap", overlap == 0, f"{overlap:,} overlapping sessions")
    first_exp = ev[ev["event_name"] == "experiment_viewed"].assign(
        experiment_id=lambda x: prop(x["properties"], "experiment_id")).groupby(["experiment_id", "anonymous_id"])["event_ts"].min()
    a_ts = asg.set_index(["experiment_id", "unit_id"])["assigned_ts"]
    j = pd.concat([a_ts, first_exp.rename_axis(["experiment_id", "unit_id"])], axis=1, join="inner")
    check("assignment logged before (or at) the first exposure event", bool((j.iloc[:, 0] <= j.iloc[:, 1]).all()))

    print("\n== 5. Experiments (clean; counts only, nothing by arm)")
    check("one variant per unit and experiment", not asg.duplicated(["experiment_id", "unit_id"]).any())
    ex = ev[ev["event_name"] == "experiment_viewed"]
    ev_v = pd.DataFrame({"experiment_id": prop(ex["properties"], "experiment_id"), "unit_id": ex["anonymous_id"],
                         "variant_id": prop(ex["properties"], "variant_id")})
    m = ev_v.merge(asg[["experiment_id", "unit_id", "variant_id"]], on=["experiment_id", "unit_id"], suffixes=("", "_a"))
    check("exposure events match the assigned variant", bool((m["variant_id"] == m["variant_id_a"]).all()))
    exps = {e["experiment_id"]: e for e in cfg.EXPERIMENTS}
    for eid, e in exps.items():
        a = asg[asg["experiment_id"] == eid]
        counts = [int((a["variant_id"] == v).sum()) for v, _, _ in e["variants"]]
        n = sum(counts)
        stat = sum((cnt - n * s) ** 2 / (n * s) for cnt, (_, _, s) in zip(counts, e["variants"]))
        p = chi2_sf(stat, len(counts) - 1)
        check(f"{eid}: no SRM on server assignments (p >= 0.001)", p >= 0.001, f"units={n:,}, p={p:.3f}")
    a1 = asg[asg["experiment_id"] == "exp_001_ldp_contact_redesign"][["unit_id", "variant_id"]]
    a3 = asg[asg["experiment_id"] == "exp_003_ldp_market_price_badge"][["unit_id", "variant_id"]]
    both = a1.merge(a3, on="unit_id", suffixes=("_1", "_3"))
    tab = pd.crosstab(both["variant_id_1"], both["variant_id_3"]).to_numpy()
    expct = np.outer(tab.sum(1), tab.sum(0)) / tab.sum()
    p_ind = chi2_sf(float(((tab - expct) ** 2 / expct).sum()), (tab.shape[0] - 1) * (tab.shape[1] - 1))
    check("EXP-001 x EXP-003 assignments independent (6 cells)", p_ind >= 0.001,
          f"units in both={int(tab.sum()):,}, smallest cell={int(tab.min()):,}, p={p_ind:.3f}")

    print("\n== 6. No ground-truth leakage in observed tables")
    forbidden = ["persona", "intent", "propensity", "appeal", "market_value", "true_", "effect", "responsiveness",
                 "is_bot", "latent", "contact_mult", "click_mult", "submit_mult"]
    bad = []
    for t in sorted(p.name for p in raw.iterdir()):
        cols = pq.ParquetFile(next((raw / t).rglob("*.parquet"))).schema_arrow.names
        bad += [f"{t}.{c}" for c in cols if any(w in c.lower() for w in forbidden)]
    sample = ev["properties"].iloc[::25].map(json.loads)
    keys = Counter(k for p in sample for k in p)
    bad += [f"properties.{k}" for k in keys if any(w in k.lower() for w in forbidden)]
    check("no latent or effect columns / property keys", not bad, ", ".join(bad))
    check("manifest holds counts only (no arm-level keys)",
          not any(k in json.dumps(manifest) for k in ["clean_sample", "variant", "power_recheck"]))
    files = [p for p in raw.rglob("*") if p.is_file()]
    check("raw/ (BigQuery input) contains only table Parquet files",
          all(p.suffix == ".parquet" and "sealed" not in p.parts for p in files), f"{len(files):,} files")
    params, _ = sealed.load_params(args.out)
    values = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        else:
            values.append(f"{o}")
    walk(params)
    values = [v for v in values if len(v.split(".")[-1]) >= 3]          # distinctive decimals only
    repo = Path(__file__).resolve().parent.parent
    texts = [p for d in ["docs", "generator_pa", "specs"] for p in (repo / d).rglob("*") if p.is_file()
             and p.suffix in {".md", ".py", ".yml", ".json", ".sha256"}] + [repo / "CLAUDE.md", base / "manifest.json"]
    hits = sum(p.read_text(encoding="utf-8", errors="ignore").count(v) for p in texts for v in values)
    props_arr = pa.chunked_array([pa.array(ev["properties"].to_numpy(dtype=object), type=pa.string())])
    hits_data = sum(int(pc.sum(pc.match_substring(props_arr, v)).as_py() or 0) for v in values)
    check("sealed parameter values absent from repo text files and manifest", hits == 0, f"{hits} matches")
    check("sealed parameter values absent from event properties", hits_data == 0, f"{hits_data} matches")

    print("\n== 7. Overall plausibility (clean, all units together)")
    n_sessions = ev.loc[ev["event_name"] == "session_started", "session_id"].nunique()
    vc = ev["event_name"].value_counts()
    n_pv = int(vc.get("page_viewed", 0))
    print(f"    anonymous_ids={ev['anonymous_id'].nunique():,} users={len(users):,} sessions={n_sessions:,} "
          f"page_views={n_pv:,} pages/session={n_pv / n_sessions:.2f}")
    print(f"    card clicks / results pages={vc['listing_card_clicked'] / vc['search_results_viewed']:.3f}  "
          f"intent (started+phone) / LDP={(vc['contact_started'] + vc['phone_revealed']) / vc['listing_detail_viewed']:.4f}  "
          f"submitted / started={vc['contact_submitted'] / vc['contact_started']:.3f}  "
          f"responses / leads={vc['seller_response_received'] / vc['contact_submitted']:.3f}")
    rev = imps["clearing_price_cpm"].sum() / 1000
    print(f"    ad requests={len(req):,} bid density={len(bids) / len(req):.2f} fill rate={len(imps) / len(req):.3f} "
          f"eCPM={imps['clearing_price_cpm'].mean():.3f} viewability={imps['is_viewable'].mean():.3f} "
          f"CTR={len(clicks) / len(imps):.4%} ad revenue={rev:,.0f} USD")
    tmo = bids.groupby("ssp_id")["bid_status"].apply(lambda s: (s == "timeout").mean()).round(3).to_dict()
    print(f"    timeout share by SSP={tmo}")
    spend = imps.assign(day=imps["impression_ts"].dt.date).groupby(["campaign_id", "day"])["clearing_price_cpm"].sum() / 1000
    ratio = spend.reset_index().merge(camps[["campaign_id", "daily_budget_usd"]], on="campaign_id")
    capped = float((ratio["clearing_price_cpm"] / ratio["daily_budget_usd"] >= 0.9).mean())
    check("pacing binds for part of the campaign-days (>= 90% of daily budget)", 0.05 <= capped <= 0.7,
          f"{capped:.1%} of {len(ratio):,} campaign-days", warn=True)
    print("    events by name:", vc.to_dict())

    print("\n== 8. Anomalies in raw vs manifest")
    rv = read(raw, "raw_events", ["event_id", "event_name", "event_source", "event_ts", "sent_at", "received_at",
                                  "anonymous_id", "app_version", "properties"])
    dups = int(rv["event_id"].duplicated().sum())
    check("Q01 rows with a repeated event_id = manifest", dups == A["q01_duplicate_events"], f"{dups:,}")
    bad_name = int(rv.loc[rv["event_name"] == cfg.ANOMALIES["q06_event_name_casing"]["bad_name"], "event_id"].nunique())
    check("Q06 distinct wrong-name events = manifest", bad_name == A["q06_event_name_casing"], f"{bad_name:,}")
    q5 = cfg.ANOMALIES["q05_missing_listing_id"]
    no_lid = (rv["event_name"] == "listing_detail_viewed") & ~rv["properties"].str.contains('"listing_id"')
    check("Q05 distinct LDP events without listing_id = manifest", int(rv.loc[no_lid, "event_id"].nunique()) == A["q05_missing_listing_id"],
          f"{int(rv.loc[no_lid, 'event_id'].nunique()):,}, all app_version {q5['app_version']}: "
          f"{bool((rv.loc[no_lid, 'app_version'] == q5['app_version']).all())}")
    rl = read(raw, "raw_listings")
    check("Q08 raw listings = clean + reposts", len(rl) == len(listings) + A["q08_dealer_reposts"])
    n_raw_exp = int((rv["event_name"] == "experiment_viewed").sum())
    print(f"    Q09 experiment_viewed rows: clean={int(vc['experiment_viewed']):,} raw={n_raw_exp:,} (incl. Q01 duplicates)")

    print("\n== 9. Q03 / Q04: event time, send delay and receive time (raw vs clean)")
    client = rv["event_source"] != "server"
    send_delay = (rv["sent_at"] - rv["event_ts"]).dt.total_seconds()
    net_delay = (rv["received_at"] - rv["sent_at"]).dt.total_seconds()
    app = rv["event_source"].isin(["ios", "android"])
    not_q02_copy = ~rv["event_id"].str.endswith("_r")          # Q02 copies inherit the shifts of their original
    late = app & (send_delay > 3600) & not_q02_copy
    q03_detected = int(rv.loc[late, "event_id"].nunique())
    check("Q03: late app events detected by send delay > 1 h = manifest", q03_detected == A["q03_late_app_events"],
          f"{q03_detected:,}; their receive delay (received_at - sent_at) max {net_delay[late].max():.2f} s")
    skew = client & (net_delay.abs() > 300) & not_q02_copy
    q04_detected = int(rv.loc[skew, "event_id"].nunique())
    check("Q04: clock-skewed events detected by |received_at - sent_at| > 5 min = manifest",
          q04_detected == A["q04_client_clock_skew"], f"{q04_detected:,}")
    corrected = rv["received_at"] - (rv["sent_at"] - rv["event_ts"])
    rv["corrected"] = corrected.where(client, rv["event_ts"])
    first_copy = ~rv.duplicated("event_id") & ~rv["event_id"].str.endswith("_r")
    jj = rv.loc[first_copy, ["event_id", "corrected"]].merge(ev[["event_id", "event_ts"]], on="event_id")
    err = (jj["corrected"] - jj["event_ts"]).dt.total_seconds().abs()
    check("corrected time = received_at - (sent_at - event_ts) recovers the true event time (<= 0.5 s)",
          bool(err.max() <= 0.5), f"max error {err.max():.3f} s over {len(jj):,} events")

    print("\n== 10. Q08: dealer-repost fingerprint")
    fp = ["seller_id", "model_id", "year", "mileage_km", "price_eur"]
    collisions = int(listings.duplicated(fp, keep=False).sum())
    check("fingerprint has no collisions among distinct vehicles (clean listings)", collisions == 0,
          f"{collisions:,} clean listings share a fingerprint", warn=True)
    gt = json.loads((base / "sealed" / "ground_truth.json").read_text())
    true_reposts = set(gt["dealer_repost_listing_ids"])
    ordered = rl.sort_values(["published_ts", "listing_id"])
    flagged = set(ordered.loc[ordered.duplicated(fp, keep="first"), "listing_id"])   # later copies = reposts
    tp, fp_n, fn = len(flagged & true_reposts), len(flagged - true_reposts), len(true_reposts - flagged)
    check("fingerprint detects every repost and nothing else (validated against the sealed repost list)",
          fp_n == 0 and fn == 0, f"true positives={tp:,} false positives={fp_n:,} missed={fn:,}", warn=True)
    rep = rl[rl["listing_id"].isin(true_reposts)]
    check("reposts are active and published before the snapshot",
          bool((rep["status"] == "active").all() and (rep["published_ts"] < rep["snapshot_at"]).all()))

    print("\n== 11. Q02: the 2-second double-firing rule")
    keyed = ev[ev["event_name"].isin(["favourite_added", "favourite_removed", "compare_added", "listing_card_clicked",
                                      "listing_detail_viewed", "contact_started", "phone_revealed"])].copy()
    keyed["listing_id"] = prop(keyed["properties"], "listing_id")
    keyed = keyed.sort_values(["anonymous_id", "event_name", "listing_id", "event_ts"])
    gap = keyed.groupby(["anonymous_id", "event_name", "listing_id"])["event_ts"].diff().dt.total_seconds()
    legit = keyed[gap <= 2].groupby("event_name").size().to_dict()
    check("clean data: no legitimate same-action repeats within 2 s (rule removes no real action)", not legit,
          f"legitimate repeats within 2 s: {legit or 0}", warn=True)
    fav = rv[(rv["event_name"] == "favourite_added")].drop_duplicates("event_id").copy()
    fav["listing_id"] = prop(fav["properties"], "listing_id")
    fav = fav.sort_values(["anonymous_id", "listing_id", "event_ts"])
    g2 = fav.groupby(["anonymous_id", "listing_id"])["event_ts"].diff().dt.total_seconds()
    caught = int((g2 <= 2).sum())
    check("raw data: the 2-second rule finds exactly the injected double firings", caught == A["q02_ios_double_favourite"],
          f"{caught:,} found vs {A['q02_ios_double_favourite']:,} injected")

    print("\n== 12. Power re-check with real exposures and PRE-PERIOD baselines (no treatment data)")
    from statistics import NormalDist
    z = NormalDist().inv_cdf
    day = (ev["event_ts"] - win_start).dt.total_seconds() / 86400
    first_ldp = pd.DataFrame({"u": ev.loc[ldp, "anonymous_id"], "d": day[ldp]}).groupby("u")["d"].min()
    pre_units = first_ldp[first_ldp < 7].index
    sm = ev["event_name"] == "contact_submitted"
    conv_pre = ev.loc[sm & (day < 14) & ev["anonymous_id"].isin(pre_units), "anonymous_id"].nunique()
    p_contact = conv_pre / len(pre_units)
    srv = ev["event_name"] == "search_results_viewed"
    first_srv = pd.DataFrame({"u": ev.loc[srv, "anonymous_id"], "d": day[srv]}).groupby("u")["d"].min()
    pre_s = first_srv[first_srv < 14].index
    clickers = ev.loc[(ev["event_name"] == "listing_card_clicked") & (day < 21), "anonymous_id"].unique()
    p_click = float(np.isin(pre_s, clickers).mean())
    print(f"    pre-period baselines: contact submission per LDP-viewing unit={p_contact:.3f} (n={len(pre_units):,}); "
          f"searcher card-click rate={p_click:.3f} (n={len(pre_s):,})")
    plan = {}
    for eid, e in exps.items():
        k = len(e["variants"])
        n_arm = int((asg["experiment_id"] == eid).sum() / k)
        alpha = 0.05 / (k - 1) if k > 2 else 0.05
        p0 = p_click if e["surface"] == "srp" else p_contact
        mde = (z(1 - alpha / 2) + z(0.8)) * (2 * p0 * (1 - p0) / n_arm) ** 0.5 / p0
        plan[eid] = {"n_per_arm": n_arm, "alpha": alpha, "baseline": round(p0, 4), "mde_relative": round(mde, 4)}
        print(f"    {eid}: units/arm={n_arm:,} alpha={alpha:.3f} baseline={p0:.3f} MDE(rel, 80% power)={mde:.1%}")

    print("\n== 13. Files and estimated BigQuery logical storage (raw/)")
    total_files, total_logical = 0, 0
    rows_out = []
    for t in sorted(p.name for p in raw.iterdir()):
        fs = sorted((raw / t).rglob("*.parquet"))
        size = sum(f.stat().st_size for f in fs)
        logical = 0
        rows = 0
        for f in fs:
            tb = pq.read_table(f)
            rows += tb.num_rows
            for col in tb.columns:
                if pa.types.is_string(col.type) or pa.types.is_large_string(col.type):
                    lens = pc.utf8_length(col)
                    logical += int(pc.sum(lens).as_py() or 0) + 2 * (len(col) - col.null_count)
                elif pa.types.is_boolean(col.type):
                    logical += len(col) - col.null_count
                else:
                    logical += 8 * (len(col) - col.null_count)
        total_files += len(fs)
        total_logical += logical
        rows_out.append((t, rows, len(fs), size, logical))
        print(f"    {t:<28} rows={rows:>11,} files={len(fs):>4} parquet={size / 1e6:>8.1f} MB  est. logical={logical / 1e9:>6.3f} GB")
    print(f"    TOTAL files={total_files:,} est. logical storage={total_logical / 1e9:.2f} GB")

    # ---- sealed: arm-level clean metrics (never printed)
    sub = ev.loc[sm, ["anonymous_id", "event_ts"]]
    arms = {}
    for eid in exps:
        a = asg[asg["experiment_id"] == eid][["unit_id", "variant_id", "assigned_ts"]]
        s = sub.merge(a, left_on="anonymous_id", right_on="unit_id")
        conv = s[s["event_ts"] >= s["assigned_ts"]].groupby("variant_id")["unit_id"].nunique()
        arms[eid] = {v: {"units": int((a["variant_id"] == v).sum()), "units_with_contact": int(conv.get(v, 0))}
                     for v in sorted(a["variant_id"].unique())}
    gt["clean_sample_contact_by_arm"] = arms
    gt["power_recheck"] = plan
    sealed.write_ground_truth(base, gt)
    print("\n(arm-level clean metrics written to the sealed ground truth; not printed)")
    summary = Counter(s for s, _ in RESULTS)
    print(f"\nSUMMARY: PASS={summary['PASS']} WARN={summary['WARN']} FAIL={summary['FAIL']}")
    for s, n in RESULTS:
        if s != "PASS":
            print(f"  {s}: {n}")
    sys.exit(1 if summary["FAIL"] else 0)


if __name__ == "__main__":
    main()
