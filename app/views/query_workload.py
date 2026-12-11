"""Run the application query workload (Q1-Q10) with user-chosen parameters."""
from __future__ import annotations

import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # app/ (for `db`, `ui`)

import streamlit as st  # noqa: E402

from db import airports, bar, carriers, run_sql  # noqa: E402
from ui import badges, friendly, page_header  # noqa: E402
from workload import QUERIES  # noqa: E402

page_header("Query workload",
            "Ten questions travelers and analysts ask of the data. Pick one, set its parameters and run it: "
            "every answer is computed live by MySQL.")

qid = st.selectbox("Question", list(QUERIES), format_func=lambda k: f"{k} · {QUERIES[k].title}")
q = QUERIES[qid]

with st.container(border=True):
    st.markdown(f"#### {q.title}")
    st.markdown(q.question)
    badges(q.operations)

with st.form(f"params-{qid}", border=True):
    params = {}
    cols = st.columns(max(1, len(q.params)))
    for col, p in zip(cols, q.params):
        with col:
            if p.kind == "airport":
                opts = airports()
                params[p.name] = st.selectbox(p.label, opts, index=opts.index(p.default))
            elif p.kind == "carrier":
                cdf = carriers()
                codes = cdf["carrier_code"].tolist()
                names = dict(zip(cdf["carrier_code"], cdf["carrier_name"]))
                params[p.name] = st.selectbox(p.label, codes, index=codes.index(p.default),
                                              format_func=lambda c: f"{c} · {names[c]}")
            elif p.kind == "date":
                params[p.name] = st.date_input(p.label, p.default, min_value=date(2025, 8, 1),
                                               max_value=date(2026, 7, 31))
            elif p.kind == "int":
                params[p.name] = st.number_input(p.label, value=int(p.default), step=1)
            else:
                params[p.name] = st.text_input(p.label, p.default).strip().upper()
    submitted = st.form_submit_button("Run query", type="primary", icon=":material/play_arrow:")

if submitted:
    with st.spinner("Running on MySQL..."):
        df, secs = run_sql(q.sql(), params)
    for c in df.columns:  # DECIMAL -> float for charts and display
        if len(df) and isinstance(df[c].dropna().iloc[0] if df[c].notna().any() else None, Decimal):
            df[c] = df[c].astype(float)
    if {"yr", "mon"} <= set(df.columns):
        df.insert(0, "month", df["yr"].astype(str) + "-" + df["mon"].astype(str).str.zfill(2))
        df = df.drop(columns=["yr", "mon"])
    if qid == "Q3" and {"origin", "dest"} <= set(df.columns):
        df.insert(0, "route", df["origin"] + " → " + df["dest"])
    st.session_state["last_result"] = {"qid": qid, "df": df, "secs": secs, "params": params,
                                       "at": time.strftime("%H:%M:%S")}

res = st.session_state.get("last_result")
if res and res["qid"] == qid:
    df, secs = res["df"], res["secs"]
    m = st.columns(3)
    m[0].metric("Rows returned", f"{len(df):,}", border=True)
    m[1].metric("Query time", f"{secs*1000:,.0f} ms" if secs < 10 else f"{secs:,.1f} s", border=True)
    m[2].metric("Ran at", res["at"], border=True)
    tabs = st.tabs([":material/bar_chart: Chart", ":material/table: Table", ":material/code: SQL"]
                   if q.chart else [":material/table: Table", ":material/code: SQL"])
    if q.chart:
        with tabs[0]:
            x, y = q.chart
            if len(df) and x in df.columns:
                horizontal = df[x].astype(str).str.len().max() > 6
                st.altair_chart(bar(df, x, y, title=f"{y.replace('_', ' ')} by {x.replace('_', ' ')}",
                                    horizontal=horizontal, sort="-x" if horizontal else None), width="stretch")
            else:
                st.info("No rows to chart for these parameters.")
        table_tab, sql_tab = tabs[1], tabs[2]
    else:
        table_tab, sql_tab = tabs[0], tabs[1]
    with table_tab:
        st.dataframe(friendly(df), hide_index=True, width="stretch")
    with sql_tab:
        st.code(q.sql(), language="sql")
        st.caption(f"Parameters: {res['params']}")
else:
    with st.expander("SQL for this question", icon=":material/code:"):
        st.code(q.sql(), language="sql")
