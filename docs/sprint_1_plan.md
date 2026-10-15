# Sprint 1 Plan — Synthetic data loaded

**Sprint goal:** a reproducible, seeded generator produces a coherent auction universe at `dev` scale (~1M ad requests), with planted patterns and injected defects, loaded into BigQuery `raw_adtech` and verified by row counts.

**Capacity:** ~8 h (one week). **Estimate:** 8.5 h → story S1.8 is the first to slip if needed.

## Definition of Done

Status at sprint close (2026-10-15):

- [x] `python generator/generate.py --scale dev --seed 42` runs end to end on Windows and writes daily-partitioned Parquet (~20 s; `clean/` and `raw/`).
- [x] Running it twice with the same seed produces identical row counts per table (and identical file checksums): 254 files, same hash.
- [x] `docs/assumptions.md` and `docs/defect_catalog.md` exist and are complete.
- [x] All raw tables are in BigQuery dataset `raw_adtech`: 6 event tables + 7 dimensions (`scripts/load_raw.py`, 154 `bq load` jobs, 0 failed).
- [x] A count check script confirms BigQuery row counts = generator manifest counts, for every table (`scripts/check_counts.py`; event tables per `dt`).
- [x] Everything stays within the BigQuery free tier: loads are free, queries billed 73 MB in total, storage ~0.5 GB.
- [x] Small commits: one or more per story, none mixing stories.

Note: `loaded_at` (simulated) is on the 6 event tables only; dimensions don't need source freshness.

## Stories (in priority order)

### S1.1 — Project setup · 0.5 h
Python environment, folder layout and GCP access ready.

Acceptance criteria:
- `requirements.txt` with pinned versions (numpy, pandas, pyarrow, google-cloud-bigquery).
- Folders: `generator/`, `data/` (git-ignored), `scripts/`, `docs/`.
- `.gitignore` excludes `data/`, `.venv/`, credentials and `target/`.
- `gcloud auth application-default login` works and dataset `raw_adtech` exists in the agreed region.

### S1.2 — Dimensions · 1 h
Generate the reference entities: publishers, ad units (size, device, country, floor), SSPs, DSPs, advertisers, campaigns, plus an FX table (EUR→USD by day).

Acceptance criteria:
- Small, readable sizes (e.g. 5 publishers, ~40 ad units, 3 SSPs, 6 DSPs, ~30 campaigns).
- Every foreign key points to an existing row (campaign → advertiser → DSP, ad unit → publisher).
- Floor is a parameter per ad unit.
- Written as CSVs that can later become dbt seeds.

### S1.3 — Auction flow · 2.5 h
Simulate the full funnel: ad request → bids (0..N) → second-price winner with floor → impression → viewability → click → conversion.

Acceptance criteria:
- Each auction has a unique `auction_id`; bids, impressions, clicks and conversions reference it.
- Bid prices are CPM, log-normal by device, country and size.
- Winner = highest bid ≥ floor; clearing price = max(second bid, floor) (+ small increment). No winner → unfilled request.
- Rates (fill, viewability, CTR, CVR) fall inside the ranges in `docs/assumptions.md`.
- Output: one Parquet folder per table, partitioned by day (`dt=YYYY-MM-DD`).
- Generator writes a `manifest.json` with row counts per table and per day.

### S1.4 — Planted patterns · 0.5 h
Add the three "stories" the marts will later reveal.

Acceptance criteria:
- One ad unit where fill rate drops sharply above a floor threshold.
- One DSP that systematically overbids (bid/clearing ratio clearly higher than peers).
- One campaign whose DSP-reported impressions differ from ad server impressions by more than the discrepancy threshold.
- Each pattern is switchable in config and listed in `docs/assumptions.md` as a generator property.

### S1.5 — DSP reported delivery · 0.5 h
`raw_dsp_reported_delivery` at campaign × day, derived from served impressions with realistic noise.

Acceptance criteria:
- Normal campaigns within ±(small %) of ad server impressions; the planted campaign outside the threshold.
- Spend reported in the DSP's currency (EUR for the EUR DSP).

### S1.6 — Defect injection · 1.5 h
Inject the 9 defects from the brief as a separate, final step so the "clean" universe stays testable.

Acceptance criteria:
- Each defect has its own function and a config rate:
  duplicate bids (~0.3%), late impressions (up to 48 h), null `device_type` (~2%), one publisher in local time, one DSP in EUR, `clearing_price > winning_bid` (~0.05%), orphan impressions, one day with a renamed column, one source priced per impression instead of CPM.
- The manifest records how many rows each defect affected (this is the ground truth for Sprint 2 tests).

### S1.7 — Documentation · 1 h
Acceptance criteria:
- `docs/assumptions.md`: each parameter (CTR, fill rate, viewability, win rate, CVR, bid density, price distributions) with value/range and either a cited source (e.g. iPinYou for display CTR ~0.01%–0.1%) or an explicit "assumption" label.
- `docs/defect_catalog.md`: one row per defect — defect, where injected (table/column), expected volume, how it will be detected (planned dbt test), how it will be fixed in staging.

### S1.8 — Load to BigQuery + count check · 1 h
Acceptance criteria:
- A single script loads every table into `raw_adtech` (one `raw_*` table per source, dimensions as their own tables).
- Each raw table has a `loaded_at` column (needed for source freshness later).
- The schema-drift day loads without failing (the renamed column shows up as an extra nullable column).
- `scripts/check_counts.py` compares BigQuery `COUNT(*)` per table (and per day) with `manifest.json` and exits non-zero on mismatch.

## Out of scope for Sprint 1
- `full` scale (~20M requests): the generator supports the flag, but we only run `dev`.
- Any dbt models (Sprint 2).
- Partitioning/clustering of raw tables (Sprint 4 measures it).

## Risks
- Overrun on S1.3 (core simulation). Mitigation: keep the first version vectorised and simple; refine distributions later.
- Schema drift and local-time defects can break naive loading. Mitigation: load per day with field addition allowed.
