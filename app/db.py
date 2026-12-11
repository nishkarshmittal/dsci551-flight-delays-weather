"""Database helpers shared by the Streamlit pages."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from experiments.indexes import existing_indexes, production, set_visible  # noqa: E402

# Reference palette (validated categorical order, light surface).
BLUE = "#257de0"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"


def connect():
    """A fresh connection per call site; pages are short-lived scripts."""
    return config.connect()


@st.cache_data(ttl=3600, show_spinner=False)
def lookup(sql: str) -> pd.DataFrame:
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute(sql)
        return pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
    finally:
        conn.close()


def airports() -> list[str]:
    return lookup("SELECT iata_code FROM airport ORDER BY iata_code")["iata_code"].tolist()


def carriers() -> pd.DataFrame:
    return lookup("SELECT carrier_code, carrier_name FROM carrier ORDER BY carrier_name")


def run_sql(sql: str, params: dict | None = None) -> tuple[pd.DataFrame, float]:
    conn = connect()
    try:
        cur = conn.cursor()
        t0 = time.perf_counter()
        cur.execute(sql, params or {})
        rows = cur.fetchall()
        dt = time.perf_counter() - t0
        cols = [d[0] for d in cur.description]
        return pd.DataFrame(rows, columns=cols), dt
    finally:
        conn.close()


def explain_all(sql: str, params: dict, visible: list[str] | None = None, session: dict | None = None,
                analyze: bool = True) -> dict:
    """EXPLAIN / FORMAT=TREE / EXPLAIN ANALYZE under a temporary index design.

    The production index design is always restored afterwards."""
    conn = connect()
    cur = conn.cursor()
    out = {}
    try:
        cur.execute("SET SESSION max_execution_time = 300000")
        if visible is not None:
            set_visible(cur, "flight", visible)
        for k, v in (session or {}).items():
            cur.execute(f"SET SESSION {k} = {v}")
        cur.execute("EXPLAIN " + sql, params)
        cols = [d[0] for d in cur.description]
        out["explain"] = pd.DataFrame(cur.fetchall(), columns=cols)
        cur.execute("EXPLAIN FORMAT=TREE " + sql, params)
        out["tree"] = cur.fetchone()[0]
        cur.execute("EXPLAIN FORMAT=JSON " + sql, params)
        try:
            out["cost"] = float(json.loads(cur.fetchone()[0])["query_block"]["cost_info"]["query_cost"])
        except (KeyError, ValueError):
            out["cost"] = None
        if analyze:
            # Innodb_data_read counts every byte read from disk, read-ahead included
            # (it wraps at 4 GiB on this server, hence the modulo).
            cur.execute("SHOW GLOBAL STATUS LIKE 'Innodb_data_read'")
            r0 = int(cur.fetchone()[1])
            t0 = time.perf_counter()
            cur.execute("EXPLAIN ANALYZE " + sql, params)
            out["analyze"] = cur.fetchone()[0]
            out["seconds"] = time.perf_counter() - t0
            cur.execute("SHOW GLOBAL STATUS LIKE 'Innodb_data_read'")
            out["mb_read"] = ((int(cur.fetchone()[1]) - r0) % 2**32) / 2**20
    finally:
        try:
            production(cur)
        finally:
            conn.close()
    return out


def flight_indexes() -> pd.DataFrame:
    conn = connect()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT s.index_name AS index_name,
                              GROUP_CONCAT(s.column_name ORDER BY s.seq_in_index SEPARATOR ', ') AS columns,
                              MAX(s.is_visible) AS visible, MAX(s.non_unique) = 0 AS is_unique,
                              ROUND(MAX(st.stat_value) * 16 / 1024) AS size_mb
                       FROM information_schema.statistics s
                       LEFT JOIN mysql.innodb_index_stats st ON st.database_name = s.table_schema
                            AND st.table_name = s.table_name AND st.index_name = s.index_name AND st.stat_name = 'size'
                       WHERE s.table_schema = DATABASE() AND s.table_name = 'flight'
                       GROUP BY s.index_name ORDER BY s.index_name""")
        return pd.DataFrame(cur.fetchall(), columns=["index", "columns", "visible", "unique", "size_mb"])
    finally:
        conn.close()


def results_dir() -> Path:
    return config.RESULTS


def bar(df: pd.DataFrame, x: str, y: str, title: str = "", horizontal: bool = False, fmt: str = ",.1f",
        sort=None) -> alt.Chart:
    """Single-series bar chart: one hue, rounded data ends, hover tooltip, recessive axes."""
    enc_cat = alt.X(f"{x}:N", sort=sort, title=None, axis=alt.Axis(labelColor=INK2, labelAngle=0))
    enc_val = alt.Y(f"{y}:Q", title=y.replace("_", " "),
                    axis=alt.Axis(gridColor=GRID, labelColor=INK2, titleColor=INK2, format=fmt))
    if horizontal:
        enc_cat = alt.Y(f"{x}:N", sort=sort, title=None, axis=alt.Axis(labelColor=INK2))
        enc_val = alt.X(f"{y}:Q", title=y.replace("_", " "),
                        axis=alt.Axis(gridColor=GRID, labelColor=INK2, titleColor=INK2, format=fmt))
    corner = {"cornerRadiusEnd": 4}
    chart = alt.Chart(df).mark_bar(color=BLUE, **corner).encode(
        enc_cat, enc_val, tooltip=[alt.Tooltip(c) for c in df.columns[:8]])
    return chart.properties(title=title, height=alt.Step(22) if horizontal else 300).configure_view(strokeWidth=0)
