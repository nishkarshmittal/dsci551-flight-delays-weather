"""Flatten the Open-Meteo JSON files into data/clean/weather_hourly.tsv.

One row per (airport, UTC hour). Units: temperature degC, precipitation/rain
mm, snowfall cm, wind km/h, cloud cover %, weather_code = WMO 4677 code.
Hours the model left empty stay NULL.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

COLS = {"temperature_2m": "temperature_c", "precipitation": "precipitation_mm", "rain": "rain_mm",
        "snowfall": "snowfall_cm", "wind_speed_10m": "wind_speed_kmh", "wind_gusts_10m": "wind_gusts_kmh",
        "cloud_cover": "cloud_cover_pct", "weather_code": "weather_code"}


def main() -> None:
    airports = pd.read_csv(config.CLEAN / "airport_with_header.csv")
    out = config.CLEAN / "weather_hourly.tsv"
    missing, total = [], 0
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for r in airports.sort_values("airport_id").itertuples():
            f = config.RAW_WEATHER / f"{r.iata_code}.json"
            if not f.exists():
                missing.append(r.iata_code)
                continue
            h = json.loads(f.read_text(encoding="utf-8"))["hourly"]
            df = pd.DataFrame({"airport_id": r.airport_id,
                               "obs_hour_utc": pd.to_datetime(h["time"]).strftime("%Y-%m-%d %H:%M:%S")})
            for src, dst in COLS.items():
                df[dst] = h[src]
            for c in ("cloud_cover_pct", "weather_code"):
                df[c] = pd.to_numeric(df[c]).round().astype("Int16")
            df.to_csv(fh, sep="\t", index=False, header=False, na_rep="\\N", lineterminator="\n")
            total += len(df)
    print(f"{total:,} weather rows written for {len(airports) - len(missing)} airports")
    if missing:
        print(f"missing weather for {len(missing)} airports: {missing}")


if __name__ == "__main__":
    main()
