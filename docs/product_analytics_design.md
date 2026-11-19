# Used-Vehicle Marketplace — Product & Experimentation Analytics Design

**Status:** Phase B (local generator) built on branch `phase-b/vehicle-marketplace-lab`. BigQuery load not done (needs separate approval).
**Updated:** 2026-11-19. The previous, generic-classifieds version of this document is in git (commit `bf73779`); the Decision Log (section 19) lists what changed.
**Inputs:** `docs/product_analytics_requirements.md` (requirements), `docs/raw_adtech_audit.md` (existing AdTech data), `docs/tracking_plan.yml`, `docs/product_analytics_anomalies.md`.

**Source tags:**
- **[BQ]** verified in BigQuery during the audit.
- **[Code]** in the generator (`generator_pa/`).
- **[Gen]** measured on the generated data (`dev` scale, seed 42; `python generator_pa/validate_pa.py`).
- **[Doc]** a documented decision.
- **[Hyp]** a modelling assumption.

**What this document does not contain:** the real experiment parameters, the planned effect sizes and the realised outcomes. They are sealed (section 9.7).

---

## 1. Executive summary

**Business question.** How can we improve the vehicle detail page (LDP) and increase buyer contacts without damaging advertising revenue? **[Doc]**

**The simulated product** **[Code]**:
- A Spanish used-vehicle marketplace (`pub_06`, inspired by portals such as Coches.net; no brand, data or names of any real company).
- Buyers search with filters (make, model, price, km, year, fuel, transmission, province), browse results, open vehicle pages, save favourites, compare vehicles and contact sellers (form, chat, phone).
- **Sellers:** about 2,500 dealers and about 25,000 private sellers.
- **Two revenue lines:** promotion products (featured, top of search, renewal) and display advertising sold through programmatic auctions.

**Data.**
- **Dataset:** `raw_product_analytics` (16 tables), with 60 days of activity (2026-08-01 → 2026-09-29, UTC).
- **Volume:** see section 13 for the measured counts.
- **AdTech link:** it reuses DSPs, SSPs and advertisers of `raw_adtech` by reference, and its auctions are priced with the existing second-price rule (`generator/auction.py`, imported unchanged).
- **`raw_adtech` is untouched.**

**Experiments:**

| Experiment | Change | Arms |
|---|---|---|
| EXP-001 | LDP contact redesign | A control; B improved CTA, same ads; C improved CTA plus one ad slot less |
| EXP-002 | Search results quick filters | A/B |
| EXP-003 | Market price badge on the LDP | A/B; overlaps EXP-001 on days 22–42 to study interactions |

**Ground truth.**
- The true effects live in a sealed, git-ignored folder and are never loaded.
- The observed data contains no variable that reveals them.
- Analysts write a pre-analysis memo before unsealing.

**Roles:**
- Claude builds the data and the infrastructure.
- Sergi writes the dbt models and the analyses.
- ChatGPT is the teacher.

---

## 2. Architecture

```mermaid
flowchart LR
    subgraph gen["generator_pa/ (local)"]
        CFG["pa_config.py<br/>visible laws of the world"] --> ENT["entities.py<br/>persons, sellers, listings,<br/>promotions, campaigns, ad units"]
        SEAL[("data/pa/sealed/<br/>experiment_params.json")] -.->|"read by name"| BEH
        ENT --> BEH["behaviour.py<br/>sessions, page views, events,<br/>assignments"]
        BEH --> ADS["ads.py<br/>slots -> requests -> bids -> auction<br/>(generator/auction.py) -> impressions -> clicks"]
        BEH --> CLEAN[("data/pa/&lt;scale&gt;/clean")]
        ADS --> CLEAN
        CLEAN --> ANO["anomalies.py<br/>(raw only)"] --> RAW[("data/pa/&lt;scale&gt;/raw")]
        CLEAN --> GT[("data/pa/&lt;scale&gt;/sealed/<br/>ground_truth.json")]
    end
    RAW -->|"Phase C, after approval"| PA[("BigQuery<br/>raw_product_analytics")]
    AT[("raw_adtech<br/>read-only")] -.->|"advertisers, DSPs, SSPs"| PA
    PA --> DBT["dbt models (Sergi)"] --> AN["analysis (Sergi + ChatGPT)"]
```

| Dimension | Decision | Why |
|---|---|---|
| DSPs, SSPs, advertisers | **Reused by reference** from `raw_adtech` | Static, no dates **[BQ]**; one demand side across `pub_01`–`pub_06` |
| Campaigns | **New** (`cmp_031`+), pointing to existing advertisers and DSPs | All `raw_adtech` campaigns end by 2026-08-14 **[BQ]** |
| Ad units | **New** (`au_041`+) | Placements per page type of `pub_06` |
| Publisher | **New 1-row table** (`pub_06`) | `raw_adtech` must not change; dbt unions both |
| FX rates | **Not used** | All ad money is generated in USD; listing prices (EUR) are attributes, never converted |

**Engine reuse.**
- **Imported unchanged:** `resolve_auctions` (second price, floor, +0.01, cap at the bid).
- **New:** the bid generation (SSP behaviour, timeouts, pacing, contextual premium, user geography).
- **IDs:** namespaced (`auc_p06_…`, `bid_p06_…`, `imp_p06_…`, `clk_p06_…`), so they never collide with `raw_adtech`. **[Code]**

---

## 3. Data model: 16 tables

Event-like tables carry `dt` (partition = ingestion date) and `loaded_at` (simulated next-day 03:00 delivery). Snapshot tables describe the state at the end of the window (`snapshot_at` = 2026-09-30). **[Code]**

| # | Table | Grain | Primary key | Foreign keys | Main columns |
|---|---|---|---|---|---|
| 1 | `raw_locations` | Province | `province_id` (INE code) | — | `province_name`, `region` (comunidad autónoma), `timezone`, `population_weight` |
| 2 | `raw_vehicle_models` | Make × model | `model_id` | — | `make`, `model`, `segment`, `body_type`, `ref_new_price_eur`, `is_premium` |
| 3 | `raw_users` | Account | `user_id` | `province_id` | `signup_ts`, `signup_platform`, `country`, `acquisition_channel`, `user_type` (buyer / private_seller / dealer_staff), `is_internal` |
| 4 | `raw_sellers` | Seller account | `seller_id` | `user_id` (private), `province_id` | `seller_type` (private / dealer), `dealer_tier`, `dealer_size_band`, `created_ts` |
| 5 | `raw_listings` | Listing (snapshot) | `listing_id` | `seller_id`, `model_id`, `province_id` | `year`, `mileage_km`, `fuel`, `transmission`, `body_type`, `power_hp`, `colour`, `price_eur` (current), `estimated_market_price_eur` (portal estimate), `photos_count`, `warranty_months`, `published_ts`, `status`, `status_updated_ts` |
| 6 | `raw_listing_promotions` | Promotion | `promotion_id` | `listing_id`, `seller_id` | `product` (featured_7d / top_search_24h / renewal), `start_ts`, `end_ts`, `price_eur`, `billing` (dealer_plan / pay_per_use) |
| 7 | `raw_events` | Event as received | `event_id` (after deduplication) | `anonymous_id`, `user_id`, `session_id`, `page_view_id`; `listing_id` / `seller_id` / `lead_id` / `search_id` in `properties` | Envelope + `properties` JSON (`docs/tracking_plan.yml`) |
| 8 | `raw_experiments` | Experiment × variant | (`experiment_id`, `variant_id`) | — | `surface`, `allocation_pct`, `unit_type`, `start_ts`, `end_ts`, `hypothesis`, `primary_metric` (no effect sizes) |
| 9 | `raw_experiment_assignments` | Experiment × unit (server log) | (`experiment_id`, `unit_id`) | `unit_id` = `anonymous_id` | `variant_id`, `unit_type`, `user_id_at_assignment`, `assigned_ts`, `platform`, `device_type` |
| 10 | `raw_publishers` | Publisher | `publisher_id` (`pub_06`) | — | Same schema as `raw_adtech.raw_publishers` |
| 11 | `raw_ad_units` | Ad slot | `ad_unit_id` (`au_041`+) | `publisher_id` | `page_type`, `slot_name`, `slot_position`, `is_above_fold`, `ad_size`, `device_type`, `floor_cpm_usd` |
| 12 | `raw_ad_campaigns` | Campaign | `campaign_id` (`cmp_031`+) | `advertiser_id`, `dsp_id` → **`raw_adtech`** | `start_date`, `end_date`, `daily_budget_usd`, `bid_multiplier`, `pacing` |
| 13 | `raw_ad_requests` | Requested ad slot = auction | `auction_id` | `page_view_id`, `anonymous_id`, `ad_unit_id` | `request_ts`, `ad_size`, `device_type`, `country` (**user** country), `floor_cpm_usd`, `page_type`, `slot_name`, `slot_position`, `is_above_fold`, `layout_version` |
| 14 | `raw_ad_bids` | Bid (all bids) | `bid_id` | `auction_id`, `ssp_id`, `dsp_id`, `campaign_id` | `bid_ts`, `bid_price_cpm`, `bid_status` (won / lost / below_floor / timeout), `response_ms` |
| 15 | `raw_ad_impressions` | Rendered ad | `impression_id` (≤ 1 per auction) | `auction_id`, `bid_id` | `impression_ts`, `clearing_price_cpm`, `is_viewable`, `in_view_ms` |
| 16 | `raw_ad_clicks` | Ad click | `click_id` | `impression_id`, `auction_id` | `click_ts`, `ad_unit_id`, `campaign_id` |

**Derived in dbt, not raw:** sessions, page views, searches, listing views, favourites state, comparisons, contact funnel, identity map and devices. This is part of the learning work.

---

## 4. Grain, keys and relationships

| Parent → child | Cardinality | Key |
|---|---|---|
| Seller → listings | 1:N | `seller_id` |
| Vehicle model → listings | 1:N | `model_id` |
| Listing → promotions | 1:0..N | `listing_id` |
| Private seller → user | 1:1 | `user_id` |
| `anonymous_id` → events | 1:N | `anonymous_id` |
| User ↔ `anonymous_id` | N:M | Events with both (client events while logged in, `user_signed_up`, `user_logged_in`) |
| Session → page views → events | 1:N:N | `session_id`, `page_view_id` |
| Search → results pages → card clicks | 1:N:0..N | `search_id` |
| Contact attempt → lead → first response | 1:0..1:0..1 | `contact_attempt_id`, `lead_id` |
| Experiment × unit → assignment | 1:1 | (`experiment_id`, `unit_id`) |
| Page view → ad requests | 1:0..N (one per requested slot) | `page_view_id` |
| Ad request → bids | 1:0..N | `auction_id` |
| Ad request → winning bid | 1:0..1 | `auction_id`, `bid_status = 'won'` |
| Ad request → impression | 1:0..1 (a win can fail to render) | `auction_id` |
| Impression → click | 1:0..1 | `impression_id` |
| Campaign → advertiser, DSP | N:1 (cross-dataset) | `advertiser_id`, `dsp_id` |

**A page view is not an ad impression.** The chain runs: page view → slots in its layout → slots requested (lazy loading) → bids → winning bid → rendered impression → viewable or not → click.

---

## 5. Entity relationship diagram

```mermaid
erDiagram
    raw_locations ||--o{ raw_sellers : "province"
    raw_vehicle_models ||--o{ raw_listings : "model"
    raw_sellers ||--o{ raw_listings : "sells"
    raw_users |o--o| raw_sellers : "private seller account"
    raw_listings ||--o{ raw_listing_promotions : "promoted"
    raw_users }o--o{ raw_events : "user_id"
    raw_experiments ||--o{ raw_experiment_assignments : "experiment_id"
    raw_events ||--o{ raw_ad_requests : "page_view_id"
    raw_publishers ||--|{ raw_ad_units : "pub_06"
    raw_ad_units ||--o{ raw_ad_requests : "ad_unit_id"
    raw_ad_requests ||--o{ raw_ad_bids : "auction_id"
    raw_ad_requests ||--o| raw_ad_impressions : "auction_id"
    raw_ad_impressions ||--o| raw_ad_clicks : "impression_id"
    raw_ad_campaigns ||--o{ raw_ad_bids : "campaign_id"
    ADTECH_ADVERTISERS ||--o{ raw_ad_campaigns : "raw_adtech"
    ADTECH_DSPS ||--o{ raw_ad_campaigns : "raw_adtech"
    ADTECH_SSPS ||--o{ raw_ad_bids : "raw_adtech"
```

---

## 6. Tracking plan

**The full plan is in `docs/tracking_plan.yml`:** 24 events, the common envelope, required and optional properties, grain, source, trigger and how each entity is reconstructed. Key points:

- **Contact funnel in three levels, never summed together:**
  - Intent: `contact_started` (form or chat), `phone_revealed` (phone; the call is not tracked).
  - Completed: `contact_submitted` (server, lead created).
  - Confirmed: `seller_response_received` (server).
- **Listing impressions in search:** `search_results_viewed.result_listing_ids` holds up to 20 IDs in display order. Unnest them to analyse listing exposure and CTR by position.
- **Timestamps:**
  - Corrected client time = `received_at − (sent_at − event_ts)`.
  - `dt` is the ingestion date, never the event date.
- **Instrumentation:**
  - Client SDK (web and apps; apps batch offline): navigation, discovery and intent events.
  - Backend: accounts, leads, responses, listing lifecycle and promotions.
  - Experiment service: assignments.
  - Ad server: requests, bids, impressions and clicks. There are no client-side ad events in v1 (decision Q5).

---

## 7. Event taxonomy

| Category | Events |
|---|---|
| Navigation | `session_started`, `page_viewed` |
| Discovery | `search_submitted`, `search_results_viewed`, `listing_card_clicked` |
| Consideration | `listing_detail_viewed`, `favourite_added`, `favourite_removed`, `compare_added`, `compare_removed`, `comparison_viewed` |
| Contact intent | `contact_started`, `phone_revealed` |
| Contact completed / confirmed | `contact_submitted`, `seller_response_received` |
| Accounts | `user_signed_up`, `user_logged_in` |
| Supply | `listing_created`, `listing_updated`, `listing_sold`, `listing_expired`, `listing_removed`, `promotion_purchased` |
| Experimentation | `experiment_viewed` |

---

## 8. Identity

- **Identifiers:** `anonymous_id` = browser or app install; `user_id` = account; `person_id` = resolved human (built in dbt).
- **Links:** client events while logged in carry both IDs; `user_signed_up` and `user_logged_in` also carry the `anonymous_id`. **[Code]**
- **Contacting requires an account:** anonymous users sign up or log in before the lead is created, which creates the link exactly where it matters.
- **Behaviour that complicates identity, on purpose** **[Code]**:
  - 18% of registered persons use a second device.
  - iOS Safari web cookies reset after more than 7 idle days, which creates a new `anonymous_id` (cookie churn).
  - Some devices stay logged in from before the window, with no login event in the data.
- **Resolution rule (proposal for dbt):**
  - If an `anonymous_id` links to exactly one `user_id`, then `person_id = user_id` for all its events, including those before login.
  - Otherwise `person_id = anonymous_id`.
- **Consequence:** retention per device and per person differ, and both are valid views of the same data.
- **Sessions:** a device never has two sessions at once. A new session starts at least 30 minutes after the previous one ended, the same rule the client SDK uses, so a rebuilt 30-minute sessionisation and the client `session_id` agree except where anomaly Q04 (clock skew) or the corrected-time step intervenes. **[Code]**

---

## 9. Experiment design

### 9.1 Definitions **[Code]**

| | EXP-001 `exp_001_ldp_contact_redesign` | EXP-002 `exp_002_srp_filters_sort` | EXP-003 `exp_003_ldp_market_price_badge` |
|---|---|---|---|
| Surface | LDP | Results page | LDP (badge module) |
| Window | 2026-08-15 → 09-11 (28 days) | 2026-08-22 → 09-11 (21 days) | 2026-08-22 → 09-22 (32 days) |
| Arms | A control 1/3; B improved CTA (same ads) 1/3; C improved CTA, mid ad slot removed 1/3 | A 1/2; B quick filters 1/2 | A 1/2; B market price badge (good / fair / high) 1/2 |
| Unit | `anonymous_id` | `anonymous_id` | `anonymous_id` |
| Trigger (assignment) | First LDP view in the window | First results page in the window | First LDP view in the window |
| Assignment | `sha256("exp001:" + anonymous_id)` → bucket; sticky; no re-bucketing at login | Same, salt `exp002` | Same, salt `exp003` |
| Eligibility | Not `is_internal`; bots are **not** excluded by the service (they must be filtered in analysis) | Same | Same |
| Primary metric | Units with ≥1 `contact_submitted` after assignment ÷ assigned units | Units with ≥1 `listing_card_clicked` after assignment ÷ assigned units | Same as EXP-001 |
| Guardrails | Ad revenue per unit (non-inferiority −5%), impressions per session, LDP viewability, D7 return, bounce | Results pages per search | Contact intent (`contact_started` + `phone_revealed`), D7 return |
| After the window | Everyone sees control | Same | Same |

### 9.2 Analysis rules (pre-registered)

- **Population:** server assignments (intention to treat). `experiment_viewed` is only a QA signal; it loses events in arm C (anomaly Q09).
- **Multiple testing:**
  - EXP-001 has 2 confirmatory comparisons (B vs A, C vs A), analysed with Holm–Bonferroni and planned with Bonferroni (α = 0.025).
  - B vs C is descriptive.
  - Guardrails are monitored for harm and are not confirmatory claims; no correction is applied, and false-positive and false-negative risk remains.
- **Fixed horizon:** daily monitoring of SRM and guardrails only.
- **Pre-registered segment:** `device_type`. Every other cut is exploratory.
- **Non-inferiority on revenue (margin −5%):**
  - The margin is a business assumption, not a standard.
  - A non-significant decrease is not evidence of non-inferiority; only a CI whose lower bound is above −5% is.

### 9.3 Overlapping experiments (EXP-001 × EXP-003) and interactions

- **Independent assignment:** the two experiments use independent salts. Units exposed to both fall into 6 cells (A/B/C × A/B), about 1/6 each. Local check: a χ² test of independence on the assignments.
- **Main effects:** each experiment is analysed on its full population, averaging over the other. This is valid under independent randomisation and reads as "average effect under the current mix".
- **Interaction analysis:**
  - Run it on the units in both experiments, over the common window (2026-08-22 → 09-11).
  - Estimate contrasts (B×badge, C×badge) as differences of differences, or a linear probability model with interaction terms. Report CIs.
- **Power of the interaction:** an interaction contrast has about 2× the standard error of a main effect, so only large interactions are detectable. A null result is "no evidence of interaction", not "no interaction".
- **Scale:** two multiplicative effects produce a small additive interaction by themselves. Report differences in percentage points and in relative terms.
- **The simulator includes an interaction parameter whose value is sealed.** It may be neutral or not, so the analysis must not assume either.

### 9.4 Power, MDE and sample size

**Formulas** (two-proportion z-test, equal allocation, per arm):
- Sample size to detect p₀ → p₁:

  n = (z₁₋α/2 + z₁₋β)² · [p₀(1 − p₀) + p₁(1 − p₁)] / (p₁ − p₀)²

- Minimum detectable effect:

  MDE_abs ≈ (z₁₋α/2 + z₁₋β) · √(2 · p₀(1 − p₀) / n), and MDE_rel = MDE_abs / p₀

- Power for a true difference Δ:

  power ≈ Φ(|Δ| / SE − z₁₋α/2)

**In plain English.** A difference counts as real when it is about 2–2.2 standard errors from zero (depending on α). To be detected 80% of the time, the true effect must sit about 0.84 standard errors further out. The MDE is that distance, and it shrinks with the square root of the sample.

**Measured inputs** **[Gen]**:
- **Exposure counts:** from the generated assignments.
- **Baselines:** from the **pre-period**, before any experiment started, so no treatment data is used.
- **Output:** `validate_pa.py` prints them, together with the resulting MDE (section 13).

**What is not here.** The **planned effect sizes and the power against them are sealed** (`data/pa/sealed/power_planning.md`), as are the real parameters. This document gives the tools to compute power, not the answers.

**Revenue is a separate question.**
- **Assumption:** the CV of ad revenue per unit is planned at 1.5 [Hyp] and must be measured in the pre-period.
- **Formula:** SE_rel ≈ CV · √(2/n).
- **Consequence:** being powered for conversion does not imply being powered to detect revenue harm.

### 9.5 How treatments reach the outcomes (no outcome is assigned by hand) **[Code]**

```mermaid
flowchart LR
    ARM1["EXP-001 arm"] -->|"sealed: CTA multiplier by device (B, C)"| CI["contact intent on the LDP"]
    ARM1 -->|"design: C removes the mid slot"| SL["ad slots on the LDP"]
    ARM3["EXP-003 arm"] -->|"sealed: badge multiplier by price band"| CI
    ARM1 & ARM3 -->|"sealed: interaction multiplier"| CI
    SL -->|"visible law: ad density"| CI
    SL -->|"visible law: ad density"| CONT["continue browsing"]
    CI --> LEAD["contact_submitted"] -->|"50% go to messages (no ads)"| CONT
    CONT --> PV["page views"] --> REQ["ad requests"]
    SL --> REQ
    REQ --> AUC["bids and auction"] --> IMP["impressions"] --> REV["revenue"]
    ARM2["EXP-002 arm"] -->|"sealed: card click multiplier"| CLICK["result clicks"]
```

- **Arm-specific inputs (sealed):** the multipliers on contact intent (EXP-001 B/C, EXP-003 B, their interaction) and on card clicks (EXP-002 B).
- **Design facts (visible):** C has one LDP slot less.
- **Everything else is shared machinery**, including ad density, lazy loading, viewability, the bid model and pacing. Ad revenue therefore changes only through slots, page views, requests and auctions.

### 9.6 Randomisation by `anonymous_id`: limitations

| Limitation | Effect on interpretation | How to handle it |
|---|---|---|
| A person with 2 devices is 2 units, bucketed independently | Per-device intention-to-treat effect; some persons see two variants | Measure persons with conflicting arms; run a sensitivity analysis without them |
| Cookie churn (iOS Safari) creates new units | More units than people; some dilution | Report the churn rate; sensitivity analysis |
| Bots are assigned like anyone else | They dilute rates and add noise | Filter them with behavioural rules before analysis |
| Consent-rejected users have no client events | Their server conversions exist, their navigation does not | Use server conversions for the primary metric; report coverage |

### 9.7 Ground truth: sealed, and the pre-analysis memo

| Layer | Contents | Location | Visible before the memo? |
|---|---|---|---|
| Laws of the world | Behaviour shared by all arms | `pa_config.py`, this document | Yes |
| Planned effects, power against them | Design-time sizing | `data/pa/sealed/power_planning.md` | **No** |
| Real parameters | Arm-specific multipliers | `data/pa/sealed/experiment_params.json`; the repo holds only names (`experiment_params.template.json`) and the hash (`sealed_params.sha256`) | **No** |
| Realised outcomes, bot IDs, anomaly IDs | Clean-sample arm metrics, power re-check, affected IDs | `data/pa/<scale>/sealed/ground_truth.json` | **No** |
| Observed data | 16 tables | `data/pa/<scale>/raw` → BigQuery | Yes |

**Leakage rules:**
- No latent variable is written: persona, intent, appeal, true market value, seller responsiveness, bot flag.
- `raw_experiments` has no effect sizes.
- The manifest holds counts only.
- The loader will refuse `sealed/`.
- Validation prints no arm-level results.

**What is visible on purpose**, because a portal would have it:
- `estimated_market_price_eur` (the portal's noisy estimate).
- `price_badge` (what the user sees).
- `cta_position`.
- Dealer tier.

**Pre-analysis memo (before unsealing).** The memo states:
1. Hypotheses.
2. Primary and guardrail metrics.
3. Planned comparisons.
4. Methods and decision criteria.
5. Expected outcomes and why.
6. How the recommendation will balance contacts against ad revenue.

**Unsealing:** commit the memo, write the analysis and its conclusion, then open the sealed folder and write the comparison as a separate section.

---

## 10. Metric definitions

Defaults:
- Time in UTC, from the corrected event time.
- Exclude `is_internal`, bots and duplicates.
- The unit is `anonymous_id` for experiments and `person_id` for product reporting.

| Metric | Formula (numerator ÷ denominator) | Unit | Notes |
|---|---|---|---|
| Search-to-LDP conversion | Searches (`search_id`) with ≥1 card click ÷ searches | Search | Zero-result searches stay in the denominator |
| Listing CTR in search | Card clicks ÷ listing impressions (unnested `result_listing_ids`) | Listing impression | By position and by featured status |
| LDP view rate | Sessions with ≥1 LDP ÷ sessions | Session | Depends on the session definition |
| Contact intent rate | LDP views followed by `contact_started` or `phone_revealed` (same listing and session) ÷ LDP views | LDP view | Client events: lost with consent rejection |
| Contact submission rate (primary) | Units with ≥1 `contact_submitted` ÷ units | Unit | Server event: robust to client loss |
| Contact completion | `contact_submitted` ÷ `contact_started` (same `contact_attempt_id`) | Attempt | Phone is excluded (not completable) |
| Seller response rate | Leads answered ≤ 48 h ÷ leads | Lead | Right-censored at the window end |
| Favourite / compare rate | LDP views with a net add ÷ LDP views | LDP view | iOS double fire (Q02) |
| Engagement | Pages per session, duration, engaged sessions | Session | |
| D7 / D30 retention | First-seen cohort active on day 7 / 30 ÷ cohort | Person or device | Car buying is episodic: in-market users leave after buying |
| Ad requests per page view | Requests ÷ ad-eligible page views | Page view | Lazy loading |
| Bid rate | Requests with ≥1 non-timeout bid ÷ requests | Request | |
| Timeout rate | `timeout` bids ÷ bids, by SSP | Bid | |
| Auction fill / fill rate | Requests with a `won` bid ÷ requests / impressions ÷ requests | Request | |
| Viewability, CTR | Viewable ÷ impressions; clicks ÷ impressions | Impression | |
| eCPM, RPM | Revenue ÷ impressions × 1,000; revenue ÷ page views × 1,000 | | |
| Ad revenue | Σ `clearing_price_cpm` ÷ 1,000 over deduplicated impressions | Impression | Gross USD |
| Revenue per session / per unit | Ad revenue aggregated to the page view, then to the session or unit | Session / unit | Zero-inflated, skewed |
| Promotion revenue | Σ `price_eur` of `pay_per_use` promotions | Promotion | EUR, separate from ad revenue |

---

## 11. Advertising economics and the anti-fan-out rules

- **The price chain:**
  - Winning bid = highest bid at or above the floor.
  - Clearing price = max(second eligible bid, floor) + 0.01, capped at the winning bid **[Code: `resolve_auctions`]**.
  - Revenue = clearing price ÷ 1,000 per **rendered** impression.
  - Bids are never revenue.
- **What drives the bid** **[Code]**:
  - Size, device and user country.
  - Campaign multiplier.
  - Contextual premium: automotive and finance advertisers on LDP and results pages.
  - Above-the-fold factor, evening factor and SSP price factor.
  - Even pacing on daily budgets, re-evaluated four times a day. Budgets scale with traffic and are sized so that roughly a quarter of the campaign-days reach their budget, so budget delivery and pacing can be analysed. **[Gen]**
- **Other mechanics:**
  - SSPs differ in latency; bids over 800 ms time out.
  - Render rate depends on the platform.
  - Viewability depends on slot, position and dwell; CTR depends on viewability and device.
- **Rules for the dbt models:**
  1. Revenue comes only from `raw_ad_impressions`, deduplicated, with at most one impression per auction (test).
  2. Aggregate ads to `page_view_id` **before** joining to sessions, units or events; joining impressions to events at event grain multiplies revenue.
  3. Revenue in each aggregated model must reconcile with staging (test).
  4. Ad requests whose `page_view_id` has no `page_viewed` (consent, Q10) are reported as unattributed revenue, never dropped.

---

## 12. Statistical assumptions

| Metric type | Method |
|---|---|
| Binary per unit | Two-proportion z-test, Wald or Wilson CI on the difference |
| Mean per unit (revenue) | Welch t-test; winsorisation at p99.9 as a sensitivity check; bootstrap optional |
| Ratio with another denominator (CTR, revenue per session) | Aggregate to the unit first, or use the delta method (optional) |
| Guardrail | One-sided non-inferiority |
| SRM | χ² goodness of fit, alarm if p < 0.001 |

**Distributions in the data** **[Code]**:
- Heavy-tailed visit frequency.
- Zero-inflated contacts and revenue.
- Bots as outliers.
- Seasonality: a dip in early August and a September recovery.
- Day-of-week effects.
- Local-time daily curves (Canarias one hour behind).

**Optional advanced topics:** CUPED (the pre-period exists), sequential testing and bootstrap.

---

## 13. Volumes (dev scale, seed 42) **[Gen]**

The measured counts are filled in after the `dev` run; see section 13.1.

### 13.1 Measured counts

From the 2026-11-19 run, raw tables (what is loaded to BigQuery). Logical size is estimated from column types: strings = length + 2 bytes, numbers and timestamps = 8 bytes.

| Table | Rows | Parquet files | Parquet size | Est. logical size |
|---|---|---|---|---|
| `raw_ad_bids` | 9,480,393 | 120 | 200.0 MB | 1.20 GB |
| `raw_events` | 6,005,504 (clean 6,412,668) | 315 | 438.2 MB | 2.19 GB |
| `raw_ad_requests` | 3,469,830 | 120 | 81.3 MB | 0.58 GB |
| `raw_ad_impressions` | 2,761,078 | 120 | 97.7 MB | 0.44 GB |
| `raw_experiment_assignments` | 215,671 | 78 | 3.5 MB | 0.02 GB |
| `raw_users` | 104,071 | 1 | 1.7 MB | 0.01 GB |
| `raw_listings` | 73,855 (clean 73,307) | 1 | 2.4 MB | 0.01 GB |
| `raw_listing_promotions` | 35,493 | 1 | 0.5 MB | < 0.01 GB |
| `raw_sellers` | 27,500 | 1 | 0.6 MB | < 0.01 GB |
| `raw_ad_clicks` | 2,993 | 92 | 0.6 MB | < 0.01 GB |
| Small dimensions (`raw_vehicle_models` 84, `raw_locations` 52, `raw_ad_campaigns` 45, `raw_ad_units` 21, `raw_experiments` 7, `raw_publishers` 1) | 210 | 6 | < 0.1 MB | < 0.01 GB |
| **Total** | **≈ 22.2M** | **855** | **≈ 826 MB** | **≈ 4.45 GB** |

**Behaviour, measured in the clean data:**

| Area | Measurement |
|---|---|
| Identities and sessions | 140,997 anonymous IDs; 104,071 accounts; 670,044 sessions; 1.91M page views (2.85 per session) |
| Search and detail pages | Card clicks per results page 0.600; contact intent per LDP 7.7%; submitted per started 68.5%; seller replies per lead 72.2% |
| Advertising | Fill rate 0.796; bid density 2.73; eCPM 1.11 USD; viewability 0.577; CTR 0.108%; ad revenue 3,058 USD |
| Timeouts by SSP | `ssp_01` 1.0%, `ssp_02` 3.3%, `ssp_03` 19.4% |
| Budgets | 18.8% of campaign-days reach their daily budget |

**Experiments (pre-period baselines, no treatment data):**

| Experiment | Units per arm | Baseline | α | MDE (relative, 80% power) |
|---|---|---|---|---|
| EXP-001 | 23,343 | 13.3% | 0.025 | 7.3% |
| EXP-002 | 31,693 | 82.1% | 0.05 | 1.0% |
| EXP-003 | 41,128 | 13.3% | 0.05 | 5.0% |

- **EXP-001 × EXP-003 overlap:** 61,145 units are in both experiments; the smallest of the 6 cells holds 10,048 units.
- **Units assigned:** 70,029 (EXP-001), 63,386 (EXP-002), 82,256 (EXP-003).

---

## 14. BigQuery cost estimate

All of this section is **[Hyp]**; prices must be verified before Phase C.

| Item | Estimate |
|---|---|
| Load | **Estimated**, not confirmed: no charge for batch load jobs. The plan is 24 `bq load` jobs from local Parquet chunks (≤ 90 MB each, `scripts/load_raw_pa.py`). The 90 MB size is a precaution: the documented 100 MB local-file limit applies to the Google Cloud console, and no limit is documented for `bq load` |
| Storage | **Estimated** ≈ 4.45 GiB logical (section 13.1) + `raw_adtech` 0.49 GB **[BQ]**. The free 10 GiB/month applies per **billing account**, so it is not confirmed available until the account's consumption is known. Without free tier: ≈ $0.02–0.023 per GiB-month (EU row on the official page not confirmed), about $0.10/month |
| Validation after load | **Estimated** ≈ 0.5 GB billed (metadata checks free; 1 GB cap per query). On-demand $6.25/TiB (general rate; EU row not confirmed) → about $0.003 without free tier |
| Analysis | Partition pruning keeps typical queries in the 10–500 MB range |

---

## 15. Data-quality anomalies

**The catalog is in `docs/product_analytics_anomalies.md`:** 10 anomalies (Q01–Q10), each with its mechanism, measured count, business consequence and detection and resolution strategy.

**What is never altered:** assignment variants, server conversion events and ad revenue rows.

---

## 16. dbt learning architecture

**Learning rule** **[Doc]**:
- Sergi writes the Product Analytics dbt models, with ChatGPT as teacher.
- Claude does not implement them. If asked, it reviews.

**Suggested layers** (names are proposals):

| Layer | Models |
|---|---|
| Staging (views) | `stg_pa__events` (deduplicated, JSON parsed, corrected timestamps, event date), one staging model per raw table |
| Intermediate | `int_pa__identity_map`, `int_pa__sessions` (30-minute rule), `int_pa__page_views`, `int_pa__searches` and `int_pa__listing_impressions` (`UNNEST`), `int_pa__contact_funnel`, `int_pa__page_view_ads` (the anti-fan-out step), `int_pa__experiment_units` |
| Marts | `fct_sessions`, `fct_page_views`, `fct_contact_funnel`, `fct_listing_performance`, `fct_experiment_unit_metrics`, `fct_experiment_results`, `fct_ad_monetisation_daily`, `fct_retention_cohorts`, `dim_users`, `dim_devices`, `dim_listings`, `dim_sellers`, `dim_vehicle_models`, `dim_experiments`, `dim_date` |

---

## 17. Roadmap

| Phase | Status |
|---|---|
| A — Design | Approved |
| B — Local generator and validations | **Built** (this branch; see section 13.1) |
| C — BigQuery load | **Waiting for approval** of the write plan |
| D — dbt models (Sergi) | Not started |
| E — Analysis + pre-analysis memo | Not started |
| F — Portfolio | Not started |
| AdTech Sprint 2 | Paused (`docs/sprint_2_plan.md`) |

---

## 18. Risks and trade-offs

| Risk | Mitigation |
|---|---|
| Effects missing the power targets | Power re-checked with measured exposures and pre-period baselines; scale adjusted, effects never tuned to the outcome |
| Ground truth leaks | Sealed folder, template plus hash in the repo, no arm-level prints, leakage check in validation |
| Too much realism to explain | Every mechanism is a named, commented parameter in `pa_config.py` |
| Synthetic results read as real | Every result is labelled as generator output |
| Generator code change alters the data | Deterministic seeds; two runs give identical files (checked) |

---

## 19. Decision Log

| Date | Decision | Notes |
|---|---|---|
| 2026-11-19 | Domain changed from generic classifieds to a used-vehicle marketplace (Coches.net-inspired, no brand use) | D2; previous version in commit `bf73779` |
| 2026-11-19 | 16 raw tables (adds locations, vehicle models, sellers, promotions) | D3–D5 |
| 2026-11-19 | `result_listing_ids` as an array in `search_results_viewed` | D4 |
| 2026-11-19 | Geography: Spain by province and region; ~3% foreign users | D5 |
| 2026-11-19 | `phone_revealed` = contact intent, distinct from completed (`contact_submitted`) and confirmed (`seller_response_received`) | D6 |
| 2026-11-19 | EXP-003 window lengthened to 32 days (2026-08-22 → 09-22) for power | Point 1 |
| 2026-11-19 | Interaction parameter added to the simulator, value sealed | Point 1 |
| 2026-11-19 | Planned effect sizes and power against them moved to the sealed folder | **Supersedes** the Phase A rule that planning effects stay visible; to be confirmed |
| 2026-11-19 | Contact propensity raised so the pre-period baseline is ~11% (was ~8%) and the `dev` scale set to 200,000 persons | Calibration for power; no experiment parameter was changed |
| 2026-11-19 | Generator fixes found in the dev validation: (1) sessions of a device could overlap, so an exposure event could precede its assignment, and now sessions are at least 30 min apart; (2) experiment windows are checked on the event time; (3) campaign budgets were never reached (pacing inert), and are now scaled with traffic so ~25% of campaign-days reach them; (4) dealer reposts are copied only from active listings | No experiment parameter was changed |
| Kept from Phase A | Separate dataset; `raw_adtech` untouched; `pub_06`; own auctions with the existing engine; reuse of DSPs, SSPs and advertisers; 60 days from 2026-08-01; USD for ads; all bids kept; no client ad events; `page_view_id` link; `anonymous_id` randomisation; Holm–Bonferroni; descriptive B vs C; −5% margin; uncorrected guardrails; sealed ground truth with pre-analysis memo | |
