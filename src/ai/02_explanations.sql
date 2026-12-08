-- Plain-English explanations for the top targets of the next campaign, written by a foundation
-- model from the listed facts only (offer, card and the model's top three reasons).
-- Scope: top 20% of each tier, first 1,000 per tier. Idempotent: the table is rebuilt each run and
-- the explanation column of gold_target_scores is refreshed from it.

CREATE OR REPLACE TABLE c360_bank.cards.gold_target_explanations
COMMENT 'Explanation for each top target of the next campaign, written by databricks-claude-haiku-5-5 from the facts column only. Row filter by campaign region.'
AS
WITH t AS (
  SELECT s.target_id, s.campaign_region, s.card_product, s.offer_code, c.offer_description, r.annual_fee,
         concat_ws('; ',
           concat('meets the published ', s.card_product, ' card requirements (credit score ', r.min_credit_score, '+, income $',
                  format_number(r.min_income, 0), IF(r.max_income IS NULL, '+', concat(' to $', format_number(r.max_income, 0))), IF(r.min_avg6_deposit > 0, concat(', 6-month average deposits $', format_number(r.min_avg6_deposit, 0), '+'), ''), ')'),
           concat('ranked in the top ', CAST(ceil(100.0 * s.rank_in_tier / s.tier_size) AS INT), '% of qualified customers most likely to respond to ', s.card_product, ' offers'),
           concat('main factors behind that ranking: ', concat_ws(', ', s.reason_1, s.reason_2, s.reason_3))) AS facts
  FROM c360_bank.cards.gold_target_scores s
  JOIN c360_bank.cards.silver_campaigns c ON c.offer_code = s.offer_code
  JOIN c360_bank.cards.silver_card_rules r ON r.card_product = s.card_product
  WHERE s.top20 AND s.rank_in_tier <= 1000
),
prompts AS (
  SELECT *, concat(
    'You are briefing the credit card campaign team at a regional bank, who review each target before an offer is sent. ',
    'Offer: ', card_product, ' card (annual fee $', annual_fee, '), ', offer_description, '. ',
    'Facts about the customer (use only these; do not invent rates, amounts, promotions or other details): ', facts, '. ',
    'Reply in exactly this format and nothing else:\n',
    'Why: <one or two sentences explaining why this offer fits the customer; refer to the person as "the customer">\n',
    'Rules: Do not mention or hint at age, generation, life stage, marital status, family, children or gender. ',
    'Do not mention models, scores or probabilities. Do not say the customer is approved or creditworthy. ',
    'Explain the fit using the facts: the customer meets the card requirements and ranks among the most likely responders, ',
    'and name the customer facts behind that ranking. ',
    'Do not infer anything beyond the facts: nothing about ability to pay, affordability, absorbing the fee, spending habits, ',
    'existing balances or debts, financial needs or goals, or what the offer would help the customer do. ',
    'If a fact is about prices in the area, present it only as context (for example "prices have risen in the area"), ',
    'never as the reason the customer will accept. If the facts are few, write a shorter reason that only restates them.') AS prompt
  FROM t
),
gen AS (
  SELECT *, ai_query('databricks-claude-haiku-5-5', prompt, modelParameters => named_struct('max_tokens', 1000), failOnError => false) AS response
  FROM prompts
)
SELECT target_id, campaign_region, card_product, offer_code, facts, prompt,
       NULLIF(TRIM(regexp_replace(split(response.result, 'Rules:')[0], '\\s+', ' ')), '') AS explanation, response.errorMessage AS generation_error,
       'databricks-claude-haiku-5-5' AS llm_endpoint, current_timestamp() AS generated_at
FROM gen;

-- One retry for replies that came back incomplete (no closing punctuation); any still incomplete are
-- left blank so the app shows the reasons instead of a broken sentence.
MERGE INTO c360_bank.cards.gold_target_explanations e
USING (
  SELECT target_id, NULLIF(TRIM(regexp_replace(split(r.result, 'Rules:')[0], '\\s+', ' ')), '') AS retry_explanation
  FROM (SELECT target_id, ai_query('databricks-claude-haiku-5-5', prompt, modelParameters => named_struct('max_tokens', 1000), failOnError => false) AS r
        FROM c360_bank.cards.gold_target_explanations
        WHERE explanation IS NULL OR explanation NOT RLIKE '[.!?)]$')
) x ON e.target_id = x.target_id
WHEN MATCHED THEN UPDATE SET
  e.explanation = CASE WHEN x.retry_explanation RLIKE '[.!?)]$' THEN x.retry_explanation END,
  e.generation_error = CASE WHEN x.retry_explanation RLIKE '[.!?)]$' THEN 'retried once' ELSE 'incomplete after retry' END;

ALTER TABLE c360_bank.cards.gold_target_explanations SET ROW FILTER c360_bank.cards.cards_region_filter ON (campaign_region);
ALTER TABLE c360_bank.cards.gold_target_explanations ALTER COLUMN facts COMMENT 'Facts given to the model; the explanation must not go beyond these';

MERGE INTO c360_bank.cards.gold_target_scores s
USING c360_bank.cards.gold_target_explanations e ON s.target_id = e.target_id
WHEN MATCHED THEN UPDATE SET s.explanation = e.explanation;

-- Fail the task if more than 5% of generations errored, so a silent failure cannot pass as success.
SELECT IF(sum(IF(explanation IS NULL, 1, 0)) > 0.05 * count(*),
          raise_error(concat('Explanation generation failed for ', sum(IF(explanation IS NULL, 1, 0)), ' of ', count(*), ' rows')),
          concat('ok: ', count(explanation), ' of ', count(*), ' explanations generated; ', count_if(generation_error = 'retried once'), ' retried once; ', count_if(generation_error = 'incomplete after retry'), ' left blank')) AS generation_check
FROM c360_bank.cards.gold_target_explanations;
