# Evaluation protocol: dated change notes, runs 2 to 6

Moved here verbatim from `EVAL_PROTOCOL.md` on 2026-12-08 so each file stays within the scorer's 9,000-character limit; wording unchanged (git history has the original file).

### 2026-11-20: change before run 2 (run 1 results kept)

- **Run 1 result (kept):** cost-of-living claim not met (test ROC AUC 0.6044 with price features, 0.6053 without). Evidence: `evidence/10_eval_protocol_run1.txt`, `evidence/04_model_run1.txt`, `evidence/13_fairness_run1.txt`.
- **Change:** for run 2, calendar month of year is removed from the features of both models (with and without price data). Reason: the price series are region-wide, so in a 6-month test window month of year identifies each month as well as the prices do, and the comparison in section 7 cannot separate them.
- **Also changed before run 2:** the synthetic data's planted segments no longer use marital status (fair lending review); see `DATA_DESIGN.md`. The bars in sections 6 to 10 are unchanged.
- Any cost-of-living claim from run 2 is reported as a follow-up test added after run 1, next to the run 1 result.

### 2026-11-20: data change before run 3 (runs 1 and 2 kept)

- **Run 2 result (kept):** beats the vendor-style list (pooled 1.65x, 4 of 4 tiers); cost-of-living claim not met (test ROC AUC 0.5732 with price features, 0.5761 without); 8 cohorts meet the growth rule. Evidence: `evidence/*_run2.txt`.
- **Change:** 355 synthetic customers matching the Gold grocery segment are added (Greensboro 120, Winston-Salem 120, Apex 60, Holly Springs 55) so the segment is more visible in Genie and the app. Purpose is demo visibility, not the claims; the bars in sections 6 to 10 are unchanged.
- Run 3 results are reported as on revised data, next to runs 1 and 2.

### 2026-11-20: data change before run 4 (runs 1 to 3 kept)

- **Run 3 result (kept):** beats the vendor-style list (pooled 1.74x, 4 of 4 tiers); cost-of-living claim met (test ROC AUC 0.5866 vs 0.5728, +0.0138) after not being met in runs 1 and 2. The gap is within chance variation for a test set of about 3,800 qualified offers, so across runs the cost-of-living result is treated as inconclusive. Evidence: `evidence/*_run3.txt`.
- **Change:** 622 more Gold segment customers in Apex and 514 in Holly Springs (author's request, demo visibility); income for the Apex and Holly Springs boost set to $75,000 to $125,000 to match the mass affluent band for those suburbs. Bars unchanged.

### 2026-11-23: rule change before run 5 (runs 1 to 4 and the end-to-end rerun kept)

- **Result before the change (kept):** the end-to-end rerun of run 4's data gave the same results as run 4 (pooled 1.56x, 3 of 4 tiers; cost-of-living +0.0136; judge 99.5% / 100% / 100%). Evidence: `evidence/*_final_before_715.txt`, `evidence/11_genai_judge_run6.txt`.
- **Change:** the Platinum card's minimum credit score is lowered from 750 to 715 (author's request, a product rule). This changes which customers qualify for Platinum and the Platinum balance transfer segment, so the data is regenerated and every stage rerun. Bars unchanged.
- Run 5 results are reported next to runs 1 to 4.

### 2026-11-23: design and protocol change before run 6 (runs 1 to 5 kept)

- **Run 5 result (kept):** beats the vendor-style list 2.47x, 4 of 4 tiers; cost-of-living not met (-0.0018); 1 cohort met the growth rule. Evidence: `evidence/*` as committed at the run 5 commit.
- **Data and campaign design changes (author's choices):** the campaign window is extended to 36 months (November 2023 to October 2026) in 12 quarterly drives; customers receive 1 to 4 offers (mean 2), at most one per drive, none after accepting a card; a repeat offer of a declined tier converts at 70% (not applied to the featured segment rules); the featured Gold and Platinum segments rise across three years; a new gasoline rule for Cashback offers (see `DATA_DESIGN.md`). Bug fixed: offers and balances no longer occur before a customer joined the bank (in runs 1 to 5, about 17,400 customers who joined after November 2024 could receive offers or balances before joining).
- **Protocol changes:**
  - Section 2 (split): train = 80% of customers (same hash) in months 1 to 24 (years 1 and 2); test = the other 20% in months 25 to 36 (year 3).
  - Section 3 (timing): the customer's earlier offers (count, and count for the same card) are features; they are known at the time of each offer.
  - Section 8 (cohort growth): periods are campaign years. Growing above 10% a year = year 2 vs year 1 above 10% (training) and year 3 vs year 2 above 10% (test), at least 200 qualified offers in each year. Results by quarterly drive are reported, not claimed.
  - All bars (sections 6, 7, 9, 10) are unchanged.
- Run 6 results are reported next to runs 1 to 5.
