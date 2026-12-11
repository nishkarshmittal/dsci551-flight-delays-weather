"""Home: what the database holds, how it is shaped, and where to go next."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # app/ (for `db`, `ui`)

import streamlit as st  # noqa: E402

from db import lookup  # noqa: E402
from ui import page_header  # noqa: E402

page_header("Flight Delays & Weather",
            "Every US domestic flight from Aug 2025 to Jul 2026 (7.0M rows, BTS), linked to the hourly weather "
            "at its departure airport and to the aircraft that flew it, in MySQL 8.0.")

counts = lookup("""
    SELECT (SELECT COUNT(*) FROM flight) AS flights,
           (SELECT COUNT(*) FROM weather_hourly) AS weather_hours,
           (SELECT COUNT(*) FROM flight_delay_cause) AS delay_cause_rows,
           (SELECT COUNT(*) FROM airport) AS airports,
           (SELECT COUNT(*) FROM aircraft) AS aircraft,
           (SELECT COUNT(*) FROM carrier) AS carriers""").iloc[0]
sizes = lookup("""
    SELECT table_name AS `table`, table_rows AS est_rows,
           ROUND(data_length / 1048576) AS data_mb, ROUND(index_length / 1048576) AS index_mb
    FROM information_schema.tables WHERE table_schema = 'flightwx' AND table_name <> 'flight_load_test'
    ORDER BY data_length + index_length DESC""")
sizes["total_mb"] = sizes["data_mb"] + sizes["index_mb"]
total_gb = sizes["total_mb"].sum() / 1024

cols = st.columns(6)
for col, (label, value, help_) in zip(cols, [
        ("Flights", f"{int(counts.flights):,}", "BTS On-Time Performance, 12 monthly files"),
        ("Weather hours", f"{int(counts.weather_hours):,}", "Open-Meteo, 359 airports x 8,808 UTC hours"),
        ("Delay-cause rows", f"{int(counts.delay_cause_rows):,}", "Flights that arrived 15+ minutes late"),
        ("Airports", f"{int(counts.airports):,}", "22 time zones, Guam to Puerto Rico"),
        ("Aircraft", f"{int(counts.aircraft):,}", "Tail numbers matched to the FAA registry"),
        ("On disk", f"{total_gb:.1f} GB", "Data + indexes, all 9 tables")]):
    col.metric(label, value, help=help_, border=True)

st.subheader("Start here")
cards = st.columns(4)
for col, (page, icon, title, text) in zip(cards, [
        ("views/query_workload.py", ":material/table_view:", "Ask a question",
         "Run the ten application queries with your own airport, carrier or dates."),
        ("views/plan_lab.py", ":material/science:", "Compare index designs",
         "Run a query with and without indexes and see the plan and the speed-up."),
        ("views/experiment_results.py", ":material/monitoring:", "See the experiments",
         "Recorded timings and plans for every physical-design experiment."),
        ("views/data_pipeline.py", ":material/account_tree:", "Follow the data",
         "Sources, cleaning, bulk loads, integrity checks and a live load test.")]):
    with col.container(border=True):
        st.markdown(f"<div class='card-title'>{title}</div><div class='card-text'>{text}</div>",
                    unsafe_allow_html=True)
        try:
            st.page_link(page, label="Open", icon=icon)
        except Exception:  # noqa: BLE001 - page run outside the navigation router (tests)
            st.caption("Use the sidebar to open this page.")

left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("Schema")
    st.caption("Nine InnoDB tables. Arrows run from a foreign key to the key it references; the dashed link "
               "is the weather match on (origin airport, scheduled UTC hour).")
    dot = f"""
    digraph {{
      rankdir=LR; bgcolor="transparent"; nodesep=0.35; ranksep=0.55;
      node [shape=box, style="rounded,filled", fillcolor="#f4f6f9", color="#c2c7cf",
            fontname="Helvetica", fontsize=10.5, margin="0.18,0.08"];
      edge [color="#8a8f98", fontname="Helvetica", fontsize=9, arrowsize=0.7];
      flight [label="flight\\n{int(counts.flights):,} rows\\nPK flight_id (date order)",
              fillcolor="#dbe9fb", color="#257de0", penwidth=1.8];
      cause [label="flight_delay_cause\\n{int(counts.delay_cause_rows):,} rows\\nPK = FK flight_id"];
      weather [label="weather_hourly\\n{int(counts.weather_hours):,} rows\\nPK (airport_id, obs_hour_utc)"];
      airport [label="airport\\n{int(counts.airports)} rows"];
      carrier [label="carrier\\n{int(counts.carriers)} rows"];
      aircraft [label="aircraft\\n{int(counts.aircraft):,} rows"];
      model [label="aircraft_model\\n130 rows"];
      wcode [label="weather_code\\n28 rows"];
      cxl [label="cancellation_reason\\n4 rows"];
      cause -> flight [label="1 : 0..1"];
      flight -> carrier; flight -> airport [label="origin, dest"]; flight -> aircraft [label="tail"];
      flight -> cxl; aircraft -> model; weather -> airport; weather -> wcode;
      flight -> weather [style=dashed, arrowhead=none, color="#257de0", label="origin + UTC hour"];
    }}"""
    st.graphviz_chart(dot, width="stretch")
with right:
    st.subheader("Storage")
    st.caption("Rows are InnoDB estimates; sizes include every secondary index.")
    st.dataframe(
        sizes[["table", "est_rows", "data_mb", "index_mb", "total_mb"]],
        hide_index=True, width="stretch",
        column_config={
            "table": "Table",
            "est_rows": st.column_config.NumberColumn("Rows (est.)", format="localized"),
            "data_mb": st.column_config.NumberColumn("Data MB", format="%d"),
            "index_mb": st.column_config.NumberColumn("Index MB", format="%d"),
            "total_mb": st.column_config.ProgressColumn("Total MB", format="%d MB", min_value=0,
                                                        max_value=float(sizes["total_mb"].max())),
        })
    st.markdown("""
| Source | Used for |
|---|---|
| BTS On-Time Performance | flights, delays, cancellations, delay causes |
| Open-Meteo archive API | hourly weather per airport (UTC) |
| FAA aircraft registry | tail number → model, year built |
| OurAirports + airportsdata | coordinates, IANA time zones |
""")
