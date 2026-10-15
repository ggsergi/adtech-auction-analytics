# Assumptions

> **Draft.** The full parameter table (values, ranges and sources) is completed in story S1.7.
> All parameters live in `generator/config.py`.

## Known limitations

These are deliberate simplifications of the synthetic universe. Findings that depend on them are properties of the generator, not of real markets.

| Limitation | Effect on the data | How we handle it |
|---|---|---|
| **Few conversions at `dev` scale.** CTR (~0.09%) and post-click CVR (~4.6%) are kept realistic, so ~1M requests produce only ~700 clicks and ~30 conversions. | CVR and CPA per campaign × day are almost always 0 or based on a single conversion. | `mart_campaign_delivery_daily` keeps daily clicks and conversions, but CVR and CPA are reported **over the whole period** per campaign. `full` scale (~20M requests) gives ~20x more. |
| **Campaign budgets do not cap spend.** `daily_budget_usd` only sets how often a campaign bids (bigger budget = more bids). There is no pacing. | Daily spend can exceed the daily budget. | Budget is not used as a delivery or pacing KPI. |
| **Floors do not vary by country.** Each ad unit has one floor (USD CPM), but bid levels do vary by country (GB/DE higher, ES/IT lower). | Fill rate is lower in lower-priced countries (FR/ES/IT ~72–75% vs DE ~83%). | Expected behaviour; read country fill differences as a consequence of this rule. |
