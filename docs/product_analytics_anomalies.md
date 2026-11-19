# Data-quality anomalies — raw_product_analytics

The generator (`generator_pa/`) writes a **clean universe** (`data/pa/<scale>/clean`) and then, as a final, separate step (`generator_pa/anomalies.py`), the **raw** tables that are loaded to BigQuery, with the anomalies below.

- **Recoverable by design:** assignment variants, server conversion events (`contact_submitted`, `seller_response_received`) and ad revenue rows are never altered, so every analytical scenario can be recovered.
- **Counts:** exact rows per run are in `data/pa/<scale>/manifest.json` → `anomalies`. The affected IDs are in the sealed ground truth, not in the observed data.
- **Volumes below:** `dev` scale, seed 42.

| # | Anomaly | Where | Mechanism (generator) | Rows affected (dev) | Business consequence | Detection | Resolution |
|---|---|---|---|---|---|---|---|
| Q01 | **Duplicate events (client retries)** | `raw_events` | 0.5% of client events re-sent with the **same `event_id`**, received 1–30 s later | see "Measured counts" | Inflated page views, funnels and exposure counts | `unique(event_id)` fails; duplicates per day | Deduplicate on `event_id` in staging (keep the first `received_at`) |
| Q02 | **Double firing on iOS 4.8.0** | `raw_events` (`favourite_added`) | Each `favourite_added` from app version 4.8.0 is emitted twice, with a **new `event_id`** 0.2–0.8 s later | | Favourite rate on iOS looks higher; Q01 deduplication does not catch it | Same `anonymous_id` + `event_name` + `listing_id` within 2 s, concentrated in one `app_version` | Collapse same action within 2 s; report by `app_version` |
| Q03 | **Late app events** | `raw_events` (ios, android) | 3% of app events batched offline: `sent_at` and `received_at` shifted 1–72 h | | The last days are under-reported; daily metrics by `dt` are wrong | `dt > DATE(corrected event time)`; lag distribution by platform | Event date from corrected time, never `dt`; incremental models with a 3-day lookback |
| Q04 | **Client clock skew** | `raw_events` (all client events of affected devices) | 0.3% of devices with the clock 2–48 h off: `event_ts` and `sent_at` shifted; `received_at` correct | | Events on the wrong day and hour; broken event ordering | `event_ts` vs `received_at` outside [−5 min, +72 h], constant per device | Corrected time = `received_at − (sent_at − event_ts)` |
| Q05 | **Missing required property** | `raw_events` (`listing_detail_viewed`) | Android 5.2.0 drops `listing_id` from `listing_detail_viewed` between 2026-09-01 and 09-07 | | Listing-level funnels and listing CTR undercounted for that week and platform | `not_null(listing_id)` by `app_version` and day | Keep the event for page-level counts; exclude from listing-level metrics; report coverage |
| Q06 | **Inconsistent event naming** | `raw_events` (web) | Web emits `ListingDetailViewed` instead of `listing_detail_viewed` between 2026-08-24 and 08-26 | | Web LDP views drop to zero for three days | `accepted_values(event_name)` against `docs/tracking_plan.yml`; daily volume dip by platform | Map the alias in staging |
| Q07 | **Listing value typos** | `raw_listings` | 0.4% of listings: `mileage_km` = 0 for used cars or ×10; 0.2%: `price_eur` ÷1000 or ×10 | | Price and mileage distributions, price-vs-market analyses and averages distorted | Business rules: km = 0 for year ≤ 2024, km > 1M, price < 500 or price far from `estimated_market_price_eur` | Flag; exclude from price analyses; never "fix" silently |
| Q08 | **Dealer reposts** | `raw_listings` | 1.5% of dealer listings duplicated under a new `listing_id` (same vehicle and seller, later `published_ts`), with no activity | | Supply counts and listings per seller inflated | Same `seller_id` + model + year + `mileage_km` + `price_eur` with different `listing_id` | Deduplicate on the vehicle fingerprint; keep the listing with activity |
| Q09 | **Missing exposure events** | `raw_events` (`experiment_viewed`) | Lost for 6% of EXP-001 arm C sessions vs 2% elsewhere (an ad-layout script error) | | An analysis built on client exposure shows SRM and a biased population | SRM on `experiment_viewed` units vs the balanced server assignments | Use `raw_experiment_assignments` (intention to treat); treat `experiment_viewed` as QA |
| Q10 | **Consent rejected** | `raw_events` (client) | 8% of non-bot devices send no client analytics events; their server events and their ad requests remain | | Sessions and page views undercounted; ad requests whose `page_view_id` has no `page_viewed`; revenue not attributable to sessions | Anti-join `raw_ad_requests.page_view_id` → `page_viewed`; server conversions without client sessions | Report coverage; keep revenue as "unattributed"; primary metrics on server events |

**Not anomalies, but realistic traps that are always present** (also in `clean/`):
- **Bot traffic:** about 0.5% of persons with very high page rates, no contacts, desktop and Linux. They are assigned to experiments like anyone else and must be filtered by behaviour; the true list is sealed.
- **Cookie churn:** iOS Safari web cookies reset after 7 idle days.
- **Cross-device users:** some persons use two devices.
- **Right-censoring:** seller replies after 2026-09-30 are missing.
- **Snapshot tables:** `raw_listings` holds only the current price; earlier prices are in `listing_updated` events.

## Timestamp semantics (Q03 and Q04)

Every client event carries three clocks. Verified on the generated data (`validate_pa.py`, section 9):

| Column | Clock | Clean data | Q03 late app event | Q04 skewed device |
|---|---|---|---|---|
| `event_ts` | Device clock when the action happened | True time | **Unchanged** (true time) | Shifted by the skew (±2–48 h) |
| `sent_at` | Device clock when the batch was sent | `event_ts` + 0.2–3 s (web) or 2–60 s (apps) | Shifted by the offline delay (1–72 h) | Shifted by the same skew |
| `received_at` | Collector (server) clock | `sent_at` + 50–500 ms | Shifted by the offline delay | **Correct** (server clock) |

Three quantities follow:

| Quantity | Formula | Typical | Q03 | Q04 |
|---|---|---|---|---|
| Send delay | `sent_at − event_ts` | Seconds | **Hours** | Seconds |
| Network delay | `received_at − sent_at` | < 0.5 s | < 0.5 s | **± hours** (constant per device) |
| Corrected event time | `received_at − (sent_at − event_ts)` | — | — | — |

- **The corrected event time recovers the true time within 0.5 s for every client event,** late or skewed (checked against the clean data). Q01 retries are re-received up to 30 s later with the original `sent_at`, so deduplicate first.
- **Server events have no `sent_at`;** their `event_ts` is trusted.
- **How to classify:** a large send delay is Q03; a large network delay is Q04. An event can be both.

> **Scope of the validated rules (Q02 and Q08).** The fingerprint and the 2-second rule are validated **only against this synthetic generation** (seed 42, the mechanisms in `generator_pa/`). They hold here because the generator does not produce real-world edge cases: identical stock units, intentional double taps, reloads, slow double fires. They are **not universal truths** and must not be applied automatically to real data. On real data, each rule must be re-validated on a labelled sample, and its false-positive and false-negative rates reported.

## Q08 fingerprint check

- **Fingerprint:** `seller_id + model_id + year + mileage_km + price_eur`.
- **Collisions:** verified to have **no collisions** among distinct vehicles in the clean listings.
- **Precision and recall:** against the sealed list of reposts, it finds every repost and nothing else.
- **Coherence:** reposts are taken only from listings still active at the snapshot. The copy is active and published before 2026-09-30, so no "published after sold" incoherence.
- **Limitation:** in real data, a dealer can hold two identical units of the same model, year, mileage and price, which would collide. There is no stable vehicle identifier (VIN or stock reference) in the observed data, by design. The sealed repost list is the validation reference.
- **Validity:** zero collisions is a property of this generator, where mileage is drawn per unit and prices are rounded to 50 EUR. It is not evidence that the fingerprint is collision-free on a real dealer stock.

## Q02 two-second rule

- **Clean data:** across `favourite_added`, `favourite_removed`, `compare_added`, `listing_card_clicked`, `listing_detail_viewed`, `contact_started` and `phone_revealed`, no legitimate repeat of the same action (same device, event and listing) happens within 2 s. So the rule removes no real action here.
- **Raw data:** the rule finds exactly the injected double firings.
- **Limitations in real life:**
  - A fast add → remove → add, a double tap a user really meant, or a page reload can fall inside 2 s.
  - A double fire slower than 2 s would be missed.
  - Use the rule together with evidence that the repeats concentrate in one `app_version` (here iOS 4.8.0), and report the share removed by version.
- **Validity:** "no legitimate repeat within 2 s" is true for this generator, which never simulates fast toggling or reloads. It is not a property of real users.

## Measured counts (dev, seed 42)

From `data/pa/dev/manifest.json` (2026-11-19). Each count was re-detected independently in the raw data by `validate_pa.py`.

| # | Anomaly | Rows affected | Independent re-detection |
|---|---|---|---|
| Q01 | Duplicate events (same `event_id`) | 28,940 | Repeated `event_id` rows = 28,940 |
| Q02 | iOS 4.8.0 double favourite | 1,660 | 2-second rule finds 1,660 |
| Q03 | Late app events | 41,049 | Send delay > 1 h finds 41,049 |
| Q04 | Client clock skew | 20,991 | Network delay > 5 min finds 20,991 |
| Q05 | Missing `listing_id` (Android 5.2.0) | 6,768 | 6,768 LDP events without `listing_id`, all version 5.2.0 |
| Q06 | `ListingDetailViewed` naming | 23,106 | 23,106 distinct events |
| Q07 | Listing mileage / price typos | 427 listings | — (business rules; IDs in the sealed truth) |
| Q08 | Dealer reposts | 548 listings | Fingerprint: 548 found, 0 false positives, 0 missed |
| Q09 | Missing exposure events | 13,842 | `experiment_viewed`: 619,969 clean vs 558,888 raw (incl. Q01 copies) |
| Q10 | Consent rejected (client events removed) | 423,922 client events (generation count) | 11,233 devices; 234,729 ad requests without a page view (see "Q10 in three grains") |

Clean vs raw `raw_events`: 6,412,668 vs 6,005,504 rows (−423,922 Q10 − 13,842 Q09 + 28,940 Q01 + 1,660 Q02).

## Q10 in three grains

Consent rejection removes every client analytics event of a device, while the ad server keeps logging its ad requests. The same fact therefore appears with three different counts, which must not be confused:

| Grain | Count (dev) | Observable in `raw`? | How it is obtained |
|---|---|---|---|
| **Client events removed** | **423,922** | **No.** The rows do not exist in `raw`; this is the generation count (manifest), reproducible only by comparing `clean` with `raw` | Generator counter; equals the clean client events of the affected devices |
| **Devices** | **11,233** (8.0% of anonymous IDs) | **Indirectly** | Devices that appear in `raw_ad_requests` (or in server events) but have no client event at all in `raw_events` |
| **Ad requests without a page view** | **234,729** (6.8% of requests; 123,113 page views) | **Yes** | Ad requests whose `page_view_id` has no `page_viewed` in `raw_events` (no `dt` filter: late events, Q03, live in later partitions) |
| Ad revenue without session attribution | 186.97 USD (6.1%) | Yes | Impressions of those ad requests |

**Checked on this generation:**
- Both directions agree: every ad request without a page view belongs to a device with no client events, and every ad request of such a device has no page view.
- No other anomaly removes `page_viewed`, so there are no false positives.

The post-load validation V4′ checks all of these grains at once.

**Real-data caution.** In real data, a device with no client events does **not** prove consent rejection by itself. The same signature can come from:
- Ad blockers or tracking prevention that block the analytics SDK but not the ad call.
- SDK outages or failed releases.
- Bots that request ads without running the analytics tag.
- Server-to-server or cached traffic.
- Missing `page_view_id` propagation to the ad server.

To attribute the gap to consent, cross-check with the consent-management platform logs (consent state per device) before naming the cause. Here the attribution is exact only because the generator injects nothing else that removes page views.
