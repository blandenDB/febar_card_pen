-- Governed views and tags for c360_bank.cards (runs after the pipeline). Safe to rerun.

-- The targeting model reads only this view: no age, generation, marital status, gender
-- or date of birth (fair lending rule, EVAL_PROTOCOL.md section 4). Analysts and owners only.
CREATE OR REPLACE VIEW c360_bank.cards.v_model_features
COMMENT 'Model input: gold_features without protected attributes (age, generation, marital status, gender) or lineage flags; data owners and D&A analysts only'
AS SELECT solicitation_id, customer_id, offer_code, card_product, sent_date, sent_month, campaign_month, campaign_year, drive, prior_offers, prior_same_tier_offers, qualified, accepted,
  city, state, zip_code, campaign_region, market_type, geo_designation, low_cost_market, urban_suburban, mass_affluent,
  annual_income, income_band, credit_score, credit_tier, monthly_household_pmt, own_rent_home, employment_status, residence_year, years_at_residence,
  tenure_years, preferred_channel, channel, n_accounts, has_savings, has_money_market, avg6_total_balance,
  neg_net_flow_run_prior, checking_net_flow_prior,
  food_at_home_3m_change, gasoline_3m_change, cpi_all_items_yoy, used_vehicles_yoy, new_vehicles_yoy,
  gasoline_usd_per_gallon, cpi_interpolated, house_price_yoy
FROM c360_bank.cards.gold_features
WHERE c360_bank.cards.cards_is_analyst();

CREATE OR REPLACE VIEW c360_bank.cards.v_next_campaign_features
COMMENT 'Next campaign scoring input: gold_next_campaign_features without protected attributes; data owners and D&A analysts only'
AS SELECT target_id, customer_id, offer_code, card_product, sent_month, campaign_month, campaign_year, drive, prior_offers, prior_same_tier_offers,
  city, state, zip_code, campaign_region, market_type, geo_designation, low_cost_market, urban_suburban, mass_affluent,
  annual_income, income_band, credit_score, credit_tier, monthly_household_pmt, own_rent_home, employment_status, residence_year, years_at_residence,
  tenure_years, preferred_channel, n_accounts, has_savings, has_money_market, avg6_total_balance,
  neg_net_flow_run_prior, checking_net_flow_prior,
  food_at_home_3m_change, gasoline_3m_change, cpi_all_items_yoy, used_vehicles_yoy, new_vehicles_yoy,
  gasoline_usd_per_gallon, cpi_interpolated, house_price_yoy
FROM c360_bank.cards.gold_next_campaign_features
WHERE c360_bank.cards.cards_is_analyst();

-- Protected attributes, for the fairness monitor only. Analysts and owners only.
CREATE OR REPLACE VIEW c360_bank.cards.v_fairness_features
COMMENT 'Protected attributes per solicitation for fairness monitoring only (never a model input); data owners and D&A analysts only'
AS SELECT solicitation_id, customer_id, card_product, offer_code, campaign_month, qualified, accepted,
  age_at_solicitation, generation, marital_status, gender
FROM c360_bank.cards.gold_features
WHERE c360_bank.cards.cards_is_analyst();

-- The CDO's view: totals only. "New cards" counts accepted offers from qualified customers (cards that can be issued).
CREATE OR REPLACE VIEW c360_bank.cards.v_cdo_summary
COMMENT 'New cards and Card Product Penetration Rate (accepted qualified / qualified targeted) by month, city, tier, generation, geo designation, income band, credit tier, mass affluent flag, cash-flow strain months (0, 1, 2, 3, 4+ months in a row of negative checking net flow at the prior month-end) and moved-in-since-2020 flag; campaign_year is the calendar year (1 = 2022 to 5 = 2026), drive the calendar quarter from January 2022; totals only, no customer rows; data owners, D&A analysts and the CDO'
AS SELECT p.month,
  year(p.month) - 2021 AS campaign_year,
  CAST(ceil((months_between(p.month, DATE'2022-01-01') + 1) / 3.0) AS INT) AS drive,
  p.city, d.metro_area, r.campaign_region, p.market_type, p.geo_designation, p.tier, p.generation, p.income_band, p.credit_tier, p.mass_affluent,
  p.cash_flow_strain_months, p.moved_since_2020,
  sum(p.targeted) AS targeted, sum(p.qualified_targeted) AS qualified_targeted, sum(p.accepted_qualified) AS new_cards,
  try_divide(sum(p.accepted_qualified), sum(p.qualified_targeted)) AS penetration_rate
FROM c360_bank.cards.gold_penetration_by_tier p
LEFT JOIN c360_bank.cards.silver_city_dim d ON d.city = p.city
LEFT JOIN c360_bank.cards.silver_campaign_regions r ON r.city = p.city
WHERE c360_bank.cards.cards_current_persona() IN ('data_owner', 'dna_analyst', 'cdo')
GROUP BY ALL;

-- Public price data (South region CPI, Lower Atlantic gasoline, metro house prices); not customer data.
CREATE OR REPLACE VIEW c360_bank.cards.v_price_trends
COMMENT 'Monthly public price data by metro area: food at home and gasoline CPI (South region), gasoline dollars per gallon (Lower Atlantic), house price index (FHFA metro); October 2025 CPI interpolated (not published)'
AS SELECT month, metro_area, cpi_all_items, cpi_food_at_home, cpi_gasoline, gasoline_usd_per_gallon, cpi_used_vehicles, cpi_new_vehicles,
  food_at_home_3m_change, gasoline_3m_change, cpi_all_items_yoy, house_price_index, house_price_yoy, cpi_interpolated
FROM c360_bank.cards.silver_macro_monthly
WHERE month >= DATE'2020-01-01' AND c360_bank.cards.cards_current_persona() IN ('data_owner', 'dna_analyst', 'cdo');

CREATE OR REPLACE VIEW c360_bank.cards.v_cash_flow_strain
COMMENT 'Qualified acceptance by segment (suburban_middle_class or everyone_else), offer, year and cash-flow strain months (0, 1, 2, 3, 4+ months in a row of negative checking net flow at the prior month-end); totals only; data owners, D&A analysts and the CDO'
AS SELECT * FROM c360_bank.cards.gold_cash_flow_strain
WHERE c360_bank.cards.cards_current_persona() IN ('data_owner', 'dna_analyst', 'cdo');

CREATE OR REPLACE VIEW c360_bank.cards.v_cohort_growth
COMMENT 'Cohort acceptance growth (generation x geo designation x income band x tier), totals only; data owners, D&A analysts and the CDO'
AS SELECT * FROM c360_bank.cards.gold_cohort_growth
WHERE c360_bank.cards.cards_current_persona() IN ('data_owner', 'dna_analyst', 'cdo');

CREATE OR REPLACE VIEW c360_bank.cards.v_cohort_acceptance
COMMENT 'Cohort acceptance over the whole window (generation x geo designation x income band x credit tier x tier), totals only; accepting_5pct_or_more marks cohorts at 5% or more with at least 200 qualified offers; data owners, D&A analysts and the CDO'
AS SELECT * FROM c360_bank.cards.gold_cohort_acceptance
WHERE c360_bank.cards.cards_current_persona() IN ('data_owner', 'dna_analyst', 'cdo');

-- Tags. The shared metastore governs `pii` (allowed: ssn, address) and `data_classification`
-- (allowed: u-nnpi, cui, pii); protected attributes use our own key `cards_protected_attribute`.
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customer_identifiers SET TAGS ('data_classification' = 'pii');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customer_identifiers ALTER COLUMN address_token SET TAGS ('pii' = 'address');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customer_identifiers ALTER COLUMN ssn_last4_token SET TAGS ('pii' = 'ssn');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customers ALTER COLUMN date_of_birth SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customers ALTER COLUMN age SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customers ALTER COLUMN generation SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customers ALTER COLUMN marital_status SET TAGS ('cards_protected_attribute' = 'marital_status');
ALTER MATERIALIZED VIEW c360_bank.cards.silver_customers ALTER COLUMN gender SET TAGS ('cards_protected_attribute' = 'gender');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_features ALTER COLUMN age_at_solicitation SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_features ALTER COLUMN generation SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_features ALTER COLUMN marital_status SET TAGS ('cards_protected_attribute' = 'marital_status');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_features ALTER COLUMN gender SET TAGS ('cards_protected_attribute' = 'gender');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_next_campaign_features ALTER COLUMN age_at_solicitation SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_next_campaign_features ALTER COLUMN generation SET TAGS ('cards_protected_attribute' = 'age');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_next_campaign_features ALTER COLUMN marital_status SET TAGS ('cards_protected_attribute' = 'marital_status');
ALTER MATERIALIZED VIEW c360_bank.cards.gold_next_campaign_features ALTER COLUMN gender SET TAGS ('cards_protected_attribute' = 'gender');
ALTER TABLE c360_bank.cards.cards_entitlements SET TAGS ('cards_sensitivity' = 'access_control');
