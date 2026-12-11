"""Recorded physical-design experiments (experiments/results/*.json)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # app/ (for `db`, `ui`)

import altair as alt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from db import BLUE, GRID, INK2, results_dir  # noqa: E402
from ui import badges, page_header  # noqa: E402

page_header("Experiment results",
            "Each experiment runs one workload query under alternative physical designs: 1 cold run + 5 warm "
            "runs (median shown), buffer pool 128 MB so the 591 MB flight table cannot fit in memory.")

files = sorted(results_dir().glob("E*.json"), key=lambda p: (int("".join(ch for ch in p.stem if ch.isdigit())), p.stem))
if not files:
    st.warning("No results yet - run experiments/run_experiments.py")
    st.stop()
exps = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in files}
eid = st.selectbox("Experiment", list(exps), format_func=lambda k: f"{k} · {exps[k]['title']}")
e = exps[eid]


def fmt(ms: float) -> str:
    return f"{ms/1000:,.1f} s" if ms >= 1000 else (f"{ms:,.0f} ms" if ms >= 10 else f"{ms:,.1f} ms")


if eid == "E8":
    df = pd.DataFrame(e["results"])
    with st.container(border=True):
        st.markdown(f"**Workload operation.** Monthly bulk load of {df['rows'].iloc[0]:,} rows (July 2026) into a "
                    "scratch copy of `flight`.")
        badges(["B+ tree maintenance", "bulk insert", "sorted index build", "page splits"])
    m = st.columns(3)
    m[0].metric("PK only", f"{df.total_s.iloc[0]:.1f} s", border=True)
    m[1].metric("PK + 17 secondary indexes", f"{df.total_s.iloc[2]:.1f} s",
                delta=f"{df.total_s.iloc[2]/df.total_s.iloc[0]:.1f}x slower", delta_color="inverse", border=True)
    m[2].metric("Random primary-key order", f"{df.total_s.iloc[4]:.1f} s",
                delta=f"{df.data_mb.iloc[4]} MB vs {df.data_mb.iloc[0]} MB table", delta_color="off", border=True)
    chart = alt.Chart(df).mark_bar(color=BLUE, cornerRadiusEnd=4).encode(
        y=alt.Y("design:N", sort=None, title=None, axis=alt.Axis(labelColor=INK2, labelLimit=320)),
        x=alt.X("total_s:Q", title="seconds (load + index build)", axis=alt.Axis(gridColor=GRID, labelColor=INK2)),
        tooltip=list(df.columns)).properties(height=alt.Step(32))
    labels = chart.mark_text(align="left", dx=4, color=INK2).encode(text=alt.Text("total_s:Q", format=".1f"))
    t1, t2 = st.tabs([":material/bar_chart: Chart", ":material/table: Table"])
    with t1:
        st.altair_chart((chart + labels).configure_view(strokeWidth=0), width="stretch")
    with t2:
        st.dataframe(df, hide_index=True, width="stretch")
    st.stop()

with st.container(border=True):
    st.markdown(f"**Query {e['query']}.** {e['question']}")
    badges([c.strip() for c in e["focus"].replace(";", ",").split(",") if c.strip()][:8])

rows = []
for v in e["variants"]:
    sf, sw = v["status_first"], v["status_warm"]
    rows.append({"design": v["design"], "condition": v["condition"], "median_ms": round(v["median_s"] * 1000, 1),
                 "first_ms": round(v["first_s"] * 1000, 1), "plan": v["plan"], "est_cost": v["est_cost"],
                 "rows_read": sf.get("Innodb_rows_read"),
                 # Innodb_data_read wraps at 4 GiB on this server, hence the modulo
                 "mb_read": round((sw.get("Innodb_data_read", 0) % 2**32) / 2**20, 1),
                 "merge_passes": sw.get("Sort_merge_passes"), "returned": v["rows_returned"]})
df = pd.DataFrame(rows)

conditions = list(dict.fromkeys(df["condition"]))
cards = st.columns(min(4, len(conditions)))
for i, cond in enumerate(conditions[:4]):
    sub = df[df.condition == cond]
    best, worst = sub.loc[sub.median_ms.idxmin()], sub.loc[sub.median_ms.idxmax()]
    cards[i].metric(cond, fmt(best.median_ms), border=True,
                    delta=f"{worst.median_ms / max(best.median_ms, 0.01):,.0f}x faster than the slowest",
                    help=f"Fastest: {best.design}. Slowest: {worst.design} ({fmt(worst.median_ms)}).")

t1, t2, t3 = st.tabs([":material/bar_chart: Chart", ":material/table: All variants", ":material/account_tree: Plans"])
with t1:
    st.caption("Warm median per design. Each panel is one workload condition with its own scale.")
    base = alt.Chart(df).encode(
        y=alt.Y("design:N", sort=None, title=None, axis=alt.Axis(labelColor=INK2, labelLimit=380)),
        x=alt.X("median_ms:Q", title="median ms", axis=alt.Axis(gridColor=GRID, labelColor=INK2, titleColor=INK2)),
        tooltip=["design", "condition", "median_ms", "first_ms", "plan", "rows_read", "mb_read"])
    chart = alt.layer(
        base.mark_bar(color=BLUE, cornerRadiusEnd=4),
        base.mark_text(align="left", dx=4, color=INK2).encode(text=alt.Text("median_ms:Q", format=",.1f")),
    ).properties(width=430, height=alt.Step(26)).facet(
        facet=alt.Facet("condition:N", sort=None, title=None,
                        header=alt.Header(labelColor="#191919", labelFontWeight="bold", labelFontSize=13)),
        columns=2).resolve_scale(x="independent").configure_view(strokeWidth=0)
    st.altair_chart(chart)
with t2:
    st.dataframe(df, hide_index=True, width="stretch",
                 column_config={"median_ms": st.column_config.NumberColumn("median ms", format="%.1f"),
                                "first_ms": st.column_config.NumberColumn("cold run ms", format="%.1f"),
                                "mb_read": st.column_config.NumberColumn("MB read from disk", format="%.1f"),
                                "est_cost": st.column_config.NumberColumn("optimizer cost", format="%.0f")})
with t3:
    for v in e["variants"]:
        with st.expander(f"{v['design']} · {v['condition']} — {fmt(v['median_s'] * 1000)}"):
            st.dataframe(pd.DataFrame(v["explain"]), hide_index=True, width="stretch")
            st.code(v["explain_analyze"], language="text")
            if v.get("filesort"):
                st.markdown("**Optimizer trace: filesort**")
                st.json(v["filesort"], expanded=False)
