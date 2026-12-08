-- title: Cost-of-living cohort (run 7: Millennial and Gen X, medium and high income, Prime and Near Prime, Suburban / Urban-Suburban / Small City): Gold qualified acceptance by months of negative checking net flow and year
SELECT year(sent_month) AS year, CASE WHEN neg_net_flow_run_prior >= 4 THEN '4+' ELSE CAST(neg_net_flow_run_prior AS STRING) END AS strain_months,
  count(*) n, round(avg(CAST(accepted AS INT)), 4) acceptance
FROM c360_bank.cards.gold_features
WHERE offer_code = 'GLD_GROC5' AND qualified AND generation IN ('millennial','gen_x') AND income_band IN ('medium','high')
  AND credit_tier IN ('prime','near_prime') AND geo_designation IN ('Suburban','Urban/Suburban','Small City')
GROUP BY ALL ORDER BY 1, 2;
-- title: Same cohort, 3 months of strain: recent movers (in the home since 2020) versus others, Gold groceries, by year
SELECT year(sent_month) AS year, residence_year >= 2020 AS moved_since_2020, count(*) n, round(avg(CAST(accepted AS INT)), 4) acceptance
FROM c360_bank.cards.gold_features
WHERE offer_code = 'GLD_GROC5' AND qualified AND neg_net_flow_run_prior = 3 AND generation IN ('millennial','gen_x') AND income_band IN ('medium','high')
  AND credit_tier IN ('prime','near_prime') AND geo_designation IN ('Suburban','Urban/Suburban','Small City')
GROUP BY ALL ORDER BY 1, 2;
-- title: Essentials versus discretionary: same cohort (any strain), qualified acceptance by offer and year
SELECT offer_code, year(sent_month) AS year, count(*) n, round(avg(CAST(accepted AS INT)), 4) acceptance
FROM c360_bank.cards.gold_features
WHERE qualified AND generation IN ('millennial','gen_x') AND income_band IN ('medium','high')
  AND credit_tier IN ('prime','near_prime') AND geo_designation IN ('Suburban','Urban/Suburban','Small City')
GROUP BY ALL ORDER BY 1, 2;
-- title: Gold groceries, 3 months of strain, 2026, same groups: acceptance by geo designation
SELECT geo_designation, count(*) n, round(avg(CAST(accepted AS INT)), 4) acceptance
FROM c360_bank.cards.gold_features
WHERE offer_code = 'GLD_GROC5' AND qualified AND neg_net_flow_run_prior = 3 AND year(sent_month) = 2026
  AND generation IN ('millennial','gen_x') AND income_band IN ('medium','high') AND credit_tier IN ('prime','near_prime')
GROUP BY 1 ORDER BY 1;
-- title: Everyone else (outside the cohort): qualified acceptance by card
SELECT card_product, count(*) n, round(avg(CAST(accepted AS INT)), 4) acceptance
FROM c360_bank.cards.gold_features
WHERE qualified AND NOT (generation IN ('millennial','gen_x') AND income_band IN ('medium','high') AND credit_tier IN ('prime','near_prime')
  AND geo_designation <> 'Urban Core')
GROUP BY 1 ORDER BY 1;
-- title: Offers per customer (one per drive until a card is accepted)
SELECT count(DISTINCT customer_id) customers, count(*) offers, round(count(*) / count(DISTINCT customer_id), 1) offers_per_customer, max(prior_offers) + 1 max_offers FROM c360_bank.cards.gold_features;
