# Defect catalog

The generator writes a **clean universe** (`data/<scale>/clean`, ground truth) and then, as a final separate step (`generator/defects.py`), copies it into `data/<scale>/raw` with the defects below. Only `raw/` is loaded into BigQuery (`raw_adtech`).

- Exact rows affected per run are in `manifest.json` → `defects`.
- `python scripts/check_defects.py` finds every defect in `raw/` without reading the manifest and checks that the counts match.
- Volumes below: `dev` scale, seed 42.
- Detection tests and fixes are the plan for Sprint 2 (staging). Severity follows the brief: `error` for integrity, `warn` for business anomalies.

## Defects

| # | Defect | Where it is injected | Volume | How it is detected | How it is fixed in staging |
|---|---|---|---|---|---|
| 1 | **Duplicate bids** | `raw_bids`: exact copies of ~0.3% of rows (same `bid_id`) | 7,906 rows | `unique(bid_id)` on the source (`warn`) and on `stg_bids` (`error`) | `stg_bids`: keep one row per `bid_id` (`ROW_NUMBER()` in a second CTE, filter = 1) |
| 2 | **Late impressions** | `raw_impressions`: ~1% of rows land in a partition (`dt`) 1–2 days after their `impression_ts` date | 7,517 rows | Singular test: rows where `dt > DATE(impression_ts)` (`warn`, monitoring) | Never use `dt` as the event date: use `DATE(impression_ts)`. Incremental models reprocess a 3-day lookback window so late rows are picked up |
| 3 | **Null `device_type`** | `raw_ad_requests.device_type`: ~2% of rows | 19,605 rows | `not_null` on the source (`warn`) and on `stg_ad_requests` (`error`) | `COALESCE(device_type, ad_units.device_type)`: the ad unit dimension knows the device |
| 4 | **Publisher in local time** | `pub_01` (Europe/Madrid): `request_ts` in `raw_ad_requests` and `impression_ts` in `raw_impressions` hold local time labelled as UTC (+2 h in August) | 278,226 rows | Singular test: first `bid_ts` of an auction earlier than its `request_ts` (bids are always UTC). For `pub_01` the median gap is -2 h, for the others ~0 (`error` on staging) | Convert with the publisher's time zone from the dimension: `TIMESTAMP(DATETIME(ts), timezone)` for publishers flagged as sending local time (small seed with that flag, DST-safe) |
| 5 | **DSP reporting in EUR** | `raw_dsp_reported_delivery`: `dsp_04` rows have `reported_spend` in EUR and `currency = 'EUR'` | 63 rows | `accepted_values(currency, ['USD','EUR'])` on the source; `accepted_values(['USD'])` on staging after conversion (`error`) | Join the FX table on (`report_date`, `currency`) and multiply by `usd_per_unit` |
| 6 | **`clearing_price > winning_bid`** | `raw_impressions.clearing_price_cpm`: ~0.05% of rows set to 1.05–1.5x the winning bid | 374 rows | Singular test `clearing_price_cpm <= winning bid` (join on `bid_id`), **only valid after fixes 1, 8 and 9** (`error`) | Keep the row, flag it (`has_invalid_clearing_price`) and cap the clearing price at the winning bid for revenue (conservative). Proposal, to confirm in Sprint 2 |
| 7 | **Orphan impressions** | `raw_impressions`: ~0.1% extra rows whose `auction_id` has no ad request (`bid_id` null) | 751 rows | `relationships(auction_id → stg_ad_requests)` (`error`); singular test "orphans = 0 after staging" | `stg_impressions` keeps only impressions whose `auction_id` exists in `raw_ad_requests` |
| 8 | **Schema drift** | `raw_impressions`, partition `dt = 2026-08-10`: column `clearing_price_cpm` renamed to `clearing_price` | 53,814 rows | `not_null(clearing_price_cpm)` on the source fails for that day (`warn`); the load adds `clearing_price` as a new nullable column | `COALESCE(clearing_price_cpm, clearing_price) AS clearing_price_cpm` |
| 9 | **Price per impression instead of CPM** | `raw_bids.bid_price_cpm`: every bid from `ssp_03` divided by 1,000 | 527,759 rows | Range test per SSP: `bid_price_cpm` between 0.01 and 100 (`warn` on source, `error` on staging). `ssp_03` median is 0.001 vs ~1.0 for the others | Multiply by 1,000 for sources whose price unit is "per impression" (small seed `ssp_id → price_unit`) |

## Interactions

- **#6 depends on #1, #8 and #9.** Before deduplicating bids, converting `ssp_03` to CPM and coalescing the renamed column, the rule "clearing ≤ winning bid" fails for hundreds of thousands of rows (every `ssp_03` win). The 374 real cases only appear after the other fixes.
- **#7 and #4 overlap.** 126 orphan impressions are copies of `pub_01` impressions; they count as orphans, not as local-time rows. They are removed by fix #7 anyway.
- **#7 and #2 overlap.** A few orphans also arrive late. Each row is counted under one defect only.

## Fix order in staging

Fixes run in this order. Each step needs the ones before it.

| Step | Model | Fix | Why here |
|---|---|---|---|
| 1 | `stg_bids` | Deduplicate on `bid_id` (#1) | Everything that joins on `bid_id` needs it to be unique |
| 2 | `stg_bids` | Price per impression → CPM for `ssp_03` (#9) | Prices must share one unit before comparing them |
| 3 | `stg_ad_requests` | Local time → UTC for `pub_01` (#4); fill null `device_type` from the ad unit (#3) | Requests are the base of the funnel; timestamps and device drive every daily metric |
| 4 | `stg_impressions` | Coalesce the renamed column (#8) | The clearing price must exist on every row before any check uses it |
| 5 | `stg_impressions` | Local time → UTC for `pub_01` (#4) | Same rule as requests, so impressions and requests stay aligned |
| 6 | `stg_impressions` | Remove orphans (#7) | Needs clean auction IDs from `stg_ad_requests` |
| 7 | `stg_impressions` | Event date = `DATE(impression_ts)`, not `dt` (#2) | Needs the UTC-corrected timestamp from step 5 |
| 8 | `stg_impressions` (join to `stg_bids`) | Flag and cap clearing > winning bid (#6) | Only meaningful after steps 1, 2 and 4 |
| 9 | `stg_dsp_reported_delivery` | EUR → USD with the FX table (#5) | Independent of the others; must run before the discrepancy mart |
