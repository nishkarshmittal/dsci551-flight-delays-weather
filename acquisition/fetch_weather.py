"""Fetch hourly historical weather for every airport from Open-Meteo.

API: https://open-meteo.com/en/docs/historical-weather-api
Endpoint: https://archive-api.open-meteo.com/v1/archive

One request per airport covers the whole study window in UTC
(config.WEATHER_START..WEATHER_END, 367 days) for 8 hourly variables.
Open-Meteo weights calls by size: (variables / 10) x (days / 14), so each
request counts as about 21 calls. The free tier allows 600 calls a minute,
5,000 an hour and 10,000 a day, so ~350 airports (~7,300 weighted calls) must
be spread over more than one hour. The script paces requests against an
hourly budget, backs off on HTTP 429, and skips airports already saved, so it
can be stopped and resumed at any time.

Output: data/raw/weather/<IATA>.json (raw API response, unmodified)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

URL = "https://archive-api.open-meteo.com/v1/archive"
VARIABLES = ["temperature_2m", "precipitation", "rain", "snowfall",
             "wind_speed_10m", "wind_gusts_10m", "cloud_cover", "weather_code"]
N_DAYS = (config.WEATHER_END - config.WEATHER_START).days + 1
# Conservative weight estimate: assume variables count as at least 10 (factor 1).
WEIGHT = max(1.0, len(VARIABLES) / 10) * (N_DAYS / 14)
HOURLY_BUDGET = 4500  # stay under the 5,000/hour limit


def fetch_one(session: requests.Session, iata: str, lat: float, lon: float) -> dict:
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": config.WEATHER_START.isoformat(),
        "end_date": config.WEATHER_END.isoformat(),
        "hourly": ",".join(VARIABLES),
        "timezone": "GMT",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "temperature_unit": "celsius",
    }
    for attempt in range(1, 8):
        r = session.get(URL, params=params, timeout=120)
        if r.status_code == 200:
            data = r.json()
            n = len(data["hourly"]["time"])
            if n != N_DAYS * 24:
                raise RuntimeError(f"{iata}: expected {N_DAYS*24} hours, got {n}")
            return data
        if r.status_code == 429 or r.status_code >= 500:
            reason = r.text[:200].replace("\n", " ")
            wait = 60 * attempt if r.status_code >= 500 else (3700 if "hour" in reason.lower() else 300 * attempt)
            if "daily" in reason.lower():
                raise SystemExit(f"Daily limit reached at {iata}: {reason}. Re-run tomorrow; finished airports are kept.")
            print(f"  [{r.status_code}] {iata}: {reason} -> waiting {wait}s", flush=True)
            time.sleep(wait)
            continue
        raise RuntimeError(f"{iata}: HTTP {r.status_code} {r.text[:300]}")
    raise RuntimeError(f"{iata}: giving up after retries")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="fetch at most N airports (testing)")
    args = ap.parse_args()

    airports = pd.read_csv(config.CLEAN / "airport_with_header.csv")
    todo = [r for r in airports.itertuples() if not (config.RAW_WEATHER / f"{r.iata_code}.json").exists()]
    if args.limit:
        todo = todo[: args.limit]
    interval = 3600 * WEIGHT / HOURLY_BUDGET
    print(f"{len(airports)} airports, {len(todo)} to fetch; ~{WEIGHT:.1f} weighted calls each; "
          f"one request every {interval:.1f}s (~{len(todo)*interval/60:.0f} min)", flush=True)

    with requests.Session() as s:
        s.headers["User-Agent"] = config.USER_AGENT
        for i, r in enumerate(todo, 1):
            t0 = time.time()
            data = fetch_one(s, r.iata_code, r.latitude, r.longitude)
            out = config.RAW_WEATHER / f"{r.iata_code}.json"
            tmp = out.with_suffix(".part")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(out)
            print(f"[{i}/{len(todo)}] {r.iata_code} ok ({time.time()-t0:.1f}s)", flush=True)
            if i < len(todo):
                time.sleep(max(0.0, interval - (time.time() - t0)))
    print("weather fetch complete", flush=True)


if __name__ == "__main__":
    main()
