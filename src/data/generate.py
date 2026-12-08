"""Generate the synthetic Arkterus Bank source files (rules in DATA_DESIGN.md).

Reads the authored synthetic customer profile and monthly deposit history (parquet) and the public
price CSVs from the seed volume, and writes the source-system files (ecif, crm, macro) to the raw
volume, plus generator ground truth to the seed volume. Deterministic for a given --seed.

Run as a serverless Python file task, or locally with --seed_dir/--raw_dir paths.
"""
import argparse
import json
import shutil
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

AS_OF = pd.Timestamp("2026-11-01")                          # extract date
WINDOW = pd.period_range("2021-01", "2026-10", freq="M")    # 70 months of balance history (run 7)
OFFER_START = 12  # offers from January 2022 (window month 12); 2021 is balance history only, so every offer has a full strain count
N_DRIVES = 20  # calendar-quarter drives: drive d covers window months 12+3d..14+3d; the last drive is October 2026 only
SOURCE = "source/profile_20261208"                               # authored synthetic profile and deposit history

TIERS = {  # min score, min income, min 6-month average deposit, max income (no deposit minimum from run 7; income maximums from run 7b)
    "Silver": (600, 40_000, 0, 60_000),        # 650 before run 7 (Near Prime is 600-649); max $60,000 from run 7b
    "Gold": (650, 50_000, 0, 750_000),         # 700 before run 7, 675 in run 7; max $750,000 from run 7b
    "Platinum": (715, 150_000, 0, None),       # $125,000 before run 7b
    "Cashback": (600, 50_000, 0, 79_999),      # 650 before run 7; max $79,999 from run 7b
}
OFFERS = {  # offer_code: (card, description, campaign_code)
    "SIL_BT6": ("Silver", "0% balance transfer for 6 months", "CMP-SIL-BT6"),
    "GLD_GROC5": ("Gold", "5% cashback on groceries for 12 months", "CMP-GLD-GROC5"),
    "PLT_BT12": ("Platinum", "0% balance transfer for 12 months", "CMP-PLT-BT12"),
    "PLT_TE5": ("Platinum", "5% cashback on travel and entertainment", "CMP-PLT-TE5"),
    "CB_ALL3": ("Cashback", "3% cashback on all purchases for 6 months", "CMP-CB-ALL3"),
}
OFFER_CODES = list(OFFERS)
OFFER_CARD = np.array([OFFERS[o][0] for o in OFFER_CODES])
# Offer mix among the tiers a customer qualifies for (Platinum split evenly between its two offers)
OFFER_WEIGHT = {"SIL_BT6": 0.15, "GLD_GROC5": 0.40, "PLT_BT12": 0.10, "PLT_TE5": 0.10, "CB_ALL3": 0.25}
UNTARGETED_SHARE = 0.12  # share of offers sent without regard to qualification

# Cost-of-living cohort (DATA_DESIGN 5): share of the acceptance lift above the 3% baseline
COHORT_WEIGHT = {("millennial", "medium"): 1.00, ("gen_x", "medium"): 0.70,
                 ("millennial", "high"): 0.60, ("gen_x", "high"): 0.45}
GEO_WEIGHT = {"Suburban": 1.0, "Urban/Suburban": 1.0, "Small City": 1.0,
              "Exurban": 0.5, "Resort/Coastal": 0.5, "College Town": 0.5}   # Urban Core: no lift
COHORT_TIERS = ("prime", "near_prime")
BASELINE = 0.03
YEARS = np.arange(2021, 2027)
# Gold groceries acceptance for the full-weight cohort, by checking negative-spread run (months) and year
RUN_RATE = {
    1: np.array([0.040, 0.045, 0.050, 0.055, 0.060, 0.065]),
    2: np.array([0.050, 0.060, 0.070, 0.080, 0.090, 0.100]),
    3: np.linspace(0.045, 0.180 / 1.3, 6),  # the pressure point: 4.5% (2021) to 13.8% (2026); recent movers (x1.2-1.3) reach the 18% cap
    4: np.linspace(0.045, 0.080, 6),       # 4 or more months: a broad, milder rise
}
RATE_CAP = 0.18
CASHBACK_SHARE = 1 / 3      # Cashback (all purchases) gets a third of the Gold lift
SILVER_SHARE = 0.5          # Silver balance transfer gets half of the Gold lift
TE_DECLINE = 0.015          # Platinum travel and entertainment falls from 3% (2021) to 1.5% (2026) for the cohort

CUSTOMER_COLS = ["customer_id", "date_of_birth", "city", "state", "zip_code", "country", "gender", "marital_status",
                 "employment_status", "own_rent_home", "residency_duration_yrs", "residence_year", "annual_income",
                 "monthly_household_pmt", "credit_score", "customer_since", "preferred_channel", "consent_email",
                 "consent_sms", "consent_push", "source_system", "is_residency_imputed", "geo_designation"]


def new_ids(rng, n):
    return [str(uuid.UUID(bytes=rng.bytes(16), version=4)) for _ in range(n)]


def gold_rate(run, year):
    """Full-weight Gold groceries rate for a negative-spread run (months, at the previous month-end) and calendar year."""
    yi = np.clip(year - 2021, 0, 5)
    out = np.full(len(run), BASELINE)
    for k, curve in RUN_RATE.items():
        m = (run >= k) if k == 4 else (run == k)
        out = np.where(m, curve[yi], out)
    return out


def mover_multiplier(residency, year):
    """1.3 at residency 0 down to 1.2 at the year's top residency (2021: 0-1, 2022: 0-2, ... 2026: 0-6); 1.0 otherwise."""
    top = np.clip(year - 2020, 1, 6)
    m = (residency >= 0) & (residency <= top)
    return np.where(m, 1.3 - 0.1 * residency / top, 1.0)


def main(a):
    rng = np.random.default_rng(a.seed)
    seed_dir, raw_dir, truth_dir = Path(a.seed_dir), Path(a.raw_dir), Path(a.seed_dir) / "ground_truth"

    # Customers (DATA_DESIGN 1)
    cust = pd.read_parquet(seed_dir / SOURCE / "customers.parquet").sort_values("customer_id").reset_index(drop=True)
    cust["date_of_birth"] = pd.to_datetime(cust["date_of_birth"])
    cust["customer_since"] = pd.to_datetime(cust["customer_since"])
    cust["residency_duration_yrs"] = (AS_OF.year - cust["residence_year"]).clip(lower=0)
    cust["record_origin"], cust["origin_group"] = "source", "source"
    cust["generation"] = cust["age_group"]
    cust["address_token"] = ["ADDR-" + h[:10].upper() for h in (uuid.uuid5(uuid.NAMESPACE_OID, c).hex for c in cust.customer_id)]
    cust["ssn_last4_token"] = pd.Series(rng.integers(0, 10_000, len(cust))).astype(str).str.zfill(4)
    # Planted: Chapel Hill household payments arrive empty (filled in silver)
    chapel = (cust.city == "Chapel Hill").values
    cust.loc[chapel, "monthly_household_pmt"] = 0.0
    n = len(cust)
    summary = {"source_customers": n, "chapel_hill_payments_blanked": int(chapel.sum())}

    # Monthly deposit history -> month index arrays [customer, month]
    mon = pd.read_parquet(seed_dir / SOURCE / "monthly.parquet")
    for c in mon.columns:  # numeric only, float32, to keep memory low on serverless
        if mon[c].dtype.kind == "f":
            mon[c] = mon[c].astype(np.float32)
        elif c.startswith("has_"):
            mon[c] = mon[c].fillna(0).astype(np.int8)
    mon["ci"] = pd.Categorical(mon.pop("customer_id"), categories=cust.customer_id).codes.astype(np.int32)
    me = pd.to_datetime(mon.pop("month_end_date"))
    mon["mi"] = ((me.dt.year - WINDOW[0].year) * 12 + (me.dt.month - WINDOW[0].month)).astype(np.int16)
    del me
    mon = mon[(mon.ci >= 0) & (mon.mi >= 0) & (mon.mi < len(WINDOW))]
    T = len(WINDOW)
    run = np.zeros((n, T), np.int16)
    run[mon.ci.values, mon.mi.values] = mon.consecutive_months_neg_spread.fillna(0).astype(np.int16).values
    summary["source_monthly_rows"] = len(mon)

    # Accounts: one per product held, opened in the first month the product appears (closed if not held at the end)
    acc = []
    for prod, col in (("checking", "has_checking"), ("savings", "has_savings"), ("money_market", "has_mm"), ("cd", "has_cd")):
        h = mon[mon[col] == 1].groupby("ci").mi.agg(["min", "max"])
        if not len(h):
            continue
        ci = h.index.values
        opened = np.maximum(pd.to_datetime([WINDOW[m].start_time for m in h["min"].values]), cust.customer_since.values[ci])
        opened = np.where(h["min"].values == 0, cust.customer_since.values[ci], opened)  # held at the start: opened when they joined
        acc.append(pd.DataFrame({"account_id": [f"{prod[:2].upper()}-{i}" for i in new_ids(rng, len(ci))],
                                 "customer_id": cust.customer_id.values[ci], "product": prod,
                                 "open_date": pd.to_datetime(opened).date,
                                 "status": np.where(h["max"].values == T - 1, "open", "closed")}))
    accounts = pd.concat(acc, ignore_index=True)

    # Monthly balance files (checking customers only)
    emp = cust.employment_status.values
    age_now = ((AS_OF - cust.date_of_birth).dt.days // 365).values
    dep_type = np.select([emp == "student", emp == "retired", emp == "self_employed"],
                         ["family_support", np.where(age_now >= 73, "social_security_pension_rmd", "social_security_pension"),
                          "self_employment"], "payroll")
    mon = mon[mon.has_checking == 1].drop(columns=["consecutive_months_neg_spread", "has_checking", "has_savings", "has_mm", "has_cd"]).sort_values(["mi", "ci"])
    bal_slices = np.split(np.arange(len(mon)), np.flatnonzero(np.diff(mon.mi.values)) + 1)

    # Solicitations: one offer per calendar-quarter drive from the first drive after joining, until a card is accepted (DATA_DESIGN 4, 5)
    sc, ic = cust.credit_score.values, cust.annual_income.values
    gen, band, tier, geo = cust.generation.values, cust.income_band.values, cust.credit_tier.values, cust.geo_designation.values
    res_year = cust.residence_year.values
    w_cohort = np.array([COHORT_WEIGHT.get((g, b), 0.0) for g, b in zip(gen, band)]) * np.array([GEO_WEIGHT.get(x, 0.0) for x in geo])
    w_cohort = np.where(np.isin(tier, COHORT_TIERS), w_cohort, 0.0)
    qual_c = {t: (sc >= s_) & (sc <= 850) & (ic >= i_) & (ic <= (mx if mx is not None else np.inf)) for t, (s_, i_, _, mx) in TIERS.items()}
    join_idx = np.array([(pd.Period(d, "M") - WINDOW[0]).n for d in cust.customer_since])
    first_drive = np.clip(np.floor_divide(join_idx - OFFER_START, 3) + 1, 0, None)   # drives that start after the customer joined
    done = np.zeros(n, bool)
    rows, sid = [], 0
    for d in range(N_DRIVES):
        idx = np.flatnonzero((first_drive <= d) & ~done)
        if not len(idx):
            continue
        k = len(idx)
        first_month = OFFER_START + 3 * d
        last_month = min(first_month + 2, T - 1)
        mi = rng.integers(first_month, last_month + 1, k)
        month = WINDOW[mi]
        sent = pd.to_datetime(month.start_time) + pd.to_timedelta(rng.integers(0, 28, k), unit="D")
        sent = pd.Series(sent).where(sent > cust.customer_since.values[idx], cust.customer_since.values[idx] + pd.Timedelta(days=1))
        sent = pd.to_datetime(sent.values)
        year = month.year.values
        # Offer choice: weighted among qualified offers; a share untargeted (any offer)
        q = np.stack([qual_c[OFFERS[o][0]][idx] for o in OFFER_CODES], axis=1)
        wts = np.array([OFFER_WEIGHT[o] for o in OFFER_CODES])
        any_q = q.any(axis=1)
        untargeted = (rng.random(k) < UNTARGETED_SHARE) | ~any_q
        p_mat = np.where(untargeted[:, None], wts, q * wts)
        p_mat = p_mat / p_mat.sum(axis=1, keepdims=True)
        pick = (rng.random(k)[:, None] < p_mat.cumsum(axis=1)).argmax(axis=1)
        offer = np.array(OFFER_CODES)[pick]
        card = OFFER_CARD[pick]
        qualified = q[np.arange(k), pick]
        # Inputs known when the offer is sent: run at the previous month-end, residency in the offer year
        prev_run = np.where(mi > 0, run[idx, np.maximum(mi - 1, 0)], 0)
        residency = np.maximum(year - res_year[idx], 0)
        w = w_cohort[idx]
        mult = mover_multiplier(residency, year)
        # Baseline: Platinum 3-4%, every other card 2.5-3.5%
        pr = np.where(card == "Platinum", rng.uniform(0.03, 0.04, k), rng.uniform(0.025, 0.035, k))
        lift = gold_rate(prev_run, year) - BASELINE
        cohort = (w > 0) & qualified
        g = cohort & (offer == "GLD_GROC5")
        cb = cohort & (offer == "CB_ALL3")
        sv = cohort & (offer == "SIL_BT6")
        te = cohort & (offer == "PLT_TE5")
        pr = np.where(g, np.minimum((BASELINE + w * lift) * mult, RATE_CAP), pr)
        pr = np.where(cb, np.minimum((BASELINE + w * lift * CASHBACK_SHARE) * mult, RATE_CAP), pr)
        pr = np.where(sv, np.minimum((BASELINE + w * lift * SILVER_SHARE) * mult, RATE_CAP), pr)
        pr = np.where(te, BASELINE - w * TE_DECLINE * np.clip(year - 2021, 0, 5) / 5, pr)
        acc_ = rng.random(k) < pr
        done[idx[acc_]] = True
        rows.append(pd.DataFrame({
            "solicitation_id": [f"S{sid + t_ + 1:08d}" for t_ in range(k)], "customer_id": cust.customer_id.values[idx],
            "offer_code": offer, "card_product": card, "campaign_code": [OFFERS[o][2] for o in offer], "sent_date": sent.date,
            "response": np.where(acc_, "ACCEPTED", "DECLINED"),
            "response_date": (sent + pd.to_timedelta(np.where(acc_, rng.integers(3, 45, k), 30), unit="D")).date,
            "channel": rng.choice(["mail", "email", "mobile"], k, p=[0.5, 0.3, 0.2]),
            "_drive": d + 1, "_year": year, "_qualified": qualified, "_p": pr.round(5), "_accepted": acc_,
            "_prev_run": prev_run, "_residency": residency, "_cohort_weight": w.round(3), "_mover_mult": mult.round(3),
            "_seg_cohort": cohort, "_generation": gen[idx], "_income_band": band[idx], "_credit_tier": tier[idx], "_geo": geo[idx]}))
        sid += k
    sol = pd.concat(rows, ignore_index=True).sort_values(["sent_date", "solicitation_id"]).reset_index(drop=True)
    accepted, qualified, card = sol._accepted.values, sol._qualified.values, sol.card_product.values
    summary["acceptance_rate_overall"] = round(float(accepted.mean()), 4)
    summary["offers_per_customer"] = {str(k_): int(v) for k_, v in sol.groupby("customer_id").size().describe().round(2).items()}

    # crm cross-reference: about 1% of customers have no xref row (planted)
    cust["crm_customer_key"] = [f"C{v:09d}" for v in rng.choice(10**9, n, replace=False)]
    unmapped = rng.random(n) < 0.01
    xref = cust.loc[~unmapped, ["crm_customer_key", "customer_id"]].rename(columns={"customer_id": "ecif_customer_id"})
    xref["linked_date"] = cust.loc[~unmapped, "customer_since"].dt.date.values
    sol = sol.merge(cust[["customer_id", "crm_customer_key"]], on="customer_id")
    truth_cols = [c for c in sol.columns if c.startswith("_")]
    sol_truth = sol[["solicitation_id", "customer_id"] + truth_cols].rename(columns=lambda c: c.lstrip("_"))
    sol = sol.drop(columns=truth_cols + ["customer_id"])

    # Planted bad credit scores in ecif (outside 300-850)
    bad = rng.choice(n, 40, replace=False)
    out_c = cust[CUSTOMER_COLS + ["record_origin", "origin_group", "address_token", "ssn_last4_token"]].copy()
    out_c["date_of_birth"] = out_c.date_of_birth.dt.date
    out_c["customer_since"] = out_c.customer_since.dt.date
    out_c.loc[bad, "credit_score"] = rng.choice([0, 999, 1200], 40)

    # Write raw files
    for sub in ("ecif_customers", "ecif_accounts", "ecif_balances", "crm_campaigns", "crm_customer_xref", "crm_solicitations", "macro_prices"):
        d_ = raw_dir / sub
        if d_.exists():
            shutil.rmtree(d_)
        d_.mkdir(parents=True)
    pend = seed_dir / "pending"
    if pend.exists():
        shutil.rmtree(pend)
    pend.mkdir(parents=True)
    stamp = "20261031"
    out_c.to_csv(raw_dir / "ecif_customers" / f"ecif_customers_{stamp}.csv", index=False)
    accounts.to_csv(raw_dir / "ecif_accounts" / f"ecif_accounts_{stamp}.csv", index=False)
    cid = cust.customer_id.values
    for sl in bal_slices:  # one file per month, built when written
        b = mon.iloc[sl]
        mi_ = int(b.mi.values[0])
        pd.DataFrame({"customer_id": cid[b.ci.values], "month_end": str(WINDOW[mi_].end_time.date()),
                      "checking_balance": b.checking_balance.round(2).values, "savings_balance": b.savings_balance.round(2).values,
                      "money_market_balance": b.money_market_balance.round(2).values, "cd_balance": b.cd_balance.round(2).values,
                      "monthly_deposits": b.checking_credits.fillna(0).round(2).values, "checking_net_flow": b.checking_net_flow.round(2).values,
                      "primary_deposit_type": dep_type[b.ci.values]}).to_csv(
            raw_dir / "ecif_balances" / f"ecif_balances_{WINDOW[mi_].strftime('%Y%m')}.csv", index=False, float_format="%.2f")
    camp = pd.DataFrame([{"campaign_code": v[2], "offer_code": k_, "card_product": v[0], "offer_description": v[1],
                          "start_date": WINDOW[OFFER_START].start_time.date(), "end_date": WINDOW[-1].end_time.date()} for k_, v in OFFERS.items()])
    camp.to_csv(raw_dir / "crm_campaigns" / f"crm_campaigns_{stamp}.csv", index=False)
    xref.to_csv(raw_dir / "crm_customer_xref" / f"crm_customer_xref_{stamp}.csv", index=False)
    sol["_m"] = pd.to_datetime(sol.sent_date).dt.strftime("%Y%m")
    late_month, resend_month = "202603", "202506"
    for mth, df in sol.groupby("_m"):
        target_dir = pend if mth == late_month else raw_dir / "crm_solicitations"
        df.drop(columns="_m").to_csv(target_dir / f"crm_solicitations_{mth}.csv", index=False)
    shutil.copy(raw_dir / "crm_solicitations" / f"crm_solicitations_{resend_month}.csv",
                raw_dir / "crm_solicitations" / f"crm_solicitations_{resend_month}_resend.csv")
    for f_ in (seed_dir / "public").glob("*.csv"):
        shutil.copy(f_, raw_dir / "macro_prices" / f_.name)

    # Ground truth (never read by the pipeline)
    truth_dir.mkdir(parents=True, exist_ok=True)
    gt = cust[["customer_id", "crm_customer_key", "record_origin", "origin_group", "generation"]].copy()
    gt["xref_unmapped"] = unmapped
    gt["bad_credit_score"] = False
    gt.loc[bad, "bad_credit_score"] = True
    gt.to_csv(truth_dir / "customer_truth.csv", index=False)
    sol_truth.to_csv(truth_dir / "solicitation_truth.csv", index=False)
    resend_rows = int((sol._m == resend_month).sum())
    summary.update({
        "accounts": len(accounts), "balance_rows": len(mon), "balance_months": len(bal_slices),
        "solicitations": len(sol), "customers_with_offers": int(sol.crm_customer_key.nunique()), "solicitation_files": int(sol._m.nunique()),
        "late_file_held_back": f"crm_solicitations_{late_month}.csv", "late_file_rows": int((sol._m == late_month).sum()),
        "resend_file_duplicate_rows": resend_rows, "xref_unmapped_customers": int(unmapped.sum()), "bad_credit_scores": 40,
        "qualified_solicitations": int(qualified.sum()), "qualified_acceptance_rate": round(float(accepted[qualified].mean()), 4),
        "cohort_offers": int(sol_truth.seg_cohort.sum()),
        "acceptance_by_year": {str(k_): v for k_, v in sol_truth.groupby("year").accepted.mean().round(4).items()},
        "acceptance_by_card_qualified": {c: round(float(accepted[qualified & (card == c)].mean()), 4) for c in TIERS},
    })
    (truth_dir / "generation_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(json.dumps(summary, default=str))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed_dir", default="/Volumes/c360_bank/cards/seed")
    ap.add_argument("--raw_dir", default="/Volumes/c360_bank/cards/raw")
    ap.add_argument("--seed", type=int, default=20261120)
    main(ap.parse_args())
