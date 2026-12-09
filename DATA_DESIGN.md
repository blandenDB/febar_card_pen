# Synthetic data design

How the synthetic Arkterus Bank dataset is built. All customers are synthetic; there are no names, email addresses or phone numbers. The generator in `src/data/` implements these rules, and `evidence/` records the counts from each run.

## 1. Population

- **Source (run 7b, `source/profile_20261208`; run 7 used `profile_20261207` with 381,230 customers):** a synthetic demographic profile and monthly deposit history authored for this demo: 381,012 customers in North Carolina and South Carolina (18 cities, 39 ZIPs), one row per customer per month-end from January 2021 (or the month they joined) to October 2026. Columns used: profile attributes, geo designation (Urban Core, Urban/Suburban, Suburban, Small City, Exurban, Resort/Coastal, College Town), income band, credit tier, generation, move-in year, and monthly checking, savings, money market and CD balances, checking deposits and checking net flow (credits minus debits).
- **No added or adjusted customers** from run 7. Earlier runs added 6,250 customers and adjusted about 226 for the segments that run 7 removes (see the run 6 version of this file in git history).
- **Generations** use the source profile's bands (age on 2026-10-31): Gen Z under 30, Millennials 30 to 46, Gen X 47 to 60, Boomers 61 to 68, Silent 69 and over.
- **Income bands:** low under $50,000, medium $50,000 to $149,999, high $150,000 to $299,999, ultra-high $300,000 and up. **Credit tiers:** subprime under 600, near prime 600 to 649, prime 650 to 749, super prime 750 and up.
- Column `record_origin` is `source` for every customer.

## 2. Cleanup

- City spelling standardized ("Winston-Salem").
- Chapel Hill household payments (missing) filled from Raleigh's median for the same employment status, within plus or minus 20% (student $405 to $607, employed $732 to $1,098, self-employed $746 to $1,120, unemployed $1,075 to $1,613, retired $1,101 to $1,651).
- Other zero payments stay at 0: these customers have no mortgage or rent payment (home paid off, or someone else pays their rent).

## 2a. Two source systems

- Customer data comes from the customer system (ecif) and campaign data from the campaign system (crm), each landing as daily files at 12:01 am.
- crm uses its own customer key; a cross-reference table maps it to the ecif customer ID.
- Both systems use the same card names: Silver, Gold, Platinum, Cashback.

## 3. Accounts and balances

- One account per product a customer holds (checking, savings, money market, CD), opened in the first month the product appears (on the joining date if held from January 2021); closed if not held in October 2026.
- Monthly balances, checking deposits and checking net flow come from the source history; one balance file per month, January 2021 to October 2026.
- **Seasonal pattern in the source (run 7b):** checking rises with tax refunds in March and April and is spent down May to July, so 3-month negative runs cluster at the end of July. For Millennials, medium income, Prime in Urban/Suburban, Small City, Exurban and Suburban, part of those runs come later instead: August to October (back-to-school spending, summer electricity) for 25% of the group in 2022 rising to 33% in 2026, and November to January (holiday spending, January bills) for 15% rising to 22%. These customers keep the April refund; 30% spend it in May and 30% over May and June (a 1 or 2-month shortfall), and 40% bank it. The suburbs are a larger share of the population than in run 7 (Suburban about 30% of customers, Urban Core about 20%).
- **Cash-flow strain:** the pipeline counts the months in a row a customer's checking net flow is negative (outflows above inflows); a zero or positive month ends the run. Offers use the count at the month-end before the offer.

## 4. Campaigns

- **Window:** 58 months, January 2022 to October 2026, in 20 calendar-quarter drives (drive 1 is January to March 2022; drive 20 is October 2026 only). 2021 is balance history only, so every offer has a full count of months of negative net flow.
- **Offers:** one offer per drive from the first drive that starts after the customer joined, until the customer accepts a card (they then hold a bank card). 380,044 customers receive at least one offer.
- **Offer choice:** weighted among the offers the customer qualifies for (Gold groceries 40%, Cashback 25%, Silver 15%, Platinum balance transfer 10%, Platinum travel and entertainment 10%); 12% of offers are sent without regard to qualification.
- **Card rules (no deposit minimum for any card from run 7; income ranges from run 7b, so Silver, Gold and Cashback also have a maximum):**

| Card | Min credit score | Annual income | Offer |
|---|---|---|---|
| Silver | 600 | $40,000 to $60,000 | 0% balance transfer for 6 months |
| Gold | 650 | $50,000 to $750,000 | 5% cashback on groceries for 12 months |
| Platinum | 715 | $150,000 and up | 0% balance transfer for 12 months; separate 5% cashback on travel and entertainment |
| Cashback | 600 | $50,000 to $79,999 | 3% cashback on all purchases for 6 months |

Columns generated per solicitation: date sent, card, offer, accepted or declined. The training set is 80% of customers.

## 5. Acceptance patterns

- **Baseline:** about 3% overall. Platinum offers 3% to 4%; Silver, Gold and Cashback 2.5% to 3.5%.
- **Cost-of-living cohort (the one designed scenario):** Millennials and Gen X, medium and high income, Prime and Near Prime, outside Urban Core, on offers they qualify for. Each group gets a share of the lift above the 3% baseline:

| Group | Share | Geography | Share |
|---|---|---|---|
| Millennial, medium income | 100% | Suburban, Urban/Suburban, Small City | 100% |
| Gen X, medium income | 70% | Exurban, Resort/Coastal, College Town | 50% |
| Millennial, high income | 60% | Urban Core | none |
| Gen X, high income | 45% | | |

- **Gold groceries by cash-flow strain** (full-share group, before the mover boost):

| Months of strain | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|
| 0 | 3% | 3% | 3% | 3% | 3% |
| 1 | 4.5% | 5.0% | 5.5% | 6.0% | 6.5% |
| 2 | 6% | 7% | 8% | 9% | 10% |
| 3 | 6.4% | 8.3% | 10.1% | 12.0% | 13.8% |
| 4 or more | 5.2% | 5.9% | 6.6% | 7.3% | 8.0% |

The curves are defined from a 2021 starting point (1 month 4%, 2 months 5%, 3 months 4.5%, 4 or more 4.5%); 2021 itself has no offers.

- **Recent movers:** the rate is multiplied by 1.3 for customers in their home 0 years, falling evenly to 1.2 at the year's top residency (2022: 0 to 2 years; 2023: 0 to 3; ... 2026: 0 to 6), so recent movers with 3 months of strain reach about 18% in 2026. No rate exceeds 18%.
- **Essentials versus discretionary:** in the same cohort, Cashback (all purchases) gets a third of the Gold lift and Silver balance transfer half; Platinum travel and entertainment falls from 2.7% (2022) to 1.5% (2026). Near Prime customers qualify only for Silver and Cashback, so their strain shows there.
- No designed scenario uses marital status (fair lending review). Generation is used to shape the synthetic data only; the model never sees it.

## 6. Public macro data

Monthly series from January 2019 to October 2026 at metro or state level: gasoline prices, new and used vehicle prices, food at home, and other staples and discretionary price indexes. Source and download method are set in `BUILD_PLAN.md`.
