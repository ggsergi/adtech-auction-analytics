# Assumptions

The data in this project is **100% synthetic**, produced by a seeded generator (`generator/`). No real or employer data is used. All parameters live in `generator/config.py`; this page explains them.

Every value is labelled either with a **source** or as an **assumption** (a reasonable value chosen for the simulation, not a measured fact). Observed values are from `python generator/generate.py --scale dev --seed 42` (clean universe) and can be reproduced with `scripts/check_auction.py`.

## Universe

| Parameter | Value | Basis |
|---|---|---|
| Period | from 2026-08-01; `dev` 14 days, `full` 60 days | Assumption (fixed date for reproducibility) |
| Volume | `dev` ~72k requests/day (~1M total), `full` ~335k/day (~20M) | Brief |
| Weekend traffic | x0.9 on Saturday and Sunday | Assumption |
| Hourly profile | quiet nights, evening peak (UTC) | Assumption |
| Device mix | mobile 55%, desktop 35%, tablet 10% of requests | Assumption (European web traffic is mostly mobile) |
| Entities | 5 publishers (ES, DE, FR, IT, GB), 40 ad units, 3 SSPs, 6 DSPs, 15 advertisers, 30 campaigns | Assumption |
| Ad unit traffic | random share per unit (Dirichlet), rescaled to the device mix | Assumption |
| Currency | everything in USD; one DSP reports in EUR (defect, converted with a daily FX table) | Brief |
| EUR -> USD | random walk around 1.10, daily step sd 0.003 | Assumption |

## Auction

| Parameter | Value | Observed | Basis |
|---|---|---|---|
| Auction type | second price with floor: winner pays max(second eligible bid, floor) + 0.01, never more than its bid | clearing / winning bid median 0.68 | Brief |
| Floors | per ad unit, by size x device, log-normal noise, rounded to 0.05 USD; same in every country | 0.20–2.65 USD | Assumption |
| Bids per request | Poisson, mean 3.5 desktop / 3.0 tablet / 2.5 mobile | bid density 2.69; 6% of requests get no bid | Assumption |
| Bid price | log-normal CPM, median = size x device x country x campaign `bid_multiplier`, sigma 0.6 | median 1.04 USD, p95 4.06 | Brief (log-normal); levels are an assumption |
| Country bid level | GB 1.2, DE 1.1, FR 1.0, IT 0.85, ES 0.8 | | Assumption |
| SSP share of bids | 50% / 30% / 20% | | Assumption |
| Campaign choice | campaigns live that day bid; bigger daily budget = more bids; one bid per campaign per auction | | Assumption |
| Win rate | result of the auction, not a parameter | 24–31% per DSP (47% for the overbidding DSP) | — |

## Funnel after the auction

| Parameter | Value | Observed | Basis |
|---|---|---|---|
| Render rate | 95% of won auctions render an impression | auction fill 81% -> fill rate 77% | Assumption |
| Fill rate | result (impressions / requests) | 76.6% (desktop 83%, tablet 78%, mobile 72%) | — |
| eCPM | result | 1.34 USD (desktop 2.04, tablet 1.45, mobile 0.81) | — |
| Viewability | desktop 62%, tablet 60%, mobile 55% of impressions | 58.2% | Assumption |
| CTR | desktop 0.07%, tablet 0.09%, mobile 0.12% | 0.090% | Source: iPinYou RTB dataset, display CTR ~0.01%–0.1% (Zhang et al., 2014, *Real-Time Bidding Benchmarking with iPinYou Dataset*) |
| Post-click CVR | 4% of clicks | 4.7% | Assumption |
| Conversion delay | exponential, mean 6 h after the click | | Assumption |
| Conversion value | log-normal, median 40 USD | median ~45 USD | Assumption |
| DSP delivery report | DSP counts **wins** per campaign x day, with ~1% counting noise | gap vs ad server ~5% (render failures) | Assumption |

## Planted patterns

The generator plants three patterns so the marts have something to find. **They are properties of the generator, not real-market findings**: the project demonstrates the method that detects them. Each one is switchable in `config.PATTERNS` or per run with `--disable-pattern NAME`; `python scripts/check_patterns.py` shows them in the data.

| Pattern | How it is planted | What it looks like (`dev`, seed 42) |
|---|---|---|
| `floor_sensitive_ad_unit` (`au_017`) | Demand concentrated just above the original floor (median bid = 1.25 x floor, narrow spread). Scenario event, always on: the publisher raises this unit's floor from 0.85 to 1.25 on 2026-08-08. | Fill rate 85% -> 27% after the raise, RPM -61%. Without the pattern the same raise gives 68% -> 48%, RPM -10%. |
| `overbidding_dsp` (`dsp_03`) | All its bids are multiplied by 1.6. | Win rate 47% vs 24–31% for other DSPs; winning bid / clearing price 1.65 vs ~1.40. |
| `discrepancy_campaign` (`cmp_024`) | Its creative renders 80% of the time vs 95% for everyone else. | DSP-reported vs ad server impressions: +22% to +27% every day vs +1% to +9% for other campaigns (flag threshold 10%). |

## Known limitations

These are deliberate simplifications of the synthetic universe. Findings that depend on them are properties of the generator, not of real markets.

| Limitation | Effect on the data | How we handle it |
|---|---|---|
| **Few conversions at `dev` scale.** CTR (~0.09%) and post-click CVR (~4.7%) are kept realistic, so ~1M requests produce only ~700 clicks and ~30 conversions. | CVR and CPA per campaign x day are almost always 0 or based on a single conversion. | `mart_campaign_delivery_daily` keeps daily clicks and conversions, but CVR and CPA are reported **over the whole period** per campaign. `full` scale (~20M requests) gives ~20x more. |
| **Campaign budgets do not cap spend.** `daily_budget_usd` only sets how often a campaign bids (bigger budget = more bids). There is no pacing. | Daily spend can exceed the daily budget. | Budget is not used as a delivery or pacing KPI. |
| **Floors do not vary by country.** Each ad unit has one floor (USD CPM), but bid levels do vary by country (GB/DE higher, ES/IT lower). | Fill rate differs by country (FR 68% vs DE 83%). | Expected behaviour; read country fill differences as a consequence of this rule. |
| **No post-view conversions, no frequency capping, no users.** | Conversions only come from clicks; there is no user-level analysis. | Out of scope for this project. |
| **No ad blockers, timeouts or bot traffic as separate causes.** | All non-rendering is one 5% render failure rate. | Enough for the funnel and the discrepancy story. |
