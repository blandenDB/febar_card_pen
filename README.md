# Credit card adoption by tier: Arkterus Bank (FE Bar prototype)

Arkterus Bank currently relies on an external third-party vendor to select targets for its credit card campaigns. The vendor uses a proprietary model based on deposit and customer account data provided by the bank to select the targets and issue the offers. In return, the vendor provides post-campaign reports of new cards issued by city back to the bank. This prototype not only provides the same deliverable while keeping the data in-house, it was able to unlock critical, previously hidden data insights. For example, this prototype identifies suburban middle-class households experiencing cash-flow strain and determines the card tiers they select. It then automatically recommends target candidates for the upcoming campaign along with supporting rationale while also enabling the campaign team to review and approve these selections prior to sending out offers.

All customer data is synthetic. Public price data comes from BLS (CPI, South region), EIA (Lower Atlantic gasoline) and FHFA (metro house price index). No real customers, names or contact details are used anywhere.

## The journey (one connected flow)

| Stage | What it does here | Evidence |
|---|---|---|
| Lakeflow | Lands the daily customer (ecif) and campaign (crm) files and public prices; joins the two systems through a key cross-reference; quarantines bad rows, drops a resent file's duplicates, picks up a late file; counts months of negative checking net flow | `evidence/01`, `02` |
| Unity Catalog | Personas from an entitlement table (analyst, campaign team by region, CDO totals only); masks, region row filters, PII and protected-attribute tags; the model reads a view without age, generation, marital status or gender | `evidence/03`, `12` |
| ML and GenAI | One acceptance model per offer (MLflow, UC model `cards_acceptance_model`) against a vendor-style rule list; `ai_query` explanations; an LLM judge; a fairness monitor | `evidence/04`, `05`, `10`, `11`, `13` |
| Lakebase | Serves the next campaign's targets and stores accept or exclude decisions (Postgres row-level security by region); decisions copied back to UC nightly | `evidence/06`, `09` |
| Genie | CDO questions on penetration by city, tier and cohort, cash-flow strain, high-acceptance cohorts, prices and review outcomes; 11 benchmark questions | `evidence/07` |
| App | Streamlit app `cards-campaigns`, three linked screens: new cards by city (click a city, then a card; customer-group heat map), high-acceptance cohorts (5% cohorts, then their acceptance by quarter and offer), and target review (click a target to see why it was chosen and accept or exclude it, with an age-mix check) | `evidence/08`, `09` |

One job, `cards_daily`, runs all 12 tasks after the 12:01 am file drop (about 20 minutes, serverless; schedule 12:30 am America/New_York, paused outside evidence runs): `evidence/00_setup.txt`.

## How it was judged

`EVAL_PROTOCOL.md` was committed before any data or results: customer and time holdout, a vendor-style baseline, bars for every claim, a fairness monitor and an explanation judge. Every later change is a dated note (`EVAL_PROTOCOL_CHANGES_runs2-6.md`, `EVAL_PROTOCOL_CHANGES_run7.md`) that says whether it came before or after a result. Misses are reported, not tuned away; every earlier run's evidence is in `history/`.

## Results (run 7b, the current design)

Run 7b: 381,012 synthetic customers; offers January 2022 to October 2026, one per calendar-quarter drive until a card is accepted; card income ranges (Silver $40,000 to $60,000; Gold credit score 650+, $50,000 to $750,000; Platinum $150,000+; Cashback $50,000 to $79,999); baseline acceptance about 3%; one designed cost-of-living scenario (`DATA_DESIGN.md`). Trained on 2022 to 2025; tested on January to October 2026 for customers the model never saw.

The cost-of-living scenario is designed into the synthetic data on purpose: a known signal lets us test that the platform carries it end to end, from raw files through the governed tables and the model to a reviewed offer. It is a test of the platform, not a discovery about real customers.

| Question (bar) | Run 7b | Earlier runs | Verdict |
|---|---|---|---|
| Do in-house targets beat a vendor-style list? (1.2x, 3 of 4 tiers) | 1.85x pooled; Gold 2.13x, Cashback 1.82x, Silver 0.92x, Platinum 0.80x | Met in runs 1 to 7 (run 7: 1.60x, 4 of 4) | Not met: Silver and Platinum carry no designed signal and are small test sets |
| Does public price data improve targeting? (+0.01 AUC) | -0.0022 | Met in 2 of 8 runs | Not met |
| Follow-up, added after the run 7 result: does cash-flow strain improve targeting? (+0.01 AUC) | +0.0060 | Run 7: +0.0068 | Not met (positive) |
| Follow-up, added after the run 7 result: suburban middle class Gold groceries acceptance, 3 vs 0 months of negative checking net flow, 2026 (1.5x) | 2.22x (7.1% vs 3.2%) | Run 7: 2.45x | Met; the scenario is designed into the data, so this shows the platform carries it through to the governed tables |
| Cohorts growing above 10% a year, 2025 vs 2024 and Jan-Oct 2026 vs 2025 (200 offers per period) | 5 of 118 | Run 7: 13 | Met for 5 (a 5% growth bar was set after a result and withdrawn) |
| High-acceptance marker: cohorts (generation x geo x income x credit tier x card) at 5% or more, 2022 to Oct 2026 (200 offers; reported) | 7 of 334, led by Millennial, medium income, Prime Gold in Suburban, Urban/Suburban and Small City (5.5% to 5.7%) | Run 7b only | The designed cohort appears |
| Explanations grounded, free of protected attributes, relevant (95% each) | 99%, 97.5%, 100% | Met since the fourth judge run | Met |
| Fairness monitor (adverse impact ratio, flag below 0.8) | Silent 0.24, Boomers 0.28, Gen X 0.76 | Age skew in every run | Flagged on the review screen; the designed scenario is age-defined and the model reaches it through cash flow, income and place |

## Key decisions (details in `DECISIONS.md`)

[YOUR WORDS] Rewrite these in your own words.

- Success metric: Card Product Penetration Rate by Tier = accepted offers / qualified customers targeted.
- Story: strained suburban middle class households choose essentials (groceries, everyday cashback, balance transfers) over travel; measured by months in a row of negative checking net flow.
- Fair lending: protected attributes are tagged and never model inputs; used only for the fairness monitor; a person reviews every list.
- Lakebase holds the operational review loop (targets out, decisions back), not reporting.
- Report misses: the vendor-list result in run 7b is reported, and nothing was changed in response.

## Data

`DATA_DESIGN.md`: an authored synthetic profile and monthly deposit history (381,012 customers in North Carolina and South Carolina, January 2021 to October 2026), the card rules, the designed cash-flow strain scenario and the data problems the pipeline must handle.

## How to run

Prerequisites: Databricks CLI, a workspace with Unity Catalog, serverless compute, Lakebase and Databricks Apps, and a CLI profile.

```
databricks bundle validate --profile <profile>
databricks bundle deploy --profile <profile>
databricks bundle run cards_setup --profile <profile>      # one time: generate the source files
databricks bundle run cards_pipeline --full-refresh-all --profile <profile>
databricks bundle run cards_daily --profile <profile>       # land files, govern, train, explain, judge, serve
databricks bundle run cards_app --profile <profile>
```

The generator reads the authored synthetic profile and monthly history (parquet) from the `seed` volume (`seed/source/profile_20261208/`) and the public price CSVs in `data/public/` (`tools/download_public_data.py`). The access test, app test and Genie evidence tools in `tools/` run from a laptop with the CLI profile.

## Limits

[YOUR WORDS] What this prototype does not prove. (Draft: synthetic data with designed scenarios, so the results show the platform can carry such a pattern from raw files to a reviewed offer, not that it exists in a real bank; the model did not beat the vendor-style list in Silver or Platinum; public price indexes are regional; no credit decisioning, pricing or real campaign sending; no comparison with a real vendor's list.)

## Repository

Rules `FEBAR_CONTEXT.md`; `USE_CASE.md`, `BUILD_PLAN.md`, `DECISIONS.md`, `DATA_DESIGN.md`; protocol `EVAL_PROTOCOL.md` plus `EVAL_PROTOCOL_CHANGES_*.md`; build log `BUILD_LOG.md` plus `BUILD_LOG_*.md`; bundle `databricks.yml`, `resources/`; code `src/` (data, pipeline, governance, ai, serve, genie, app), `tools/`; current evidence `evidence/`; earlier runs and full outputs `history/`; deck spec `deck/`.
