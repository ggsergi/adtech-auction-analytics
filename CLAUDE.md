# AdTech Auction Analytics

dbt + BigQuery portfolio project analysing where revenue is lost in the ad auction funnel (publisher lens, light DSP lens). Full brief: `adtech-project-brief.md` (local only, git-ignored).

## Working rules
- Small steps; explain the why in one or two sentences. Reply in Spanish; code, model names and docs in English.
- Simple, commented code. No tools or complexity the brief doesn't ask for.
- Ask before big decisions (architecture, dependencies, anything that may cost money).
- Small commits, one per story/task.
- Synthetic data only: never use real or employer data.
- GCP: always pass `--project_id=adtech-auction-analytics` (region EU). Never touch `market-signal-stack`, the machine's default gcloud project.

## Key commands (PowerShell)
- `.\.venv\Scripts\Activate.ps1` (Python 3.13, deps pinned in `requirements.txt`)
- `python generator/generate.py --scale dev --seed 42` (writes to `data/`, git-ignored)
- `dbt build`, `dbt --version` (dbt Core 1.12, BigQuery adapter)
- `bq ls --project_id=adtech-auction-analytics` (bq fails in Git Bash; use PowerShell)

## Current sprint
Sprint 1 — synthetic data loaded (plan: `docs/sprint_1_plan.md`). DoD: seeded generator runs at `dev` scale (~1M requests) with identical output on re-run; `docs/assumptions.md` and `docs/defect_catalog.md` complete; all tables in `raw_adtech`; count check matches the generator manifest; within the BigQuery free tier.
