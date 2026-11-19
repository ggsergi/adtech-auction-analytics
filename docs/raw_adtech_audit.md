# raw_adtech audit and Product Analytics extension spec

**Date:** 2026-11-19 · **Scope:** BigQuery `adtech-auction-analytics.raw_adtech` (13 tables) and the code in this repo · **Status:** research only. No tables, datasets, data or code were created or changed.

## How to read this document

Every statement carries its source:

| Tag | Meaning |
|---|---|
| **[BQ]** | Verified with a read-only BigQuery query or table metadata. Unless a different date is given, the query ran on 2026-11-19. |
| **[Code]** | Read from the generator or scripts (`generator/`, `scripts/`). |
| **[Doc]** | Read from the project documentation (`docs/`, the local brief, `data/dev/manifest.json`). |
| **[Hyp]** | Hypothesis, interpretation or proposal: not verified. |

Unless stated otherwise, all figures describe `dev` scale with seed 42.

**Audit cost.** The audit ran 16 read-only queries, which processed 1.87 GB and billed 1.95 GB. That is about 0.2% of the 1 TB/month free tier. Every query used a 600 MB cap. **[BQ]**

---

## 1. Executive summary

### What `raw_adtech` is

- **Purpose:** a synthetic, seeded universe of programmatic display auctions for a portfolio project. The business question it serves is: *where is revenue lost in the ad auction funnel, and how reliable are the metrics that measure it?* **[Doc]**
- **Point of view:** mainly the publisher (sell side), with a lighter DSP (buy side) view. **[Doc]**

### Contents

- **Rows:** 4,376,505 in total across 13 tables, with 491 MB of logical storage. **[BQ]**
  - 6 event tables: requests, bids, impressions, clicks, conversions, and the DSP delivery report.
  - 7 dimension tables.
- **Period:** 14 days of traffic, 2026-08-01 to 2026-08-14 UTC.
- **Entities:**
  - 5 European publishers.
  - 40 ad units.
  - 3 SSPs.
  - 6 DSPs.
  - 30 campaigns.
  - 15 advertisers.

### Data quality

- **Integrity:** the auction chain is consistent. All 9 injected defects from `docs/defect_catalog.md` are present at exactly the documented volumes. **[BQ]**
- **New findings:** the audit found 5 issues the catalog does not list (section 5.2). The most important is that 111 `pub_01` clicks appear about 2 h *before* their impression. This is a side effect of the local-time defect (#4) that the catalog does not mention.

### Analyses it supports today

- The full supply-side funnel: bid density, bid rate, win rate, auction fill, fill rate, render rate, viewability, CTR, revenue, eCPM and RPM.
- Floor analysis (a pre/post natural experiment on `au_017`).
- DSP overbidding.
- Delivery reconciliation between the ad server and the DSP report.
- Data-quality engineering.

### Analyses it cannot support

- **No user-level data:** there are no users, devices, sessions, pages or experiments. **[BQ]** (schemas)
- **Conversions are statistically unusable:** only 32 in total. **[BQ]**
- **Too short a period for retention:** 14 days is too short for D30 retention or long experiments.

### For the Product Analytics extension (`raw_product_analytics`)

- **Usable join keys:**
  - `auction_id` is unique, one per request, and ordered by time within each day. It is a reliable key to attach an "ad slot" event to an auction. **[BQ]**
  - `ad_unit_id` already encodes a page layout per publisher × device (1–4 units). **[BQ]**
- **What is missing:**
  - Ad requests are not grouped into page views: 92% of publisher-seconds contain a single ad unit. **[BQ]**
  - The 5 publishers are news, sports, tech, lifestyle and finance sites. None of them is a marketplace, but the requested events (search, favourites, contact seller) are marketplace events. **[BQ]**
- **The central design decision:** a product experiment can only move ad revenue *causally* if the product world generates its own ad requests. Attaching product events to the existing, fixed auctions makes the link observational only. Section 8.2 sets out both options; the choice is yours.

---

## 2. Architecture and relationships

### 2.1 Pipeline (how the data was built)

```mermaid
flowchart LR
    CFG["generator/config.py<br/>scales, rates, patterns, defects"] --> DIM["dimensions.py<br/>7 dimension tables"]
    DIM --> AUC["auction.py<br/>simulate_day() x 14 days"]
    AUC --> CLEAN["data/dev/clean/<br/>ground truth Parquet<br/>(dt=YYYY-MM-DD)"]
    CLEAN --> DEF["defects.py<br/>9 injected defects<br/>(final, separate step)"]
    DEF --> RAW["data/dev/raw/<br/>Parquet + dt + loaded_at"]
    DIM --> CSV["data/dev/dimensions/*.csv"]
    RAW --> LOAD["scripts/load_raw.py<br/>bq load (154 jobs)"]
    CSV --> LOAD
    LOAD --> BQ[("BigQuery<br/>raw_adtech<br/>13 tables")]
    DEF --> MAN["manifest.json<br/>row counts + defect counts"]
    MAN --> CHK["scripts/check_counts.py<br/>BigQuery vs manifest"]
    BQ --> CHK
```
**[Code]**

### 2.2 Entity–relationship diagram

```mermaid
erDiagram
    raw_publishers ||--|{ raw_ad_units : "has 8"
    raw_ad_units ||--o{ raw_ad_requests : "receives"
    raw_publishers ||--o{ raw_ad_requests : "denormalised"
    raw_ad_requests ||--o{ raw_bids : "0..13 bids"
    raw_ssps ||--o{ raw_bids : "routes"
    raw_dsps ||--o{ raw_bids : "denormalised"
    raw_campaigns ||--o{ raw_bids : "places"
    raw_bids |o--o| raw_impressions : "won bid renders 0..1"
    raw_ad_requests ||--o| raw_impressions : "0..1 (orphans exist)"
    raw_impressions ||--o| raw_clicks : "0..1"
    raw_clicks ||--o| raw_conversions : "0..1"
    raw_advertisers ||--o{ raw_campaigns : "owns"
    raw_dsps ||--|{ raw_campaigns : "runs 5"
    raw_campaigns ||--o{ raw_dsp_reported_delivery : "1 row per day active"
    raw_fx_rates ||--o{ raw_dsp_reported_delivery : "rate_date+currency"
```

The cardinalities come from the code and were checked in BigQuery (section 5.4). **[Code] [BQ]**

### 2.3 Keys

Every column in every table is `NULLABLE`, because BigQuery does not enforce keys. The keys below are logical. **[BQ]** (metadata)

| Table | Logical primary key | Foreign keys (verified with 0 orphans unless noted) |
|---|---|---|
| `raw_publishers` | `publisher_id` | — |
| `raw_ad_units` | `ad_unit_id` | `publisher_id` → publishers |
| `raw_ssps` | `ssp_id` | — |
| `raw_dsps` | `dsp_id` | — |
| `raw_advertisers` | `advertiser_id` | — |
| `raw_campaigns` | `campaign_id` | `advertiser_id` → advertisers; `dsp_id` → dsps |
| `raw_fx_rates` | (`rate_date`, `currency`) | — |
| `raw_ad_requests` | `auction_id` | `publisher_id` → publishers; `ad_unit_id` → ad_units |
| `raw_bids` | `bid_id` (**7,906 duplicate rows in raw**) | `auction_id` → requests; `ssp_id`, `dsp_id`, `campaign_id` → dims |
| `raw_impressions` | `impression_id` | `auction_id` → requests (**751 orphans**); `bid_id` → bids (null on the 751 orphans); `publisher_id`, `ad_unit_id`, `ssp_id`, `dsp_id`, `campaign_id` → dims |
| `raw_clicks` | `click_id` | `impression_id` → impressions; `auction_id`; `ad_unit_id`; `campaign_id` |
| `raw_conversions` | `conversion_id` | `click_id` → clicks; `auction_id`; `campaign_id` |
| `raw_dsp_reported_delivery` | (`campaign_id`, `report_date`) | `campaign_id` → campaigns; `dsp_id` → dsps; (`report_date`, `currency`) → fx_rates |

### 2.4 Design decisions and their reasons

| Decision | Reason | Source |
|---|---|---|
| Synthetic, seeded generator instead of a public dataset | No usable public auction dataset; no employer data; reproducibility | [Doc] brief §3 |
| Clean universe kept separately from raw | The clean copy is the ground truth for testing the defect fixes | [Code] `generate.py`, `defects.py` |
| Defects injected as a final, separate step, each with its own function, random stream and row count in the manifest | Defects stay independent and countable, and dbt tests can be checked against exact numbers | [Code] `defects.py` |
| One random stream per step and day (`[seed, step, day]`) | Changing one step never changes the others | [Code] `auction.py:21` |
| Readable, time-ordered IDs (`auc_20260801_00000001`); child IDs reuse the auction number (`imp_`, `clk_`, `cnv_`) | Easy to debug; IDs sort chronologically | [Code] `auction.py:37`, `:171` |
| Second-price auction with floor and a 0.01 increment | Classic open-auction model, simple to explain | [Doc] brief; [Code] `resolve_auctions` |
| Daily Parquet partitions; `dt` and a simulated `loaded_at` written as columns | `bq load` from local files cannot read the partition from the folder name; `loaded_at` is needed for source freshness | [Code] `storage.py` |
| Local `bq load`, no GCS and no Python client | Batch loads are free; the ADC quota project points at another project | [Code] `load_raw.py`; [Doc] CLAUDE.md |
| Tables neither partitioned nor clustered | Deferred on purpose so Sprint 4 can measure the before and after | [Doc] sprint 1 plan |
| Dimensions loaded as tables (not dbt seeds) | Loaded from CSV with an explicit schema (`csv_schema()`) | [Code] `load_raw.py` |

---

## 3. Data dictionary

The column lists and types come from BigQuery metadata **[BQ]**. Meanings come from the code **[Code]**. Values and ranges were observed in BigQuery **[BQ]**.

### 3.1 `raw_publishers` — 5 rows

**Description:** the websites that sell ad space. **Grain:** one row per publisher.

| Column | Type | Meaning | Values | Nulls |
|---|---|---|---|---|
| `publisher_id` | STRING | Primary key | `pub_01`–`pub_05` | 0 |
| `publisher_name` | STRING | Display name | `Publisher 01 (news)`… | 0 |
| `vertical` | STRING | Content vertical | `news` (pub_01), `sports` (pub_02), `tech` (pub_03), `lifestyle` (pub_04), `finance` (pub_05) | 0 |
| `country` | STRING | Publisher country, ISO-2 | ES, DE, FR, IT, GB (one per publisher) | 0 |
| `timezone` | STRING | IANA time zone | Europe/Madrid, Berlin, Paris, Rome, London | 0 |

### 3.2 `raw_ad_units` — 40 rows

**Description:** an ad slot on a publisher's site. **Grain:** one row per ad unit.

| Column | Type | Meaning | Values | Nulls |
|---|---|---|---|---|
| `ad_unit_id` | STRING | Primary key | `au_001`–`au_040` (8 per publisher) | 0 |
| `publisher_id` | STRING | Foreign key to publishers | | 0 |
| `ad_unit_name` | STRING | `publisher_size_device` | e.g. `pub_01_300x250_mobile` | 0 |
| `ad_size` | STRING | Creative size | 300x250, 728x90, 970x250, 300x600, 320x50, 320x100 | 0 |
| `device_type` | STRING | Device the unit serves; one fixed device per unit | desktop / mobile / tablet | 0 |
| `country` | STRING | Copy of the publisher's country | | 0 |
| `floor_cpm_usd` | FLOAT | **Original** floor (USD CPM). Not historised: `au_017` says 0.85, but requests use 1.25 from 2026-08-08 | 0.20–2.65 | 0 |

Each publisher has 1–4 units per device; the full layout is in section 8.1. **[BQ]**

### 3.3 `raw_ssps` — 3 rows

**Description:** supply-side platforms. **Grain:** one row per SSP.

| Column | Type | Meaning | Values |
|---|---|---|---|
| `ssp_id` | STRING | Primary key | `ssp_01`–`ssp_03` |
| `ssp_name` | STRING | Name | SSP Alpha, Beta, Gamma |

### 3.4 `raw_dsps` — 6 rows

**Description:** demand-side platforms. **Grain:** one row per DSP.

| Column | Type | Meaning | Values |
|---|---|---|---|
| `dsp_id` | STRING | Primary key | `dsp_01`–`dsp_06` |
| `dsp_name` | STRING | Name | DSP A–F |
| `reporting_currency` | STRING | Currency of the DSP's delivery report | USD; **EUR for `dsp_04`** |

### 3.5 `raw_advertisers` — 15 rows

**Description:** brands that buy ads. **Grain:** one row per advertiser.

| Column | Type | Meaning | Values |
|---|---|---|---|
| `advertiser_id` | STRING | Primary key | `adv_01`–`adv_15` |
| `advertiser_name` | STRING | Name | `Advertiser 01 (retail)`… |
| `industry` | STRING | Industry | retail, travel, automotive, finance, telecom (3 each) |

`adv_04`, `adv_10`, `adv_13` and `adv_14` have no campaigns. **[BQ]**

### 3.6 `raw_campaigns` — 30 rows

**Description:** a line of demand run by one DSP for one advertiser. **Grain:** one row per campaign.

| Column | Type | Meaning | Values |
|---|---|---|---|
| `campaign_id` | STRING | Primary key | `cmp_001`–`cmp_030` (5 per DSP, in DSP order) |
| `campaign_name` | STRING | Name | `Campaign 001`… |
| `advertiser_id` | STRING | Foreign key | 11 distinct advertisers |
| `dsp_id` | STRING | Foreign key | |
| `start_date` / `end_date` | DATE | Active window (inclusive). Bids only happen inside it (0 violations, **[BQ]**) | 2026-08-01 … 2026-08-14 |
| `daily_budget_usd` | FLOAT | Sets **how often** the campaign bids (bigger budget, more bids). It does **not** cap spend | 90–1,450, rounded to 10 |
| `bid_multiplier` | FLOAT | Bid aggressiveness compared with the market | 0.76–1.36 |

### 3.7 `raw_fx_rates` — 32 rows

**Description:** daily FX rates used to convert the DSP report to USD. **Grain:** one row per date × currency.

| Column | Type | Meaning | Values |
|---|---|---|---|
| `rate_date` | DATE | Rate date | 2026-08-01 … 2026-08-16 (two extra days for late impressions, **[Code]**) |
| `currency` | STRING | Currency | USD (always 1.0), EUR |
| `usd_per_unit` | FLOAT | USD value of one unit of the currency | EUR: random walk, 1.1009–1.1132 |

### 3.8 `raw_ad_requests` — 980,226 rows

**Description:** one ad request sent by the ad server, which opens one auction. **Grain:** one row per request (`auction_id`).

| Column | Type | Meaning | Values / observations | Nulls |
|---|---|---|---|---|
| `auction_id` | STRING | Primary key. `auc_YYYYMMDD_NNNNNNNN`; the sequence is contiguous per day and follows `request_ts` order (0 gaps, 0 inversions outside `pub_01`) | 980,226 distinct | 0 |
| `request_ts` | TIMESTAMP | Request time in UTC, millisecond precision. **`pub_01`: Madrid local time labelled as UTC (+2 h)** — defect #4 | 2026-08-01 00:00:01 → 2026-08-15 01:59:49 | 0 |
| `publisher_id` | STRING | Foreign key | 5 values | 0 |
| `ad_unit_id` | STRING | Foreign key | 40 values; 2,712–164,313 requests per unit (verified 2026-11-02) | 0 |
| `ad_size` | STRING | Copy of the ad unit's size | 300x250 329,111 · 320x100 219,617 · 728x90 179,608 · 970x250 95,711 · 320x50 82,294 · 300x600 73,885 | 0 |
| `device_type` | STRING | Copy of the ad unit's device | mobile 527,646 · desktop 337,069 · tablet 95,906 | **19,605 (2.0%)** — defect #3 |
| `country` | STRING | Copy of the publisher's country (one per publisher, so it says nothing about user geography) | 5 values | 0 |
| `floor_cpm_usd` | FLOAT | Floor applied to **this** request | 0.20–2.65; `au_017` goes from 0.85 to 1.25 on 2026-08-08 | 0 |
| `dt` | DATE | Partition date = `DATE(request_ts)`, including for `pub_01`'s shifted values | 2026-08-01 … 2026-08-15 (853 rows on 08-15, all `pub_01`) | 0 |
| `loaded_at` | TIMESTAMP | Simulated file delivery time: `dt` + 1 day, 03:00 UTC | | 0 |

The `raw_ad_requests` checks ran on 2026-11-02 and 2026-11-04; the table has not changed since it was loaded. **[BQ]**

### 3.9 `raw_bids` — 2,643,250 rows (2,635,344 distinct `bid_id`)

**Description:** one bid response from a campaign, sent through an SSP into an auction. **Grain:** one row per bid. The raw table also holds exact duplicate rows (defect #1).

| Column | Type | Meaning | Values / observations | Nulls |
|---|---|---|---|---|
| `bid_id` | STRING | Primary key once deduplicated. `bid_YYYYMMDD_N`, ordered by auction and then by price (descending) | 7,906 duplicate rows, all exact copies | 0 |
| `auction_id` | STRING | Foreign key to requests | 920,796 auctions (93.9% of requests) | 0 |
| `bid_ts` | TIMESTAMP | Bid time, **always UTC**: `request_ts` + 50–800 ms, uniform | 0 violations outside `pub_01` | 0 |
| `ssp_id` | STRING | SSP the bid came through; random, 50/30/20% | ssp_01 1,318,787 · ssp_02 788,798 · ssp_03 527,759 | 0 |
| `dsp_id` | STRING | Copy of the campaign's DSP (0 mismatches) | 6 values | 0 |
| `campaign_id` | STRING | Foreign key. A campaign bids at most once per auction (verified) | 30 values | 0 |
| `bid_price_cpm` | FLOAT | Bid in USD CPM. **`ssp_03` sends the price per impression (÷1000)** — defect #9 | after the fix: p50 1.04, p95 4.06, max 63.34 | 0 |
| `bid_status` | STRING | Auction outcome | `won` 797,607 · `lost` 923,516 · `below_floor` 914,221 (deduplicated) | 0 |
| `dt` | DATE | `DATE(bid_ts)` (0 mismatches) | 2026-08-01 … 08-14 | 0 |
| `loaded_at` | TIMESTAMP | `dt` + 1 day, 03:00 UTC | | 0 |

### 3.10 `raw_impressions` — 751,839 rows

**Description:** an ad that actually rendered, as logged by the ad server. **Grain:** one row per impression; at most one per auction.

| Column | Type | Meaning | Values / observations | Nulls |
|---|---|---|---|---|
| `impression_id` | STRING | Primary key. `imp_` + the auction number | 751,839 distinct | 0 |
| `auction_id` | STRING | Foreign key to requests | **751 orphans** (sequence starting with 9) — defect #7 | 0 |
| `bid_id` | STRING | Foreign key to the winning bid. All non-null values point at `won` bids | | **751 (only the orphans)** |
| `impression_ts` | TIMESTAMP | `request_ts` + 100–1,500 ms. **`pub_01` in local time** — defect #4 | 2026-08-01 00:00:02 → 2026-08-15 01:59:50 | 0 |
| `publisher_id`, `ad_unit_id` | STRING | Copies from the request (0 mismatches) | | 0 |
| `ssp_id`, `dsp_id`, `campaign_id` | STRING | Copies from the winning bid (0 mismatches) | | 0 |
| `clearing_price_cpm` | FLOAT | Price paid (USD CPM) | 0.20–28.38 (after coalescing with `clearing_price`). **374 rows above the winning bid** — defect #6 | **53,814** (all on `dt = 2026-08-10`) |
| `clearing_price` | FLOAT | The same field, renamed on one day — defect #8 | only on `dt = 2026-08-10` | 698,025 (structural) |
| `is_viewable` | BOOLEAN | Viewability flag, drawn at random with a probability per device | 58.2% true | 0 |
| `dt` | DATE | Partition date. **7,517 rows land 1–2 days late** — defect #2 | 2026-08-01 … 2026-08-17 | 0 |
| `loaded_at` | TIMESTAMP | `dt` + 1 day, 03:00 UTC | | 0 |

### 3.11 `raw_clicks` — 678 rows

**Description:** a click on a rendered ad. **Grain:** one row per click; at most one per impression.

| Column | Type | Meaning | Values / observations | Nulls |
|---|---|---|---|---|
| `click_id` | STRING | Primary key. `clk_` + the auction number | 678 distinct | 0 |
| `impression_id` | STRING | Foreign key (0 orphans) | | 0 |
| `auction_id`, `ad_unit_id`, `campaign_id` | STRING | Copies from the impression (0 mismatches) | | 0 |
| `click_ts` | TIMESTAMP | `impression_ts` + exponential delay (mean 20 s), **always UTC** | 2026-08-01 02:35:46 → 08-14 23:08:16; median lag 11 s, maximum 98 s | 0 |
| `dt` | DATE | `DATE(click_ts)` | | 0 |
| `loaded_at` | TIMESTAMP | `dt` + 1 day, 03:00 UTC | | 0 |

### 3.12 `raw_conversions` — 32 rows

**Description:** a post-click conversion reported by the advertiser. **Grain:** one row per conversion; at most one per click.

| Column | Type | Meaning | Values / observations | Nulls |
|---|---|---|---|---|
| `conversion_id` | STRING | Primary key. `cnv_` + the auction number | 32 distinct | 0 |
| `click_id` | STRING | Foreign key (0 orphans) | | 0 |
| `auction_id`, `campaign_id` | STRING | Copies from the click | | 0 |
| `conversion_ts` | TIMESTAMP | `click_ts` + exponential delay (mean 6 h) | lag from 73 s to 13.1 h; median 2.3 h | 0 |
| `conversion_value_usd` | FLOAT | Order value; log-normal, median 40 | p50 44.28, max 226.61 | 0 |
| `dt`, `loaded_at` | DATE, TIMESTAMP | As in the other event tables | | 0 |

### 3.13 `raw_dsp_reported_delivery` — 349 rows

**Description:** what each DSP says it delivered. Used to reconcile against the ad server. **Grain:** one row per campaign × `report_date` (349 distinct pairs).

| Column | Type | Meaning | Values / observations | Nulls |
|---|---|---|---|---|
| `report_date` | DATE | Generation day, which is the **request** date in UTC **[Code]** | 2026-08-01 … 08-14 | 0 |
| `dsp_id`, `campaign_id` | STRING | Foreign keys (0 mismatches; every row falls inside the campaign window) | | 0 |
| `reported_impressions` | INTEGER | The DSP counts **wins**, not rendered impressions, plus about 1% noise | total 797,821 (wins: 797,607) | 0 |
| `reported_spend` | FLOAT | Spend in **currency units**, not CPM: sum of clearing CPM ÷ 1000 × noise | 1,071.54 USD after FX | 0 |
| `currency` | STRING | Reporting currency | USD; **EUR in 63 rows, all `dsp_04`** — defect #5 | 0 |
| `dt`, `loaded_at` | DATE, TIMESTAMP | `dt = report_date` | | 0 |

---

## 4. Data generation rules

The rules come from the code **[Code]**. The observed values were measured in BigQuery **[BQ]**.

### 4.1 Volumes and date range

| Item | Rule | Observed |
|---|---|---|
| Scales | `dev`: 14 days × 72,000 requests/day; `full`: 60 days × 335,000/day | Only `dev` is loaded **[BQ]** |
| Start date | Fixed at 2026-08-01, for reproducibility | |
| Daily volume | Poisson(72,000 × weekend factor); Saturday and Sunday × 0.9 | Weekdays about 60.1–60.9k, weekends 54.2–54.7k (non-`pub_01` requests, per `dt`) |
| Total rows | | 4,376,505 (requests 980,226 · bids 2,643,250 · impressions 751,839 · clicks 678 · conversions 32 · DSP report 349 · dimensions 131) |

### 4.2 Time distribution

- **Hourly profile:** a fixed hourly profile in **UTC**, the same for every publisher (`HOURLY_TRAFFIC`). The night is quiet (about 0.9% per hour) and the peak is at 19–20 UTC (7.5% per hour). **[BQ]** confirms it matches the configuration.
- **Within an hour:** the millisecond is uniform.
- **Event offsets:**

| Event | Offset |
|---|---|
| Bid | +50–800 ms after the request |
| Impression | +100–1,500 ms after the request |
| Click | Exponential delay, mean 20 s, after the impression |
| Conversion | Exponential delay, mean 6 h, after the click |

### 4.3 Entities, traffic and prices

- **Ad units:** each publisher gets 8 of 10 realistic size × device formats. Floor = size factor × device factor × lognormal(0, 0.2), rounded to 0.05 and at least 0.10.
- **Traffic per ad unit:** a fixed Dirichlet(2.0) share, rescaled to the device mix of mobile 55%, desktop 35% and tablet 10%. Observed: 54.9% / 35.1% / 10.0%. **[BQ]**
- **Bid count:** Poisson per request, with mean 3.5 (desktop), 3.0 (tablet) or 2.5 (mobile).
  - Bidders are drawn from the campaigns live that day, weighted by daily budget.
  - A campaign bids at most once per auction.
  - Observed: bid density 2.69, a maximum of 13 bids, and 6.1% of requests with no bid.
- **Bid price (CPM):** lognormal with sigma 0.6. The median is the product of four factors:
  - Size: 300x250 → 1.3, 728x90 → 1.0, 970x250 → 2.6, 300x600 → 2.0, 320x50 → 0.5, 320x100 → 0.8.
  - Device: desktop 1.0, tablet 0.9, mobile 0.7.
  - Country: GB 1.2, DE 1.1, FR 1.0, IT 0.85, ES 0.8.
  - The campaign's `bid_multiplier`.
- **SSP:** a random label, weighted 50/30/20%. It does not affect price or win rate: the observed win rates are 30.24%, 30.31% and 30.26%. **[BQ]**
- **Auction:**
  - The winner is the highest bid at or above the floor.
  - The winner pays max(second eligible bid, floor) + 0.01, never more than its own bid.
  - Observed: clearing ÷ winning bid has a median of 0.68; 0 clearing prices below the floor; 0 wins below the floor. **[BQ]**

### 4.4 Funnel after the auction

- **Render:** 95% of wins render (80% for `cmp_024`). Observed render rate: 94.2%.
- **Viewability:** a random flag by device (desktop 62%, tablet 60%, mobile 55%).
- **CTR:** desktop 0.07%, tablet 0.09%, mobile 0.12%. The iPinYou source is cited in `docs/assumptions.md`.
- **Post-click CVR:** 4%; observed 32 ÷ 678 = 4.7%.
- **Conversion value:** lognormal with median 40 USD.
- **DSP report:** wins and spend per campaign × day, with normal(0, 1%) noise. `dsp_04` is converted to EUR.

### 4.5 Planted business patterns (generator properties, not market findings)

| Pattern | Rule | Observed **[BQ]** |
|---|---|---|
| `floor_sensitive_ad_unit` `au_017` + floor change on 2026-08-08 | Demand median = 1.25 × the original floor, sigma 0.15; the floor goes from 0.85 to 1.25 (× 1.5, rounded) | Fill 85.0% → 26.5%; RPM 0.866 → 0.337 |
| `overbidding_dsp` `dsp_03` | All its bids × 1.6 | Win rate 47.3% vs 24.1–30.5% for the others |
| `discrepancy_campaign` `cmp_024` | Render rate 80% | DSP vs ad server gap above 10% on 14 of 14 days; other campaigns: 0 days above 10% (an approximate check on raw dates) |

### 4.6 Reproducibility

- **Random streams:** every step uses `np.random.default_rng([seed, step, day_index])`. Step 1 is dimensions, 2 requests, 3 bids, 4 impressions, 5 clicks, 6 conversions, 7 DSP report, and 21–28 the defects. **[Code]**
- **Determinism:** two runs with the same seed gave identical checksums for all 254 files. **[Doc]** (Sprint 1 DoD)
- **Library versions:** numpy, pandas and pyarrow are pinned in `requirements.txt`. **[Code]** Changing the numpy version could change the random draws; this has not been tested. **[Hyp]**
- **Determinism helpers:**
  - CSVs are written with `\n` line endings.
  - Clean and raw folders are wiped before each run.
  - The patterns can be switched off with `--disable-pattern`.

---

## 5. Data quality audit

### 5.1 Catalogued defects — all confirmed

| # | Defect | Expected (catalog) | Observed **[BQ]** |
|---|---|---|---|
| 1 | Duplicate bids | 7,906 | 2,643,250 rows vs 2,635,344 distinct `bid_id`; distinct full rows = 2,635,344, so the duplicates are exact copies |
| 2 | Late impressions | 7,517 | 7,517 rows with `dt > DATE(impression_ts)` (3,721 at +1 day, 3,796 at +2 days) |
| 3 | Null `device_type` | 19,605 | 19,605; all recoverable from `raw_ad_units` (0 left unrecoverable) |
| 4 | Local-time publisher | 278,226 | 157,185 requests + 121,041 non-orphan `pub_01` impressions = 278,226. First bid before the request: 147,445 auctions, all `pub_01`, at −7,199 s |
| 5 | EUR-reporting DSP | 63 | 63 EUR rows, all `dsp_04`; 0 without an FX match |
| 6 | Clearing above the winning bid | 374 | 374, after dedup + the `ssp_03` × 1000 fix + coalescing the drifted column |
| 7 | Orphan impressions | 751 | 751; all have a null `bid_id`; 126 of them belong to `pub_01` |
| 8 | Schema drift | 53,814 | `clearing_price` set only on `dt = 2026-08-10` (53,814 rows); never both columns set, never both null |
| 9 | Price per impression | 527,759 | `ssp_03` median 0.00104 vs 1.04 for the others |

### 5.2 New findings (not in the catalog)

| # | Finding | Evidence | Impact |
|---|---|---|---|
| N1 | **`pub_01` clicks appear about 2 h before their impression.** Clicks are written in UTC, but `pub_01` impressions are shifted | 111 clicks, minimum lag −7,199 s **[BQ]** | Any "click after impression" test or click-lag metric fails until `impression_ts` is corrected. The catalog lists #4 only for requests and impressions |
| N2 | `raw_ad_units.floor_cpm_usd` is not historised | `au_017`: 37,419 requests at 1.25 vs 0.85 in the dimension **[BQ]** | Floor analysis must use `raw_ad_requests.floor_cpm_usd` |
| N3 | `dt` is not a reliable event date in requests either | `dt = DATE(request_ts)` including `pub_01`'s shift; 11,870 `pub_01` rows a day ahead; 853 rows on 2026-08-15 **[BQ]** | Already covered by spec 001; worth adding to the catalog |
| N4 | The 278,226 in the catalog adds up two tables | See #4 above | Clarify in the catalog |
| N5 | Four advertisers have no campaigns | `adv_04`, `adv_10`, `adv_13`, `adv_14` **[BQ]** | A `relationships` test from advertisers to campaigns would flag them. Not a defect |

### 5.3 Uniqueness and nulls

- **Primary keys:** after removing the bid duplicates, every logical key is unique. **[BQ]**
  - Requests: 980,226.
  - Impressions: 751,839.
  - Clicks: 678.
  - Conversions: 32.
  - DSP report (campaign × day): 349.
  - Dimension rows: all checked in a full dump.
- **Nulls:** the only nulls in all 13 tables are listed below. **[BQ]**
  - `raw_ad_requests.device_type`: 19,605.
  - `raw_impressions.bid_id`: 751.
  - `raw_impressions.clearing_price_cpm`: 53,814, and `clearing_price`: 698,025 (structural, from the drift).
- **Timestamp collisions:** 106 cases of two requests from the same publisher in the same millisecond. They are harmless, because the key is `auction_id`. **[BQ]**

### 5.4 Referential integrity and cardinality — verified **[BQ]**

| Relationship | Type | Result |
|---|---|---|
| publisher → ad units | 1:N (exactly 8) | 0 orphans |
| ad unit → requests | 1:N | 0 orphan `ad_unit_id` / `publisher_id`; unit attributes match the requests |
| request → bids | 1:0..N (max 13) | 0 bids without a request |
| request → winning bid | 1:0..1 | 0 auctions with more than one winner; 797,607 won auctions |
| winning bid → impression | 1:0..1 | 0 impressions on non-`won` bids; 0 attribute mismatches |
| request → impression | 1:0..1 | 0 auctions with 2+ impressions; **751 orphan impressions** |
| impression → click | 1:0..1 | 0 orphan clicks |
| click → conversion | 1:0..1 | 0 orphan conversions |
| advertiser → campaigns | 1:N | 0 orphans (4 advertisers unused) |
| DSP → campaigns | 1:N (exactly 5) | Matches the DSP on bids and on the report |
| campaign → DSP report rows | 1:N (1 per active day) | 0 unknown campaigns; 0 rows outside the campaign window |
| DSP report → FX | N:1 on (`report_date`, `currency`) | 0 unmatched |
| campaign ↔ ad unit, DSP ↔ SSP | N:M through bids | Random pairing, with no supply-path configuration **[Code]** |

### 5.5 Time inconsistencies

| Issue | Count | Source |
|---|---|---|
| `pub_01` request and impression timestamps in local time | 278,226 rows | #4 |
| First bid earlier than the request | 147,445 auctions (all `pub_01`) | #4 |
| Click earlier than its impression | 111 (all `pub_01`) | N1 |
| Impression partition later than the event date | 7,517 | #2 |
| Request `dt` a day ahead | 11,870 (`pub_01`) | N3 |
| Bid and impression lags outside 50–800 / 100–1,500 ms (excluding `pub_01`) | 0 | — |

### 5.6 Unrealistic distributions (generator simplifications)

| Simplification | Evidence | Why it matters |
|---|---|---|
| One UTC hourly curve for every publisher, regardless of time zone | Code + **[BQ]** profile | Real traffic follows local time; "time of day" results are artefacts |
| `country` = publisher country | 1:1 **[BQ]** | No geographic analysis within a publisher |
| SSP has no behavioural effect | Identical win rates and prices **[BQ]** | SSP comparisons will show nothing |
| Stationary prices: no intraday, weekday or campaign-pacing dynamics | Code | eCPM by hour or weekday is flat |
| Budgets do not cap spend; no pacing; no frequency capping | Code; `docs/assumptions.md` | Budget and pacing KPIs are meaningless |
| Viewability and CTR are independent coin flips (CTR does not depend on viewability, size or campaign) | Code | No creative or viewability-driven CTR analysis |
| 32 conversions in total | **[BQ]**: 10 campaigns with 0, a maximum of 4 per campaign | CVR and CPA cannot be read by campaign × day; even per-period results are noisy |
| No bid requests or no-bids per DSP (only bid responses) | Schema | DSP bid rate per bid request cannot be computed |
| Requests are independent, with no page context | 8% of publisher-seconds have 2+ units **[BQ]** | No page views, sessions or ad density per page |

---

## 6. Current capabilities and limitations

### 6.1 Analyses supported today (verified metrics, raw data with the staging fixes applied in the query **[BQ]**)

| Slice | Requests | Bid rate | Auction fill | Fill rate | Viewability | CTR | Revenue USD | eCPM | RPM |
|---|---|---|---|---|---|---|---|---|---|
| All | 980,226 | 93.9% | 81.4% | 76.6% | 58.2% | 0.090% | 1,009.24 | 1.344 | 1.030 |
| desktop | 344,011 | 97.0% | 88.5% | 83.3% | 62.1% | 0.071% | 584.70 | 2.040 | 1.700 |
| mobile | 538,338 | 91.8% | 76.6% | 72.1% | 55.0% | 0.105% | 313.84 | 0.809 | 0.583 |
| tablet | 97,877 | 95.0% | 82.9% | 78.0% | 60.0% | 0.086% | 110.70 | 1.450 | 1.131 |
| pub_01 (ES) | 157,185 | 93.8% | 81.8% | 77.0% | 57.9% | 0.092% | 157.18 | 1.299 | 1.000 |
| pub_02 (DE) | 133,540 | 95.0% | 88.5% | 83.4% | 59.6% | 0.079% | 180.38 | 1.620 | 1.351 |
| pub_03 (FR) | 179,543 | 93.9% | 72.3% | 68.1% | 58.4% | 0.093% | 206.06 | 1.686 | 1.148 |
| pub_04 (IT) | 199,030 | 94.6% | 82.0% | 77.2% | 59.0% | 0.086% | 185.01 | 1.204 | 0.930 |
| pub_05 (GB) | 310,928 | 93.2% | 83.0% | 78.1% | 57.2% | 0.096% | 280.61 | 1.156 | 0.902 |

How these figures were computed:
- **Device:** filled from the ad unit where it was null.
- **Clearing price:** capped at the winning bid.
- **Orphan impressions:** excluded.

| Analysis | Supported? | Notes |
|---|---|---|
| Auction funnel (request → bid → win → render → view → click → conversion) | Yes | Conversion step only at period level |
| Bid density, bid rate, win rate (per bid and per DSP) | Yes | 30.3% of bids win; `dsp_03` 47.3% |
| Fill rate, render rate | Yes | Render 94.2% |
| CTR | Yes, with caution | 678 clicks: fine overall, thin per campaign × day |
| Revenue, eCPM, RPM | Yes | After the defect fixes |
| Yield and floor optimisation | Yes, limited | One natural pre/post experiment (`au_017`); floors are otherwise static |
| By publisher, ad unit, device, size | Yes | Country = publisher |
| By DSP, campaign, advertiser | Yes | Advertiser and industry through campaigns |
| By SSP | Technically yes | Shows no differences by construction |
| DSP vs ad server reconciliation, FX | Yes | `cmp_024` story |
| Data quality and observability practice | Yes | 9 + 5 issues with exact counts |
| Time of day, weekday | Yes, with caution | One UTC curve for all; weekend effect × 0.9 |

### 6.2 Analyses not possible (no data)

- **User level:** reach, frequency, retention, cohorts, LTV, identity.
- **Sessions and pages:** sessions, page views, navigation and search funnels, ad load per page.
- **Randomised experiments:** no assignment or exposure tables exist. The floor A/B test in the brief (Sprint 4) is not generated yet; `au_017` is pre/post, not randomised.
- **Conversion depth:** post-view or multi-touch attribution, and statistically meaningful CVR or CPA by campaign.
- **Geography:** below publisher country.
- **Context:** browser, OS, app vs web, consent, ad position or viewport, creative, deal or PMP, header-bidding timeouts, invalid traffic.
- **Budgets:** pacing and budget delivery.
- **History:** seasonality longer than 2 weeks.

---

## 7. Code and documentation

### 7.1 Inventory

| File | Role | Reusable for the extension? |
|---|---|---|
| `generator/config.py` | All parameters (scales, rates, patterns, defects) | **Pattern** yes: one config module per universe |
| `generator/dimensions.py` | Builds and validates the 7 dimension tables (PK and FK assertions) | `validate()` pattern yes |
| `generator/auction.py` | Daily simulation; `rng_for`, `make_ids`, second-price auction | **Yes**: the auction engine (`simulate_bids` → `resolve_auctions` → impressions/clicks) could price ad slots generated by the product world |
| `generator/defects.py` | One function per defect, own random stream, row counts | **Pattern** yes, for product-analytics anomalies |
| `generator/storage.py` | Daily Parquet partitions; `dt`/`loaded_at`; partition override for late rows | **Yes**, as is (needs a new `EVENT_COLUMN` map) |
| `generator/generate.py` | CLI entry point; writes clean, raw and manifest | Pattern yes |
| `scripts/load_raw.py` | `bq load` per partition; `--replace` on the first file; `ALLOW_FIELD_ADDITION` | Yes, but `DATASET` and `RAW_TABLES` are hard-coded |
| `scripts/check_counts.py` | BigQuery vs manifest row counts, with a dry run and a 1 GB cap | Yes; dataset hard-coded |
| `scripts/check_auction.py`, `check_patterns.py`, `check_defects.py` | Local (pandas) checks of rates, patterns and defects | Pattern yes |
| `docs/assumptions.md`, `docs/defect_catalog.md` | Parameter sources; defect catalog | Template for the extension's docs |
| `docs/sprint_2_plan.md`, `specs/001…` | Sprint 2 (staging) in progress; both untracked in git | — |

### 7.2 How to reproduce

PowerShell, from the repo root:

```powershell
.\.venv\Scripts\Activate.ps1                      # Python 3.13
python -m pip install -r requirements.txt         # dbt-core 1.12.6, dbt-bigquery 1.12.1, numpy 2.5.4, pandas 3.0.6, pyarrow 26.0.0
python generator/generate.py --scale dev --seed 42   # writes data/dev/{dimensions,clean,raw}, manifest.json (~20 s)
python scripts/load_raw.py                        # bq load into raw_adtech (needs the Google Cloud SDK; free)
python scripts/check_counts.py                    # BigQuery counts vs manifest
```
**[Code] [Doc]**

### 7.3 Known limitations of the code and documentation

- **No dbt project yet:** there is no `dbt_project.yml`, because Sprint 2 S2.1 has not started. **[Code]** (git ls-files)
- **Missing docs:** `README.md` is a one-line placeholder, and `docs/metrics.md` (required by the brief) does not exist. **[Code]**
- **Empty spec:** `specs/002-int-ad-requests-clean/spec.md` is empty. **[Code]**
- **Hard-coded loaders:** `load_raw.py` and `check_counts.py` hard-code `raw_adtech`, so they need a parameter before they can load a second dataset. **[Code]**
- **No generator tests:** the generator has no unit tests; correctness rests on the `check_*` scripts and the manifest. **[Code]**
- **Inferred dimension types:** `csv_schema()` infers types from pandas dtypes, and only columns named `*_date` become DATE. **[Code]**
- **Bash vs PowerShell:** `bq` only works from PowerShell on this machine. **[Doc]** (CLAUDE.md)

---

## 8. Product Analytics extension (`raw_product_analytics`)

### 8.1 What can be reused, and what was verified

| Identifier | Verified property **[BQ]** | Use in the product world |
|---|---|---|
| `auction_id` | Unique; exactly one per request; contiguous sequence per day; ordered by `request_ts` (excluding `pub_01`) | Key to attach an **ad slot / ad view** event to an auction. Works for either option below |
| `ad_unit_id` | Fixed size and device per unit; 1–4 units per publisher × device (layout below) | Page template ↔ ad slots. A user's device must match the unit's device |
| `publisher_id` | 5 publishers, each with one country, vertical and time zone | The "product" must be one publisher, or a new one (decision D2) |
| Timestamps | Millisecond precision; UTC except `pub_01` (+2 h, CEST all period) | Product events must be UTC; join to ads on *corrected* time |
| `campaign_id`, `click_id` | Click IDs derived from the auction | A product `ad_clicked` event could carry `click_id` |
| User, device, session, page IDs | **Do not exist** in any of the 13 tables | Must be created |

**Current ad layout per publisher × device** (the basis for page templates) **[BQ]**:

| Publisher | Desktop | Mobile | Tablet |
|---|---|---|---|
| pub_01 | 728x90, 970x250, 300x600 | 300x250, 320x50, 320x100 | 300x250, 300x600 |
| pub_02 | 300x250, 728x90, 970x250, 300x600 | 300x250, 320x50 | 300x250, 728x90 |
| pub_03 | 728x90, 970x250, 300x600 | 300x250 (`au_017`), 320x100 | 300x250, 728x90, 300x600 |
| pub_04 | 300x250, 728x90, 970x250 | 300x250, 320x50 | 300x250, 728x90, 300x600 |
| pub_05 | 300x250, 728x90, 970x250, 300x600 | 300x250, 320x50, 320x100 | 300x600 |

### 8.2 How to link the two worlds — decision required

Today's requests are independent draws with no page context: 92% of publisher-seconds hold a single ad unit, with 1.12 requests per publisher-second on average. **[BQ]** So page views cannot be *recovered* from `raw_adtech`; they have to be synthesised. There are two coherent ways to do it.

| | **Option 1 — Attach to existing auctions** | **Option 2 — Product-first, reusing the auction engine** |
|---|---|---|
| How | A new generator reads the existing requests of one publisher and builds users, sessions and page views around them (`page_view_ts` just before `request_ts`; one page view per auction or per small time window) | A new generator creates users → sessions → page views → ad slots, then prices each slot with the existing auction code (`auction.py`) to produce new auctions with their own `auction_id` |
| `raw_adtech` | Untouched; every ad event joins to a real `auction_id` | Untouched now. The new auctions live in the new dataset (or, later and with your approval, are appended as a new publisher) |
| Product change → ad revenue | **Observational only**: the auctions are fixed, so a product treatment cannot change bids, fill or eCPM | **Causal**: more or fewer page views, slots or viewability change auctions and revenue |
| Realism of the page layout | Low: most page views hold one ad request | High: page templates request their full layout at once |
| Effort | Smaller | Larger (the engine is reused, but the orchestration is new) |
| Fit with the goal ("how product changes affect conversion and ad revenue") | Partial | Full |

**[Hyp]** My recommendation is Option 2, because the goal you stated needs a causal link, and Option 1 cannot provide one. The choice is yours (D1).

### 8.3 Proposed tables

All proposed tables are new and live in `raw_product_analytics`. **[Hyp]**

| Table | Grain | Key columns | Notes |
|---|---|---|---|
| `raw_users` | One row per registered user | `user_id`, `signup_ts`, `country`, `acquisition_channel`, `user_type` (buyer/seller/both), `is_premium` | Slowly changing attributes as a snapshot |
| `raw_devices` | One row per device / anonymous ID | `anonymous_id`, `device_type`, `os`, `browser`, `platform` (web/ios/android), `first_seen_ts` | Enables identity stitching practice |
| `raw_listings` | One row per listing (marketplace item) | `listing_id`, `seller_user_id`, `category`, `price_eur`, `created_ts`, `status` | Needed for favourites and seller contacts |
| `raw_events` | One row per tracked event | `event_id`, `event_name`, `event_ts` (client), `received_at` (server), `anonymous_id`, `user_id` (null before login), `session_id`, `page_view_id`, `publisher_id`, `page_type`, `platform`, `app_version`, `properties` (JSON), `dt`, `loaded_at` | One wide event stream, like Segment, GA4 or Snowplow; staging parses the JSON |
| `raw_experiments` | One row per experiment × variant | `experiment_id`, `variant`, `allocation`, `start_ts`, `end_ts`, `unit` (user), `hypothesis` | Experiment registry |
| `raw_experiment_assignments` | One row per user × experiment (server log) | `experiment_id`, `user_id`/`anonymous_id`, `variant`, `assigned_ts` | Exposure is a separate event (`experiment_exposure`), so assigned-but-not-exposed and SRM can be practised |
| `raw_ad_slot_events` *(Option 2)* or event names inside `raw_events` | One row per ad slot rendered or viewed | `page_view_id`, `slot_position`, `ad_unit_id`, `auction_id`, `is_viewable` | The bridge to auctions |

Sessions are **not** a raw table. The client sends `session_id` (like `ga_session_id`), and dbt rebuilds sessions with a 30-minute inactivity rule, so the two definitions can be compared. **[Hyp]**

### 8.4 Tracking plan (events and properties) **[Hyp]**

**Common properties on every event:**
- Identity and timing: `event_id`, `event_name`, `event_ts`, `received_at`, `anonymous_id`, `user_id`, `session_id`.
- Context: `page_view_id`, `page_type`, `platform`, `os`, `app_version`, `device_type`, `country`.
- Ads: `consent_ads` (bool).
- Experiments: `experiments` (active variants).

| Event | When | Specific properties |
|---|---|---|
| `session_start` | First event of a session | `traffic_source`, `utm_source/medium/campaign`, `landing_page_type` |
| `page_view` | Each page or screen | `page_type` (home, search_results, listing_detail, favourites, chat, profile), `referrer_page_type` |
| `search_performed` | Search submitted | `search_id`, `query_category`, `filters_count`, `sort`, `results_count` |
| `search_result_clicked` | Result opened | `search_id`, `listing_id`, `position` |
| `listing_viewed` | Listing detail shown | `listing_id`, `category`, `price_eur`, `seller_user_id` |
| `favorite_added` / `favorite_removed` | Heart toggled | `listing_id`, `source_page_type` |
| `contact_seller` | Message or call to a seller (primary conversion) | `listing_id`, `channel` (chat/phone), `is_first_contact` |
| `signup_completed`, `login` | Account events | `method` |
| `listing_published` | Seller publishes an item (supply conversion) | `listing_id`, `category`, `is_promoted` |
| `purchase_promotion` | Seller pays to promote (transactional revenue) | `listing_id`, `product`, `price_eur` |
| `ad_slot_rendered` | Ad slot filled on a page | `ad_unit_id`, `slot_position`, `auction_id` |
| `ad_viewable` | Slot meets viewability | `auction_id`, `time_in_view_ms` |
| `ad_clicked` | Click on an ad | `auction_id`, `click_id`, `campaign_id` |
| `experiment_exposure` | User sees the tested surface | `experiment_id`, `variant` |
| `scroll_depth`, `app_open`, `notification_opened` | Engagement | `depth_pct`, `notification_type` |

### 8.5 Volume and period **[Hyp]**

**Period:**
- 14 days (today's window) is too short for D30 retention or a two-week experiment with a pre-period.
- Proposal: **60 days** for the product world.
- In Option 2, the product's auctions follow the same 60 days. Under Option 1, `raw_adtech` only covers 14 days, so the overlap would be 14 days (another reason for Option 2).

**Volume** (`dev`, 60 days; about 6M rows, about 1 GB logical, inside the free tier):

| Table | Rows (order of magnitude) |
|---|---|
| users | 50k |
| devices | 65k |
| listings | 40k |
| events | ~4.5M (≈ 1.25M page views, 400k searches, 600k ad-slot events, 60k favourites, 25k contacts, 5k transactions, plus engagement and exposures) |
| experiment assignments | 100k (2 experiments) |

**Behaviour shapes:**
- Heavy-tailed activity (most users visit once; a core returns weekly).
- Local-time daily curves per country.
- Weekly seasonality.
- Signup cohorts spread over the period.

### 8.6 Realistic A/B experiments **[Hyp]**

- **Randomisation:** at user level, deterministic: `hash(experiment_id, user_id)` → variant, 50/50, with a fixed seed.
- **Exposure:** logged only when the user reaches the tested surface. Analysis uses intention-to-treat on assigned users, plus an exposed-only view.
- **Treatment effects:** multiplicative lifts on specific behaviour probabilities, plus:
  - Heterogeneity by device.
  - A novelty effect that decays over the first days.
  - A pre-period, so CUPED can be practised.
- **Suggested experiments:**
  - **Exp 1 — Denser ad layout on search results** (one extra slot). Expected: ad RPM up, contact rate slightly down (a revenue vs engagement trade-off with guardrails). Only Option 2 makes the RPM change causal.
  - **Exp 2 — New search ranking.** Expected: search-to-contact conversion up, with no ad effect (a clean product test).
- **Planted pitfall:** one experiment with a small SRM caused by a logging bug (for example, exposure events dropped for one variant on one app version). The SRM check should catch it.

### 8.7 Controlled anomalies for data-quality practice **[Hyp]**

Inject them like `defects.py`: a final, separate step with its own stream and counts in the manifest.

| Anomaly | Where | Detects / practises |
|---|---|---|
| Duplicate events (client retries, same `event_id`) | `raw_events` | Deduplication, `unique` tests |
| Late events (`received_at` 1–3 days after `event_ts`) | `raw_events` | Lookback windows; event date vs load date |
| Client clock skew (`event_ts` in the future or far past) | `raw_events` | Timestamp sanity tests |
| Bot sessions (hundreds of page views per minute) | `raw_events` | Bot filtering rules |
| Logged-in events missing `user_id` | `raw_events` | Identity stitching through `anonymous_id` |
| Tracking-plan violation: unknown `event_name` casing, or a property renamed in one app version (JSON drift) | `raw_events` | `accepted_values`, JSON schema checks |
| PII in the free-text search query (emails) | `raw_events.properties` | Governance and masking in staging |
| Exposure before assignment; SRM in one experiment | experiments | Experiment validity checks |
| Session ID reset at midnight | `raw_events` | Sessionisation vs client sessions |

### 8.8 dbt models to build later **[Hyp]**

- **Staging:**
  - `stg_pa__events` (JSON parsed, deduplicated, UTC).
  - `stg_pa__users`, `stg_pa__devices`, `stg_pa__listings`.
  - `stg_pa__experiments`, `stg_pa__experiment_assignments`.
- **Intermediate:**
  - `int_identity_map` (anonymous_id → user_id).
  - `int_sessions` (30-minute rule).
  - `int_page_views`, `int_search_funnel`.
  - `int_experiment_exposures` (first exposure per user).
  - `int_ad_slot_auctions` (ad-slot events joined to `int_auctions` from the AdTech side).
- **Marts:**
  - `mart_product_funnel_daily` (visit → search → listing view → contact).
  - `mart_user_engagement_daily` (DAU/WAU/MAU, stickiness).
  - `mart_retention_cohorts`, `mart_search_performance`.
  - `mart_experiment_results` (sample size, lift, CI, p-value, SRM, guardrails).
  - `mart_user_monetisation` (ad revenue per user and session, plus transactional revenue).
  - `mart_ad_load_vs_engagement`.

---

## 9. Recommendations and decisions for the next phase

### 9.1 Decisions required before designing the generator

| # | Decision | Options | My recommendation **[Hyp]** |
|---|---|---|---|
| D1 | How the product world links to ads | Option 1 (attach to existing auctions) or Option 2 (product-first, reusing the auction engine) | Option 2 |
| D2 | Which publisher is the product | A new `pub_06` (classifieds marketplace), or reinterpret an existing one (all five are news or content sites) | A new `pub_06`, because the requested events are marketplace events |
| D3 | Period and scale | Keep 14 days, or 60 days for the product world | 60 days |
| D4 | Where the new auctions live (Option 2 only) | Inside `raw_product_analytics`, or appended later to `raw_adtech` as `pub_06` | Inside `raw_product_analytics` for now, so `raw_adtech` stays untouched |
| D5 | Priority against the current plan | Finish Sprints 2–3 (staging, marts) first, or start the extension now | Finish Sprint 2 first: its staging patterns and the `int_auctions` model are what the bridge model will join to |

### 9.2 Next steps once the decisions are made

1. **Write the extension's brief and plan:** `docs/product_analytics_assumptions.md`, the tracking plan as YAML, and an anomaly catalog in the same format as `docs/defect_catalog.md`.
2. **Parameterise the shared scripts:** add a dataset parameter to `load_raw.py` and `check_counts.py`.
3. **Add a validation script** to the new generator, mirroring `check_patterns.py`: experiment lifts, SRM and anomaly counts.
4. **Update the catalog:** add N1–N5 from section 5.2 to `docs/defect_catalog.md`, especially N1, because it affects any click-timing test.
