# AdTech Auction Analytics

dbt + BigQuery portfolio project analysing where revenue is lost in the ad auction funnel (publisher lens, light DSP lens). Full brief: `adtech-project-brief.md` (local only, git-ignored).

## Working rules
- Small steps; explain the why in one or two sentences. Reply in Spanish; code, model names and docs in English.
- Simple, commented code. No tools or complexity the brief doesn't ask for.
- Ask before big decisions (architecture, dependencies, anything that may cost money).
- Small commits, one per story/task.
- Synthetic data only: never use real or employer data.
- GCP: always pass `--project_id=adtech-auction-analytics` (region EU). Never touch `market-signal-stack`, the machine's default gcloud project. ADC's quota project points there, so use the `bq` CLI, not the Python client; set `quota_project` in the dbt profile.

## Key commands (PowerShell)
- `.\.venv\Scripts\Activate.ps1` (Python 3.13, deps pinned in `requirements.txt`)
- `python generator/generate.py --scale dev --seed 42` (writes `data/dev/{clean,raw}`, git-ignored)
- `python scripts/load_raw.py` then `python scripts/check_counts.py` (bq load of `raw/` into `raw_adtech`)
- `dbt build`, `dbt --version` (dbt Core 1.12, BigQuery adapter)
- bq works in PowerShell only (fails in Git Bash)

## Current priority: Product Analytics Phase B (branch `phase-b/vehicle-marketplace-lab`)
Used-vehicle marketplace (`pub_06`) for dataset `raw_product_analytics`. Design: `docs/product_analytics_design.md`; requirements: `docs/product_analytics_requirements.md`; tracking plan: `docs/tracking_plan.yml`; anomalies: `docs/product_analytics_anomalies.md`.
- **Local generator** (`generator_pa/`, imports `generator/auction.py` unchanged):
  - `python generator_pa/generate_pa.py --scale dev --seed 42` writes `data/pa/dev/{clean,raw}`, `manifest.json` and `sealed/`.
  - Then run `python generator_pa/validate_pa.py --scale dev`.
- **Sealed ground truth:**
  - `data/pa/sealed/` and `data/pa/<scale>/sealed/` hold the real experiment parameters, the planned effects and the realised outcomes.
  - Never print, quote or load them. They are opened only after Sergi commits a pre-analysis memo.
  - The repo keeps only `generator_pa/experiment_params.template.json` and `sealed_params.sha256`.
- **BigQuery:** no write or load to `raw_product_analytics` without Sergi's explicit approval of the write plan (tables, volume, cost, commands).
- **Roles:** Claude builds data and infrastructure. Sergi writes the Product Analytics dbt models and analyses, with ChatGPT as teacher. Claude does not implement those models; it reviews them only if asked.

## AdTech Sprint 2 — PAUSED
Plan: `docs/sprint_2_plan.md`. Nothing implemented; spec 002 pending. Approved decisions not yet applied are listed at the end of the plan ("Approved decisions pending application") and supersede its "Way of working" when Sprint 2 resumes:
- **Authorship by difficulty:** Sergi writes the simple and intermediate models; Claude implements `int_impressions_clean`, five dimension models, one of `stg_clicks`/`stg_conversions` and prepares S2.1.
- **Support method:** hints first; after three hints, explain the approach without writing the SQL; the full solution only on explicit request.
