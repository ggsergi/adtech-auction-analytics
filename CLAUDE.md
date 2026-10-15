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

## Current sprint
Sprint 2 — staging and quality (plan: `docs/sprint_2_plan.md`, to be written). DoD: `stg_*` models and quality tests passing; every defect in `docs/defect_catalog.md` detected or fixed (follow its staging fix order).
