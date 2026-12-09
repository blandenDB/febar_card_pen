-- title: Serving copies in Unity Catalog (sources of the synced tables)
SELECT 'serving_target_list' t, count(*) n FROM c360_bank.cards.serving_target_list UNION ALL
SELECT 'serving_campaign_roster', count(*) FROM c360_bank.cards.serving_campaign_roster UNION ALL
SELECT 'serving_selection_mix', count(*) FROM c360_bank.cards.serving_selection_mix UNION ALL
SELECT 'serving_city_summary', count(*) FROM c360_bank.cards.serving_city_summary UNION ALL
SELECT 'serving_cohort_growth', count(*) FROM c360_bank.cards.serving_cohort_growth UNION ALL
SELECT 'serving_cohort_acceptance', count(*) FROM c360_bank.cards.serving_cohort_acceptance UNION ALL
SELECT 'serving_cohort_quarterly', count(*) FROM c360_bank.cards.serving_cohort_quarterly;
-- title: Target list by region and tier (what the campaign team reviews)
SELECT campaign_region, card_product, count(*) targets, count(explanation) with_explanation FROM c360_bank.cards.serving_target_list GROUP BY 1, 2 ORDER BY 1, 2;
-- title: Age-group selection mix shown on the review screen (Triangle region, Gold, summed over its cities)
WITH m AS (SELECT age_group, sum(qualified) qualified, sum(selected) selected FROM c360_bank.cards.serving_selection_mix
           WHERE campaign_region = 'Triangle' AND card_product = 'Gold' GROUP BY age_group)
SELECT age_group, qualified, selected, round(qualified / sum(qualified) OVER (), 3) share_of_qualified, round(selected / sum(selected) OVER (), 3) share_of_selected,
  round((selected / qualified) / max(selected / qualified) OVER (), 3) adverse_impact_ratio FROM m ORDER BY age_group;
