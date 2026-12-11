"""Shared look-and-feel helpers for the Streamlit pages."""
from __future__ import annotations

import streamlit as st

from db import lookup
from experiments.indexes import experiment_running

_CSS = """
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1280px;}
h1 {font-weight: 700; letter-spacing: -0.015em;}
[data-testid="stMetricValue"] {font-size: 1.55rem;}
[data-testid="stMetricLabel"] p {color: #5b6270;}
.hero-sub {color: #5b6270; font-size: 1.02rem; margin-top: -0.6rem; margin-bottom: 1.2rem;}
.card-title {font-weight: 600; font-size: 1.02rem; margin-bottom: 0.15rem;}
.card-text {color: #5b6270; font-size: 0.92rem; min-height: 2.6rem;}
.step {display: inline-block; background: #257de0; color: white; border-radius: 999px;
       width: 1.6rem; height: 1.6rem; text-align: center; line-height: 1.6rem;
       font-weight: 600; font-size: 0.85rem; margin-right: 0.45rem;}
</style>
"""


def page_header(title: str, subtitle: str) -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
    st.title(title)
    st.markdown(f"<div class='hero-sub'>{subtitle}</div>", unsafe_allow_html=True)


def step(n: int, text: str) -> None:
    st.markdown(f"<span class='step'>{n}</span><b>{text}</b>", unsafe_allow_html=True)


def badges(items: list[str], color: str = "blue") -> None:
    st.markdown(" ".join(f":{color}-badge[{i}]" for i in items))


def friendly(df):
    """Column names for display: 'avg_dep_delay' -> 'avg dep delay'."""
    return df.rename(columns=lambda c: str(c).replace("_", " "))


def sidebar_status() -> None:
    with st.sidebar:
        st.markdown("### :material/flight_takeoff: Flight Delays & Weather")
        st.caption("DSCI 551 · Fall 2026 · MySQL 8.0 physical-design study")
        try:
            n = lookup("SELECT table_rows AS n FROM information_schema.tables "
                       "WHERE table_schema = 'flightwx' AND table_name = 'flight'")["n"].iloc[0]
            st.success(f"Connected to MySQL · `flightwx` · ~{int(n)/1e6:.1f}M flights", icon=":material/database:")
        except Exception as exc:  # noqa: BLE001 - show any connection problem to the user
            st.error(f"MySQL not reachable: {exc}. Start the MySQL80 service and check `.env`.",
                     icon=":material/error:")
        busy = experiment_running()
        if busy:
            st.warning(f"Experiment {busy} is running: Plan Lab and load test are paused.",
                       icon=":material/hourglass_top:")
