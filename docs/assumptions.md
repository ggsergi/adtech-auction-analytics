# Assumptions

> **Draft.** The full parameter table (values, ranges and sources) is completed in story S1.7.
> All parameters live in `generator/config.py`.

## Planted patterns

The generator plants three patterns so the marts have something to find. **They are properties of the generator, not real-market findings**: the project demonstrates the method that detects them. Each one is switchable in `config.PATTERNS` or per run with `--disable-pattern NAME`; `python scripts/check_patterns.py` shows them in the data.

| Pattern | How it is planted | What it looks like (`dev`, seed 42) |
|---|---|---|
| `floor_sensitive_ad_unit` (`au_017`) | Demand concentrated just above the original floor (median bid = 1.25 x floor, narrow spread). Scenario event, always on: the publisher raises this unit's floor from 0.85 to 1.25 on 2026-08-08. | Fill rate 85% -> 27% after the raise, RPM -61%. Without the pattern the same raise gives 68% -> 48%, RPM -10%. |
| `overbidding_dsp` (`dsp_03`) | All its bids are multiplied by 1.6. | Win rate 47% vs 24–31% for other DSPs; winning bid / clearing price 1.65 vs ~1.40. |
| `discrepancy_campaign` (`cmp_024`) | Its creative renders 80% of the time vs 95% for everyone else. | The DSP counts wins, the ad server counts impressions: gap ~25% vs ~5% for other campaigns. |

## Known limitations

These are deliberate simplifications of the synthetic universe. Findings that depend on them are properties of the generator, not of real markets.

| Limitation | Effect on the data | How we handle it |
|---|---|---|
| **Few conversions at `dev` scale.** CTR (~0.09%) and post-click CVR (~4.6%) are kept realistic, so ~1M requests produce only ~700 clicks and ~30 conversions. | CVR and CPA per campaign × day are almost always 0 or based on a single conversion. | `mart_campaign_delivery_daily` keeps daily clicks and conversions, but CVR and CPA are reported **over the whole period** per campaign. `full` scale (~20M requests) gives ~20x more. |
| **Campaign budgets do not cap spend.** `daily_budget_usd` only sets how often a campaign bids (bigger budget = more bids). There is no pacing. | Daily spend can exceed the daily budget. | Budget is not used as a delivery or pacing KPI. |
| **Floors do not vary by country.** Each ad unit has one floor (USD CPM), but bid levels do vary by country (GB/DE higher, ES/IT lower). | Fill rate is lower in lower-priced countries (FR/ES/IT ~72–75% vs DE ~83%). | Expected behaviour; read country fill differences as a consequence of this rule. |
