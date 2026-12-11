"""Clean the 12 BTS monthly files into load-ready TSVs.

For each month this writes
  data/clean/flight_YYYY_MM.tsv              -> table `flight`
  data/clean/flight_delay_cause_YYYY_MM.tsv  -> table `flight_delay_cause`
and, after all months, data/clean/tails_seen.csv and data/clean/carriers_seen.csv.

Transformations
* keep 27 of the ~110 BTS columns (diversion detail columns are dropped);
* local scheduled departure (FlightDate + CRSDepTime) -> UTC using the origin
  airport's IANA time zone; DST gaps shift forward, repeated fall-back hours
  are read as standard time;
* hhmm integers -> TIME ('2400' becomes '00:00');
* tail numbers upper-cased; BTS rows that omit the leading 'N' get it added;
* delay-cause minutes (present only when the flight arrived 15+ min late)
  move to a separate 1:0..1 table;
* flight_id is assigned in (flight_date, carrier, flight number, origin)
  order, so the clustered primary key is physically ordered by date.
NULLs are written as \\N for LOAD DATA.
"""
from __future__ import annotations

import re
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from acquisition.download_bts import zip_path  # noqa: E402

USECOLS = ["FlightDate", "Reporting_Airline", "DOT_ID_Reporting_Airline", "Tail_Number",
           "Flight_Number_Reporting_Airline", "OriginAirportID", "Origin", "DestAirportID", "Dest",
           "CRSDepTime", "DepDelay", "TaxiOut", "TaxiIn", "CRSArrTime", "ArrDelay", "Cancelled",
           "CancellationCode", "Diverted", "CRSElapsedTime", "ActualElapsedTime", "AirTime", "Distance",
           "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"]

FLIGHT_COLS = ["flight_id", "flight_date", "carrier_code", "flight_number", "tail_number",
               "origin_id", "dest_id", "crs_dep_time", "sched_dep_utc", "crs_arr_time",
               "dep_delay", "arr_delay", "taxi_out", "taxi_in", "crs_elapsed", "actual_elapsed",
               "air_time", "distance", "cancelled", "cancellation_code", "diverted"]
CAUSE_COLS = ["flight_id", "carrier_delay", "weather_delay", "nas_delay", "security_delay",
              "late_aircraft_delay"]

TAIL_OK = re.compile(r"^N[0-9][0-9A-Z]{0,4}$")
TAIL_NO_N = re.compile(r"^[0-9][0-9A-Z]{0,4}$")


def hhmm_to_time(s: pd.Series) -> pd.Series:
    v = s.astype("Int64") % 2400
    return (v // 100).astype("string").str.zfill(2) + ":" + (v % 100).astype("string").str.zfill(2) + ":00"


def normalize_tail(s: pd.Series) -> pd.Series:
    t = s.astype("string").str.strip().str.upper()
    t = t.mask(t.str.match(TAIL_NO_N.pattern, na=False), "N" + t)
    return t.where(t.str.match(TAIL_OK.pattern, na=False))  # anything else -> NULL


def to_utc(local: pd.Series, tz: pd.Series) -> pd.Series:
    out = pd.Series(pd.NaT, index=local.index, dtype="datetime64[ns]")
    for zone, idx in local.groupby(tz).groups.items():
        part = local.loc[idx]
        loc = part.dt.tz_localize(zone, ambiguous=np.zeros(len(part), dtype=bool),
                                  nonexistent="shift_forward")
        out.loc[idx] = loc.dt.tz_convert("UTC").dt.tz_localize(None)
    return out


def process_month(y: int, m: int, airports: pd.DataFrame,
                  start_id: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    with zipfile.ZipFile(zip_path(y, m)) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        df = pd.read_csv(zf.open(name), usecols=USECOLS, low_memory=False,
                         dtype={"Tail_Number": str, "CancellationCode": str, "Reporting_Airline": str})

    df = df.sort_values(["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin"],
                        kind="mergesort").reset_index(drop=True)
    tz = df["OriginAirportID"].map(airports["tz_name"])
    if tz.isna().any():
        raise SystemExit(f"{y}-{m}: origin airports without time zone: {df.loc[tz.isna(),'Origin'].unique()}")

    crs = df["CRSDepTime"].astype(int)
    local = pd.to_datetime(df["FlightDate"]) + pd.to_timedelta((crs // 100) * 60 + crs % 100, unit="m")
    sched_utc = to_utc(local, tz)

    out = pd.DataFrame({
        "flight_id": np.arange(start_id, start_id + len(df), dtype=np.int64),
        "flight_date": df["FlightDate"],
        "carrier_code": df["Reporting_Airline"],
        "flight_number": df["Flight_Number_Reporting_Airline"].astype("Int32"),
        "tail_number": normalize_tail(df["Tail_Number"]),
        "origin_id": df["OriginAirportID"].astype("Int32"),
        "dest_id": df["DestAirportID"].astype("Int32"),
        "crs_dep_time": hhmm_to_time(df["CRSDepTime"]),
        "sched_dep_utc": sched_utc.dt.strftime("%Y-%m-%d %H:%M:%S"),
        "crs_arr_time": hhmm_to_time(df["CRSArrTime"]),
        "dep_delay": df["DepDelay"].round().astype("Int16"),
        "arr_delay": df["ArrDelay"].round().astype("Int16"),
        "taxi_out": df["TaxiOut"].round().astype("Int16"),
        "taxi_in": df["TaxiIn"].round().astype("Int16"),
        "crs_elapsed": df["CRSElapsedTime"].round().astype("Int16"),
        "actual_elapsed": df["ActualElapsedTime"].round().astype("Int16"),
        "air_time": df["AirTime"].round().astype("Int16"),
        "distance": df["Distance"].round().astype("Int32"),
        "cancelled": df["Cancelled"].astype("Int8"),
        "cancellation_code": df["CancellationCode"].where(df["Cancelled"] == 1),
        "diverted": df["Diverted"].astype("Int8"),
    })[FLIGHT_COLS]

    has_cause = df["CarrierDelay"].notna()
    cause = pd.DataFrame({
        "flight_id": out.loc[has_cause, "flight_id"],
        "carrier_delay": df.loc[has_cause, "CarrierDelay"].round().astype("Int16"),
        "weather_delay": df.loc[has_cause, "WeatherDelay"].round().astype("Int16"),
        "nas_delay": df.loc[has_cause, "NASDelay"].round().astype("Int16"),
        "security_delay": df.loc[has_cause, "SecurityDelay"].round().astype("Int16"),
        "late_aircraft_delay": df.loc[has_cause, "LateAircraftDelay"].round().astype("Int16"),
    })[CAUSE_COLS]

    # Rows that break the schema's CHECK rules are quarantined, not loaded
    # (LOAD DATA LOCAL would silently skip them). Their ids leave gaps.
    rules = {
        "cancellation_code present iff cancelled": (out["cancelled"] == 1) != out["cancellation_code"].notna(),
        "completed flight without dep_delay": (out["cancelled"] == 0) & out["dep_delay"].isna(),
        "completed, not diverted, without arr_delay":
            (out["cancelled"] == 0) & (out["diverted"] == 0) & out["arr_delay"].isna(),
    }
    reject = pd.Series(False, index=out.index)
    reasons = pd.Series("", index=out.index)
    for reason, mask in rules.items():
        reasons[mask & ~reject] = reason
        reject |= mask
    rejected = out[reject].assign(reason=reasons[reject])
    out = out[~reject]
    cause = cause[~cause["flight_id"].isin(rejected["flight_id"])]
    assert out["cancellation_code"].dropna().isin(list("ABCD")).all()

    extra = pd.DataFrame({"raw_tail": df["Tail_Number"], "tail": normalize_tail(df["Tail_Number"]),
                          "carrier": df["Reporting_Airline"], "dot_id": df["DOT_ID_Reporting_Airline"]})
    return out, cause, extra, rejected


def main() -> None:
    airports = pd.read_csv(config.CLEAN / "airport_with_header.csv").set_index("airport_id")
    next_id = 1
    tails, carriers, bad_tails, rejected_all = [], [], [], []
    summary = []
    for y, m in config.MONTHS:
        t0 = time.time()
        flights, cause, extra, rejected = process_month(y, m, airports, next_id)
        next_id += len(flights) + len(rejected)
        rejected_all.append(rejected)
        flights.to_csv(config.CLEAN / f"flight_{y}_{m:02d}.tsv", sep="\t", index=False, header=False,
                       na_rep="\\N", lineterminator="\n")
        cause.to_csv(config.CLEAN / f"flight_delay_cause_{y}_{m:02d}.tsv", sep="\t", index=False,
                     header=False, na_rep="\\N", lineterminator="\n")
        tails.append(extra.dropna(subset=["tail"]).groupby(["tail", "carrier"]).size().rename("n").reset_index())
        carriers.append(extra[["carrier", "dot_id"]].drop_duplicates())
        bad = extra[extra["raw_tail"].notna() & extra["tail"].isna()]["raw_tail"]
        bad_tails.append(bad.value_counts())
        summary.append({"month": f"{y}-{m:02d}", "flights": len(flights), "with_cause": len(cause),
                        "cancelled": int(flights["cancelled"].sum()), "diverted": int(flights["diverted"].sum()),
                        "null_tail": int(flights["tail_number"].isna().sum())})
        print(f"{y}-{m:02d}: {len(flights):,} flights, {len(cause):,} cause rows ({time.time()-t0:.0f}s)", flush=True)

    t = pd.concat(tails).groupby(["tail", "carrier"])["n"].sum().reset_index()
    t.to_csv(config.CLEAN / "tails_seen.csv", index=False)
    pd.concat(carriers).drop_duplicates().to_csv(config.CLEAN / "carriers_seen.csv", index=False)
    bt = pd.concat(bad_tails).groupby(level=0).sum().sort_values(ascending=False)
    bt.to_csv(config.CLEAN / "rejected_tail_values.csv", header=["rows"])
    rej = pd.concat(rejected_all)
    rej.to_csv(config.CLEAN / "rejected_flights.csv", index=False)
    s = pd.DataFrame(summary)
    s.to_csv(config.CLEAN / "flight_summary.csv", index=False)
    print(s.to_string(index=False))
    print(f"quarantined rows: {len(rej)}  {rej['reason'].value_counts().to_dict()}")
    print(f"TOTAL flights {s.flights.sum():,}; distinct tails {t['tail'].nunique():,}; "
          f"rejected tail values {len(bt)} ({int(bt.sum()) if len(bt) else 0} rows)")


if __name__ == "__main__":
    main()
