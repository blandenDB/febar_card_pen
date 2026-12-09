"""Card adoption app for Arkterus Bank: where new cards come from, high-acceptance cohorts, and the
next campaign's target review (pick a target to see why it was chosen and accept or exclude it).

Reads only the Lakebase `app` views and writes app.target_reviews. The signed-in user comes from
the X-Forwarded-Email header that Databricks Apps sets; every query runs in a transaction that sets
app.reviewer, so Postgres views and row-level security return only that reviewer's regions.
All customer data is synthetic.
"""
import json
import os

import altair as alt
import pandas as pd
import psycopg
import streamlit as st
from databricks.sdk import WorkspaceClient

ENDPOINT = os.environ.get("LAKEBASE_ENDPOINT", "projects/cards-lakebase/branches/production/endpoints/primary")
TIERS = ["Gold", "Cashback", "Silver", "Platinum"]
# Display names: generation, income class, credit tier (Title Case, short).
GEN = {"gen_z": "GenZ", "millennial": "Millennials", "gen_x": "GenX", "boomer": "Boomers", "silent": "Silent"}
INCOME = {"low": "Lower Income", "medium": "Middle Class", "high": "High Income", "ultra_high": "Ultra High Income"}
CREDIT = {"subprime": "Subprime", "near_prime": "Near Prime", "prime": "Prime", "super_prime": "Super Prime"}
# Categorical colors in fixed order (validated: adjacent CVD and normal-vision separation pass on the light surface).
# Each card keeps its color on every screen; the three lighter hues always carry labels or tooltips.
# Card colors chosen by the author: Gold = burnt gold, Cashback = dark crimson, Silver = silver, Platinum = ice blue
# (Platinum's travel offer a deeper steel blue). Validated: adjacent colorblind and normal-vision separation pass;
# the lighter colors always carry visible labels.
GOLD, CRIMSON, SILVER, ICE, STEEL = "#b8860b", "#8b0016", "#8e9196", "#7cc4e8", "#2f6f9f"
OFFERS = [("GLD_GROC5", "Gold", "Gold: 5% Back on Groceries", GOLD),
          ("CB_ALL3", "Cashback", "Cashback: 3% on Everything", CRIMSON),
          ("SIL_BT6", "Silver", "Silver: 0% Balance Transfer, 6 Months", SILVER),
          ("PLT_BT12", "Platinum", "Platinum: 0% Balance Transfer, 12 Months", ICE),
          ("PLT_TE5", "Platinum", "Platinum: 5% Back on Travel and Entertainment", STEEL)]
OFFER_LABEL = {c: l for c, _, l, _ in OFFERS}
OFFER_SHORT = {"GLD_GROC5": "Gold: Groceries", "CB_ALL3": "Cashback: Everything", "SIL_BT6": "Silver: Transfer 6 Mo",
               "PLT_BT12": "Platinum: Transfer 12 Mo", "PLT_TE5": "Platinum: Travel"}
OFFER_SCALE = alt.Scale(domain=[l for _, _, l, _ in OFFERS], range=[h for _, _, _, h in OFFERS])
TIER_SCALE = alt.Scale(domain=TIERS, range=[GOLD, CRIMSON, SILVER, ICE])
INK, INK2, GRID, BORDER = "#0b0b0b", "#52514e", "#e8e7e2", "#c9c8c1"
FONT = "Source Sans Pro, Source Sans 3, Helvetica, Arial, sans-serif"   # Streamlit's own font, so charts match the page
BASELINE, MARKER = 0.03, 0.05

st.set_page_config(page_title="Card Adoption by Tier", layout="wide")
st.markdown(f"""<style>
.block-container {{padding-top: 1.6rem; padding-bottom: 2rem; padding-left: 2rem; padding-right: 2rem; max-width: 100%;}}
h1 {{font-weight: 700; letter-spacing: -0.01em; margin-bottom: 0.1rem;}}
.lede {{color: {INK2}; font-size: 1.0rem; margin: 0 0 1.1rem 0; max-width: 980px;}}
.section {{font-size: 1.05rem; font-weight: 600; color: {INK}; margin: 0 0 0.3rem 0;}}
.hint {{color: {INK2}; font-size: 0.86rem; margin-bottom: 0.4rem;}}
/* every visual sits in a keyed container (st-key-viz_*): 2pt border, same color everywhere */
div[class*="st-key-viz_"] {{border: 2pt solid {BORDER}; border-radius: 10px; padding: 14px 16px 10px 16px; background: #ffffff;}}
[data-testid="stMetric"] {{background: #f7f7f5; border: 2pt solid {BORDER}; border-radius: 10px; padding: 10px 16px;}}
[data-testid="stMetricLabel"] p {{color: {INK2};}}
.pill {{display: inline-block; padding: 2px 10px; border-radius: 999px; background: #eef3fb; color: #1c4f8f; font-size: 0.8rem; margin-right: 6px;}}
.why {{background: #f7f7f5; border-left: 3px solid #2a78d6; padding: 10px 14px; border-radius: 6px; color: {INK};}}
</style>""", unsafe_allow_html=True)


def styled(chart):
    """Recessive axes and grid, no inner chart border, the page font, text in ink colors (never series colors)."""
    return (chart.configure(font=FONT).configure_view(strokeWidth=0)
            .configure_axis(gridColor=GRID, domainColor=GRID, tickColor=GRID, labelColor=INK2, titleColor=INK2,
                            labelFontSize=12, titleFontSize=12, titleFontWeight="normal", labelFont=FONT, titleFont=FONT)
            .configure_legend(labelColor=INK2, titleColor=INK2, labelFontSize=12, symbolType="circle", orient="bottom",
                              labelFont=FONT, titleFont=FONT)
            .configure_text(font=FONT))


_box_count = [0]


def box():
    """A container with a unique key, so the CSS above draws its 2pt border."""
    _box_count[0] += 1
    return st.container(key=f"viz_{_box_count[0]}")


def header(title, hint=None):
    st.markdown(f"<div class='section'>{title}</div>" + (f"<div class='hint'>{hint}</div>" if hint else ""), unsafe_allow_html=True)


def picked(event, param, field):
    """First selected value of a point selection from st.altair_chart(on_select='rerun'), or None."""
    try:
        sel = (event.selection or {}).get(param) or []
        return sel[0].get(field) if sel else None
    except AttributeError:
        return None


def pct(x, digits=1):
    return "" if pd.isna(x) else f"{x:.{digits}%}"


def cohort_name(r):
    """'Middle Class Suburban Millennials Near Prime: Silver'."""
    return f"{INCOME[r.income_band]} {r.geo_designation} {GEN[r.generation]} {CREDIT[r.credit_tier]}: {r.tier}"


@st.cache_resource
def workspace():
    return WorkspaceClient()


@st.cache_resource(ttl=40 * 60)  # database OAuth tokens last about an hour
def credential():
    w = workspace()
    return {"token": w.postgres.generate_database_credential(endpoint=ENDPOINT).token,
            "user": os.environ.get("PGUSER") or w.current_user.me().user_name,
            "host": os.environ.get("PGHOST") or w.postgres.get_endpoint(name=ENDPOINT).status.hosts.host,
            "dbname": os.environ.get("PGDATABASE", "cards")}


def run(reviewer, sql, params=None, write=False):
    c = credential()
    with psycopg.connect(host=c["host"], dbname=c["dbname"], user=c["user"], password=c["token"], sslmode="require", connect_timeout=10) as conn:
        with conn.transaction():
            cur = conn.cursor()
            cur.execute("SELECT set_config('app.reviewer', %s, true)", (reviewer,))
            cur.execute(sql, params or ())
            if write:
                return None
            return pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])


def nums(df, cols):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def with_rate(df, num="new_cards", den="qualified_targeted", out="rate"):
    df[out] = df[num] / df[den].where(df[den] > 0)
    return df


reviewer = st.context.headers.get("X-Forwarded-Email", "")
if not reviewer and not os.environ.get("DATABRICKS_APP_NAME"):
    reviewer = os.environ.get("CARDS_DEV_REVIEWER", "")  # local testing only; never used inside Databricks Apps
if not reviewer:
    st.error("No signed-in user was forwarded to the app. Open it from the Databricks Apps URL.")
    st.stop()

regions = run(reviewer, "SELECT region FROM app.my_regions ORDER BY region")["region"].tolist()
st.sidebar.markdown("### Arkterus Bank\nCard Campaigns")
if not regions:
    st.title("Card Adoption by Tier")
    st.info("You are not on the campaign team roster. Ask your data owner to add you (cards_campaign_roster).")
    st.stop()
page = st.sidebar.radio("View", ["New Cards by City", "High-Acceptance Cohorts", "Target Review"], key="page")
st.sidebar.markdown(f"<span class='hint'>{reviewer}<br>Regions: {', '.join(regions)}</span>", unsafe_allow_html=True)
st.sidebar.caption("Synthetic customer data; public price data from BLS, EIA and FHFA. Penetration rate = new cards "
                   "(accepted offers from customers who met the card's rules) / qualified offers sent.")

# ---------------------------------------------------------------------------------------------------
if page == "New Cards by City":
    st.title("Where New Cards Come From")
    st.markdown("<p class='lede'>Every card the bank issued from a campaign offer, by city, card and customer group. "
                "Click a city to see its card mix, then click a card to see which customer groups took it. "
                "Click empty space to clear.</p>", unsafe_allow_html=True)
    cs = run(reviewer, """SELECT date_part('year', month)::int AS yr, city, tier, cohort_generation, income_band,
                                SUM(qualified_targeted) AS qualified_targeted, SUM(new_cards) AS new_cards
                         FROM app.city_summary GROUP BY 1, 2, 3, 4, 5""")
    cs = nums(cs, ["qualified_targeted", "new_cards"])
    cs["year"] = cs.yr.astype(str).where(cs.yr < 2026, "2026 (Jan to Oct)")
    f1, _ = st.columns([1, 3])
    year = f1.selectbox("Campaign Year", ["All Years"] + sorted(cs.year.unique()), key="year")
    d = cs if year == "All Years" else cs[cs.year == year]
    kpis = st.container()

    by_city = with_rate(d.groupby("city", as_index=False)[["new_cards", "qualified_targeted"]].sum())
    H = max(380, 26 * len(by_city))   # both visuals in this row share one height
    left, right = st.columns(2, gap="medium")
    with left:
        with box():
            header("New Cards by City")
            sel_c = alt.selection_point(fields=["city"], name="city_pick")
            bars = alt.Chart(by_city).mark_bar(cornerRadiusEnd=4, height={"band": 0.72}, color="#44505f").encode(
                x=alt.X("new_cards:Q", title="New Cards", axis=alt.Axis(format=",d", tickCount=5)),
                y=alt.Y("city:N", sort="-x", title=None, axis=alt.Axis(labelLimit=300)),
                opacity=alt.condition(sel_c, alt.value(1), alt.value(0.35)),
                tooltip=[alt.Tooltip("city:N", title="City"), alt.Tooltip("new_cards:Q", format=",", title="New Cards"),
                         alt.Tooltip("qualified_targeted:Q", format=",", title="Qualified Offers"),
                         alt.Tooltip("rate:Q", format=".1%", title="Penetration Rate")]).add_params(sel_c)
            ev_c = st.altair_chart(styled(bars.properties(height=H)), width="stretch", on_select="rerun", key="city_chart")
            city_sel = picked(ev_c, "city_pick", "city")
    scope = d[d.city == city_sel] if city_sel else d
    with right:
        with box():
            header(f"Card Mix: {city_sel or 'All Cities'}")
            by_tier = with_rate(scope.groupby("tier", as_index=False)[["new_cards", "qualified_targeted"]].sum())
            by_tier["share"] = by_tier.new_cards / by_tier.new_cards.sum()
            by_tier["tier_order"] = by_tier.tier.map({t: i for i, t in enumerate(TIERS)})
            by_tier["label"] = by_tier.tier + " " + (by_tier.share * 100).round(0).astype(int).astype(str) + "%"
            sel_t = alt.selection_point(fields=["tier"], name="tier_pick")
            base = alt.Chart(by_tier).encode(theta=alt.Theta("new_cards:Q", stack=True), order=alt.Order("tier_order:Q"))
            r_out = min(160, int(H * 0.36))
            donut = base.mark_arc(innerRadius=int(r_out * 0.55), outerRadius=r_out, stroke="#ffffff", strokeWidth=2).encode(
                color=alt.Color("tier:N", scale=TIER_SCALE, legend=None),
                opacity=alt.condition(sel_t, alt.value(1), alt.value(0.35)),
                tooltip=[alt.Tooltip("tier:N", title="Card"), alt.Tooltip("new_cards:Q", format=",", title="New Cards"),
                         alt.Tooltip("share:Q", format=".0%", title="Share of New Cards"),
                         alt.Tooltip("rate:Q", format=".1%", title="Penetration Rate")]).add_params(sel_t)
            labels = base.mark_text(radius=r_out + 46, fontSize=13, color=INK2).encode(text=alt.Text("label:N"))
            ev_t = st.altair_chart(styled((donut + labels).properties(height=H)), width="stretch", on_select="rerun", key="tier_chart")
            tier_sel = picked(ev_t, "tier_pick", "tier")
    scope_t = scope[scope.tier == tier_sel] if tier_sel else scope
    with kpis:
        k = st.columns(4)
        k[0].metric("New Cards", f"{int(scope_t.new_cards.sum()):,}")
        k[1].metric("Qualified Offers", f"{int(scope_t.qualified_targeted.sum()):,}")
        q = scope_t.qualified_targeted.sum()
        k[2].metric("Penetration Rate", f"{scope_t.new_cards.sum() / q:.1%}" if q else "n/a")
        k[3].metric("Showing", " / ".join([x for x in [city_sel or "All Cities", tier_sel] if x]))

    g = with_rate(scope_t.groupby(["cohort_generation", "income_band"], as_index=False)[["new_cards", "qualified_targeted"]].sum())
    g = g[g.new_cards > 0]
    g["group"] = g.cohort_generation.map(GEN) + ": " + g.income_band.map(INCOME)
    with box():
        header(f"Who Took {tier_sel or 'the Cards'}: {city_sel or 'All Cities'}")
        # Heat map: generation x income class; color = new cards (ice blue to blood red), labels = new cards and rate.
        g["gen"] = g.cohort_generation.map(GEN)
        g["income"] = g.income_band.map(INCOME)
        g["cell"] = g.new_cards.map("{:,.0f}".format) + " · " + g.rate.map(pct)
        dark = g.new_cards > g.new_cards.max() * 0.62 if len(g) else g.new_cards
        g["ink"] = ["#ffffff" if x else INK for x in dark]
        gen_order = [GEN[k] for k in ("gen_z", "millennial", "gen_x", "boomer", "silent")]
        inc_order = [INCOME[k] for k in ("low", "medium", "high", "ultra_high")]
        heat = alt.Chart(g).mark_rect(cornerRadius=4, stroke="#ffffff", strokeWidth=2).encode(
            x=alt.X("income:N", sort=inc_order, title=None, axis=alt.Axis(orient="top", labelAngle=0, labelFontSize=13, labelLimit=240)),
            y=alt.Y("gen:N", sort=gen_order, title=None, axis=alt.Axis(labelFontSize=13, labelLimit=240, labelPadding=10, minExtent=130)),
            # temperature scale requested by the author: ice blue (fewest new cards) to blood red (most)
            color=alt.Color("new_cards:Q", title="New Cards", scale=alt.Scale(range=["#cfe8f6", "#f3e3dc", "#8a0303"], interpolate="lab"),
                            legend=alt.Legend(orient="right", format=",d", gradientLength=220)),
            tooltip=[alt.Tooltip("gen:N", title="Generation"), alt.Tooltip("income:N", title="Income Class"),
                     alt.Tooltip("new_cards:Q", format=",", title="New Cards"),
                     alt.Tooltip("qualified_targeted:Q", format=",", title="Qualified Offers"),
                     alt.Tooltip("rate:Q", format=".1%", title="Penetration Rate")])
        cell_txt = alt.Chart(g).mark_text(fontSize=13, fontWeight=600).encode(
            x=alt.X("income:N", sort=inc_order), y=alt.Y("gen:N", sort=gen_order), text="cell:N",
            color=alt.condition(alt.datum.ink == "#ffffff", alt.value("#ffffff"), alt.value(INK)))
        st.altair_chart(styled((heat + cell_txt).properties(height=360, padding={"left": 12, "right": 8, "top": 6, "bottom": 6})),
                        width="stretch", key="group_chart")
    with st.expander("Table View"):
        with box():
            t = g[["group", "qualified_targeted", "new_cards", "rate"]].sort_values("new_cards", ascending=False).copy()
            t["rate"] = t.rate.map(pct)
            st.dataframe(t.rename(columns={"group": "Group", "qualified_targeted": "Qualified Offers", "new_cards": "New Cards",
                                           "rate": "Penetration Rate"}), hide_index=True, width="stretch")

# ---------------------------------------------------------------------------------------------------
elif page == "High-Acceptance Cohorts":
    st.title("High-Acceptance Cohorts")
    st.markdown("<p class='lede'>Customer groups (income class, market, generation, credit tier and card) whose qualified "
                "acceptance from January 2022 to October 2026 is 5% or more, with at least 200 qualified offers, against a "
                "baseline of about 3%. Pick a card and offer, then click a cohort to see how its acceptance moved quarter "
                "by quarter.</p>", unsafe_allow_html=True)
    c1, c2, _ = st.columns(3)
    card = c1.selectbox("Card", ["All Cards"] + TIERS, key="hc_card")
    offer_opts = [l for _, t, l, _ in OFFERS if card in ("All Cards", t)]
    offer = c2.selectbox("Offer", ["All Offers"] + offer_opts, key="hc_offer")
    ca = run(reviewer, "SELECT * FROM app.cohort_acceptance WHERE accepting_5pct_or_more")
    ca = nums(ca, ["qualified_offers", "new_cards", "acceptance_rate"])
    if card != "All Cards":
        ca = ca[ca.tier == card]
    if offer != "All Offers":
        ca = ca[ca.tier == next(t for _, t, l, _ in OFFERS if l == offer)]
    if ca.empty:
        st.info("No cohort accepts at 5% or more for this card.")
        st.stop()
    ca["cohort"] = ca.apply(cohort_name, axis=1)
    ca["short"] = ca.cohort.str.rsplit(":", n=1).str[0]   # the bar color shows the card
    ca = ca.sort_values("acceptance_rate", ascending=False)
    # one bar per cohort (Gold and Silver cohorts can share a short name): repeat names get an invisible suffix
    ca["label"] = ca.short + ca.groupby("short").cumcount().map(lambda k: "\u200b" * k)
    label_w = int(min(520, max(260, 7.2 * ca.short.str.len().max())))   # pixels reserved for the names

    with box():
        header("Cohorts Accepting at 5% or More", "Click a cohort to follow it below. Dashed lines: the 3% baseline and the 5% marker.")
        sel_k = alt.selection_point(fields=["cohort_id"], name="cohort_pick")
        hbar = alt.Chart(ca).mark_bar(cornerRadiusEnd=4, height={"band": 0.66}).encode(
            x=alt.X("acceptance_rate:Q", title="Qualified Acceptance, January 2022 to October 2026",
                    axis=alt.Axis(format="%", tickCount=6), scale=alt.Scale(domain=[0, max(0.07, ca.acceptance_rate.max() * 1.1)])),
            y=alt.Y("label:N", sort="-x", title=None, axis=alt.Axis(labelLimit=label_w, labelFontSize=13, minExtent=label_w, labelPadding=8)),
            color=alt.Color("tier:N", scale=TIER_SCALE, legend=None),
            opacity=alt.condition(sel_k, alt.value(1), alt.value(0.35)),
            tooltip=[alt.Tooltip("cohort:N", title="Cohort"), alt.Tooltip("acceptance_rate:Q", format=".2%", title="Acceptance"),
                     alt.Tooltip("qualified_offers:Q", format=",", title="Qualified Offers"),
                     alt.Tooltip("new_cards:Q", format=",", title="New Cards")]).add_params(sel_k)
        refs = pd.DataFrame({"x": [BASELINE, MARKER], "label": ["Baseline About 3%", "5% Marker"]})
        rule = alt.Chart(refs).mark_rule(strokeDash=[4, 4], color=INK2, strokeWidth=1).encode(x="x:Q")
        rule_t = alt.Chart(refs).mark_text(align="left", dx=4, dy=-6, fontSize=11, color=INK2, baseline="bottom").encode(
            x="x:Q", y=alt.value(0), text="label:N")
        ev_k = st.altair_chart(styled((hbar + rule + rule_t).properties(height=max(320, 56 * len(ca)), padding={"left": 12, "right": 16, "top": 8, "bottom": 4})), width="stretch",
                               on_select="rerun", key=f"cohort_chart_{card}_{offer}")
        cohort_sel = picked(ev_k, "cohort_pick", "cohort_id")
    row = ca[ca.cohort_id == cohort_sel].iloc[0] if cohort_sel in set(ca.cohort_id) else ca.sort_values("qualified_offers", ascending=False).iloc[0]

    cq = run(reviewer, "SELECT * FROM app.cohort_quarterly WHERE group_id = %s", (row.group_id,))
    cq = nums(cq, ["qualified_offers", "new_cards"])
    cq["offer"] = cq.offer_code.map(OFFER_LABEL)
    if offer != "All Offers":
        cq = cq[cq.offer == offer]
    elif card != "All Cards":
        cq = cq[cq.tier == card]
    with box():
        header(f"Qualified Acceptance by Quarter: {row.cohort.split(':')[0]}")
        st.markdown(f"<span class='pill'>{row.tier}: {row.acceptance_rate:.2%} Acceptance</span>"
                    f"<span class='pill'>{int(row.qualified_offers):,} Qualified Offers</span>"
                    f"<span class='pill'>{int(row.new_cards):,} New Cards</span>", unsafe_allow_html=True)
        ln = with_rate(cq.copy(), den="qualified_offers")
        ln = ln[ln.qualified_offers >= 50].sort_values("quarter_start")
        order = sorted(cq.quarter_label.unique())
        lines = alt.Chart(ln).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=64, filled=True, stroke="#ffffff", strokeWidth=2)).encode(
            x=alt.X("quarter_label:N", sort=order, title="Quarter", axis=alt.Axis(labelAngle=-45, labelOverlap=True)),
            y=alt.Y("rate:Q", title="Qualified Acceptance Rate", axis=alt.Axis(format="%", tickCount=6)),
            color=alt.Color("offer:N", scale=OFFER_SCALE, legend=None),
            tooltip=[alt.Tooltip("offer:N", title="Offer"), alt.Tooltip("quarter_label:N", title="Quarter"),
                     alt.Tooltip("rate:Q", format=".2%", title="Acceptance"),
                     alt.Tooltip("qualified_offers:Q", format=",", title="Qualified Offers"),
                     alt.Tooltip("new_cards:Q", format=",", title="New Cards")])
        qrefs = alt.Chart(refs).mark_rule(strokeDash=[4, 4], color=INK2, strokeWidth=1).encode(y="x:Q")
        qref_t = alt.Chart(refs).mark_text(align="left", x=4, dy=-6, fontSize=11, color=INK2).encode(y="x:Q", text="label:N")
        # No legend: each line is named at its last point (identity never rests on color alone).
        last = ln.sort_values("quarter_start").groupby("offer_code", as_index=False).tail(1).copy()
        last["short"] = last.offer_code.map(OFFER_SHORT)
        # keep end labels apart when lines finish close together (about 14px at this chart's scale)
        gap = max(0.0035, (ln.rate.max() if len(ln) else 0.08) * 0.045)
        last = last.sort_values("rate", ascending=False)
        ys = []
        for v in last.rate:
            ys.append(min(v, ys[-1] - gap) if ys else v)
        last["label_y"] = ys
        end_lbl = alt.Chart(last).mark_text(align="left", dx=10, fontSize=12, fontWeight=600, color=INK2).encode(
            x=alt.X("quarter_label:N", sort=order), y="label_y:Q", text="short:N")
        st.altair_chart(styled((qrefs + qref_t + lines + end_lbl).properties(height=440, padding={"left": 8, "right": 190, "top": 10, "bottom": 8})),
                        width="stretch", key="quarter_chart")

    with st.expander("Table View: This Cohort by Quarter and Offer"):
        with box():
            tv = with_rate(cq.copy(), den="qualified_offers").sort_values(["quarter_start", "offer_code"])
            tv["rate"] = tv.rate.map(lambda x: pct(x, 2))
            st.dataframe(tv[["quarter_label", "offer", "qualified_offers", "new_cards", "rate"]].rename(
                columns={"quarter_label": "Quarter", "offer": "Offer", "qualified_offers": "Qualified Offers", "new_cards": "New Cards",
                         "rate": "Acceptance"}), hide_index=True, width="stretch")

    cg = run(reviewer, "SELECT * FROM app.cohort_growth WHERE growing_above_10pct ORDER BY tier, generation")
    if card != "All Cards":
        cg = cg[cg.tier == card]
    with box():
        header("Cohorts Growing Above 10% a Year",
               "Qualified acceptance up more than 10% in 2025 vs 2024 and in January to October 2026 vs the same months of 2025, "
               "with at least 200 qualified offers in each period (EVAL_PROTOCOL.md section 8).")
        if cg.empty:
            st.write("No cohort meets the growth rule for this card.")
        else:
            cg["cohort"] = cg.income_band.map(INCOME) + " " + cg.geo_designation + " " + cg.generation.map(GEN) + ": " + cg.tier
            show = cg[["cohort", "growth_train", "growth_test", "rate_2024", "rate_2025", "rate_2026"]].copy()
            for c in show.columns[1:]:
                show[c] = pd.to_numeric(show[c]).map(pct)
            st.dataframe(show.rename(columns={"cohort": "Cohort", "growth_train": "Growth 2025 vs 2024", "growth_test": "Growth 2026 vs 2025 (Jan-Oct)",
                                              "rate_2024": "2024", "rate_2025": "2025", "rate_2026": "2026 (Jan-Oct)"}),
                         hide_index=True, width="stretch")

# ---------------------------------------------------------------------------------------------------
else:
    st.title("Next Campaign: Review Targets")
    st.markdown("<p class='lede'>The model's top-ranked customers for the November 2026 campaign in your regions. "
                "Click a target to see why it was chosen, then accept or exclude it. Decisions are copied to the "
                "Lakehouse nightly and show up in Genie.</p>", unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    region = c1.selectbox("Region", regions, key="rv_region")
    tier = c2.selectbox("Card", TIERS, key="rv_tier")
    offers = run(reviewer, "SELECT DISTINCT offer_code, offer_description FROM app.targets WHERE campaign_region = %s AND card_product = %s ORDER BY offer_code", (region, tier))
    if offers.empty:
        st.info("No targets for this region and card.")
        st.stop()
    offer_by_label = {OFFER_LABEL.get(c, d): c for c, d in zip(offers.offer_code, offers.offer_description)}
    offer = offer_by_label[c3.selectbox("Offer", list(offer_by_label), key="rv_offer")]

    mix = run(reviewer, "SELECT age_group, qualified, selected, share_of_qualified, share_of_selected, adverse_impact_ratio FROM app.selection_mix WHERE campaign_region = %s AND card_product = %s", (region, tier))
    if not mix.empty:
        mix = nums(mix, ["qualified", "selected", "share_of_qualified", "share_of_selected", "adverse_impact_ratio"])
        mix["Age Group"] = mix.age_group.map(GEN)
        mix["Flag"] = mix.adverse_impact_ratio.map(lambda r: "Below 0.8" if r < 0.8 else "")
        flagged = mix[mix.Flag != ""]["Age Group"].tolist()
        with st.expander(f"Fairness Check: Age Mix of Selected Targets ({len(flagged)} group{'s' if len(flagged) != 1 else ''} below 0.8)", expanded=bool(flagged)):
            with box():
                header("Selection Rate vs the Most-Selected Age Group", "Below 0.8 is flagged for review; selection is not adjusted by age. "
                       "The model never uses age, but it can pick up age-linked patterns through other facts.")
                air = alt.Chart(mix).mark_bar(cornerRadiusEnd=4, height={"band": 0.7}, color="#44505f").encode(
                    x=alt.X("adverse_impact_ratio:Q", title="Adverse Impact Ratio", scale=alt.Scale(domain=[0, 1])),
                    y=alt.Y("Age Group:N", sort="-x", title=None),
                    tooltip=[alt.Tooltip("Age Group:N"), alt.Tooltip("adverse_impact_ratio:Q", format=".2f", title="Ratio"),
                             alt.Tooltip("share_of_qualified:Q", format=".0%", title="Share of Qualified"),
                             alt.Tooltip("share_of_selected:Q", format=".0%", title="Share of Selected")])
                air_l = alt.Chart(mix).mark_text(align="left", dx=6, fontSize=11, color=INK2).encode(
                    x="adverse_impact_ratio:Q", y=alt.Y("Age Group:N", sort="-x"), text=alt.Text("adverse_impact_ratio:Q", format=".2f"))
                line08 = alt.Chart(pd.DataFrame({"x": [0.8]})).mark_rule(strokeDash=[4, 4], color=INK2).encode(x="x:Q")
                st.altair_chart(styled((air + air_l + line08).properties(height=200)), width="stretch", key="mix_chart")
            with box():
                show = mix[["Age Group", "qualified", "selected", "share_of_qualified", "share_of_selected", "adverse_impact_ratio", "Flag"]].copy()
                for c in ["share_of_qualified", "share_of_selected"]:
                    show[c] = show[c].map("{:.0%}".format)
                show["adverse_impact_ratio"] = show.adverse_impact_ratio.map("{:.2f}".format)
                st.dataframe(show.rename(columns={"qualified": "Qualified", "selected": "Selected", "share_of_qualified": "Share of Qualified",
                                                  "share_of_selected": "Share of Selected", "adverse_impact_ratio": "Adverse Impact Ratio"}),
                             hide_index=True, width="stretch", key="mix_table")

    tg = run(reviewer, """SELECT t.target_id, t.city, t.rank_in_tier, t.score, t.explanation, t.reason_1, r.decision
                          FROM app.targets t LEFT JOIN app.latest_reviews r ON r.target_id = t.target_id
                          WHERE t.campaign_region = %s AND t.card_product = %s AND t.offer_code = %s
                          ORDER BY t.rank_in_tier LIMIT 200""", (region, tier, offer))
    tg["decision"] = tg.decision.fillna("not reviewed").str.title()
    tg["score"] = pd.to_numeric(tg.score)
    tg["likelihood"] = tg.score * 100   # the model's predicted probability of accepting this offer, in percent
    left, right = st.columns([3, 2], gap="medium")
    with left:
        with box():
            header(f"Top {len(tg)} Targets", "Click a row to open it.")
            view = tg[["rank_in_tier", "city", "likelihood", "decision", "reason_1"]].rename(
                columns={"rank_in_tier": "Rank", "city": "City", "likelihood": "Likelihood to Accept", "decision": "Decision", "reason_1": "Top Reason"})
            pick = st.dataframe(view, hide_index=True, width="stretch", height=560, on_select="rerun", selection_mode="single-row", key="rv_table",
                                column_config={"Likelihood to Accept": st.column_config.ProgressColumn(
                                    "Likelihood to Accept", format="%.1f%%", min_value=0, max_value=float(max(tg.likelihood.max(), 1.0)),
                                    help="The model's predicted probability that this customer accepts the offer")})
            rows = pick.selection.rows if pick else []
            by_label = {f"#{int(r.rank_in_tier)}  {r.target_id}": r.target_id for r in tg.itertuples()}
            chosen = st.selectbox("Or Find a Target by Rank or ID", ["(none)"] + list(by_label), key="rv_pick")
    tid = tg.iloc[rows[0]].target_id if rows else by_label.get(chosen) or tg.target_id.iloc[0]
    with right:
        t = run(reviewer, "SELECT * FROM app.targets WHERE target_id = %s", (tid,))
        r = t.iloc[0]
        with box():
            header(f"Target #{int(r.rank_in_tier):,} · {r.city}")
            st.markdown(f"<span class='pill'>{r.card_product}</span><span class='pill'>{OFFER_LABEL.get(r.offer_code, r.offer_description)}</span>"
                        f"<span class='pill'>Annual Fee ${int(r.annual_fee)}</span>", unsafe_allow_html=True)
            m1, m2 = st.columns(2)
            m1.metric("Rank in Tier", f"{int(r.rank_in_tier):,} of {int(r.tier_size):,}")
            m2.metric("Likelihood to Accept", f"{float(r.score):.1%}", help="The model's predicted probability that this customer accepts the offer")
            why = (r.explanation or "").replace("Why: ", "") or "No generated explanation; see the reasons below."
            st.markdown("**Why This Target**")
            st.markdown(f"<div class='why'>{why}</div>", unsafe_allow_html=True)
            st.markdown("**Top Reasons (Largest Effect on the Score)**")
            for x in (r.reason_1, r.reason_2, r.reason_3):
                st.markdown("- " + x)
            with st.form("decide", clear_on_submit=True):
                decision = st.radio("Decision", ["accept", "exclude"], horizontal=True, format_func=str.title)
                reason = st.text_input("Reason (Optional)", max_chars=500)
                if st.form_submit_button("Record Decision", type="primary"):
                    run(reviewer, "INSERT INTO app.target_reviews (target_id, campaign_region, card_product, offer_code, decision, reason) VALUES (%s, %s, %s, %s, %s, %s)",
                        (tid, region, tier, offer, decision, reason or None), write=True)
                    st.success(f"Recorded: {decision}. Decisions are copied to the Lakehouse nightly.")
            hist = run(reviewer, "SELECT decision, reason, created_at FROM app.target_reviews WHERE target_id = %s ORDER BY created_at DESC", (tid,))
            st.markdown("**Review History**")
            if hist.empty:
                st.caption("Not reviewed yet.")
            else:
                st.dataframe(hist.rename(columns={"decision": "Decision", "reason": "Reason", "created_at": "Recorded At"}),
                             hide_index=True, width="stretch", key="hist_table")
            st.caption(f"Target {tid} · customer {r.customer_id} (synthetic) · model version {r.model_version}")
