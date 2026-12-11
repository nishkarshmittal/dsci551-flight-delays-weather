"""Small lookup tables: carrier, cancellation_reason, weather_code.

Carrier names and business model come from the BTS carrier list
(https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72=Y_UNIQUE_CARRIERS);
the DOT id is taken from the flight files. Cancellation codes follow the BTS
definitions. WMO weather codes follow WMO 4677 as used by Open-Meteo
(https://open-meteo.com/en/docs#weather_variable_documentation).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

CARRIERS = {
    "AA": ("American Airlines", "network"), "AS": ("Alaska Airlines", "network"),
    "B6": ("JetBlue Airways", "low-cost"), "DL": ("Delta Air Lines", "network"),
    "F9": ("Frontier Airlines", "low-cost"), "G4": ("Allegiant Air", "low-cost"),
    "HA": ("Hawaiian Airlines", "network"), "MQ": ("Envoy Air", "regional"),
    "NK": ("Spirit Air Lines", "low-cost"), "OH": ("PSA Airlines", "regional"),
    "OO": ("SkyWest Airlines", "regional"), "UA": ("United Air Lines", "network"),
    "WN": ("Southwest Airlines", "low-cost"), "YX": ("Republic Airline", "regional"),
    "9E": ("Endeavor Air", "regional"), "QX": ("Horizon Air", "regional"),
    "EV": ("ExpressJet Airlines", "regional"), "ZW": ("Air Wisconsin", "regional"),
    "C5": ("CommuteAir", "regional"), "G7": ("GoJet Airlines", "regional"),
    "PT": ("Piedmont Airlines", "regional"), "SY": ("Sun Country Airlines", "low-cost"),
    "MX": ("Breeze Airways", "low-cost"), "XP": ("Avelo Airlines", "low-cost"),
}

CANCELLATION = [("A", "Carrier"), ("B", "Weather"), ("C", "National Air System"), ("D", "Security")]

# (code, description, category, is_precipitation)
WMO = [
    (0, "Clear sky", "clear", 0), (1, "Mainly clear", "clear", 0), (2, "Partly cloudy", "cloudy", 0),
    (3, "Overcast", "cloudy", 0), (45, "Fog", "fog", 0), (48, "Depositing rime fog", "fog", 0),
    (51, "Light drizzle", "drizzle", 1), (53, "Moderate drizzle", "drizzle", 1),
    (55, "Dense drizzle", "drizzle", 1), (56, "Light freezing drizzle", "freezing", 1),
    (57, "Dense freezing drizzle", "freezing", 1), (61, "Slight rain", "rain", 1),
    (63, "Moderate rain", "rain", 1), (65, "Heavy rain", "rain", 1),
    (66, "Light freezing rain", "freezing", 1), (67, "Heavy freezing rain", "freezing", 1),
    (71, "Slight snowfall", "snow", 1), (73, "Moderate snowfall", "snow", 1),
    (75, "Heavy snowfall", "snow", 1), (77, "Snow grains", "snow", 1),
    (80, "Slight rain showers", "rain", 1), (81, "Moderate rain showers", "rain", 1),
    (82, "Violent rain showers", "rain", 1), (85, "Slight snow showers", "snow", 1),
    (86, "Heavy snow showers", "snow", 1), (95, "Thunderstorm", "thunderstorm", 1),
    (96, "Thunderstorm with slight hail", "thunderstorm", 1),
    (99, "Thunderstorm with heavy hail", "thunderstorm", 1),
]


def write(name: str, rows: list[tuple]) -> None:
    pd.DataFrame(rows).to_csv(config.CLEAN / name, sep="\t", index=False, header=False, na_rep="\\N",
                              lineterminator="\n")
    print(f"{name}: {len(rows)} rows")


def main() -> None:
    seen = pd.read_csv(config.CLEAN / "carriers_seen.csv").drop_duplicates("carrier")
    rows = []
    for r in seen.sort_values("carrier").itertuples():
        name, kind = CARRIERS.get(r.carrier, (r.carrier, "network"))
        rows.append((r.carrier, name, kind, int(r.dot_id)))
    write("carrier.tsv", rows)
    write("cancellation_reason.tsv", CANCELLATION)
    write("weather_code.tsv", WMO)


if __name__ == "__main__":
    main()
