"""Card adoption app for Arkterus Bank: where new cards come from, high-acceptance cohorts, and the
next campaign's target review (pick a target to see why it was chosen and accept or exclude it).

Reads only the Lakebase `app` views and writes app.target_reviews. The signed-in user comes from
the X-Forwarded-Email header that Databricks Apps sets; every query runs in a transaction that sets
app.reviewer, so Postgres views and row-level security return only that reviewer's regions.
All customer data is synthetic.
"""
import html
import os

import altair as alt
import pandas as pd
import psycopg
import streamlit as st
from databricks.sdk import WorkspaceClient

ENDPOINT = os.environ.get("LAKEBASE_ENDPOINT", "projects/cards-lakebase/branches/production/endpoints/primary")
TIERS = ["Gold", "Cashback", "Silver", "Platinum"]
GEN = {"gen_z": "GenZ", "millennial": "Millennials", "gen_x": "GenX", "boomer": "Boomers", "silent": "Silent"}
INCOME = {"low": "Lower Income", "medium": "Middle Class", "high": "High Income", "ultra_high": "Ultra High Income"}
CREDIT = {"subprime": "Subprime", "near_prime": "Near Prime", "prime": "Prime", "super_prime": "Super Prime"}
# Card colors chosen by the author (Gold burnt gold, Cashback dark crimson, Silver silver, Platinum ice blue;
# Platinum travel a deeper steel blue). Validated: adjacent colorblind and normal-vision separation pass;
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
TIER_COLOR = dict(zip(TIERS, [GOLD, CRIMSON, SILVER, ICE]))
SLATE, CORAL, INK, INK2, GRID, BORDER, NEUTRAL = "#1B3139", "#FF5F46", "#1B3139", "#5B6B70", "#ECE9E2", "#E3DED3", "#44505f"
FONT = "DM Sans, Source Sans Pro, Helvetica, Arial, sans-serif"
BASELINE, MARKER = 0.03, 0.05

st.set_page_config(page_title="Arkterus Bank · Card Campaigns", layout="wide", initial_sidebar_state="collapsed")
st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText, button, input, select, textarea {{font-family: {FONT} !important;}}
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], footer, #MainMenu {{display: none !important;}}
header[data-testid="stHeader"] {{background: transparent; height: 0;}}
.block-container {{padding: 0.8rem 2.2rem 2.5rem 2.2rem; max-width: 100%;}}
@keyframes rise {{from {{opacity: 0; transform: translateY(6px);}} to {{opacity: 1; transform: none;}}}}
.topbar {{background: {SLATE}; border-radius: 16px; padding: 18px 26px; display: flex; align-items: center;
  justify-content: space-between; color: #fff; box-shadow: 0 6px 18px rgba(27,49,57,.18); animation: rise .4s ease-out;}}
.brand {{display: flex; align-items: center; gap: 12px; font-size: 1.15rem; font-weight: 700; letter-spacing: .01em;}}
.brand .dot {{width: 12px; height: 12px; border-radius: 3px; background: {CORAL}; box-shadow: 14px 0 0 #FF957F, 28px 0 0 #F7C2B6; margin-right: 30px;}}
.brand small {{display: block; font-weight: 400; font-size: .82rem; color: #C9D6DA; letter-spacing: 0;}}
.who {{text-align: right; font-size: .82rem; color: #C9D6DA;}}
.chip {{display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: .76rem; font-weight: 600; margin: 4px 0 0 6px;
  background: rgba(255,255,255,.10); color: #fff; border: 1px solid rgba(255,255,255,.18);}}
/* page tabs: the horizontal radio styled as pills */
div[class*="st-key-nav"] [role="radiogroup"] {{gap: 6px; background: #fff; border: 2pt solid {BORDER}; border-radius: 999px;
  padding: 5px; width: fit-content; margin-top: 14px;}}
div[class*="st-key-nav"] [role="radiogroup"] label {{padding: 7px 18px; border-radius: 999px; margin: 0; cursor: pointer; transition: background .15s;}}
div[class*="st-key-nav"] [role="radiogroup"] label:not([data-selected="true"]):hover {{background: #F4F2EE;}}
div[class*="st-key-nav"] label[data-selected="true"] {{background: {SLATE};}}
div[class*="st-key-nav"] label[data-selected="true"] p {{color: #fff !important; font-weight: 600;}}
div[class*="st-key-nav"] label[data-testid="stRadioOption"] > div > div:first-child {{display: none;}}
div[class*="st-key-nav"] label[data-testid="stRadioOption"] p {{font-weight: 500; color: {INK};}}
h1.ptitle {{font-size: 1.9rem; font-weight: 700; color: {INK}; margin: 18px 0 2px 0; letter-spacing: -.01em;}}
.lede {{color: {INK2}; font-size: 1rem; margin: 0 0 14px 0; max-width: 1000px;}}
/* cards: every visual sits in a keyed container (st-key-viz_*) */
div[class*="st-key-viz_"] {{background: #fff; border: 2pt solid {BORDER}; border-radius: 14px; padding: 16px 18px 10px 18px;
  box-shadow: 0 2px 10px rgba(27,49,57,.06); transition: box-shadow .2s, transform .2s; animation: rise .35s ease-out;}}
div[class*="st-key-viz_"]:hover {{box-shadow: 0 8px 22px rgba(27,49,57,.12); transform: translateY(-1px);}}
.ctitle {{font-size: 1.02rem; font-weight: 700; color: {INK}; margin: 0 0 2px 0;}}
.csub {{font-size: .84rem; color: {INK2}; margin-bottom: 6px;}}
.tag {{display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .76rem; font-weight: 600; margin-left: 8px;
  background: #FFF1EE; color: #C2412D; border: 1px solid #FFD3CA; vertical-align: middle;}}
/* KPI tiles */
.kpis {{display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin: 4px 0 14px 0;}}
.kpi {{background: #fff; border: 2pt solid {BORDER}; border-radius: 14px; padding: 14px 18px 14px 20px; position: relative; overflow: hidden;
  box-shadow: 0 2px 10px rgba(27,49,57,.06); animation: rise .35s ease-out;}}
.kpi:before {{content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 6px; background: var(--accent, {CORAL});}}
.kpi .lab {{font-size: .78rem; font-weight: 600; color: {INK2}; text-transform: uppercase; letter-spacing: .04em;}}
.kpi .val {{font-size: 1.85rem; font-weight: 700; color: {INK}; line-height: 1.15; margin-top: 4px;}}
.kpi .sub {{font-size: .82rem; color: {INK2}; margin-top: 2px;}}
.up {{color: #00875A; font-weight: 700;}} .down {{color: #B42318; font-weight: 700;}}
/* target detail */
.meter {{height: 12px; background: #EEEBE4; border-radius: 999px; overflow: hidden; margin: 6px 0 2px 0;}}
.meter > div {{height: 100%; background: linear-gradient(90deg, #FF957F, {CORAL}); border-radius: 999px;}}
.why {{background: #F7F5F0; border-left: 4px solid {CORAL}; padding: 12px 14px; border-radius: 8px; color: {INK}; font-size: .95rem; margin: 8px 0;}}
.reason {{display: flex; gap: 10px; align-items: flex-start; margin: 6px 0; font-size: .92rem; color: {INK};}}
.reason b {{flex: 0 0 24px; height: 24px; border-radius: 50%; background: {SLATE}; color: #fff; font-size: .78rem; display: flex;
  align-items: center; justify-content: center;}}
.pill {{display: inline-block; padding: 3px 11px; border-radius: 999px; font-size: .78rem; font-weight: 600; margin: 0 6px 6px 0;
  background: #EEF3F4; color: {SLATE};}}
.tl {{border-left: 2px solid {BORDER}; margin: 6px 0 0 6px; padding-left: 14px;}}
.tl div {{position: relative; margin-bottom: 8px; font-size: .86rem; color: {INK2};}}
.tl div:before {{content: ""; position: absolute; left: -21px; top: 4px; width: 10px; height: 10px; border-radius: 50%; background: {CORAL};}}
.tl b {{color: {INK};}}
div[class*="st-key-act_"] button {{border-radius: 10px; font-weight: 700; padding: 8px 0;}}
</style>""", unsafe_allow_html=True)


def styled(chart):
    """Recessive axes and grid, no inner border, the page font, text in ink colors (never series colors)."""
    return (chart.configure(font=FONT, background="transparent").configure_view(strokeWidth=0)
            .configure_axis(gridColor=GRID, domainColor=GRID, tickColor=GRID, labelColor=INK2, titleColor=INK2,
                            labelFontSize=12, titleFontSize=12, titleFontWeight="normal", labelFont=FONT, titleFont=FONT)
            .configure_legend(labelColor=INK2, titleColor=INK2, labelFontSize=12, symbolType="circle", orient="bottom",
                              labelFont=FONT, titleFont=FONT)
            .configure_text(font=FONT))


_box_count = [0]


def box():
    """A container with a unique key, so the CSS draws it as a card with a 2pt border."""
    _box_count[0] += 1
    return st.container(key=f"viz_{_box_count[0]}")


def card_header(title, sub=None, tag=None):
    st.markdown(f"<div class='ctitle'>{title}" + (f"<span class='tag'>{html.escape(tag)}</span>" if tag else "") + "</div>"
                + (f"<div class='csub'>{sub}</div>" if sub else ""), unsafe_allow_html=True)


def kpis(items):
    """items: (label, value, sub, accent color)."""
    st.markdown("<div class='kpis'>" + "".join(
        f"<div class='kpi' style='--accent:{a}'><div class='lab'>{l}</div><div class='val'>{v}</div><div class='sub'>{s}</div></div>"
        for l, v, s, a in items) + "</div>", unsafe_allow_html=True)


def page_title(title, lede):
    st.markdown(f"<h1 class='ptitle'>{title}</h1><p class='lede'>{lede}</p>", unsafe_allow_html=True)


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

regions = run(reviewer, "SELECT region FROM app.my_regions ORDER BY region")["region"].tolist()   # access boundary (row-level security)
cities = run(reviewer, "SELECT DISTINCT city FROM app.targets ORDER BY city")["city"].tolist() if regions else []
st.markdown(f"""<div class='topbar'><div class='brand'><span class='dot'></span><div>Arkterus Bank · Card Campaigns
<small>Synthetic customers · new cards, high-acceptance cohorts and the next campaign's targets</small></div></div>
<div class='who'>{html.escape(reviewer)}<br>{''.join(f"<span class='chip'>{html.escape(c)}</span>" for c in cities) or "<span class='chip'>No cities</span>"}</div></div>""",
            unsafe_allow_html=True)
if not regions:
    st.info("You are not on the campaign team roster. Ask your data owner to add you (cards_campaign_roster).")
    st.stop()
with st.container(key="nav"):
    page = st.radio("View", ["New Cards by City", "High-Acceptance Cohorts", "Target Review"], horizontal=True,
                    label_visibility="collapsed", key="page")

# ---------------------------------------------------------------------------------------------------
if page == "New Cards by City":
    page_title("Where New Cards Come From", "Every card issued from a campaign offer, by city, card and customer group. "
               "Click a city, then a card, to drill in; click empty space to clear.")
    cs = run(reviewer, """SELECT date_part('year', month)::int AS yr, city, tier, cohort_generation, income_band,
                                SUM(qualified_targeted) AS qualified_targeted, SUM(new_cards) AS new_cards
                         FROM app.city_summary GROUP BY 1, 2, 3, 4, 5""")
    cs = nums(cs, ["qualified_targeted", "new_cards"])
    cs["year"] = cs.yr.astype(str).where(cs.yr < 2026, "2026 (Jan to Oct)")
    f1, _ = st.columns([1, 4])
    year = f1.selectbox("Campaign Year", ["All Years"] + sorted(cs.year.unique()), key="year")
    d = cs if year == "All Years" else cs[cs.year == year]
    kpi_slot = st.empty()

    by_city = with_rate(d.groupby("city", as_index=False)[["new_cards", "qualified_targeted"]].sum())
    H = max(400, 26 * len(by_city))
    left, right = st.columns([3, 2], gap="medium")
    with left:
        with box():
            card_header("New Cards by City", "Bar length = new cards; hover for the penetration rate")
            sel_c = alt.selection_point(fields=["city"], name="city_pick")
            hov_c = alt.selection_point(fields=["city"], name="city_hover", on="pointerover", clear="pointerout", empty=False)
            bars = alt.Chart(by_city).mark_bar(cornerRadiusEnd=5, height={"band": 0.72}).encode(
                x=alt.X("new_cards:Q", title="New Cards", axis=alt.Axis(format=",d", tickCount=5)),
                y=alt.Y("city:N", sort="-x", title=None, axis=alt.Axis(labelLimit=300, labelFontSize=12.5)),
                color=alt.condition(hov_c, alt.value(CORAL), alt.value(NEUTRAL)),
                opacity=alt.condition(sel_c, alt.value(1), alt.value(0.3)),
                tooltip=[alt.Tooltip("city:N", title="City"), alt.Tooltip("new_cards:Q", format=",", title="New Cards"),
                         alt.Tooltip("qualified_targeted:Q", format=",", title="Qualified Offers"),
                         alt.Tooltip("rate:Q", format=".1%", title="Penetration Rate")]).add_params(sel_c, hov_c)
            vals = alt.Chart(by_city).mark_text(align="left", dx=6, fontSize=11, color=INK2).encode(
                x="new_cards:Q", y=alt.Y("city:N", sort="-x"), text=alt.Text("new_cards:Q", format=",d"))
            ev_c = st.altair_chart(styled((bars + vals).properties(height=H)), width="stretch", on_select="rerun",
                                   selection_mode=["city_pick"], key="city_chart")
            city_sel = picked(ev_c, "city_pick", "city")
    scope = d[d.city == city_sel] if city_sel else d
    with right:
        with box():
            by_tier = with_rate(scope.groupby("tier", as_index=False)[["new_cards", "qualified_targeted"]].sum())
            by_tier["share"] = by_tier.new_cards / by_tier.new_cards.sum()
            by_tier["tier_order"] = by_tier.tier.map({t: i for i, t in enumerate(TIERS)})
            by_tier["label"] = by_tier.tier + " " + (by_tier.share * 100).round(0).astype(int).astype(str) + "%"
            card_header("Card Mix", "Share of new cards by card; click a card to filter", tag=city_sel or "All Cities")
            sel_t = alt.selection_point(fields=["tier"], name="tier_pick")
            hov_t = alt.selection_point(fields=["tier"], name="tier_hover", on="pointerover", clear="pointerout", empty=False)
            r_out = min(150, int(H * 0.33))
            base = alt.Chart(by_tier).encode(theta=alt.Theta("new_cards:Q", stack=True), order=alt.Order("tier_order:Q"))
            donut = base.mark_arc(innerRadius=int(r_out * 0.6), outerRadius=r_out, strokeWidth=3, cornerRadius=4).encode(
                stroke=alt.condition(hov_t, alt.value(SLATE), alt.value("#ffffff")),
                color=alt.Color("tier:N", scale=TIER_SCALE, legend=None),
                opacity=alt.condition(sel_t, alt.value(1), alt.value(0.3)),
                tooltip=[alt.Tooltip("tier:N", title="Card"), alt.Tooltip("new_cards:Q", format=",", title="New Cards"),
                         alt.Tooltip("share:Q", format=".0%", title="Share of New Cards"),
                         alt.Tooltip("rate:Q", format=".1%", title="Penetration Rate")]).add_params(sel_t, hov_t)
            labels = base.mark_text(radius=r_out + 40, fontSize=13, fontWeight=600, color=INK).encode(text="label:N")
            total = pd.DataFrame({"t": [f"{int(by_tier.new_cards.sum()):,}"], "s": ["new cards"]})
            center = (alt.Chart(total).mark_text(fontSize=24, fontWeight=700, color=INK, dy=-8).encode(text="t:N")
                      + alt.Chart(total).mark_text(fontSize=12, color=INK2, dy=16).encode(text="s:N"))
            ev_t = st.altair_chart(styled((donut + labels + center).properties(height=H - 34)), width="stretch", on_select="rerun",
                                   selection_mode=["tier_pick"], key="tier_chart")
            tier_sel = picked(ev_t, "tier_pick", "tier")
    scope_t = scope[scope.tier == tier_sel] if tier_sel else scope
    q = scope_t.qualified_targeted.sum()
    rate_now = scope_t.new_cards.sum() / q if q else float("nan")
    top = by_city.sort_values("new_cards", ascending=False).iloc[0] if len(by_city) else None
    with kpi_slot.container():
        kpis([("New Cards", f"{int(scope_t.new_cards.sum()):,}", " · ".join(x for x in [city_sel or "All cities", tier_sel or "all cards", year] if x), CORAL),
              ("Qualified Offers", f"{int(q):,}", "offers to customers who met the card's rules", SLATE),
              ("Penetration Rate", pct(rate_now), f"<span class='{'up' if rate_now >= BASELINE else 'down'}'>{rate_now / BASELINE:.2f}×</span> the 3% baseline"
               if q else "", GOLD),
              ("Top City", top.city if top is not None else "", f"{int(top.new_cards):,} new cards" if top is not None else "", ICE)])

    g = with_rate(scope_t.groupby(["cohort_generation", "income_band"], as_index=False)[["new_cards", "qualified_targeted"]].sum())
    g = g[g.new_cards > 0]
    with box():
        card_header(f"Who Took {tier_sel or 'the Cards'}", "Generation × income class · each cell shows new cards and penetration rate",
                    tag=city_sel or "All Cities")
        g["gen"] = g.cohort_generation.map(GEN)
        g["income"] = g.income_band.map(INCOME)
        g["cell"] = g.new_cards.map("{:,.0f}".format) + " · " + g.rate.map(pct)
        g["ink"] = ["#ffffff" if x else INK for x in (g.new_cards > g.new_cards.max() * 0.62 if len(g) else g.new_cards)]
        gen_order = [GEN[k] for k in ("gen_z", "millennial", "gen_x", "boomer", "silent")]
        inc_order = [INCOME[k] for k in ("low", "medium", "high", "ultra_high")]
        hov_g = alt.selection_point(fields=["gen", "income"], name="cell_hover", on="pointerover", clear="pointerout", empty=False)
        heat = alt.Chart(g).mark_rect(cornerRadius=6).encode(
            x=alt.X("income:N", sort=inc_order, title=None, axis=alt.Axis(orient="top", labelAngle=0, labelFontSize=13, labelLimit=240, domain=False, ticks=False)),
            y=alt.Y("gen:N", sort=gen_order, title=None, axis=alt.Axis(labelFontSize=13, labelLimit=240, labelPadding=10, minExtent=130, domain=False, ticks=False)),
            # temperature scale requested by the author: ice blue (fewest new cards) to blood red (most)
            color=alt.Color("new_cards:Q", title="New Cards", scale=alt.Scale(range=["#cfe8f6", "#f3e3dc", "#8a0303"], interpolate="lab"),
                            legend=alt.Legend(orient="right", format=",d", gradientLength=220)),
            stroke=alt.condition(hov_g, alt.value(SLATE), alt.value("#ffffff")),
            strokeWidth=alt.value(3),
            tooltip=[alt.Tooltip("gen:N", title="Generation"), alt.Tooltip("income:N", title="Income Class"),
                     alt.Tooltip("new_cards:Q", format=",", title="New Cards"),
                     alt.Tooltip("qualified_targeted:Q", format=",", title="Qualified Offers"),
                     alt.Tooltip("rate:Q", format=".1%", title="Penetration Rate")]).add_params(hov_g)
        cell_txt = alt.Chart(g).mark_text(fontSize=13, fontWeight=600).encode(
            x=alt.X("income:N", sort=inc_order), y=alt.Y("gen:N", sort=gen_order), text="cell:N",
            color=alt.condition(alt.datum.ink == "#ffffff", alt.value("#ffffff"), alt.value(INK)))
        st.altair_chart(styled((heat + cell_txt).properties(height=360, padding={"left": 12, "right": 8, "top": 6, "bottom": 6})),
                        width="stretch", key="group_chart")
    with st.expander("Table View"):
        t = g[["gen", "income", "qualified_targeted", "new_cards", "rate"]].sort_values("new_cards", ascending=False).copy()
        t["rate"] = t.rate.map(pct)
        st.dataframe(t.rename(columns={"gen": "Generation", "income": "Income Class", "qualified_targeted": "Qualified Offers",
                                       "new_cards": "New Cards", "rate": "Penetration Rate"}), hide_index=True, width="stretch")

# ---------------------------------------------------------------------------------------------------
elif page == "High-Acceptance Cohorts":
    page_title("High-Acceptance Cohorts", "Customer groups accepting at 5% or more from January 2022 to October 2026 "
               "(at least 200 qualified offers), against a baseline of about 3%. Click a cohort to follow it quarter by quarter.")
    c1, c2, _ = st.columns([1, 1.4, 2])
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
    ca["label"] = ca.short + ca.groupby("short").cumcount().map(lambda k: "​" * k)
    ca["lift"] = ca.acceptance_rate / BASELINE
    label_w = int(min(520, max(260, 7.2 * ca.short.str.len().max())))   # pixels reserved for the names
    kpi_slot = st.empty()

    with box():
        card_header("Cohorts Accepting at 5% or More", "Bar color = card · dashed lines mark the 3% baseline and the 5% marker")
        sel_k = alt.selection_point(fields=["cohort_id"], name="cohort_pick")
        hov_k = alt.selection_point(fields=["cohort_id"], name="cohort_hover", on="pointerover", clear="pointerout", empty=False)
        hbar = alt.Chart(ca).mark_bar(cornerRadiusEnd=6, height={"band": 0.62}).encode(
            x=alt.X("acceptance_rate:Q", title="Qualified Acceptance, January 2022 to October 2026",
                    axis=alt.Axis(format="%", tickCount=6), scale=alt.Scale(domain=[0, max(0.07, ca.acceptance_rate.max() * 1.12)])),
            y=alt.Y("label:N", sort=list(ca.label), title=None, axis=alt.Axis(labelLimit=label_w, labelFontSize=13, minExtent=label_w, labelPadding=8)),
            color=alt.Color("tier:N", scale=TIER_SCALE, legend=None),
            opacity=alt.condition(sel_k, alt.value(1), alt.value(0.3)),
            stroke=alt.condition(hov_k, alt.value(SLATE), alt.value(None)), strokeWidth=alt.value(2),
            tooltip=[alt.Tooltip("cohort:N", title="Cohort"), alt.Tooltip("acceptance_rate:Q", format=".2%", title="Acceptance"),
                     alt.Tooltip("lift:Q", format=".2f", title="× Baseline"),
                     alt.Tooltip("qualified_offers:Q", format=",", title="Qualified Offers"),
                     alt.Tooltip("new_cards:Q", format=",", title="New Cards")]).add_params(sel_k, hov_k)
        vals = alt.Chart(ca).mark_text(align="left", dx=8, fontSize=12, fontWeight=600, color=INK).encode(
            x="acceptance_rate:Q", y=alt.Y("label:N", sort=list(ca.label)), text=alt.Text("acceptance_rate:Q", format=".2%"))
        refs = pd.DataFrame({"x": [BASELINE, MARKER], "label": ["Baseline About 3%", "5% Marker"]})
        rule = alt.Chart(refs).mark_rule(strokeDash=[4, 4], color=INK2, strokeWidth=1).encode(x="x:Q")
        rule_t = alt.Chart(refs).mark_text(align="left", dx=4, dy=-6, fontSize=11, color=INK2, baseline="bottom").encode(
            x="x:Q", y=alt.value(0), text="label:N")
        ev_k = st.altair_chart(styled((hbar + vals + rule + rule_t).properties(height=max(320, 56 * len(ca)),
                                      padding={"left": 12, "right": 16, "top": 12, "bottom": 4})), width="stretch",
                               on_select="rerun", selection_mode=["cohort_pick"], key=f"cohort_chart_{card}_{offer}")
        cohort_sel = picked(ev_k, "cohort_pick", "cohort_id")
    row = ca[ca.cohort_id == cohort_sel].iloc[0] if cohort_sel in set(ca.cohort_id) else ca.sort_values("qualified_offers", ascending=False).iloc[0]

    cq = run(reviewer, "SELECT * FROM app.cohort_quarterly WHERE group_id = %s", (row.group_id,))
    cq = nums(cq, ["qualified_offers", "new_cards"])
    cq["offer"] = cq.offer_code.map(OFFER_LABEL)
    if offer != "All Offers":
        cq = cq[cq.offer == offer]
    elif card != "All Cards":
        cq = cq[cq.tier == card]
    ln = with_rate(cq.copy(), den="qualified_offers")
    ln = ln[ln.qualified_offers >= 50].sort_values("quarter_start")
    peak = ln[ln.tier == row.tier].sort_values("rate", ascending=False).head(1)
    with kpi_slot.container():
        kpis([("Selected Cohort", f"{row.tier}", html.escape(row.short) + ("" if cohort_sel else " · largest; click a bar to switch"), TIER_COLOR[row.tier]),
              ("Acceptance", f"{row.acceptance_rate:.2%}", f"<span class='up'>{row.lift:.2f}×</span> the 3% baseline", CORAL),
              ("Qualified Offers", f"{int(row.qualified_offers):,}", f"{int(row.new_cards):,} new cards", SLATE),
              ("Best Quarter", peak.quarter_label.iloc[0] if len(peak) else "n/a", f"{peak.rate.iloc[0]:.2%} on {OFFER_SHORT[peak.offer_code.iloc[0]]}" if len(peak) else "", GOLD)])

    with box():
        card_header("Qualified Acceptance by Quarter", "Hover for every offer in a quarter", tag=row.short)
        order = sorted(cq.quarter_label.unique())
        nearest = alt.selection_point(fields=["quarter_label"], name="q_hover", on="pointerover", nearest=True, clear="pointerout", empty=False)
        base = alt.Chart(ln).encode(x=alt.X("quarter_label:N", sort=order, title="Quarter", axis=alt.Axis(labelAngle=-45, labelOverlap=True)))
        lines = base.mark_line(strokeWidth=2.5, interpolate="monotone").encode(
            y=alt.Y("rate:Q", title="Qualified Acceptance Rate", axis=alt.Axis(format="%", tickCount=6)),
            color=alt.Color("offer:N", scale=OFFER_SCALE, legend=None))
        pts = base.mark_point(filled=True, size=70, stroke="#ffffff", strokeWidth=2).encode(
            y="rate:Q", color=alt.Color("offer:N", scale=OFFER_SCALE, legend=None),
            opacity=alt.condition(nearest, alt.value(1), alt.value(0.55)),
            tooltip=[alt.Tooltip("offer:N", title="Offer"), alt.Tooltip("quarter_label:N", title="Quarter"),
                     alt.Tooltip("rate:Q", format=".2%", title="Acceptance"),
                     alt.Tooltip("qualified_offers:Q", format=",", title="Qualified Offers"),
                     alt.Tooltip("new_cards:Q", format=",", title="New Cards")]).add_params(nearest)
        cross = base.mark_rule(color=INK2, strokeWidth=1).encode(opacity=alt.condition(nearest, alt.value(0.45), alt.value(0)))
        qrefs = alt.Chart(refs).mark_rule(strokeDash=[4, 4], color=INK2, strokeWidth=1).encode(y="x:Q")
        qref_t = alt.Chart(refs).mark_text(align="left", x=4, dy=-6, fontSize=11, color=INK2).encode(y="x:Q", text="label:N")
        # no legend: each line is named at its last point (identity never rests on color alone)
        last = ln.groupby("offer_code", as_index=False).tail(1).copy()
        last["short"] = last.offer_code.map(OFFER_SHORT)
        gap = max(0.0035, (ln.rate.max() if len(ln) else 0.08) * 0.045)
        last = last.sort_values("rate", ascending=False)
        ys = []
        for v in last.rate:
            ys.append(min(v, ys[-1] - gap) if ys else v)
        last["label_y"] = ys
        end_lbl = alt.Chart(last).mark_text(align="left", dx=10, fontSize=12, fontWeight=700).encode(
            x=alt.X("quarter_label:N", sort=order), y="label_y:Q", text="short:N",
            color=alt.Color("offer:N", scale=OFFER_SCALE, legend=None))
        st.altair_chart(styled((qrefs + qref_t + cross + lines + pts + end_lbl).properties(
            height=440, padding={"left": 8, "right": 200, "top": 10, "bottom": 8})), width="stretch", key="quarter_chart")

    c_a, c_b = st.columns(2, gap="medium")
    with c_a:
        with st.expander("Table View: This Cohort by Quarter and Offer"):
            tv = with_rate(cq.copy(), den="qualified_offers").sort_values(["quarter_start", "offer_code"])
            tv["rate"] = tv.rate.map(lambda x: pct(x, 2))
            st.dataframe(tv[["quarter_label", "offer", "qualified_offers", "new_cards", "rate"]].rename(
                columns={"quarter_label": "Quarter", "offer": "Offer", "qualified_offers": "Qualified Offers", "new_cards": "New Cards",
                         "rate": "Acceptance"}), hide_index=True, width="stretch")
    with c_b:
        cg = run(reviewer, "SELECT * FROM app.cohort_growth WHERE growing_above_10pct ORDER BY tier, generation")
        if card != "All Cards":
            cg = cg[cg.tier == card]
        with st.expander(f"Cohorts Growing Above 10% a Year ({len(cg)})"):
            st.caption("Qualified acceptance up more than 10% in 2025 vs 2024 and in Jan to Oct 2026 vs the same months of 2025 "
                       "(EVAL_PROTOCOL.md section 8).")
            if cg.empty:
                st.write("No cohort meets the growth rule for this card.")
            else:
                cg["cohort"] = cg.income_band.map(INCOME) + " " + cg.geo_designation + " " + cg.generation.map(GEN) + ": " + cg.tier
                show = cg[["cohort", "growth_train", "growth_test", "rate_2024", "rate_2025", "rate_2026"]].copy()
                for c in show.columns[1:]:
                    show[c] = pd.to_numeric(show[c]).map(pct)
                st.dataframe(show.rename(columns={"cohort": "Cohort", "growth_train": "Growth 2025 vs 2024", "growth_test": "Growth 2026 vs 2025",
                                                  "rate_2024": "2024", "rate_2025": "2025", "rate_2026": "2026 (Jan-Oct)"}),
                             hide_index=True, width="stretch")

# ---------------------------------------------------------------------------------------------------
else:
    page_title("Next Campaign: Review Targets", "The model's top-ranked customers for the November 2026 campaign in your cities. "
               "Click a target to see why it was chosen, then accept or exclude it; decisions reach the Lakehouse nightly and show up in Genie.")
    c1, c2, c3, _ = st.columns([1, 1, 1.6, 0.6])
    city = c1.selectbox("City", ["All Cities"] + cities, key="rv_city")
    tier = c2.selectbox("Card", TIERS, key="rv_tier")
    one_city = city != "All Cities"
    offers = run(reviewer, "SELECT DISTINCT offer_code, offer_description FROM app.targets WHERE card_product = %s"
                 + (" AND city = %s" if one_city else "") + " ORDER BY offer_code", (tier, city) if one_city else (tier,))
    if offers.empty:
        st.info("No targets for this city and card.")
        st.stop()
    offer_by_label = {OFFER_LABEL.get(c, d): c for c, d in zip(offers.offer_code, offers.offer_description)}
    offer = offer_by_label[c3.selectbox("Offer", list(offer_by_label), key="rv_offer")]

    tg = run(reviewer, """SELECT t.target_id, t.city, t.rank_in_tier, t.score, t.explanation, t.reason_1, r.decision
                          FROM app.targets t LEFT JOIN app.latest_reviews r ON r.target_id = t.target_id
                          WHERE t.card_product = %s AND t.offer_code = %s""" + (" AND t.city = %s" if one_city else "") + """
                          ORDER BY t.rank_in_tier LIMIT 200""", (tier, offer, city) if one_city else (tier, offer))
    tg["decision"] = tg.decision.fillna("not reviewed").str.title()
    tg["score"] = pd.to_numeric(tg.score)
    tg["likelihood"] = tg.score * 100   # the model's predicted probability of accepting this offer, in percent
    # age mix for the city (or all your cities): sum the per-city counts, then shares and the ratio to the most-selected group
    mix = run(reviewer, "SELECT age_group, SUM(qualified) AS qualified, SUM(selected) AS selected FROM app.selection_mix WHERE card_product = %s"
              + (" AND city = %s" if one_city else "") + " GROUP BY age_group", (tier, city) if one_city else (tier,))
    if not mix.empty:
        mix = nums(mix, ["qualified", "selected"])
        mix["share_of_qualified"] = mix.qualified / mix.qualified.sum()
        mix["share_of_selected"] = mix.selected / max(mix.selected.sum(), 1)
        sel_rate = mix.selected / mix.qualified.where(mix.qualified > 0)
        mix["adverse_impact_ratio"] = (sel_rate / sel_rate.max()).fillna(0) if sel_rate.max() > 0 else 0.0
    flagged = mix[mix.adverse_impact_ratio < 0.8].age_group.map(GEN).tolist() if not mix.empty else []
    reviewed = int((tg.decision != "Not Reviewed").sum())
    kpis([("Targets", f"{len(tg):,}", f"top ranked for {tier} in {html.escape(city if one_city else 'all your cities')}", TIER_COLOR[tier]),
          ("Avg Likelihood to Accept", f"{tg.score.mean():.1%}", f"<span class='up'>{tg.score.mean() / BASELINE:.1f}×</span> the 3% baseline", CORAL),
          ("Reviewed", f"{reviewed:,}", f"{len(tg) - reviewed:,} still to review", SLATE),
          ("Fairness Check", f"{len(flagged)} flagged", ", ".join(flagged) + " below 0.8" if flagged else "no age group below 0.8", "#B42318" if flagged else "#00875A")])

    if not mix.empty:
        with st.expander(f"Fairness Check: Age Mix of Selected Targets ({len(flagged)} group{'s' if len(flagged) != 1 else ''} below 0.8)", expanded=False):
            mix["Age Group"] = mix.age_group.map(GEN)
            mix["Flag"] = mix.adverse_impact_ratio.map(lambda r: "Below 0.8" if r < 0.8 else "")
            air = alt.Chart(mix).mark_bar(cornerRadiusEnd=5, height={"band": 0.66}).encode(
                x=alt.X("adverse_impact_ratio:Q", title="Selection Rate vs the Most-Selected Group", scale=alt.Scale(domain=[0, 1.05])),
                y=alt.Y("Age Group:N", sort="-x", title=None),
                color=alt.condition(alt.datum.adverse_impact_ratio < 0.8, alt.value("#B42318"), alt.value(NEUTRAL)),
                tooltip=[alt.Tooltip("Age Group:N"), alt.Tooltip("adverse_impact_ratio:Q", format=".2f", title="Ratio"),
                         alt.Tooltip("share_of_qualified:Q", format=".0%", title="Share of Qualified"),
                         alt.Tooltip("share_of_selected:Q", format=".0%", title="Share of Selected")])
            air_l = alt.Chart(mix).mark_text(align="left", dx=6, fontSize=11, color=INK2).encode(
                x="adverse_impact_ratio:Q", y=alt.Y("Age Group:N", sort="-x"), text=alt.Text("adverse_impact_ratio:Q", format=".2f"))
            line08 = alt.Chart(pd.DataFrame({"x": [0.8]})).mark_rule(strokeDash=[4, 4], color=INK2).encode(x="x:Q")
            st.altair_chart(styled((air + air_l + line08).properties(height=190)), width="stretch", key="mix_chart")
            show = mix[["Age Group", "qualified", "selected", "share_of_qualified", "share_of_selected", "adverse_impact_ratio", "Flag"]].copy()
            for c in ["share_of_qualified", "share_of_selected"]:
                show[c] = show[c].map("{:.0%}".format)
            show["adverse_impact_ratio"] = show.adverse_impact_ratio.map("{:.2f}".format)
            st.dataframe(show.rename(columns={"qualified": "Qualified", "selected": "Selected", "share_of_qualified": "Share of Qualified",
                                              "share_of_selected": "Share of Selected", "adverse_impact_ratio": "Adverse Impact Ratio"}),
                         hide_index=True, width="stretch", key="mix_table")
            st.caption("The model never uses age, but it can pick up age-linked patterns through other facts. Below 0.8 is flagged "
                       "for review; selection is not adjusted by age.")

    left, right = st.columns([3, 2], gap="medium")
    with left:
        with box():
            card_header(f"Top {len(tg)} Targets", "Click a row to open it")
            view = tg[["rank_in_tier", "city", "likelihood", "decision", "reason_1"]].rename(
                columns={"rank_in_tier": "Rank", "city": "City", "likelihood": "Likelihood to Accept", "decision": "Decision", "reason_1": "Top Reason"})
            pick = st.dataframe(view, hide_index=True, width="stretch", height=600, on_select="rerun", selection_mode="single-row", key="rv_table",
                                column_config={"Likelihood to Accept": st.column_config.ProgressColumn(
                                    "Likelihood to Accept", format="%.1f%%", min_value=0, max_value=float(max(tg.likelihood.max(), 1.0)),
                                    help="The model's predicted probability that this customer accepts the offer"),
                                    "Rank": st.column_config.NumberColumn("Rank", format="#%d", width="small")})
            rows = pick.selection.rows if pick else []
            by_label = {f"#{int(r.rank_in_tier)}  {r.target_id}": r.target_id for r in tg.itertuples()}
            chosen = st.selectbox("Or Find a Target by Rank or ID", ["(none)"] + list(by_label), key="rv_pick")
    tid = tg.iloc[rows[0]].target_id if rows else by_label.get(chosen) or tg.target_id.iloc[0]
    with right:
        t = run(reviewer, "SELECT * FROM app.targets WHERE target_id = %s", (tid,))
        r = t.iloc[0]
        p = float(r.score)
        with box():
            st.markdown(f"<div class='ctitle'>Target #{int(r.rank_in_tier):,} · {html.escape(r.city)}</div>"
                        f"<div style='margin:6px 0 4px 0'><span class='pill' style='background:{TIER_COLOR[r.card_product]};color:#fff'>{html.escape(r.card_product)}</span>"
                        f"<span class='pill'>{html.escape(OFFER_LABEL.get(r.offer_code, r.offer_description))}</span>"
                        f"<span class='pill'>Annual Fee ${int(r.annual_fee)}</span></div>"
                        f"<div class='csub' style='margin-top:6px'>Likelihood to Accept · rank {int(r.rank_in_tier):,} of {int(r.tier_size):,}</div>"
                        f"<div style='display:flex;align-items:baseline;gap:10px'><span style='font-size:2rem;font-weight:700;color:{INK}'>{p:.1%}</span>"
                        f"<span class='up'>{p / BASELINE:.1f}× the 3% baseline</span></div>"
                        f"<div class='meter'><div style='width:{min(100, p / max(float(tg.score.max()), 0.0001) * 100):.0f}%'></div></div>",
                        unsafe_allow_html=True)
            why = (r.explanation or "").replace("Why: ", "") or "No generated explanation; see the reasons below."
            st.markdown("<div class='ctitle' style='margin-top:12px'>Why This Target</div>"
                        f"<div class='why'>{html.escape(why)}</div>"
                        "<div class='ctitle' style='margin-top:10px'>Top Reasons</div>"
                        + "".join(f"<div class='reason'><b>{k}</b><span>{html.escape(x)}</span></div>" for k, x in enumerate((r.reason_1, r.reason_2, r.reason_3), 1)),
                        unsafe_allow_html=True)
            with st.form("decide", clear_on_submit=True, border=False):
                reason = st.text_input("Reason (Optional)", max_chars=500, placeholder="e.g. already holds a competitor card")
                b1, b2 = st.columns(2)
                with b1:
                    with st.container(key="act_accept"):
                        accept = st.form_submit_button("Accept", type="primary", width="stretch")
                with b2:
                    with st.container(key="act_exclude"):
                        exclude = st.form_submit_button("Exclude", width="stretch")
                if accept or exclude:
                    decision = "accept" if accept else "exclude"
                    run(reviewer, "INSERT INTO app.target_reviews (target_id, campaign_region, card_product, offer_code, decision, reason) VALUES (%s, %s, %s, %s, %s, %s)",
                        (tid, r.campaign_region, tier, offer, decision, reason or None), write=True)   # the target's own region (row-level security)
                    st.success(f"Recorded: {decision}. Decisions are copied to the Lakehouse nightly.")
            hist = run(reviewer, "SELECT decision, reason, created_at FROM app.target_reviews WHERE target_id = %s ORDER BY created_at DESC", (tid,))
            st.markdown("<div class='ctitle' style='margin-top:6px'>Review History</div>", unsafe_allow_html=True)
            if hist.empty:
                st.caption("Not reviewed yet.")
            else:
                st.markdown("<div class='tl'>" + "".join(
                    f"<div><b>{html.escape(str(h.decision).title())}</b> · {pd.to_datetime(h.created_at):%b %d, %Y %H:%M}"
                    + (f"<br>{html.escape(str(h.reason))}" if h.reason else "") + "</div>" for h in hist.head(6).itertuples()) + "</div>",
                    unsafe_allow_html=True)
                with st.expander("History Table"):
                    st.dataframe(hist.rename(columns={"decision": "Decision", "reason": "Reason", "created_at": "Recorded At"}),
                                 hide_index=True, width="stretch", key="hist_table")
            st.caption(f"Target {tid} · customer {r.customer_id} (synthetic) · model version {r.model_version}")
