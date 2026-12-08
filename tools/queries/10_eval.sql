-- title: EVAL_PROTOCOL.md results (sections 6 and 7), table cards_eval_results
SELECT tier, n_test, top20_n, base_rate, model_top20_rate, baseline_top20_rate, model_no_macro_top20_rate, ratio_vs_baseline FROM c360_bank.cards.cards_eval_results ORDER BY tier;
SELECT DISTINCT pooled_model_top20_rate, pooled_baseline_top20_rate, pooled_ratio, tiers_at_or_above_baseline, auc_pooled, auc_pooled_no_macro,
  round(auc_pooled - auc_pooled_no_macro, 4) AS auc_gain_from_prices, claim_beats_vendor_style_list, claim_cost_of_living, mlflow_run_id, evaluated_at FROM c360_bank.cards.cards_eval_results;
-- title: Cohort growth (section 8): cohorts with at least 200 qualified offers per period, and how many grow above 10% a year
SELECT count(*) AS cohorts, count_if(least(n_2024, n_2025, n_2025_jan_oct, n_2026) >= 200) AS cohorts_with_enough_volume,
  count_if(growing_above_10pct) AS growing_above_10pct FROM c360_bank.cards.gold_cohort_growth;
-- title: High-acceptance marker (run 7b note): cohorts (generation x geo x income band x credit tier x tier) accepting at 5% or more over January 2022 to October 2026, at least 200 qualified offers
SELECT count(*) AS cohorts, count_if(qualified_offers >= 200) AS cohorts_with_enough_volume, count_if(accepting_5pct_or_more) AS accepting_5pct_or_more
FROM c360_bank.cards.gold_cohort_acceptance;
-- title: Cohorts accepting at 5% or more (largest 12 by offers)
SELECT concat_ws(' / ', generation, geo_designation, income_band, credit_tier, tier) AS cohort, qualified_offers, new_cards, round(acceptance_rate, 4) AS rate,
  round(rate_2022, 4) r2022, round(rate_2024, 4) r2024, round(rate_2026, 4) r2026
FROM c360_bank.cards.gold_cohort_acceptance WHERE accepting_5pct_or_more ORDER BY qualified_offers DESC LIMIT 12;
-- title: The planted cohort's Gold rows (Millennial and Gen X, medium and high income, Prime, Suburban / Urban-Suburban / Small City)
SELECT concat_ws(' / ', generation, geo_designation, income_band) AS cohort, qualified_offers, round(acceptance_rate, 4) AS rate, accepting_5pct_or_more AS at_5pct
FROM c360_bank.cards.gold_cohort_acceptance WHERE tier = 'Gold' AND credit_tier = 'prime' AND generation IN ('millennial','gen_x') AND income_band IN ('medium','high')
  AND geo_designation IN ('Suburban','Urban/Suburban','Small City') ORDER BY rate DESC;
-- title: Follow-up 2a (added after the run 7 result): cash-flow strain model test, pooled test AUC with and without the two cash-flow features (bar +0.01)
SELECT DISTINCT auc_pooled, auc_pooled_no_cash_flow, round(auc_pooled - auc_pooled_no_cash_flow, 4) AS auc_gain_from_cash_flow, claim_cash_flow_strain FROM c360_bank.cards.cards_eval_results;
-- title: Follow-up 2b (added after the run 7 result): suburban middle class, Gold groceries, January to October 2026, 3 months vs 0 months of strain (bar 1.5x, at least 200 offers each)
WITH r AS (
  SELECT sum(CASE WHEN cash_flow_strain_months = '3' THEN qualified_targeted END) AS n_3m, sum(CASE WHEN cash_flow_strain_months = '3' THEN new_cards END) AS acc_3m,
         sum(CASE WHEN cash_flow_strain_months = '0' THEN qualified_targeted END) AS n_0m, sum(CASE WHEN cash_flow_strain_months = '0' THEN new_cards END) AS acc_0m
  FROM c360_bank.cards.gold_cash_flow_strain WHERE segment = 'suburban_middle_class' AND offer_code = 'GLD_GROC5' AND year = 2026
)
SELECT n_3m, round(acc_3m / n_3m, 4) AS rate_3m, n_0m, round(acc_0m / n_0m, 4) AS rate_0m, round((acc_3m / n_3m) / (acc_0m / n_0m), 3) AS ratio_3m_vs_0m,
  ((acc_3m / n_3m) / (acc_0m / n_0m) >= 1.5 AND least(n_3m, n_0m) >= 200) AS claim_met FROM r;
-- title: Gold groceries acceptance by months of cash-flow strain and year: suburban middle class versus everyone else
SELECT segment, cash_flow_strain_months AS strain,
  round(sum(CASE WHEN year = 2022 THEN new_cards END) / sum(CASE WHEN year = 2022 THEN qualified_targeted END), 4) y2022,
  round(sum(CASE WHEN year = 2023 THEN new_cards END) / sum(CASE WHEN year = 2023 THEN qualified_targeted END), 4) y2023,
  round(sum(CASE WHEN year = 2024 THEN new_cards END) / sum(CASE WHEN year = 2024 THEN qualified_targeted END), 4) y2024,
  round(sum(CASE WHEN year = 2025 THEN new_cards END) / sum(CASE WHEN year = 2025 THEN qualified_targeted END), 4) y2025,
  round(sum(CASE WHEN year = 2026 THEN new_cards END) / sum(CASE WHEN year = 2026 THEN qualified_targeted END), 4) y2026,
  sum(qualified_targeted) n
FROM c360_bank.cards.gold_cash_flow_strain WHERE offer_code = 'GLD_GROC5' GROUP BY 1, 2 ORDER BY 1 DESC, 2;
