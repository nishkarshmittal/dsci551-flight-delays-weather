"""Plan Lab: run a workload query under two index designs side by side."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # app/ (for `db`, `ui`)

import streamlit as st  # noqa: E402

from db import airports, carriers, explain_all, flight_indexes  # noqa: E402
from experiments.harness import summarize_plan  # noqa: E402
from experiments.indexes import PRODUCTION, experiment_running  # noqa: E402
from ui import page_header, step  # noqa: E402
from workload import QUERIES  # noqa: E402

page_header("Plan lab",
            "Run one query under two physical designs and compare MySQL's execution plans and timings. "
            "Indexes outside a design are made INVISIBLE for that run; the production design is restored afterwards.")

busy = experiment_running()
if busy:
    st.warning(f"Experiment {busy} is running and owns the index design, so the Plan Lab is paused. "
               "Changing index visibility now would wait behind the experiment's queries and change what it "
               "is measuring. Try again when it finishes.", icon=":material/hourglass_top:")

idx = flight_indexes()
all_names = [n for n in idx["index"].tolist() if n != "PRIMARY"]
production = [n for n in PRODUCTION["flight"] if n in all_names]
PRESETS = {"No secondary index (PK only)": [], "Production design (9 indexes)": production, "Custom": None}

left, right = st.columns([1, 1], gap="large")
with left:
    with st.container(border=True):
        step(1, "Pick a query and its parameters")
        qid = st.selectbox("Query", list(QUERIES), format_func=lambda k: f"{k} · {QUERIES[k].title}",
                           label_visibility="collapsed")
        q = QUERIES[qid]
        st.caption(q.question)
        params = {}
        pcols = st.columns(2)
        for i, p in enumerate(q.params):
            key = f"{qid}-{p.name}"
            with pcols[i % 2]:
                if p.kind == "airport":
                    opts = airports()
                    params[p.name] = st.selectbox(p.label, opts, index=opts.index(p.default), key=key)
                elif p.kind == "carrier":
                    codes = carriers()["carrier_code"].tolist()
                    params[p.name] = st.selectbox(p.label, codes, index=codes.index(p.default), key=key)
                elif p.kind == "date":
                    params[p.name] = st.date_input(p.label, p.default, min_value=date(2025, 8, 1),
                                                   max_value=date(2026, 7, 31), key=key)
                elif p.kind == "int":
                    params[p.name] = st.number_input(p.label, value=int(p.default), step=1, key=key)
                else:
                    params[p.name] = st.text_input(p.label, p.default, key=key).strip().upper()
with right:
    with st.container(border=True):
        step(2, "Pick the two designs to compare")
        designs = {}
        for label, default in (("A", 0), ("B", 1)):
            choice = st.selectbox(f"Design {label}", list(PRESETS), index=default, key=f"design-{label}")
            if PRESETS[choice] is None:
                vis = st.multiselect(f"Visible indexes in design {label}", all_names, default=production,
                                     key=f"custom-{label}")
                designs[label] = (f"Custom ({len(vis)} indexes)", vis)
            else:
                designs[label] = (choice, PRESETS[choice])
        with st.expander("Session settings (applied to both)", icon=":material/tune:"):
            sort_kb = st.select_slider("sort_buffer_size", [32, 256, 2048, 16384, 131072], value=256,
                                       format_func=lambda v: f"{v} KB" if v < 1024 else f"{v//1024} MB")
            join_kb = st.select_slider("join_buffer_size", [256, 2048, 16384, 262144], value=256,
                                       format_func=lambda v: f"{v} KB" if v < 1024 else f"{v//1024} MB")
            no_hash = st.checkbox("Disable hash join (optimizer_switch block_nested_loop=off)")
            run_analyze = st.checkbox("Run EXPLAIN ANALYZE (executes the query)", value=True)

step(3, "Compare")
if st.button("Compare designs", type="primary", icon=":material/compare_arrows:", disabled=bool(busy)):
    session = {"sort_buffer_size": sort_kb * 1024, "join_buffer_size": join_kb * 1024}
    if no_hash:
        session["optimizer_switch"] = "'block_nested_loop=off'"
    out = {}
    for label in ("A", "B"):
        with st.spinner(f"Running design {label}: {designs[label][0]}..."):
            out[label] = explain_all(q.sql(), params, visible=designs[label][1], session=session,
                                     analyze=run_analyze)
    st.session_state["plan_lab"] = {"qid": qid, "out": out, "designs": designs, "analyze": run_analyze}

res = st.session_state.get("plan_lab")
if res and res["qid"] == qid:
    out, names, analyzed = res["out"], res["designs"], res["analyze"]
    if analyzed:
        a, b = out["A"]["seconds"], out["B"]["seconds"]
        fast, slow = ("B", "A") if b < a else ("A", "B")
        ratio = max(a, b) / max(min(a, b), 1e-6)
        st.success(f"Design {fast} ({names[fast][0]}) ran **{ratio:,.0f}× faster** than design {slow}.",
                   icon=":material/speed:")
    cols = st.columns(2, gap="large")
    for col, label in zip(cols, ("A", "B")):
        o = out[label]
        with col:
            with st.container(border=True):
                st.markdown(f"#### Design {label} · {names[label][0]}")
                m = st.columns(3)
                m[0].metric("Estimated cost", f"{o['cost']:,.0f}" if o.get("cost") else "–")
                if analyzed:
                    s = o["seconds"]
                    m[1].metric("Wall time", f"{s*1000:,.0f} ms" if s < 10 else f"{s:,.1f} s")
                    m[2].metric("Read from disk", f"{o['mb_read']:,.1f} MB")
                st.markdown("**Access path:** `" + summarize_plan(o["explain"].to_dict("records")) + "`")
                tabs = st.tabs(["Plan tree", "EXPLAIN", "EXPLAIN ANALYZE"] if analyzed else ["Plan tree", "EXPLAIN"])
                with tabs[0]:
                    st.code(o["tree"], language="text")
                with tabs[1]:
                    st.dataframe(o["explain"], hide_index=True, width="stretch")
                if analyzed:
                    with tabs[2]:
                        st.code(o["analyze"], language="text")

with st.expander("How to read a plan", icon=":material/help:"):
    st.markdown("""
- **type** is the access method: `const`/`eq_ref` = one row via a unique key · `ref` = index lookup on equal values ·
  `range` = index range scan · `index` = full index scan · `ALL` = full table scan.
- **key** is the index used; **rows** × **filtered** % is the optimizer's row estimate.
- **Extra**: `Using index` = covering index (no table access) · `Using filesort` = explicit sort ·
  `Using temporary` = temporary table for GROUP BY / window · `Using join buffer (hash join)` = hash join ·
  `Using index condition` = index condition pushdown.
- In EXPLAIN ANALYZE, `actual time=first..last` is in milliseconds and `rows` / `loops` are measured, not estimated.
""")
