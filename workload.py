"""Registry of the application query workload (Q1-Q10).

Each entry names its SQL file in sql/queries/, the real-world question it
answers, its parameters with defaults, and the database operations involved.
Used by the Streamlit app and documented in the final report.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import config

YEAR_FROM, YEAR_TO = date(2025, 8, 1), date(2026, 7, 31)


@dataclass
class Param:
    name: str
    label: str
    kind: str          # 'airport' | 'carrier' | 'date' | 'int' | 'tail'
    default: object


@dataclass
class Query:
    id: str
    file: str
    title: str
    question: str
    operations: list[str]
    params: list[Param] = field(default_factory=list)
    chart: tuple[str, str] | None = None   # (x column, y column) for a simple bar chart

    def sql(self) -> str:
        text = (config.SQL_DIR / "queries" / f"{self.file}.sql").read_text(encoding="utf-8")
        return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("--")).strip()

    def defaults(self) -> dict:
        return {p.name: p.default for p in self.params}


QUERIES: dict[str, Query] = {q.id: q for q in [
    Query("Q1", "q01_departure_board", "Departure board",
          "Which departures from an airport in a date window left more than N minutes late, worst first?",
          ["selection (origin, date range, delay)", "3-way join", "ORDER BY ... LIMIT (top-N sort)"],
          [Param("airport", "Origin airport", "airport", "DEN"),
           Param("date_from", "From", "date", date(2026, 1, 15)),
           Param("date_to", "To", "date", date(2026, 1, 15)),
           Param("min_delay", "Minimum departure delay (min)", "int", 30)]),
    Query("Q2", "q02_carrier_scorecard", "Carrier scorecard",
          "What were one carrier's monthly on-time rate, average arrival delay and cancellation rate?",
          ["selection (carrier)", "aggregation", "GROUP BY month", "ORDER BY"],
          [Param("carrier", "Carrier", "carrier", "WN")], chart=("month", "on_time_pct")),
    Query("Q3", "q03_worst_routes_v2", "Worst routes",
          "Among routes with enough completed flights, which have the highest average arrival delay?",
          ["selection", "GROUP BY (origin, dest)", "HAVING", "3-way join", "ORDER BY ... LIMIT"],
          [Param("date_from", "From", "date", YEAR_FROM), Param("date_to", "To", "date", YEAR_TO),
           Param("min_flights", "Minimum completed flights", "int", 200)], chart=("route", "avg_arr_delay")),
    Query("Q4", "q04_weather_impact", "Weather impact at an airport",
          "How much later do departures leave when the weather at the scheduled hour is snowy, stormy, wet, gusty or foggy?",
          ["selection", "4-way join incl. composite-key join to hourly weather", "GROUP BY expression"],
          [Param("airport", "Origin airport", "airport", "DEN"),
           Param("date_from", "From", "date", YEAR_FROM), Param("date_to", "To", "date", YEAR_TO)],
          chart=("conditions", "avg_dep_delay")),
    Query("Q5", "q05_weather_cancellations", "Weather and cancellations",
          "Nationally, how much more often are flights cancelled in snowy or wet hours than in dry ones?",
          ["large 2-way join (7M x 3.1M)", "aggregation", "GROUP BY expression"],
          [Param("date_from", "From", "date", date(2026, 1, 1)), Param("date_to", "To", "date", date(2026, 1, 31))],
          chart=("conditions", "cancel_pct")),
    Query("Q6", "q06_aircraft_day", "Aircraft day",
          "In what order did one aircraft fly its legs on a day, and how much delay did each leg inherit?",
          ["equality selection", "3-way join", "window function LAG()", "ORDER BY"],
          [Param("tail", "Tail number", "tail", "N491AS"), Param("date", "Date", "date", date(2026, 1, 15))]),
    Query("Q7", "q07_fleet_age_v2", "Fleet age",
          "Do older aircraft of the same family arrive later or divert more often?",
          ["3-way join to aircraft dimensions", "GROUP BY family and age band", "HAVING", "COUNT DISTINCT"],
          [Param("date_from", "From", "date", YEAR_FROM), Param("date_to", "To", "date", YEAR_TO),
           Param("min_flights", "Minimum flights per group", "int", 5000)]),
    Query("Q8", "q08_national_top_n_v2", "National top-N delays",
          "What were the N longest departure delays anywhere in the country in a period?",
          ["range selection", "3-way join", "ORDER BY ... LIMIT"],
          [Param("date_from", "From", "date", date(2026, 1, 5)), Param("date_to", "To", "date", date(2026, 1, 11)),
           Param("n", "N", "int", 20)]),
    Query("Q9", "q09_busy_hours", "Busy hours",
          "At an airport, how many departures are scheduled in each local hour and how punctual is each hour?",
          ["selection", "GROUP BY", "ORDER BY", "covering-index candidate"],
          [Param("airport", "Origin airport", "airport", "DEN")], chart=("local_hour", "on_time_dep_pct")),
    Query("Q10", "q10_delay_causes", "Delay causes by carrier",
          "How are each carrier's delay minutes split between carrier, weather, air-system, security and late-aircraft causes?",
          ["join on the shared clustered key (1:0..1)", "join to carrier", "aggregation", "GROUP BY"],
          [Param("date_from", "From", "date", YEAR_FROM), Param("date_to", "To", "date", YEAR_TO)],
          chart=("carrier_code", "late_aircraft_share_pct")),
]}
