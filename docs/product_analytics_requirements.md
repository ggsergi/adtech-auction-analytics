# Product Analytics & Experimentation — Portfolio Requirements

## 1. Project purpose

Build a realistic, end-to-end Product Analytics and Experimentation portfolio project using synthetic data.

The project must demonstrate the skills expected from a **Senior Product Analyst / Senior Product & Data Analyst**, with a particular focus on:

- Product Analytics.
- Experimentation and A/B testing.
- Advanced SQL.
- Statistical reasoning and interpretation.
- Tracking plans and instrumentation.
- Data quality and analytics engineering.
- Business impact measurement.
- Data storytelling and product recommendations.

The objective is not to build the largest possible data platform. It is to create a realistic, technically credible project that I fully understand and can confidently explain in senior-level interviews.

The project should demonstrate how a Product Analyst connects product behaviour, experimentation, advertising monetisation and business outcomes.

## 2. Central business question

The project will simulate a classified marketplace where users browse listings and interact with sellers.

The central business question is:

**Which changes to the listing detail page improve user engagement and conversion without damaging advertising revenue?**

The analysis should consider three dimensions:

1. User behaviour and product engagement.
2. Marketplace conversion and business outcomes.
3. Advertising monetisation and revenue.

Examples of product metrics:

- Listing detail page views.
- Search-to-detail conversion.
- Favourite rate.
- Contact initiation rate.
- Contact submission rate.
- Buyer activation.
- Engagement.
- Retention.
- Conversion rate by segment.

Examples of advertising metrics:

- Ad requests.
- Bid rate.
- Auction fill rate.
- Render rate.
- Viewability.
- CTR.
- Revenue.
- eCPM.
- RPM.
- Advertising revenue per session.

The project should make it possible to identify trade-offs between user experience and monetisation.

## 3. Existing AdTech dataset

The existing BigQuery project is:

`adtech-auction-analytics`

Existing dataset:

`raw_adtech`

It contains 13 tables covering the programmatic advertising lifecycle:

- Ad requests.
- Bids.
- Impressions.
- Clicks.
- Conversions.
- DSP delivery reports.
- Publishers.
- Ad units.
- SSPs.
- DSPs.
- Advertisers.
- Campaigns.
- FX rates.

The dataset contains approximately 4.38 million rows.

Its structure, data quality issues, generator logic and limitations are documented in:

`docs/raw_adtech_audit.md`

This audit is the technical reference for the existing dataset.

The existing `raw_adtech` dataset must remain untouched throughout the project unless I explicitly approve a change.

## 4. Product Analytics extension: architecture decisions

The new dataset will be:

`raw_product_analytics`

The product world will represent a new classified marketplace publisher:

`pub_06`

The product world must generate its own users, sessions, page views, product events and advertising activity.

### Important architectural decision

Use the existing AdTech auction engine as the basis for generating advertising auctions in the new product world.

The product-first approach is required because the project must simulate causal relationships between product changes and advertising revenue.

For example:

- An experiment changes the listing detail page layout.
- The new layout changes the number or visibility of advertising slots.
- The generated page views and ad slots produce new advertising requests.
- The auction engine generates bids, impressions and revenue.
- The experiment analysis measures both product outcomes and advertising outcomes.

Do not simply attach synthetic product events to existing fixed auctions. That would only support observational analysis and would not allow the treatment to influence advertising revenue.

The new product-world auctions must live in `raw_product_analytics`.

Reuse existing dimensions such as DSPs, SSPs, advertisers and campaigns by reference where technically appropriate. Do not duplicate dimensions unnecessarily. Explain any limitations or required adaptations.

## 5. Time horizon and data volume

Generate approximately 60 days of product activity.

The data should support:

- Daily and weekly behavioural analysis.
- Cohort analysis.
- D7 retention.
- D30 retention.
- Funnel analysis.
- Experiment analysis.
- Segment comparisons.
- Advertising monetisation analysis.

Volumes should be realistic enough for analytical exercises without generating unnecessarily large or expensive datasets.

Propose appropriate volumes for users, sessions, page views, events, listings and auctions.

Explain the assumptions behind the proposed volumes.

The generator must be reproducible using a fixed seed.

## 6. Product Analytics data model

Design a coherent set of raw tables.

Potential entities include:

- Users.
- Devices.
- Listings.
- Sessions.
- Page views.
- User events.
- Searches.
- Favourites.
- Seller contact attempts.
- Seller contact submissions.
- Experiment assignments.
- Experiment exposures.
- Advertising requests and auction outcomes.

These are suggestions, not a mandatory table list. Recommend the smallest coherent model that supports the business question and the learning objectives.

For every proposed table, document:

- Table name.
- Business purpose.
- Grain.
- Primary key.
- Foreign keys.
- Important columns and data types.
- Relationships with other tables.
- Expected row volume.
- Event timestamp.
- Ingestion timestamp, where relevant.
- Partitioning recommendations, where appropriate.

Avoid unnecessary duplication and ambiguous grains.

## 7. Tracking plan and instrumentation

The project must include a realistic Product Analytics tracking plan.

Define an event taxonomy with consistent naming conventions.

Potential events include:

- `session_started`
- `page_viewed`
- `search_performed`
- `listing_viewed`
- `listing_favorited`
- `seller_contact_started`
- `seller_contact_submitted`
- `ad_slot_viewed`
- `ad_clicked`

For each event, document:

- Event name.
- Business definition.
- Trigger condition.
- Required properties.
- Optional properties.
- User and session identifiers.
- Listing or page identifiers, where relevant.
- Timestamp.
- Experiment identifiers and variant, where applicable.
- Expected owner or implementation responsibility.

Also define:

- User identity and anonymous identity.
- Session generation rules.
- Page view generation rules.
- Event ordering.
- Frontend versus backend events.
- Tracking QA checks.
- Duplicate event handling.
- Late-arriving events.
- Missing or invalid properties.

The goal is to demonstrate that I understand how to define what needs to be measured, collaborate with Product Managers and Developers, and validate instrumentation quality.

I do not need to become an SDK implementation specialist.

## 8. Experimentation framework

The dataset must support realistic A/B experiments.

Design experiments around changes to the listing detail page.

Potential examples:

- New page layout.
- Different placement of the contact seller CTA.
- Changes to favourite button visibility.
- Changes to advertising slot placement or density.
- Changes to the presentation of listing information.

For each experiment, define:

- Business hypothesis.
- Product change.
- Control and treatment.
- Randomisation unit.
- Eligibility criteria.
- Assignment timestamp.
- Exposure definition.
- Primary metric.
- Secondary metrics.
- Guardrail metrics.
- Expected effect.
- Experiment duration.
- Sample size assumptions.
- Minimum Detectable Effect (MDE).
- Statistical power.
- Significance level.

Use a consistent assignment mechanism. Users should not switch variants between sessions unless the experiment explicitly requires a different design.

The generated experiment data should include different outcomes:

- Positive treatment effect.
- No statistically conclusive effect.
- Negative treatment effect.
- Different effects across meaningful user segments.
- Potential trade-offs between engagement, conversion and advertising revenue.

The true simulated effect must be documented separately from the results an analyst would infer.

Do not make every experiment successful.

## 9. Statistical realism and experimentation pitfalls

The project must support practical exercises involving:

### Essential statistical concepts

- Means, medians and percentiles.
- Variability and standard deviation.
- Conversion rates and ratios.
- Absolute and relative uplift.
- Confidence intervals.
- Hypothesis testing.
- P-values and statistical significance.
- Type I and Type II errors.
- Sample size.
- Statistical power.
- Minimum Detectable Effect.

### Experimentation quality

- Randomisation and experimental units.
- Sample Ratio Mismatch (SRM).
- Primary, secondary and guardrail metrics.
- Multiple comparisons.
- Peeking and premature stopping.
- Outliers and skewed distributions.
- Segmentation.
- Correlation versus causation.

### Advanced topics to support where appropriate

- CUPED.
- Sequential testing.
- Bootstrap methods.
- Introductory causal inference.
- Bayesian experimentation concepts.

The goal is practical Product Analytics competence, not an academic statistics course.

Do not introduce complex statistical techniques without explaining their business relevance.

The generated data should allow the analyst to identify when an apparent improvement is unreliable or misleading.

## 10. Advertising monetisation and causal relationships

Advertising revenue must be connected to product behaviour through generated auctions.

The data model should make it possible to analyse:

- Ad slots per page.
- Ad requests per page view.
- Ad impressions per session.
- Viewability.
- CTR.
- Revenue per session.
- Revenue per page view.
- Revenue per user.
- eCPM.
- RPM.

Experiments should be able to change advertising outcomes through realistic mechanisms.

For example:

- Reducing advertising density may improve user engagement but reduce impressions.
- Moving an ad slot may improve viewability.
- Changing page layout may affect both contact conversion and advertising inventory.
- Increasing the number of page views may increase advertising opportunities.

Ensure that the simulated relationships are coherent and documented.

Avoid artificially making every product change affect advertising revenue.

## 11. Realism improvements to the existing generator

The audit identified several simplifications in the existing AdTech generator.

Where appropriate, improve the new product-world generator to avoid reproducing these limitations.

Consider:

- SSP-specific behaviour and performance.
- Local-time traffic patterns by country.
- User geography distinct from publisher geography.
- More realistic conversion volumes.
- Campaign budgets and pacing.
- More realistic CTR and viewability relationships.
- More realistic user and session behaviour.
- More realistic advertising demand and auction dynamics.

Do not change the original `raw_adtech` generator without explicit approval.

The new generator should be realistic enough to support meaningful analysis, but should remain understandable and reproducible.

## 12. Controlled data-quality anomalies

The new dataset should contain a limited number of intentional data-quality issues for analytical engineering exercises.

Potential examples:

- Duplicate events.
- Missing event properties.
- Invalid identifiers.
- Late-arriving events.
- Inconsistent event naming.
- Incorrect timestamps.
- Missing experiment exposure events.
- Duplicate experiment assignments.
- Invalid user/session relationships.

Each anomaly must have:

- A clear definition.
- A reproducible generation mechanism.
- An expected row count or measurable impact.
- A documented business consequence.
- A potential detection and resolution strategy.

Keep clean ground-truth data separate from raw data with injected anomalies where appropriate.

Do not create arbitrary defects that have no useful analytical purpose.

## 13. dbt and Analytics Engineering learning responsibilities

This project is also a learning environment.

**I will write the dbt models myself.**

Claude Code must act as:

- Tutor.
- Reviewer.
- Technical mentor.
- SQL reviewer.
- Data modelling reviewer.

Do not build the complete dbt transformation layer on my behalf.

I want to practise and understand:

- Sources.
- Staging models.
- Intermediate models.
- Marts.
- Fact and dimension modelling.
- Grain and cardinality.
- Deduplication.
- Incremental models.
- Tests.
- Documentation.
- Data quality.
- Performance and cost optimisation.

Potential future models include:

- `fct_user_events`
- `fct_sessions`
- `fct_listing_views`
- `fct_conversion_funnel`
- `fct_experiment_assignments`
- `fct_experiment_results`
- `fct_ad_monetization`
- `dim_users`
- `dim_listings`
- `dim_experiments`

These are proposals, not a mandatory implementation list.

When reviewing my SQL or dbt code:

1. Let me attempt the solution first.
2. Identify errors and weaknesses.
3. Explain why they matter.
4. Discuss alternative approaches and trade-offs.
5. Suggest improvements.
6. Do not immediately replace my work with a complete solution.

The objective is that I can independently design, build, explain and defend the models.

## 14. Portfolio deliverables

The final project should produce enough material to demonstrate senior-level Product Analytics capabilities.

Potential deliverables:

- Technical architecture documentation.
- Data dictionary.
- Tracking plan.
- Event taxonomy.
- Experiment design documentation.
- dbt project and tested models.
- Product metrics definitions.
- Funnel analysis.
- Cohort and retention analysis.
- A/B testing analysis.
- Statistical interpretation.
- Advertising monetisation analysis.
- Executive-level recommendations.
- Final business case and data storytelling presentation.

The final analysis should answer the central business question with evidence and clearly explain limitations.

It should distinguish:

- What was deliberately simulated.
- What was observed in the generated data.
- What was inferred statistically.
- What can and cannot be claimed causally.

## 15. Quality standards

Prioritise:

1. Analytical correctness.
2. Statistical credibility.
3. Coherent data relationships.
4. Realistic business scenarios.
5. Reproducibility.
6. Understandable architecture.
7. Reasonable BigQuery costs.
8. Clear documentation.
9. Interview defensibility.

Avoid:

- Unnecessary tables.
- Artificial complexity.
- Arbitrary data volumes.
- Unexplained statistical assumptions.
- Models that I cannot understand.
- Results that are too perfect to be credible.
- Building infrastructure simply to make the project look sophisticated.

A smaller, well-designed project that I can defend is better than a huge project that I cannot explain.

## 16. Working principles

- Existing `raw_adtech` data must remain untouched unless I explicitly approve changes.
- BigQuery must remain read-only during the design phase.
- Do not create datasets or tables without explicit approval.
- Do not generate or load data without explicit approval.
- Do not run expensive queries without explaining their expected cost.
- Keep a record of BigQuery bytes processed and billed.
- Do not commit or push changes unless I explicitly request it.
- Document assumptions and distinguish verified facts from hypotheses.
- Challenge architectural decisions when there is a technically better alternative, explaining the trade-offs.
- Prefer simple, robust solutions over unnecessary sophistication.

## 17. Learning context and final objective

My target professional direction is:

**Senior Product Analyst / Senior Product & Data Analyst, specialising in Product Analytics and Experimentation.**

I already have professional experience in Business Analytics, Product Analytics, Yield Management, BI, advertising monetisation, experimentation and data storytelling.

I am strengthening my technical and statistical skills to become more independent and credible in senior Product Analytics roles.

This project must help me demonstrate that I can:

- Translate business problems into analytical questions.
- Define product metrics.
- Design tracking plans.
- Write advanced SQL.
- Analyse funnels, cohorts and retention.
- Design and evaluate A/B experiments.
- Apply statistics correctly.
- Understand data modelling and dbt.
- Connect product decisions with commercial outcomes.
- Communicate findings and make recommendations.

**The ultimate goal is not just to have a portfolio project. It is to become a better Product Analyst through building one.**