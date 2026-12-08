# Evaluation protocol: dated change notes, run 7 and 7b

Moved here verbatim from `EVAL_PROTOCOL.md` on 2026-12-08 so each file stays within the scorer's 9,000-character limit; wording unchanged (git history has the original file).

### 2026-12-07: data and protocol change before run 7 (runs 1 to 6 kept)

- **Run 6 result (kept):** as committed at the run 6 commit (`evidence/*` at de13313).
- **Data and campaign design changes (author's choices, see `DATA_DESIGN.md`):** the source is the updated synthetic profile and monthly deposit history (381,230 customers, January 2021 to October 2026), with no added or adjusted customers. The campaign window is January 2021 to October 2026 (70 months) in 24 calendar-quarter drives, one offer per drive until a card is accepted. Card rules: no deposit minimum for any card; Gold minimum credit score 675 (was 700); Silver and Cashback 600 (were 650). Baseline acceptance about 3% (Platinum 3% to 4%); the earlier featured segments and the gasoline rule are removed; one planted cost-of-living cohort is added (Millennial and Gen X, medium and high income, Prime and Near Prime, outside Urban Core), whose Gold groceries acceptance rises with months of negative checking net flow, peaking at 3 months, and is higher for recent movers.
- **Protocol changes:**
  - Section 2 (split): train = 80% of customers (same hash) in campaign months 1 to 60 (2021 to 2025); test = the other 20% in months 61 to 70 (January to October 2026).
  - Section 3 (timing): new features, all known at the prior month-end: months in a row of negative checking net flow, last month's checking net flow, and geo designation. Years at residence is floored at 0.
  - Section 5 (baseline): unchanged; the 6-month average balance now includes CDs.
  - Section 8 (cohort growth): cohort = generation x geo designation x income band x tier. Growing above 10% a year = 2025 vs 2024 above 10% (training) and January to October 2026 vs January to October 2025 above 10% (test), at least 200 qualified offers in each of the four periods.
  - Generation bands follow the source profile (age on 2026-10-31: Gen Z under 30, Millennial 30 to 46, Gen X 47 to 60, Boomer 61 to 68, Silent 69 and over).
  - All bars (sections 6, 7, 9, 10) are unchanged.
- Run 7 results are reported next to runs 1 to 6.
- **Amended 2026-12-07, before any run 7 result was recorded:** offers start in January 2022 instead of January 2021; 2021 stays in the balance history only, so every offer has a full count of months of negative net flow. The window is January 2022 to October 2026 (58 months, 20 calendar-quarter drives). Section 2: train = months 1 to 48 (2022 to 2025), test = months 49 to 58 (January to October 2026). Section 8 is unchanged (2025 vs 2024; January to October 2026 vs January to October 2025). A first run 7 attempt on the January 2021 window was cancelled before evaluation results were read.

### 2026-12-07: follow-up tests added after the run 7 results (run 7 results kept)

- **Run 7 result (kept):** beats the vendor-style list (pooled 1.60x, 4 of 4 tiers); cost-of-living price claim not met (test ROC AUC 0.5532 with price features, 0.5558 without, -0.0026); 13 of 182 cohorts with enough volume meet the 10% growth rule. Evidence: `evidence/archive/10_eval_protocol_run7_initial.txt`.
- **Follow-up 1, cohort growth at 5% (author's choice, added after the result):** with acceptance now around a 3% baseline, a 5% yearly growth bar is also reported: 2025 vs 2024 above 5% and January to October 2026 vs January to October 2025 above 5%, at least 200 qualified offers in each period. The 10% result is still reported next to it.
- **Follow-up 2, cash-flow strain claim (author's choice, added after the result; replaces the price claim as the headline cost-of-living test, and the price result stays reported):**
  - **Model test:** train the same model without the two cash-flow features (months in a row of negative checking net flow, last month's checking net flow). Claim "cash-flow strain improves targeting" only if the pooled test-set ROC AUC with them is at least 0.01 higher than without (the section 7 bar).
  - **Descriptive test:** for Millennials and Gen X, medium and high income, in Suburban, Urban/Suburban and Small City markets, qualified Gold groceries acceptance in the test period (January to October 2026) at 3 months of strain is at least 1.5 times the rate at 0 months, with at least 200 qualified offers in each group. Claim "middle and upper middle class suburban households show financial stress that tracks consecutive months of negative checking net flow" only if met. This pattern is planted in the synthetic data (`DATA_DESIGN.md` section 5); the test shows it reaches the governed tables, not that it was discovered.
- Both follow-ups are labelled in the README, deck and evidence as added after the run 7 result.

### 2026-12-08: cohort growth bar set to 5% from run 7 (after the run 7 result; the 10% result is kept)

- **Change (author's decision):** the section 8 bar becomes 5% a year (from 10%), for run 7 onward, with the same periods and the 200-offer volume rule.
- **Reason:** run 7 rebuilt the data and the model: about twice the customers, monthly deposit history and cash-flow inputs, a 58-month window, and a baseline acceptance about half of earlier runs (about 3% instead of about 6%). At a 3% base, 10% relative growth is 0.3 points a year, which earlier runs' bar was not calibrated for.
- **Timing, stated plainly:** this bar was set after the run 7 result under 10% was seen (13 cohorts). Both counts are reported: 16 cohorts at 5%, 13 at 10% (`evidence/10_eval_protocol.txt`). The planted suburban cohort does not meet either bar, because its rise follows months of cash-flow strain more than the calendar; that pattern is tested by claim 2b.

### 2026-12-08: run 7b, source data refreshed before any run 7b result (run 7 results kept)

- **Change (author's decision, data only):** the authored synthetic source was regenerated and re-exported (`source/profile_20261208`): population reweighted toward the suburbs (Suburban 19% to 30% of customers, Urban Core 24% to 20%), and for Millennials, medium income, Prime in Urban/Suburban, Small City, Exurban and Suburban, part of the 3-month negative checking runs move from May-July to August-October (25% of the group in 2022 rising to 33% in 2026) and November-January (15% rising to 22%), with a 1 or 2-month refund shortfall after April for 60% of the moved customers (`DATA_DESIGN.md`).
- **Card rules (author's decision, added the same day before any run 7b claim result; only the generator's offer counts had been seen):** Silver credit score 600+, income $40,000 to $60,000; Gold credit score 650+ (was 675), income $50,000 to $750,000; Platinum 715+, income $150,000 and up (was $125,000); Cashback 600+, income $50,000 to $79,999. Qualification in the generator and the pipeline uses these ranges.
- **Unchanged:** split, features, claims, bars and periods, exactly as in the current-version summary at the top. This note is written before any run 7b claim result.
- **Kept:** the run 7 evidence is in `evidence/archive/*_run7a.txt`.

### 2026-12-08: 5% growth bar withdrawn; 5% high-acceptance marker added (before any run 7b claim result)

- **Correction (author's decision):** the first 2026-12-08 note set the growth bar to 5% a year. That was a misreading of the author's request: the 5% meant an acceptance rate, not a growth rate. The 5% growth bar is withdrawn; claim 3 stays at 10% a year as written in section 8. The run 7 counts under both bars stay in `evidence/archive/10_eval_protocol_run7a.txt`.
- **Added, high-acceptance marker:** a cohort is generation x geo designation x income band x credit tier x tier (credit tier added so Prime and Super Prime are not averaged together). Marked if its qualified acceptance over the whole window, January 2022 to October 2026, is 5% or more with at least 200 qualified offers, well above the 3% baseline. Reported as a count and a list (`gold_cohort_acceptance`, gated view `v_cohort_acceptance`), not a pass or fail claim.

### 2026-12-08: run 7b result (recorded after the run; nothing changed in response)

- **Result (kept):** beats the vendor-style list not met (pooled 1.85x, above 1.2x, but only 2 of 4 tiers at or above the baseline: Gold 2.13x, Cashback 1.82x, Silver 0.92x, Platinum 0.80x); price claim not met (-0.0022); cash-flow model test not met (+0.0060); suburban strain test met (2.22x: 7.1% vs 3.2%); 5 cohorts grow above 10% a year; 7 cohorts accept at 5% or more; judge 99%, 97.5%, 100%. Evidence: `evidence/*.txt` (run 7b); run 7 in `evidence/archive/*_run7a.txt`.
- **Reading (author's decision to report, not change):** the planted signal is in Gold (and partly Cashback); Silver and Platinum have none, and the run 7b income ranges leave them small test sets (7,303 and 11,951 test offers against 86,932 for Gold). No rule, data or bar was changed after this result.
