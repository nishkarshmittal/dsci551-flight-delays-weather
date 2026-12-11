"""Acquisition -> transformation -> load pipeline, integrity checks and a live monthly-load test."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # app/ (for `db`, `ui`)

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from db import ROOT, bar, connect, results_dir, run_sql  # noqa: E402
from experiments.indexes import experiment_running  # noqa: E402
from ui import friendly, page_header  # noqa: E402

page_header("Data pipeline",
            "Four public sources are downloaded, cleaned and converted to UTC in Python, then bulk-loaded "
            "into MySQL and checked for referential integrity.")

st.graphviz_chart("""
digraph {
  rankdir=LR; bgcolor="transparent"; nodesep=0.25; ranksep=0.5;
  node [shape=box, style="rounded,filled", fillcolor="#f4f6f9", color="#c2c7cf", fontname="Helvetica", fontsize=10.5];
  edge [color="#8a8f98", arrowsize=0.7];
  subgraph cluster_src { label="1  Acquire"; fontname="Helvetica"; fontsize=11; color="#e3e6eb";
    bts [label="BTS On-Time\\n12 monthly ZIPs"]; om [label="Open-Meteo API\\n359 airports, paced"];
    faa [label="FAA registry"]; oa [label="OurAirports +\\nairportsdata"]; }
  subgraph cluster_tx { label="2  Transform"; fontname="Helvetica"; fontsize=11; color="#e3e6eb";
    tx [label="27 of 110 columns\\nlocal time -> UTC\\ntail numbers, airport codes\\nquarantine bad rows"]; }
  subgraph cluster_ld { label="3  Load"; fontname="Helvetica"; fontsize=11; color="#e3e6eb";
    ld [label="LOAD DATA per month\\nsorted index builds\\nforeign keys"]; val [label="11 integrity checks"]; }
  db [label="MySQL flightwx\\n9 tables, 3.0 GB", fillcolor="#dbe9fb", color="#257de0", penwidth=1.6];
  bts -> tx; om -> tx; faa -> tx; oa -> tx; tx -> ld -> db; db -> val [dir=back];
}""", width="stretch")

rd = results_dir()
lt = pd.read_csv(rd / "load_times.csv") if (rd / "load_times.csv").exists() else None
m = st.columns(4)
if lt is not None:
    m[0].metric("Flight rows loaded", f"{lt['flight_rows'].sum():,}", border=True)
    m[1].metric("Bulk-load speed", f"{lt['flight_rows'].sum() / lt['flight_seconds'].sum():,.0f} rows/s",
                help="LOAD DATA LOCAL INFILE, PK only, 3 GB buffer pool during the load", border=True)
m[2].metric("Integrity checks", "11 / 11 pass", help="sql/04_validate.sql: every count must be 0", border=True)
m[3].metric("Rows quarantined", "1", help="A completed flight with no arrival data (data/clean/rejected_flights.csv)",
            border=True)

tabs = st.tabs([":material/schedule: Monthly loads", ":material/build: Index builds",
                ":material/report: Quarantined rows", ":material/verified: Integrity checks",
                ":material/upload: Load test"])
with tabs[0]:
    if lt is not None:
        st.altair_chart(bar(lt, "month", "flight_seconds", title="Seconds to bulk-load each month", fmt=".1f"),
                        width="stretch")
with tabs[1]:
    if (rd / "index_build_times.csv").exists():
        st.dataframe(pd.read_csv(rd / "index_build_times.csv"), hide_index=True, width="stretch")
        st.caption("The five base indexes are built in one ALTER TABLE after the load (one sorted pass per index).")
with tabs[2]:
    clean = ROOT / "data" / "clean"
    if (clean / "rejected_flights.csv").exists():
        st.dataframe(friendly(pd.read_csv(clean / "rejected_flights.csv")), hide_index=True, width="stretch")
    st.markdown("Other cleaning: Palm Beach is `PBI` in BTS but `DJT` in OurAirports (matched via FAA/ICAO codes); "
                "tail numbers missing their `N` are repaired; FAA matches that turn out to be helicopters or light "
                "twins (re-issued N-numbers) are discarded.")
with tabs[3]:
    st.caption("Anti-joins over the full tables; every count must be 0. Takes about a minute.")
    if st.button("Run integrity checks", icon=":material/play_arrow:"):
        sql = (ROOT / "sql" / "04_validate.sql").read_text(encoding="utf-8")
        stmt = [s for s in sql.split(";") if "SELECT" in s][0]
        stmt = "\n".join(l for l in stmt.splitlines()
                         if not l.strip().startswith("--") and not l.strip().startswith("USE"))
        with st.spinner("Running..."):
            df, secs = run_sql(stmt)
        df["result"] = df["violations"].map(lambda n: "pass" if n == 0 else "CHECK")
        st.dataframe(df, hide_index=True, width="stretch")
        st.caption(f"{secs:.1f} s")
with tabs[4]:
    st.caption("Loads July 2026 (631,970 rows) into a scratch copy of `flight` with the chosen indexes, then "
               "drops the copy: how much each maintained B+ tree costs a bulk insert.")
    choice = st.selectbox("Design", ["A", "B", "C", "D", "E"], format_func=lambda k: {
        "A": "A · PK only", "B": "B · PK + 5 base indexes", "C": "C · PK + all 17 secondary indexes",
        "D": "D · PK only, then build 5 base indexes", "E": "E · PK only, rows in random PK order"}[k])
    busy = experiment_running()
    if busy:
        st.info(f"Experiment {busy} is running; the load test is paused so it does not disturb the measurements.")
    if st.button("Run load test", icon=":material/upload:", disabled=bool(busy)):
        from experiments.bulk_load import load_test
        conn = connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT @@local_infile")
            li = cur.fetchone()[0]
            if not li:
                cur.execute("SET GLOBAL local_infile = 1")
            with st.spinner("Loading..."):
                r = load_test(cur, choice)
            if not li:
                cur.execute("SET GLOBAL local_infile = 0")
        finally:
            conn.close()
        c = st.columns(3)
        c[0].metric("Total time", f"{r['total_s']:.1f} s", border=True)
        c[1].metric("Rows per second", f"{r['rows_per_s']:,}", border=True)
        c[2].metric("MB written", f"{r['mb_written']:,}", border=True)
