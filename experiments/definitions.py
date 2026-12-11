
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.harness import Experiment, Variant, query_text  # noqa: E402

YEAR = ("2025-08-01", "2026-07-31")
HUB, SMALL = "DEN", "GFK"
DAY = "2026-01-15"


def grid(designs: dict, conditions: dict, sql: str, table: str = "flight", **kw) -> list[Variant]:
    """designs: label -> visible list (or (visible list, sql override));
    conditions: label -> params dict (or (params, session dict))."""
    out = []
    for dlabel, dspec in designs.items():
        visible, dsql = (dspec if isinstance(dspec, tuple) else (dspec, sql))
        for clabel, cspec in conditions.items():
            params, session = (cspec if isinstance(cspec, tuple) else (cspec, {}))
            out.append(Variant(design=dlabel, condition=clabel, sql=dsql, params=params,
                               visible={table: visible}, session=dict(session), **kw))
    return out


# --------------------------------------------------------------------- E1
def e1() -> Experiment:
    sql = query_text("q01_departure_board")
    designs = {
        "no index (PK only)": [],
        "INDEX(origin_id)": ["ix_origin"],
        "INDEX(flight_date)": ["ix_date"],
        "INDEX(origin_id, flight_date)": ["ix_flight_origin_date"],
        "INDEX(flight_date, origin_id)": ["ix_date_origin"],
    }
    conds = {
        f"{HUB} hub, 1 day": {"airport": HUB, "date_from": DAY, "date_to": DAY, "min_delay": 30},
        f"{HUB} hub, 12 months": {"airport": HUB, "date_from": YEAR[0], "date_to": YEAR[1], "min_delay": 30},
        f"{SMALL} small, 1 day": {"airport": SMALL, "date_from": DAY, "date_to": DAY, "min_delay": 30},
        f"{SMALL} small, 12 months": {"airport": SMALL, "date_from": YEAR[0], "date_to": YEAR[1], "min_delay": 30},
    }
    return Experiment("E1", "Selection: single vs composite index and column order", "Q1",
                      "Which departures from an airport in a date window were more than 30 minutes late?",
                      "table scan vs index access, composite column order, selectivity (hub vs small "
                      "airport, 1 day vs 12 months), ICP, top-N filesort", grid(designs, conds, sql))


# --------------------------------------------------------------------- E2
def e2() -> Experiment:
    sql = query_text("q02_carrier_scorecard")
    forced = sql.replace("FROM flight f", "FROM flight f FORCE INDEX (ix_carrier)")
    designs = {
        "no index (PK only)": [],
        "INDEX(carrier_code)": ["ix_carrier"],
        "INDEX(carrier_code) FORCED": (["ix_carrier"], forced),
        "covering INDEX(carrier, date, arr_delay, cancelled)": ["ix_carrier_cover"],
    }
    conds = {"WN 19.7% of rows": {"carrier": "WN"}, "AS 4.3% of rows": {"carrier": "AS"},
             "HA 0.5% of rows": {"carrier": "HA"}}
    return Experiment("E2", "Selectivity: when MySQL ignores an index; covering index", "Q2",
                      "What were one carrier's monthly on-time rate, average delay and cancellation rate?",
                      "index selectivity, optimizer choosing a table scan over an available index, "
                      "forcing the index, index-only (covering) access", grid(designs, conds, sql))


# --------------------------------------------------------------------- E4
def e4() -> Experiment:
    sql = query_text("q08_national_top_n")
    designs = {
        "no index (PK only)": [],
        "INDEX(flight_date)": ["ix_date"],
        "INDEX(dep_delay)": ["ix_dep_delay"],
        "INDEX(flight_date, dep_delay)": ["ix_date_delay"],
    }
    conds = {
        "1 week": {"date_from": "2026-01-05", "date_to": "2026-01-11", "n": 20},
        "1 month": {"date_from": "2026-01-01", "date_to": "2026-01-31", "n": 20},
        "12 months": {"date_from": YEAR[0], "date_to": YEAR[1], "n": 20},
    }
    return Experiment("E4", "Sorting: top-N filesort vs index-provided order", "Q8",
                      "What were the 20 longest departure delays nationwide in a week, a month or a year?",
                      "ORDER BY ... LIMIT: priority-queue filesort vs backward index scan with early "
                      "termination; how range selectivity decides which wins",
                      grid(designs, conds, sql, trace=True))


def e4b() -> Experiment:
    """Deep pagination forces a sort of 200,020+ rows -> external merge sort."""
    sql = query_text("q08_national_top_n").replace("LIMIT %(n)s", "LIMIT 20 OFFSET 200000")
    p = {"date_from": YEAR[0], "date_to": YEAR[1]}
    variants = [
        Variant(design="no index (PK only)", condition=f"sort_buffer_size={label}", sql=sql, params=p,
                visible={"flight": []}, session={"sort_buffer_size": size}, trace=True, runs=3)
        for label, size in (("32KB", 32768), ("256KB (default)", 262144), ("2MB", 2097152),
                            ("16MB", 16777216), ("128MB", 134217728))
    ]
    variants.append(Variant(design="INDEX(dep_delay)", condition="sort_buffer_size=256KB (default)", sql=sql,
                            params=p, visible={"flight": ["ix_dep_delay"]}, trace=True, runs=3))
    return Experiment("E4b", "Sorting: external merge sort and sort_buffer_size", "Q8 (page 10,001)",
                      "Which flights rank 200,001-200,020 by departure delay over the year (deep pagination)?",
                      "internal vs external sorting, merge passes vs sort buffer size, index-provided "
                      "order avoiding the sort", variants)


# --------------------------------------------------------------------- E5
def e5() -> Experiment:
    sql = query_text("q09_busy_hours")
    designs = {
        "no index (PK only)": [],
        "INDEX(origin_id, flight_date)": ["ix_flight_origin_date"],
        "covering INDEX(origin_id, sched_dep_hour, dep_delay, cancelled)": ["ix_origin_hour_cover"],
    }
    conds = {f"{HUB} hub": {"airport": HUB}, f"{SMALL} small": {"airport": SMALL}}
    return Experiment("E5", "Covering index and index-ordered GROUP BY", "Q9",
                      "At an airport, how many departures are scheduled in each local hour and how punctual is each hour?",
                      "index-only access vs index + clustered lookups vs table scan; grouping in index "
                      "order without a temporary table", grid(designs, conds, sql))


def e5b() -> Experiment:
    sql = query_text("q06_aircraft_day")
    designs = {
        "no index (PK only)": [],
        "INDEX(tail_number)": ["ix_tail"],
        "INDEX(tail_number, flight_date, sched_dep_utc)": ["ix_flight_tail_date_dep"],
    }
    # Same query without the window function: shows whether the index order
    # alone removes the filesort (MySQL keeps the window sort regardless).
    plain = sql.replace(",\n       LAG(f.arr_delay) OVER (ORDER BY f.sched_dep_utc) AS prev_leg_arr_delay", "")
    assert plain != sql
    p = {"tail": "N491AS", "date": DAY}
    variants = []
    for label, vis in designs.items():
        variants.append(Variant(design=label, condition="with LAG() window (Q6)", sql=sql, params=p,
                                visible={"flight": vis}, trace=True))
        variants.append(Variant(design=label, condition="plain ORDER BY (no window)", sql=plain, params=p,
                                visible={"flight": vis}, trace=True))
    return Experiment("E5b", "Index-provided ordering (with and without a window function)", "Q6",
                      "In what order did one aircraft (N491AS, 17 legs on 2026-01-15) fly its legs, and what "
                      "delay did each leg inherit?",
                      "equality on an index prefix + ORDER BY on the next index column; whether MySQL uses "
                      "the index order to skip the sort for ORDER BY and for LAG() OVER (ORDER BY ...)",
                      variants)


# --------------------------------------------------------------------- E7
def e7() -> Experiment:
    sql = query_text("q03_worst_routes")
    designs = {
        "no index (PK only)": [],
        "INDEX(flight_date)": ["ix_date"],
        "covering INDEX(origin, dest, cancelled, diverted, arr_delay, date)": ["ix_route_cover"],
    }
    conds = {
        "12 months, >= 200 flights": {"date_from": YEAR[0], "date_to": YEAR[1], "min_flights": 200},
        "January 2026, >= 20 flights": {"date_from": "2026-01-01", "date_to": "2026-01-31", "min_flights": 20},
    }
    return Experiment("E7", "Aggregation: temporary-table GROUP BY vs index-ordered grouping", "Q3",
                      "Which routes with enough flights have the highest average arrival delay?",
                      "hash aggregation in a temporary table vs streaming aggregation over a covering "
                      "index that is already ordered by (origin, dest)", grid(designs, conds, sql))


def e4c() -> Experiment:
    """Top-N below a join: the LIMIT is above the airport joins, so filesort cannot use a heap."""
    orig = query_text("q08_national_top_n")
    v2 = query_text("q08_national_top_n_v2")
    variants = []
    for clabel, p in (("1 week", {"date_from": "2026-01-05", "date_to": "2026-01-11", "n": 20}),
                      ("12 months", {"date_from": YEAR[0], "date_to": YEAR[1], "n": 20})):
        variants.append(Variant("original: ORDER BY/LIMIT above the joins", clabel, orig, p, {"flight": []},
                                trace=True))
        variants.append(Variant("rewrite: ORDER BY/LIMIT in a derived table", clabel, v2, p, {"flight": []},
                                trace=True))
    return Experiment("E4c", "Sorting: top-N heap vs full external sort (query rewrite)", "Q8",
                      "What were the 20 longest departure delays nationwide (no index on dep_delay)?",
                      "filesort priority-queue optimization; why a LIMIT above a join forces a full sort; "
                      "derived table with ORDER BY ... LIMIT", variants)


def e7b() -> Experiment:
    orig = query_text("q03_worst_routes")
    v2 = query_text("q03_worst_routes_v2")
    p = {"date_from": YEAR[0], "date_to": YEAR[1], "min_flights": 200}
    variants = [
        Variant("no index (PK only)", "original: join, then GROUP BY", orig, p, {"flight": []}),
        Variant("no index (PK only)", "rewrite: GROUP BY, then join", v2, p, {"flight": []}),
        Variant("covering INDEX(origin, dest, cancelled, diverted, arr_delay, date)", "original: join, then GROUP BY",
                orig, p, {"flight": ["ix_route_cover"]}),
        Variant("covering INDEX(origin, dest, cancelled, diverted, arr_delay, date)", "rewrite: GROUP BY, then join",
                v2, p, {"flight": ["ix_route_cover"]}),
    ]
    return Experiment("E7b", "Aggregation: aggregate before joining (query rewrite)", "Q3",
                      "Which routes with at least 200 completed flights in 12 months have the highest average arrival delay?",
                      "join-then-aggregate (2 lookups per row, temporary table) vs aggregate-then-join; "
                      "streaming GROUP BY in covering-index order", variants)


NO_WEATHER = {"E1": e1, "E2": e2, "E4": e4, "E4b": e4b, "E4c": e4c, "E5": e5, "E5b": e5b, "E7": e7, "E7b": e7b}


# --------------------------------------------------------------------- E3
Q5B = """SELECT a.iata_code AS airport,
       COUNT(*) AS flights,
       SUM(f.cancellation_code = 'B') AS weather_coded
FROM flight f
JOIN weather_hourly w ON w.airport_id = f.origin_id AND w.obs_hour_utc = f.dep_hour_utc
JOIN airport a ON a.airport_id = f.origin_id
WHERE f.cancelled = %(cancelled)s AND w.snowfall_cm >= %(min_snow)s
GROUP BY a.iata_code
ORDER BY flights DESC
LIMIT 15"""

HIST_ON = ["ANALYZE TABLE flight UPDATE HISTOGRAM ON cancelled WITH 2 BUCKETS",
           "ANALYZE TABLE weather_hourly UPDATE HISTOGRAM ON snowfall_cm WITH 128 BUCKETS"]
HIST_OFF = ["ANALYZE TABLE flight DROP HISTOGRAM ON cancelled",
            "ANALYZE TABLE weather_hourly DROP HISTOGRAM ON snowfall_cm"]


def e3() -> Experiment:
    base = ["ix_flight_origin_date", "ix_origin_dephour"]
    conds = {
        "cancelled flights, snow >= 2 cm/h": {"cancelled": 1, "min_snow": 2.0},
        "completed flights, snow >= 2 cm/h": {"cancelled": 0, "min_snow": 2.0},
    }
    variants = []
    for label, vis, hist in (
            ("no histograms", base, False),
            ("histograms on cancelled + snowfall_cm", base, True),
            ("INDEX(cancelled), no histograms", base + ["ix_cancelled"], False),
            ("INDEX(cancelled) + histograms", base + ["ix_cancelled"], True)):
        for clabel, p in conds.items():
            variants.append(Variant(design=label, condition=f"Q5b {clabel}", sql=Q5B, params=p,
                                    visible={"flight": vis}, setup=HIST_ON if hist else HIST_OFF,
                                    teardown=HIST_OFF if hist else []))
    # Q10: the optimizer guesses that a BETWEEN on flight_date (non-leading in the
    # covering carrier index) keeps 11% of rows; a histogram tells it 100%.
    q10 = query_text("q10_delay_causes")
    prod = BASE_PROD
    for clabel, p in (("Q10 12 months", {"date_from": YEAR[0], "date_to": YEAR[1]}),
                      ("Q10 January 2026", {"date_from": "2026-01-01", "date_to": "2026-01-31"})):
        variants.append(Variant("no histograms", clabel, q10, p, {"flight": prod},
                                setup=["ANALYZE TABLE flight DROP HISTOGRAM ON flight_date"], runs=3))
        variants.append(Variant("histogram on flight_date", clabel, q10, p, {"flight": prod},
                                setup=["ANALYZE TABLE flight UPDATE HISTOGRAM ON flight_date WITH 256 BUCKETS"],
                                teardown=["ANALYZE TABLE flight DROP HISTOGRAM ON flight_date"], runs=3))
    return Experiment("E3", "Statistics: histograms, a boolean index, and join order", "Q5b, Q10",
                      "Q5b: in heavy-snow hours (>= 2 cm/h at the origin), which airports had the most cancelled "
                      "(or completed) departures? Q10: delay minutes by cause per carrier.",
                      "cardinality estimates for non-indexed predicates (default guesses vs histograms), "
                      "join-order choice, when a boolean-flag index is used or ignored", variants)


BASE_PROD = ["uq_flight_natural", "ix_flight_origin_date", "ix_flight_dest", "ix_flight_tail_date_dep",
             "ix_flight_cancel_code", "ix_carrier_cover"]


# --------------------------------------------------------------------- E6
def _hash(sql: str, alias_table: str, alias: str) -> str:
    """Disable the join-lookup use of the inner table's primary key so MySQL must
    fall back to a hash join (index still usable for range scans).

    For weather_hourly the foreign-key index on weather_code must be hidden too:
    InnoDB appends the primary key to every secondary index, so with
    use_index_extensions MySQL can still do a one-row lookup through
    (weather_code, airport_id, obs_hour_utc) when the query also joins weather_code.
    """
    hidden = "PRIMARY, fk_wx_code" if alias_table == "weather_hourly" else "PRIMARY"
    return sql.replace(f"JOIN {alias_table} {alias} ", f"JOIN {alias_table} {alias} IGNORE INDEX FOR JOIN ({hidden}) ", 1)


def e6() -> Experiment:
    q4 = query_text("q04_weather_impact")
    q5 = query_text("q05_weather_cancellations")
    q7 = query_text("q07_fleet_age")
    q10 = query_text("q10_delay_causes")
    prod = BASE_PROD
    v = []
    den_month = {"airport": HUB, "date_from": "2026-01-01", "date_to": "2026-01-31"}
    den_year = {"airport": HUB, "date_from": YEAR[0], "date_to": YEAR[1]}
    for clabel, p in (("Q4 DEN, 1 month (small input)", den_month), ("Q4 DEN, 12 months", den_year)):
        v.append(Variant("index nested loop (weather PK eq_ref)", clabel, q4, p, {"flight": prod}))
        v.append(Variant("hash join (weather PK not used for join)", clabel, _hash(q4, "weather_hourly", "w"), p,
                         {"flight": prod}))
    nat_month = {"date_from": "2026-01-01", "date_to": "2026-01-31"}
    nat_year = {"date_from": YEAR[0], "date_to": YEAR[1]}
    # A hash join needs NO usable join index on either side; otherwise MySQL flips
    # the join and probes the other table's B+ tree instead (a nested loop).
    no_origin = [i for i in prod if i != "ix_flight_origin_date"]
    no_tail = [i for i in prod if i != "ix_flight_tail_date_dep"]
    for clabel, p in (("Q5 national, 1 month", nat_month), ("Q5 national, 12 months (large input)", nat_year)):
        v.append(Variant("index nested loop (weather PK eq_ref)", clabel, q5, p, {"flight": prod}, runs=3))
        v.append(Variant("hash join, join_buffer 256KB (spills)", clabel, _hash(q5, "weather_hourly", "w"), p,
                         {"flight": no_origin}, runs=3))
        v.append(Variant("hash join, join_buffer 1GB (in memory)", clabel, _hash(q5, "weather_hourly", "w"), p,
                         {"flight": no_origin}, session={"join_buffer_size": 1073741824}, runs=3))
    p7 = {"date_from": YEAR[0], "date_to": YEAR[1], "min_flights": 5000}
    v.append(Variant("index nested loop (aircraft PK eq_ref)", "Q7 12 months (small build side)", q7, p7,
                     {"flight": prod}, runs=3))
    # JOIN_ORDER puts the 6,329-row aircraft table first, so it is the hash build
    # side; without it MySQL pairs aircraft_model with flight (no join condition).
    q7_hash = _hash(q7, "aircraft", "a").replace("SELECT am.model_family", "SELECT /*+ JOIN_ORDER(a, f, am) */ am.model_family", 1)
    v.append(Variant("hash join (aircraft PK not used for join)", "Q7 12 months (small build side)",
                     q7_hash, p7, {"flight": no_tail}, runs=3))
    v2 = query_text("q07_fleet_age_v2")
    v2_temptable = v2.replace("/*+ SET_VAR(internal_tmp_mem_storage_engine = MEMORY) */", "")
    assert v2_temptable != v2
    v.append(Variant("rewrite: aggregate per tail first (TempTable)", "Q7 12 months (small build side)",
                     v2_temptable, p7, {"flight": prod}, runs=3))
    v.append(Variant("rewrite + MEMORY temp-table engine", "Q7 12 months (small build side)",
                     v2, p7, {"flight": prod}, runs=3))
    p10 = {"date_from": YEAR[0], "date_to": YEAR[1]}
    order = lambda s: s.replace("SELECT c.carrier_code", "SELECT /*+ JOIN_ORDER(dc, f, c) */ c.carrier_code", 1)
    v.append(Variant("index nested loop (flight PK eq_ref)", "Q10 12 months (same clustered order)", order(q10),
                     p10, {"flight": prod}, runs=3))
    v.append(Variant("hash join, join_buffer 256KB (spills)", "Q10 12 months (same clustered order)",
                     order(_hash(q10, "flight", "f")), p10, {"flight": prod}, runs=3))
    v.append(Variant("hash join, join_buffer 1GB (in memory)", "Q10 12 months (same clustered order)",
                     order(_hash(q10, "flight", "f")), p10, {"flight": prod},
                     session={"join_buffer_size": 1073741824}, runs=3))
    return Experiment("E6", "Joins: index nested loop vs hash join on small and large inputs", "Q4, Q5, Q7, Q10",
                      "Weather impact at one airport (Q4), national cancellations by weather (Q5), fleet age (Q7) "
                      "and delay causes (Q10)",
                      "index nested-loop join via the inner table's B+ tree vs hash join (build + probe, "
                      "spilling to disk when the build side exceeds join_buffer_size); input sizes; access "
                      "locality; sort-merge join discussed in theory", v)


def e6_quick() -> Experiment:
    """Four-variant subset of E6 (small vs large join input, INLJ vs hash) for the demo."""
    full = e6()
    keep = [v for v in full.variants
            if (v.condition.startswith("Q4 DEN, 1 month") or v.condition.startswith("Q10"))
            and not v.design.endswith("1GB (in memory)")]
    for v in keep:
        v.runs = 2
    return Experiment("E6q", "Joins (quick subset): index nested loop vs hash join", "Q4, Q10",
                      full.question, full.focus, keep)


WEATHER = {"E3": e3, "E6": e6, "E6q": e6_quick}
