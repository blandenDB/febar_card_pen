"""Local test of the campaign app with Streamlit's AppTest, against the real Lakebase views.
Runs as the CLI user acting as the roster reviewer (CARDS_DEV_REVIEWER): renders the three screens,
then opens one target on the review screen, records a decision through its form and reads it back.

Usage: DATABRICKS_CONFIG_PROFILE=febar CARDS_DEV_REVIEWER=<your email> .venv/bin/python tools/test_app.py
"""
import json
import os
import re

from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "app", "app.py")
def table_with(at, col):
    """First rendered dataframe that has the given column (AppTest does not expose element keys for tables)."""
    return next((d.value for d in at.dataframe if col in d.value.columns), None)


out = {"step": "app_test"}
at = AppTest.from_file(APP, default_timeout=180).run()
assert not at.exception, at.exception
out["city_page"] = {"metrics": {m.label: m.value for m in at.metric}, "charts": len(at.get("vega_lite_chart"))}
at.sidebar.radio[0].set_value("High-Acceptance Cohorts").run()
assert not at.exception, at.exception
out["cohorts_page"] = {"charts": len(at.get("vega_lite_chart")), "tables": len(at.dataframe),
                       "sections": [re.sub("<[^>]+>", " ", m.value).split("  ")[0].strip() for m in at.markdown if "class='section'" in m.value]}
at.selectbox(key="hc_card").select("Gold").run()
assert not at.exception, at.exception
out["cohorts_page"]["gold_filter_ok"] = len(at.get("vega_lite_chart")) >= 2 and "Platinum: 5%" not in at.selectbox(key="hc_offer").options
at.sidebar.radio[0].set_value("Target Review").run()
at.selectbox(key="rv_region").select("Triangle").run()
at.selectbox(key="rv_tier").select("Gold").run()
assert not at.exception, at.exception
mix = table_with(at, "Age Group")
targets = table_with(at, "Rank")
out["review_page"] = {"mix_rows": len(mix), "mix_flags": mix[mix["Flag"] != ""]["Age Group"].tolist(), "targets_listed": len(targets),
                      "charts": len(at.get("vega_lite_chart"))}
label = at.selectbox(key="rv_pick").options[3]
tid = label.split()[-1]
at.selectbox(key="rv_pick").select(label).run()
next(r for r in at.radio if r.label == "Decision").set_value("exclude")
at.text_input[0].input("demo review: already holds a competitor card (synthetic)")
at.button[0].click().run()
out["decision_recorded"] = any("Recorded: exclude" in x.value for x in at.success)
at.run()
hist = table_with(at, "Recorded At")
out["detail_panel"] = {"target_id": tid, "reasons_listed": sum(1 for m in at.markdown if m.value.startswith("- ")),
                       "history_rows": 0 if hist is None else len(hist), "latest_decision": None if hist is None else hist.iloc[0]["Decision"]}
out["exceptions"] = len(at.exception)
ok = (not at.exception and out["city_page"]["charts"] >= 3 and out["cohorts_page"]["charts"] >= 2 and out["cohorts_page"]["gold_filter_ok"] and out["decision_recorded"]
      and out["detail_panel"]["latest_decision"] == "exclude")
out["status"] = "ok" if ok else "failed"
print(json.dumps(out, default=str))
raise SystemExit(0 if ok else 1)
