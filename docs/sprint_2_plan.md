# Sprint 2 Plan — Staging and quality

> **Status: PAUSED (2026-11-19).** Product Analytics Phase B (vehicle marketplace generator) takes priority, by Sergi's decision (D1). Nothing below has been implemented. Decisions approved after this plan was last edited, and not yet applied to the stories, are listed in "Approved decisions pending application" at the end. They **supersede** the conflicting parts of this plan (in particular "Way of working") when Sprint 2 resumes.

**Sprint goal:** a dbt project on top of `raw_adtech` with one clean `stg_*` model per source, quality tests passing, and every defect in `docs/defect_catalog.md` either detected by a test or fixed (following the catalog's fix order).

**Exceptions to fixing in staging:**
- For **requests** and **impressions**, staging only renames and casts. Corrections live in intermediate models:
  - `int_ad_requests_clean` (S2.4b, option A, spec 001);
  - `int_impressions_clean` (planned, S2.6b).
- `stg_bids` and `stg_dsp_reported_delivery` still apply fixes in staging (see "Open points").

**Capacity:** ~8 h. **Estimate:** 9.5 h, including S2.4b (+1 h, estimate added on 2026-11-19). The S2.6 split (S2.6 + S2.6b) is not re-estimated yet. → S2.8 (defect coverage report) is the first to shrink if needed.

**Way of working this sprint** (updated 2026-11-19, applies to the **whole of Sprint 2**):
- **Claude Code writes every Sprint 2 dbt model**, its YAML and its tests: `stg_ad_requests`, `int_ad_requests_clean`, `stg_impressions`, `int_impressions_clean` and every later Sprint 2 model.
- **Sergi reviews the SQL, understands the implementation and explains the design decisions before accepting each model.** This does not delegate his learning: before accepting a model, Sergi must be able to explain independently:
  1. Grain and primary key.
  2. Inputs and dependencies.
  3. Joins and cardinality, where applicable.
  4. Transformations, filters and business rules.
  5. Data-quality tests.
  6. Architectural decisions and their trade-offs.
- Before every model commit, the model's grain is stated and confirmed.
- Models that have a spec (001, 002, …) are implemented only after the spec is approved.
- This split applies to Sprint 2 (the AdTech world) only. The separate agreement that **Sergi writes the dbt models for the Product Analytics world** (`docs/product_analytics_requirements.md`) is unchanged.

## Definition of Done

- [ ] `dbt debug` and `dbt build` run clean against BigQuery project `adtech-auction-analytics` (EU), with `quota_project: adtech-auction-analytics` in the profile.
- [ ] One `stg_*` model per raw source table, plus staging for the dimensions.
- [ ] Every key has `unique` / `not_null` / `relationships` tests; `accepted_values` on devices, statuses and currencies.
- [ ] Each of the 9 defects is detected (source test, `warn`) and fixed, as listed in the catalog.
  - Bids and the DSP report: fixed in staging (staging test, `error`).
  - Requests (#3, #4): fixed in `int_ad_requests_clean`.
  - Impressions (#2, #4, #6, #7, #8): fixed in `int_impressions_clean`.
  - Severities as in the stories below.
- [ ] Singular tests from the brief pass on the corrected models (`int_*_clean` for requests and impressions): `clearing_price <= winning_bid`, orphan impressions = 0, impressions ≤ requests.
- [ ] Sources documented in YAML with freshness on `loaded_at`; lineage visible in `dbt docs`.
- [ ] Cost guard: `maximum_bytes_billed` set in the profile; the sprint stays in the free tier.
- [ ] Small commits; grain confirmed before each model commit.

## Stories (in priority order)

### S2.1 — dbt project setup · 0.75 h
Acceptance criteria:
- dbt project at the repo root (`dbt_project.yml`, `models/staging`, `models/intermediate`, `models/marts`, `tests/`, `seeds/`).
- `profiles.yml` at the repo root (already git-ignored) with: `method: oauth`, `project` and `quota_project` = `adtech-auction-analytics`, `location: EU`, target dataset `dbt_dev`, `maximum_bytes_billed: 1000000000`. A committed `profiles.example.yml` shows the shape without anything personal.
- Staging materialized as **views** (cheap, always current); layers land in their own datasets (`dbt_dev_staging`, …).
- `dbt debug` passes.

### S2.2 — Sources and source tests · 1 h
Acceptance criteria:
- `models/staging/_sources.yml` declares the 6 raw event tables and the 7 dimension tables of `raw_adtech`, with descriptions.
- Freshness on `loaded_at` for the event tables (thresholds per open question 1).
- Source tests that **detect** the defects, severity `warn`: duplicate `bid_id`, null `device_type`, currency not USD, `clearing_price_cpm` null (drift day), bid price out of range.
- `dbt source freshness` and `dbt test --select source:*` run; the expected warnings appear with the catalog's counts.

### S2.3 — Fix-config seeds · 0.5 h
Acceptance criteria:
- `seeds/publisher_time_settings.csv` (`publisher_id`, `sends_local_time`): `pub_01` = true.
- `seeds/ssp_price_units.csv` (`ssp_id`, `price_unit`): `ssp_03` = `per_impression`, others `cpm`.
- Both documented and tested (`unique` key, `accepted_values` on `price_unit`). Staging reads these instead of hard-coding IDs.

### S2.4 — `stg_ad_requests` (written by Claude Code, reviewed and explained by Sergi) · 1.5 h
**Spec:** `specs/001-stg-ad-requests/spec.md` (approved). It is the source of truth for this story; the summary below must not contradict it.

**Responsibilities:** as in "Way of working".
- Claude Code writes the model SQL, the YAML and the tests.
- Sergi reviews them and explains the six points listed there (grain and key, inputs, joins, transformations, tests, decisions) before accepting the model.

Source schema (`raw_adtech.raw_ad_requests`, 980,226 rows):

| Column | Type | Notes |
|---|---|---|
| `auction_id` | STRING | One per ad request |
| `request_ts` | TIMESTAMP | UTC, **except `pub_01`: local time (Europe/Madrid) labelled as UTC** (defect #4) |
| `publisher_id` | STRING | |
| `ad_unit_id` | STRING | |
| `ad_size` | STRING | e.g. `300x250` |
| `device_type` | STRING | `desktop` / `mobile` / `tablet`; **~2% null** (defect #3) |
| `country` | STRING | ISO-2 |
| `floor_cpm_usd` | FLOAT | Floor applied to this request (changes over time for `au_017`) |
| `dt` | DATE | File partition date (not the event date) |
| `loaded_at` | TIMESTAMP | Simulated delivery time of the file |

Inputs it may use: only `source('raw_adtech', 'raw_ad_requests')`. No joins, no seeds (spec 001, REQ-02/03).

Acceptance criteria (summary of spec 001):
- **Model:**
  - View; renames and casts only; no business logic, no derived columns.
  - Grain: one row per ad request (`auction_id`).
  - Row count checked once at review against 980,226; not a permanent test.
- **Columns:**
  - `request_ts` is renamed to `request_ts_raw`, with its value unchanged; it is not reliable as UTC.
  - `dt` and `loaded_at` are kept as they are.
  - `device_type` keeps its nulls.
  - `floor_cpm_usd` is FLOAT64.
- **Tests:**
  - `unique` and `not_null` (`error`) on `auction_id`, and `not_null` (`error`) on every other column except `device_type`.
  - `device_type` nulls: `warn` above 0, `error` above 29,400 (3% at dev scale).
  - `accepted_values` on `device_type`.
  - `relationships` (`error`) from `ad_unit_id` and `publisher_id` to `source('raw_adtech', …)`.
  - No first-bid test on this model. Under spec 001 as amended (REQ-19 to REQ-21), the test lives only in `int_ad_requests_clean`, with severity `warn` (S2.4b): the comparison is only reliable after the UTC correction. Measured on the uncorrected `request_ts_raw`, the gap affects 147,445 auctions, all `pub_01` (evidence, not a test here).
    [was: "A singular test (`warn`, no `dt` filter): the first `bid_ts` of an auction is not earlier than its `request_ts_raw`. Expected: 147,445 auctions, all `pub_01`."]
- **Documentation:** YAML with a description for the model and each column, including the `request_ts_raw`, `dt`, `country` and `floor_cpm_usd` warnings from the spec.
- **Review:** Sergi reviews the SQL, explains each line and the decisions, and states the grain before the commit.

### S2.4b — `int_ad_requests_clean` (option A, agreed 2026-11-04) · ~1 h
The corrections for `raw_ad_requests` moved here from the previous version of S2.4.

**Status: blocked until spec 002 is approved.**
- **Spec:** `specs/002-int-ad-requests-clean/spec.md` exists but is **empty: not written, not approved**.
- It must be written and approved before any implementation.
- This plan does not add requirements to it.

**Responsibilities (confirmed 2026-11-19):**
- Claude Code implements the model after spec 002 is approved.
- Sergi reviews the implementation and explains the SQL and the architectural decisions, as in "Way of working".

**First-bid test (confirmed 2026-11-19):** the test "first `bid_ts` of an auction is not earlier than its request timestamp" belongs in `int_ad_requests_clean`, with an initial severity of **`warn`**. Its details are left to spec 002.

Inputs it may use: `ref('stg_ad_requests')`, the ad unit and publisher dimensions, the `publisher_time_settings` seed (S2.3).

Acceptance criteria (carried over from the previous S2.4; to be confirmed in spec 002):
- Grain: one row per ad request; `auction_id` `unique` and `not_null`.
- **Time:** a true-UTC request timestamp for every publisher. Local timestamps of publishers flagged in the seed are converted with their time zone from the publisher dimension (DST-aware, no fixed +2 h).
- **Date:** a request date column derived from the corrected timestamp (not from `dt`).
- **Device:**
  - `device_type` has no nulls: missing values are filled from the ad unit dimension, and a boolean column says which rows were filled.
  - `not_null` on `device_type` (`error`).
- **Exposure:** downstream consumers that need true UTC, an event date or a complete `device_type` read this model (spec 001, REQ-28).

### S2.5 — `stg_bids` · 1 h
Acceptance criteria:
- Grain: one row per `bid_id` (duplicates removed; 2,635,344 rows).
- Prices in CPM for every SSP, using the `ssp_price_units` seed.
- `accepted_values` on `bid_status` (`won`, `lost`, `below_floor`); price range test (`error`); `relationships` to auctions, DSPs, SSPs, campaigns.

### S2.6 — `stg_impressions` (staging only) · estimate pending
Same pattern as `stg_ad_requests` (decided 2026-11-19): **staging renames and casts; it does not correct data or apply business logic.**

Acceptance criteria:
- **Model:**
  - View on `source('raw_adtech', 'raw_impressions')`.
  - Grain: one row per source row (751,839 rows, including the 751 orphans and both drift columns).
  - No filtering, deduplication or joins.
- **Columns:**
  - Renames and explicit casts (no `SELECT *`).
  - **Raw values that downstream corrections need are preserved as they are:**
    - `impression_ts` unchanged; not reliable as UTC for `pub_01`.
    - Both `clearing_price_cpm` and the drift-day column `clearing_price`.
    - `bid_id` with its nulls.
    - `dt` and `loaded_at`.
  - Naming of the preserved raw columns (e.g. a `_raw` suffix as in spec 001): **pending**, to be decided before implementation.
- **Tests:** tests that **detect** defects here (`warn`) are allowed. The decision on which detection tests live in staging vs `int_impressions_clean` is **pending**.
- **Documentation:** YAML describing each column and which raw values are not reliable.

### S2.6b — `int_impressions_clean` (planned component, not implemented) · estimate pending
The intermediate model that receives the corrections previously listed in S2.6. **The data-quality requirements are unchanged; only their location moves from staging to this model.** Carried over as they were, in the catalog's fix order:
- Drifted column coalesced into `clearing_price_cpm` (#8).
- `impression_ts` converted to UTC for flagged publishers, with the same rule as requests (#4).
- Orphan impressions removed: only impressions whose auction exists in the requests (#7); row count = 751,088.
- Event date from the corrected `impression_ts`, never from `dt` (#2).
- Clearing price above the winning bid: flagged and capped at the winning bid (#6; open question 4).
- Grain: one row per `impression_id`; `relationships` to requests and bids.

**Pending before implementation:**
- Whether it needs its own spec (like 001 and 002).
- Whether orphan removal checks against `stg_ad_requests` or `int_ad_requests_clean`.
- Its estimate.

Responsibilities as in "Way of working".

### S2.7 — Remaining staging models · 1 h
Acceptance criteria:
- `stg_clicks`, `stg_conversions`: types, keys, `relationships` back up the funnel.
- `stg_dsp_reported_delivery`: spend converted to USD with the FX table; `accepted_values(currency) = ['USD']` after conversion; grain one row per campaign × report date.
- Staging for the dimensions (`stg_publishers`, `stg_ad_units`, `stg_ssps`, `stg_dsps`, `stg_advertisers`, `stg_campaigns`, `stg_fx_rates`).

### S2.8 — Singular tests and defect coverage · 1.25 h
Acceptance criteria:
- Singular tests (`error`) on the corrected models (`int_impressions_clean`, `int_ad_requests_clean`, `stg_bids`): clearing ≤ winning bid; orphan impressions = 0; impressions ≤ requests (per ad unit and day).
- First bid not earlier than its request: **only on `int_ad_requests_clean`, severity `warn`** (spec 001 as amended, REQ-19 to REQ-21; S2.4b). No `dt` filter; bids from `source('raw_adtech', 'raw_bids')`. Any later change of severity is left to spec 002.
  [was: "First bid not earlier than its request: `warn` on `stg_ad_requests`, as approved in spec 001 (REQ-19 to REQ-21), where it is expected to fire; **`warn` (initial severity) on `int_ad_requests_clean`**, as confirmed for spec 002 (S2.4b); any later change of severity is left to spec 002."]
- Late-impression monitor (`warn`): rows whose partition date is after their event date.
- `docs/defect_catalog.md` gains a "Status" column: test name and result for each of the 9 defects.
- `dbt build` passes with no errors; only the expected source `warn`s remain.

## Out of scope for Sprint 2
- Intermediate models and marts (Sprint 3), except `int_ad_requests_clean` (S2.4b, option A) and `int_impressions_clean` (S2.6b, planned).
- Unit tests for ratio formulas (Sprint 3, with the marts).
- Incremental models, partitioning, clustering (Sprint 4).

## Open questions (to confirm before S2.1)
1. **Freshness:** the data is a frozen snapshot (Aug 2026), so freshness against "now" will always be stale. Proposal: realistic thresholds (`warn` after 26 h, `error` after 50 h), run `dbt source freshness` on its own (not inside `dbt build`/CI), and document the stale result as expected.
2. **Packages:** none. Range tests are a small generic test of our own instead of adding `dbt_utils`.
3. **Datasets:** `dbt_dev` as target, one dataset per layer (`dbt_dev_staging`, …) with dbt's default naming.
4. **Clearing above winning bid (#6):** flag + cap at the winning bid, as proposed in the catalog.

## Open points (to be resolved when each relevant story starts)

Recorded 2026-11-19. None of these topics is being worked on now, and the related stories and responsibilities are unchanged until they are resolved.

| # | Topic | Resolve when |
|---|---|---|
| 1 | **Detailed design of S2.6 (`stg_impressions`) and S2.6b (`int_impressions_clean`).** Naming of the preserved raw columns; which detection tests live in staging vs the intermediate model; whether orphans are checked against `stg_ad_requests` or `int_ad_requests_clean`; estimates | S2.6 starts |
| 2 | **Spec 003:** whether `int_impressions_clean` gets its own spec (like 001 and 002) | S2.6b starts |
| 3 | **Architectural review of `stg_bids`** (S2.5 still deduplicates and converts to CPM in staging): keep it, or follow the staging/intermediate split | S2.5 starts |
| 4 | **Architectural review of `stg_dsp_reported_delivery`** (S2.7 still converts EUR → USD in staging): keep it, or follow the split | S2.7 starts |
| 5 | **Resolved 2026-11-19:** the S2.4 and S2.8 summaries now match spec 001 as amended (first-bid test only on `int_ad_requests_clean`, `warn`). [was: "The S2.4 and S2.8 summaries still mention the first-bid test on `stg_ad_requests`. Spec 001 (amended, the source of truth) moves it to `int_ad_requests_clean` only, with `warn`. Those two summaries were not edited in the 2026-11-19 task (outside the authorized changes) and need aligning"] | — [was: Before S2.4 starts] |

**Resolved 2026-11-19:**
- *Two first-bid tests* (former point 2): spec 001 was amended (REQ-19 to REQ-21). The test lives only in `int_ad_requests_clean`, with severity `warn`.
- *Defect catalog consistency* (former point 3): the catalog now places the impression fixes in `int_impressions_clean` and the first-bid test in `int_ad_requests_clean` (`warn`), with earlier wording kept as `[was: …]`.

## Approved decisions pending application (recorded 2026-11-19, Sprint 2 paused)

Approved by Sergi in the planning reviews of 2026-11-19, but not yet written into the stories, specs or catalog. Apply them when Sprint 2 resumes, each with a Decision Log entry.

**1. Authorship by difficulty.** This replaces "Claude Code writes every Sprint 2 dbt model".

| Model / task | Author |
|---|---|
| S2.1 setup | Hybrid: Claude prepares the configuration; Sergi reviews, understands and explains it |
| Seeds | Sergi |
| Dimension staging | Sergi writes 2 (one simple, one with a particularity); Claude writes the other 5; Sergi reviews their consistency |
| `stg_ad_requests` | Sergi (spec 001; its header "Author of the SQL: Claude Code" must be updated) |
| `stg_bids` | Sergi, once open point 3 (deduplication and normalisation) is resolved |
| `stg_impressions` | Sergi, once the naming of the preserved raw columns is defined |
| `int_ad_requests_clean` | Sergi, after spec 002 is approved |
| `int_impressions_clean` | Claude implements, after Sergi designs and explains the solution |
| `stg_clicks` / `stg_conversions` | Sergi writes one; Claude writes the other (Sergi reviews the replicated pattern) |
| Tests of S2.2 and S2.8 | Sergi |

Every model Claude implements comes with an **independent challenge**, in which Sergi reproduces, modifies or explains its logic.

**2. Support method when Sergi writes SQL.** Questions first, then progressive hints. After three hints without progress, Claude explains the approach and reasoning but does not write the full SQL. The full solution is given only if Sergi asks for it explicitly. Every review is checked against the approved spec: grain, keys, casts, logic, cardinality, tests and performance.

**3. Open questions 1–3:** option (a) in each (freshness thresholds run separately, no packages, one dataset per layer). **Question 4 (#6):** open until the empirical validation of the second-price recomputation.

**4. Detection / verification matrix approved.** It includes a new **#4 detector on the sources in S2.2**, plus three requests:
- Document exactly what the late-impression monitor measures, so that real delays are not mixed with time-zone or calendar effects.
- Recount #9 before the DoD.
- Label the #6 verification test as a regression guard.

**5. Plan structure:**
- Split into Sprint 2a and Sprint 2b, with a formal checkpoint after 2a. Sprint 2b is not a prerequisite for Product Analytics.
- Capacity: 3 h per week on the project, plus 3 h per week of SQL and technical preparation outside the project.

**6. Documentation convention:** a brief Decision Log at the end of each modified document, keeping the existing `[was: …]` history.

## Decision Log

| Date | Decision |
|---|---|
| 2026-11-19 | Sprint 2 paused in favour of Product Analytics Phase B (D1); approved-but-unapplied decisions recorded above |
