"""Build the airport dimension from the BTS files plus reference data.

* BTS gives every airport's stable numeric id (OriginAirportID), IATA code,
  city name and state.
* OurAirports adds the official name, coordinates and elevation.
* airportsdata adds the IANA time zone, which the flight transform needs to
  convert local scheduled times to UTC and the weather fetch needs for
  nothing (weather is requested in UTC).

Output: data/clean/airport.tsv (tab-separated, \\N = NULL) in table column order.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import airportsdata
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from acquisition.download_bts import zip_path  # noqa: E402

COLS = ["OriginAirportID", "Origin", "OriginCityName", "OriginState",
        "DestAirportID", "Dest", "DestCityName", "DestState"]


def bts_airports() -> pd.DataFrame:
    frames = []
    for y, m in config.MONTHS:
        with zipfile.ZipFile(zip_path(y, m)) as zf:
            name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
            df = pd.read_csv(zf.open(name), usecols=COLS, dtype=str)
        o = df[COLS[:4]].set_axis(["airport_id", "iata_code", "city_name", "state_code"], axis=1)
        d = df[COLS[4:]].set_axis(["airport_id", "iata_code", "city_name", "state_code"], axis=1)
        frames.append(pd.concat([o, d]).drop_duplicates())
        print(f"  scanned {y}-{m:02d}")
    ap = pd.concat(frames).drop_duplicates()
    # One row per BTS airport id; keep the most recent spelling if a city name changed.
    ap = ap.drop_duplicates("airport_id", keep="last")
    if ap.iata_code.duplicated().any():
        raise SystemExit(f"IATA code maps to several airport ids: {ap[ap.iata_code.duplicated(keep=False)]}")
    return ap


def lookup_ourairports(code: str, oa: pd.DataFrame) -> pd.Series | None:
    """IATA code first; then the FAA location id; then the ICAO 'K'+code.

    Needed because reference sets follow code changes that BTS does not: e.g.
    Palm Beach (BTS 'PBI') is listed by OurAirports under its new IATA code
    'DJT', but its FAA local code is still 'PBI' and its ICAO ident is 'KPBI'.
    """
    for col, key in (("iata_code", code), ("local_code", code), ("ident", "K" + code)):
        hit = oa[oa[col] == key]
        if len(hit):
            return hit.iloc[0]
    return None


def lookup_tz(code: str, lat: float, lon: float, dbs: dict) -> str | None:
    for kind, key in (("IATA", code), ("LID", code), ("ICAO", "K" + code)):
        ref = dbs[kind].get(key)
        if ref and ref.get("tz"):
            return ref["tz"]
    # Last resort: time zone of the nearest airport in airportsdata (within ~50 km).
    best, best_d = None, 0.5 ** 2
    for ref in dbs["ICAO"].values():
        d = (ref["lat"] - lat) ** 2 + (ref["lon"] - lon) ** 2
        if d < best_d and ref.get("tz"):
            best, best_d = ref["tz"], d
    return best


def main() -> None:
    ap = bts_airports()
    oa = pd.read_csv(config.RAW_REF / "ourairports_airports.csv", dtype=str, keep_default_na=False)
    # Prefer real airports over heliports/closed entries when a code repeats.
    rank = {"large_airport": 0, "medium_airport": 1, "small_airport": 2}
    oa = oa.assign(_r=oa["type"].map(rank).fillna(9)).sort_values("_r", kind="mergesort")
    dbs = {k: airportsdata.load(k) for k in ("IATA", "LID", "ICAO")}

    rows, problems, notes = [], [], []
    for r in ap.itertuples(index=False):
        o = lookup_ourairports(r.iata_code, oa)
        ref = dbs["IATA"].get(r.iata_code)
        if o is not None:
            name, lat, lon, elev = o["name"], float(o.latitude_deg), float(o.longitude_deg), o.elevation_ft
            elev = int(float(elev)) if elev else None
            if o["iata_code"] != r.iata_code:
                notes.append(f"{r.iata_code}: matched OurAirports {o['ident']} (IATA now '{o['iata_code']}')")
        elif ref:
            name, lat, lon, elev = ref["name"], ref["lat"], ref["lon"], int(ref["elevation"])
            notes.append(f"{r.iata_code}: coordinates from airportsdata")
        else:
            problems.append(f"no coordinates for {r.iata_code} ({r.city_name})")
            continue
        tz = lookup_tz(r.iata_code, lat, lon, dbs)
        if not tz:
            problems.append(f"no time zone for {r.iata_code}")
            continue
        rows.append({
            "airport_id": int(r.airport_id), "iata_code": r.iata_code, "airport_name": name,
            "city_name": r.city_name, "state_code": r.state_code,
            "latitude": round(lat, 6), "longitude": round(lon, 6),
            "elevation_ft": elev, "tz_name": tz,
        })
    for n in notes:
        print("  note:", n)
    if problems:
        raise SystemExit("Unresolved airports:\n  " + "\n  ".join(problems))
    out = pd.DataFrame(rows).sort_values("airport_id")
    out.to_csv(config.CLEAN / "airport.tsv", sep="\t", index=False, header=False, na_rep="\\N")
    out.to_csv(config.CLEAN / "airport_with_header.csv", index=False)
    print(f"{len(out)} airports written; time zones: {out.tz_name.nunique()}")


if __name__ == "__main__":
    main()
