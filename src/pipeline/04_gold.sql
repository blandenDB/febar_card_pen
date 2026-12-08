-- Gold: business-ready tables for the CDO, Genie, the model and the app.

CREATE OR REFRESH MATERIALIZED VIEW gold_features
COMMENT 'One row per solicitation: point-in-time features and the accepted label. Includes protected attributes for fairness monitoring only; the model reads v_model_features, which excludes them.'
AS
SELECT
  s.solicitation_id, s.customer_id, s.offer_code, s.card_product, s.sent_date, s.sent_month, s.campaign_month, s.campaign_year, s.drive,
  s.prior_offers, s.prior_same_tier_offers,
  s.qualified, s.accepted,
  -- profile (static ecif attributes)
  c.city, c.state, c.zip_code, c.campaign_region, c.market_type, c.geo_designation, c.low_cost_market, c.urban_suburban, c.mass_affluent,
  c.annual_income, c.income_band, c.credit_score, c.credit_tier, c.monthly_household_pmt, c.own_rent_home, c.employment_status,
  c.residence_year, greatest(year(s.sent_date) - c.residence_year, 0) AS years_at_residence,
  datediff(s.sent_date, c.customer_since) / 365.25 AS tenure_years,
  c.preferred_channel, s.channel,
  -- accounts and balances known before the solicitation month
  coalesce(acc.n_accounts, 0) AS n_accounts, coalesce(acc.has_savings, false) AS has_savings,
  coalesce(acc.has_money_market, false) AS has_money_market,
  s.avg6_total_balance,
  -- checking cash flow at the prior month-end: consecutive months with outflows above inflows (run 7)
  coalesce(pb.neg_net_flow_run_months, 0) AS neg_net_flow_run_prior, pb.checking_net_flow AS checking_net_flow_prior,
  -- public prices, as published one month before the solicitation month
  m.food_at_home_3m_change, m.gasoline_3m_change, m.cpi_all_items_yoy, m.used_vehicles_yoy, m.new_vehicles_yoy,
  m.gasoline_usd_per_gallon, m.cpi_interpolated,
  -- house prices, three months behind (quarterly publication)
  h.house_price_yoy,
  -- protected attributes (fairness monitor only)
  c.age - floor(datediff(DATE'2026-11-01', s.sent_date) / 365) AS age_at_solicitation,
  c.generation, c.marital_status, c.gender,
  c.record_origin
FROM silver_solicitations s
JOIN silver_customers c ON c.customer_id = s.customer_id
LEFT JOIN (
  SELECT s2.solicitation_id, count(*) AS n_accounts, count_if(a.product = 'savings') > 0 AS has_savings,
         count_if(a.product = 'money_market') > 0 AS has_money_market
  FROM silver_solicitations s2 JOIN silver_accounts a ON a.customer_id = s2.customer_id AND a.open_date < s2.sent_month
  GROUP BY s2.solicitation_id
) acc ON acc.solicitation_id = s.solicitation_id
LEFT JOIN silver_balances_monthly pb ON pb.customer_id = s.customer_id AND pb.month = add_months(s.sent_month, -1)
LEFT JOIN silver_macro_monthly m ON m.metro_area = c.metro_area AND m.month = add_months(s.sent_month, -1)
LEFT JOIN silver_macro_monthly h ON h.metro_area = c.metro_area AND h.month = add_months(s.sent_month, -3);

CREATE OR REFRESH MATERIALIZED VIEW gold_penetration_by_tier
COMMENT 'Card Product Penetration Rate by Tier: one row per month x city x tier x generation x market type x geo designation x income band x credit tier x mass affluent x cash-flow strain (months in a row of negative checking net flow at the prior month-end: 0, 1, 2, 3, 4+) x moved in since 2020; accepted offers / qualified customers targeted'
AS SELECT
  s.sent_month AS month, c.city, c.market_type, c.geo_designation, s.card_product AS tier, c.generation, c.income_band, c.credit_tier, c.mass_affluent,
  CASE WHEN coalesce(pb.neg_net_flow_run_months, 0) >= 4 THEN '4+' ELSE CAST(coalesce(pb.neg_net_flow_run_months, 0) AS STRING) END AS cash_flow_strain_months,
  coalesce(c.residence_year >= 2020, false) AS moved_since_2020,
  count(*) AS targeted,
  count_if(s.qualified) AS qualified_targeted,
  count_if(s.accepted) AS new_cards,
  count_if(s.accepted AND s.qualified) AS accepted_qualified,
  try_divide(count_if(s.accepted AND s.qualified), count_if(s.qualified)) AS penetration_rate
FROM silver_solicitations s JOIN silver_customers c ON c.customer_id = s.customer_id
LEFT JOIN silver_balances_monthly pb ON pb.customer_id = s.customer_id AND pb.month = add_months(s.sent_month, -1)
GROUP BY ALL;

CREATE OR REFRESH MATERIALIZED VIEW gold_cohort_growth
COMMENT 'One row per cohort (generation x geo designation x income band x tier): qualified acceptance by calendar year 2022 to 2026 (2026 is January to October) and January to October 2025; growth_train = 2025 vs 2024 (training years), growth_test = January to October 2026 vs January to October 2025 (test); growing_above_10pct when both exceed 10% with at least 200 qualified offers in each of the four periods (EVAL_PROTOCOL.md section 8, as changed before run 7)'
AS
WITH p AS (
  SELECT c.generation, c.geo_designation, c.income_band, s.card_product AS tier, year(s.sent_month) AS yr, month(s.sent_month) <= 10 AS jan_oct,
         count(*) AS n, sum(CAST(s.accepted AS INT)) AS acc
  FROM silver_solicitations s JOIN silver_customers c ON c.customer_id = s.customer_id
  WHERE s.qualified
  GROUP BY ALL
),
w AS (
  SELECT generation, geo_designation, income_band, tier,
    sum(CASE WHEN yr = 2022 THEN n END) AS n_2022, try_divide(sum(CASE WHEN yr = 2022 THEN acc END), sum(CASE WHEN yr = 2022 THEN n END)) AS rate_2022,
    sum(CASE WHEN yr = 2023 THEN n END) AS n_2023, try_divide(sum(CASE WHEN yr = 2023 THEN acc END), sum(CASE WHEN yr = 2023 THEN n END)) AS rate_2023,
    sum(CASE WHEN yr = 2024 THEN n END) AS n_2024, try_divide(sum(CASE WHEN yr = 2024 THEN acc END), sum(CASE WHEN yr = 2024 THEN n END)) AS rate_2024,
    sum(CASE WHEN yr = 2025 THEN n END) AS n_2025, try_divide(sum(CASE WHEN yr = 2025 THEN acc END), sum(CASE WHEN yr = 2025 THEN n END)) AS rate_2025,
    sum(CASE WHEN yr = 2025 AND jan_oct THEN n END) AS n_2025_jan_oct,
    try_divide(sum(CASE WHEN yr = 2025 AND jan_oct THEN acc END), sum(CASE WHEN yr = 2025 AND jan_oct THEN n END)) AS rate_2025_jan_oct,
    sum(CASE WHEN yr = 2026 THEN n END) AS n_2026, try_divide(sum(CASE WHEN yr = 2026 THEN acc END), sum(CASE WHEN yr = 2026 THEN n END)) AS rate_2026
  FROM p GROUP BY ALL
)
SELECT *,
  try_divide(rate_2025, rate_2024) - 1 AS growth_train,
  try_divide(rate_2026, rate_2025_jan_oct) - 1 AS growth_test,
  coalesce(try_divide(rate_2025, rate_2024) - 1 > 0.10 AND try_divide(rate_2026, rate_2025_jan_oct) - 1 > 0.10
           AND least(n_2024, n_2025, n_2025_jan_oct, n_2026) >= 200, false) AS growing_above_10pct
FROM w;

CREATE OR REFRESH MATERIALIZED VIEW gold_cohort_acceptance
COMMENT 'One row per cohort (generation x geo designation x income band x credit tier x tier): qualified offers, new cards and acceptance over the whole window (January 2022 to October 2026) and by calendar year; accepting_5pct_or_more marks cohorts accepting at 5% or more over the whole window with at least 200 qualified offers, well above the 3% baseline (EVAL_PROTOCOL.md 2026-12-08 run 7b note)'
AS
WITH p AS (
  SELECT c.generation, c.geo_designation, c.income_band, c.credit_tier, s.card_product AS tier, year(s.sent_month) AS yr,
         count(*) AS n, count_if(s.accepted) AS acc
  FROM silver_solicitations s JOIN silver_customers c ON c.customer_id = s.customer_id
  WHERE s.qualified
  GROUP BY ALL
)
SELECT generation, geo_designation, income_band, credit_tier, tier,
  sum(n) AS qualified_offers, sum(acc) AS new_cards, try_divide(sum(acc), sum(n)) AS acceptance_rate,
  try_divide(sum(CASE WHEN yr = 2022 THEN acc END), sum(CASE WHEN yr = 2022 THEN n END)) AS rate_2022,
  try_divide(sum(CASE WHEN yr = 2023 THEN acc END), sum(CASE WHEN yr = 2023 THEN n END)) AS rate_2023,
  try_divide(sum(CASE WHEN yr = 2024 THEN acc END), sum(CASE WHEN yr = 2024 THEN n END)) AS rate_2024,
  try_divide(sum(CASE WHEN yr = 2025 THEN acc END), sum(CASE WHEN yr = 2025 THEN n END)) AS rate_2025,
  try_divide(sum(CASE WHEN yr = 2026 THEN acc END), sum(CASE WHEN yr = 2026 THEN n END)) AS rate_2026,
  coalesce(sum(n) >= 200 AND try_divide(sum(acc), sum(n)) >= 0.05, false) AS accepting_5pct_or_more
FROM p GROUP BY ALL;

CREATE OR REFRESH MATERIALIZED VIEW gold_cash_flow_strain
COMMENT 'Cash-flow strain: qualified acceptance by offer, year and months in a row of negative checking net flow at the prior month-end (0, 1, 2, 3, 4+), for the middle and upper middle class suburban cohort (Millennials and Gen X, medium and high income, Suburban, Urban/Suburban and Small City) and for everyone else; totals only (EVAL_PROTOCOL.md follow-up 2)'
AS
SELECT
  CASE WHEN c.generation IN ('millennial', 'gen_x') AND c.income_band IN ('medium', 'high')
            AND c.geo_designation IN ('Suburban', 'Urban/Suburban', 'Small City') THEN 'suburban_middle_class' ELSE 'everyone_else' END AS segment,
  s.offer_code, s.card_product AS tier, year(s.sent_month) AS year,
  CASE WHEN coalesce(pb.neg_net_flow_run_months, 0) >= 4 THEN '4+' ELSE CAST(coalesce(pb.neg_net_flow_run_months, 0) AS STRING) END AS cash_flow_strain_months,
  count(*) AS qualified_targeted, count_if(s.accepted) AS new_cards,
  try_divide(count_if(s.accepted), count(*)) AS penetration_rate
FROM silver_solicitations s
JOIN silver_customers c ON c.customer_id = s.customer_id
LEFT JOIN silver_balances_monthly pb ON pb.customer_id = s.customer_id AND pb.month = add_months(s.sent_month, -1)
WHERE s.qualified
GROUP BY ALL;

CREATE OR REFRESH MATERIALIZED VIEW gold_next_campaign_features
COMMENT 'Next campaign (November 2026, campaign month 59, drive 20): one row per customer x offer the customer qualifies for today, for customers who have not accepted a card, with the same point-in-time features as gold_features. Includes protected attributes for fairness monitoring only; the model reads v_next_campaign_features.'
AS
WITH c AS (SELECT * FROM silver_customers WHERE customer_id NOT IN (SELECT customer_id FROM silver_solicitations WHERE accepted)),
hist AS (SELECT customer_id, card_product, count(*) AS n FROM silver_solicitations GROUP BY ALL),
hist_total AS (SELECT customer_id, count(*) AS n FROM silver_solicitations GROUP BY customer_id),
avg6 AS (
  SELECT customer_id, avg(total_balance) AS avg6_total_balance FROM silver_balances_monthly
  WHERE month >= DATE'2026-05-01' AND month < DATE'2026-11-01' GROUP BY customer_id
),
acc AS (
  SELECT customer_id, count(*) AS n_accounts, count_if(product = 'savings') > 0 AS has_savings,
         count_if(product = 'money_market') > 0 AS has_money_market
  FROM silver_accounts WHERE open_date < DATE'2026-11-01' GROUP BY customer_id
),
offers AS (SELECT DISTINCT offer_code, card_product FROM silver_campaigns)
SELECT
  concat(c.customer_id, '-', o.offer_code) AS target_id, c.customer_id, o.offer_code, o.card_product,
  DATE'2026-11-01' AS sent_month, 59 AS campaign_month, 5 AS campaign_year, 20 AS drive,
  CAST(coalesce(htot.n, 0) AS INT) AS prior_offers,
  CAST(coalesce(ht.n, 0) AS INT) AS prior_same_tier_offers,
  c.city, c.state, c.zip_code, c.campaign_region, c.market_type, c.geo_designation, c.low_cost_market, c.urban_suburban, c.mass_affluent,
  c.annual_income, c.income_band, c.credit_score, c.credit_tier, c.monthly_household_pmt, c.own_rent_home, c.employment_status,
  c.residence_year, greatest(2026 - c.residence_year, 0) AS years_at_residence,
  datediff(DATE'2026-11-01', c.customer_since) / 365.25 AS tenure_years, c.preferred_channel,
  coalesce(acc.n_accounts, 0) AS n_accounts, coalesce(acc.has_savings, false) AS has_savings,
  coalesce(acc.has_money_market, false) AS has_money_market, a.avg6_total_balance,
  coalesce(pb.neg_net_flow_run_months, 0) AS neg_net_flow_run_prior, pb.checking_net_flow AS checking_net_flow_prior,
  m.food_at_home_3m_change, m.gasoline_3m_change, m.cpi_all_items_yoy, m.used_vehicles_yoy, m.new_vehicles_yoy,
  m.gasoline_usd_per_gallon, m.cpi_interpolated, h.house_price_yoy,
  c.age AS age_at_solicitation, c.generation, c.marital_status, c.gender
FROM c
CROSS JOIN offers o
JOIN silver_card_rules r ON r.card_product = o.card_product
LEFT JOIN avg6 a ON a.customer_id = c.customer_id
LEFT JOIN acc ON acc.customer_id = c.customer_id
LEFT JOIN hist ht ON ht.customer_id = c.customer_id AND ht.card_product = o.card_product
LEFT JOIN hist_total htot ON htot.customer_id = c.customer_id
LEFT JOIN silver_balances_monthly pb ON pb.customer_id = c.customer_id AND pb.month = DATE'2026-10-01'
LEFT JOIN silver_macro_monthly m ON m.metro_area = c.metro_area AND m.month = DATE'2026-10-01'
LEFT JOIN silver_macro_monthly h ON h.metro_area = c.metro_area AND h.month = DATE'2026-08-01'
WHERE c.credit_score >= r.min_credit_score AND c.annual_income >= r.min_income AND c.annual_income <= coalesce(r.max_income, c.annual_income)
  AND coalesce(a.avg6_total_balance, 0) >= r.min_avg6_deposit;
