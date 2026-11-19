# Spec 001: stg_ad_requests

**Status:** approved; amended 2026-11-19 (REQ-19 to REQ-21: the first-bid test moves to `int_ad_requests_clean`)
**Source:** `source('raw_adtech', 'raw_ad_requests')`
**Grain:** one row per `auction_id`
**Author of the SQL:** Claude Code.
**Reviewer:** Sergi, who must explain each line (and state the grain) before the model is committed.

## Decisions taken
- `stg_ad_requests` is a view that only renames and casts: no joins, no business logic.
- `request_ts` is renamed to `request_ts_raw`, with its value unchanged. `dt` keeps its name.
- `device_type` keeps its nulls.
- `int_ad_requests_clean` enters Sprint 2 and owns the UTC conversion, the `device_type` fill and the event date.
- `floor_cpm_usd` is FLOAT64, the same type as `bid_price_cpm` in `raw_bids`.

## Out of scope
- UTC conversion (defect #4), `device_type` fill (defect #3) and event date: all in `int_ad_requests_clean`.
- The specification of `int_ad_requests_clean`.

## Dependencies
- S2.2 declares `raw_ad_requests`, `raw_ad_units`, `raw_publishers` and `raw_bids` as sources.

## Requirements

### Model
- **REQ-01:** The `stg_ad_requests` model shall be materialized as a view in the staging layer.
- **REQ-02:** The model shall read only from `source('raw_adtech', 'raw_ad_requests')`.
- **REQ-03:** The model shall not join to any other relation.
- **REQ-04:** The model shall return exactly one row for each source row, without filtering, deduplicating or aggregating.
- **REQ-05:** The model shall list its columns explicitly and shall not use `SELECT *`.
- **REQ-06:** The model shall cast every column to the type in the column contract.
- **REQ-07:** The model shall not add derived or flag columns.

### Value preservation
- **REQ-08:** The model shall expose the source `request_ts` value unchanged, as `request_ts_raw`, for every publisher.
- **REQ-09:** If `device_type` is null in the source, then the model shall keep it null.
- **REQ-10:** The model shall expose `dt` and `loaded_at` with their source names and values.
- **REQ-11:** The model shall expose `floor_cpm_usd` as the floor applied to each request, including changes over time for `au_017`.

### Tests
- **REQ-12:** When `dbt test` runs on the model, a `unique` test on `auction_id` shall fail with severity `error` if any value repeats.
- **REQ-13:** When `dbt test` runs on the model, `not_null` tests with severity `error` shall run on `auction_id`, `request_ts_raw`, `publisher_id`, `ad_unit_id`, `ad_size`, `country`, `floor_cpm_usd`, `dt` and `loaded_at`.
- **REQ-14:** If `device_type` contains more than 0 and at most 29,400 nulls, then a `not_null` test shall report them with severity `warn`.
- **REQ-15:** If `device_type` contains more than 29,400 nulls, then the same test shall fail with severity `error`.
- **REQ-16:** If a non-null `device_type` is not `desktop`, `mobile` or `tablet`, then an `accepted_values` test shall fail with severity `error`.
- **REQ-17:** If an `ad_unit_id` does not exist in `source('raw_adtech', 'raw_ad_units')`, then a `relationships` test in the staging YAML shall fail with severity `error`.
- **REQ-18:** If a `publisher_id` does not exist in `source('raw_adtech', 'raw_publishers')`, then a `relationships` test in the staging YAML shall fail with severity `error`.
- **REQ-19 (amended 2026-11-19):** `stg_ad_requests` shall not carry the first-bid test. The quality requirement is kept, unchanged in meaning and severity, and **lives only in `int_ad_requests_clean`**: if the first `bid_ts` of an `auction_id` is earlier than its corrected (UTC) request timestamp, a test on `int_ad_requests_clean` shall report that auction with severity `warn`.
  [was: "If the first `bid_ts` of an `auction_id` is earlier than its `request_ts_raw`, then a test in staging shall report that auction with severity `warn`."]
- **REQ-20 (amended 2026-11-19):** The test in REQ-19 shall read the corrected request timestamp from `ref('int_ad_requests_clean')` (column defined in spec 002) and bids from `source('raw_adtech', 'raw_bids')`.
  [was: "The test in REQ-19 shall read `request_ts_raw` from `ref('stg_ad_requests')` and bids from `source('raw_adtech', 'raw_bids')`."]
- **REQ-21 (amended 2026-11-19, wording kept):** The test in REQ-19 shall not filter by `dt`.
  [was: identical text; it now applies to the test on `int_ad_requests_clean`.]

**Why the test belongs in `int_ad_requests_clean`, not in staging** (technical rationale for future reviewers):
- **The source is mislabelled.** `pub_01` stores `request_ts` in local time (Europe/Madrid) but labels it UTC (defect #4). In August (CEST) the offset is +2 h (7,200 s).
- **Bids are always UTC.** They arrive 50–800 ms after the request **[Code]**.
- **So the raw comparison is meaningless for `pub_01`.** Every `pub_01` auction with bids shows the first bid about 2 h before its request: measured −7,199 s, i.e. −2 h plus the bid lag, truncated to seconds, on 147,445 auctions **[BQ]**.
- **Why this matters:** in staging the test would always fire on known, uncorrected data, so it measures the defect, not the quality of our model. The comparison is only reliable after the timestamps are converted to UTC, which happens in `int_ad_requests_clean`. There it checks that the correction worked; local-time leftovers would show up as flagged auctions.
- **Detection of the defect itself is not lost.** It stays covered by the defect catalog (#4) and the source-level evidence below.

### Documentation
- **REQ-22:** The model YAML shall describe the model and every column.
- **REQ-23:** The `request_ts_raw` description shall state that it is not reliable as UTC, that it shall not be used for analysis, and that the corrected version lives in `int_ad_requests_clean`.
- **REQ-24:** The `country` description shall state that it corresponds to a single publisher and does not represent user geography.
- **REQ-25:** The `floor_cpm_usd` description shall state that it is the floor applied to each request and can differ from `raw_ad_units`, as for `au_017`.
- **REQ-26:** The `dt` description shall state that `dt = DATE(request_ts_raw)` and that `pub_01` has 11,870 rows with `dt` one day ahead (dev scale, seed 42).
- **REQ-27:** The `device_type` description shall state that nulls are expected here, are filled in `int_ad_requests_clean`, and that the `error` threshold of 29,400 rows equals 3% at dev scale.

### Downstream contract
- **REQ-28:** Where a consumer needs true UTC time, an event date or a complete `device_type`, it shall read `int_ad_requests_clean`, not this model.

### Delivery
- **REQ-29:** When the model is reviewed, the row count shall be checked once against 980,226 and shall not become a permanent test.
- **REQ-30:** Before the model is committed, Sergi shall explain each line and state the grain.

## Column contract

| Source column | Output name | Type | Notes |
|---|---|---|---|
| `auction_id` | `auction_id` | STRING | Primary key |
| `request_ts` | `request_ts_raw` | TIMESTAMP | Not reliable as UTC |
| `publisher_id` | `publisher_id` | STRING | |
| `ad_unit_id` | `ad_unit_id` | STRING | |
| `ad_size` | `ad_size` | STRING | |
| `device_type` | `device_type` | STRING | About 2% null |
| `country` | `country` | STRING | ISO-2, corresponds to a single publisher |
| `floor_cpm_usd` | `floor_cpm_usd` | FLOAT64 | Changes over time for `au_017` |
| `dt` | `dt` | DATE | Equals `DATE(request_ts_raw)`; not an event date |
| `loaded_at` | `loaded_at` | TIMESTAMP | Simulated file delivery time |

## Expected results (dev scale, seed 42)

| Check | Expected |
|---|---|
| Rows (one-off review check) | 980,226 |
| Distinct `auction_id` | 980,226 |
| Null `device_type` | 19,605 (`warn`) |
| Orphan `ad_unit_id` / `publisher_id` | 0 / 0 |
| Rows for `pub_01` | 157,185 |
| `pub_01` rows with `dt` one day ahead | 11,870 |
| Range of `dt` | 2026-08-01 to 2026-08-15 |
| Rows with `dt = 2026-08-15` | 853 |
| `au_017` rows with a floor different from `raw_ad_units` | 37,419 |
| First bid earlier than `request_ts_raw` (measured on the **uncorrected** timestamps; evidence for REQ-19, not a test on this model since 2026-11-19) | 147,445 auctions, all `pub_01` [was: "Auctions flagged by the first-bid test (`warn`)"] |
| Same comparison, other publishers | 0 [was: "Auctions flagged for other publishers"] |
| `pub_01` requests with no bids (not covered by the first-bid comparison) | 9,740 (147,445 of 157,185 are covered) [was: "… not seen by the first-bid test"] |
