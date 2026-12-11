"""Build the aircraft and aircraft_model dimensions from the FAA registry.

Inputs
  data/clean/tails_seen.csv      tail numbers that appear in the BTS flights
  data/raw/faa/MASTER.txt        current registrations
  data/raw/faa/DEREG.txt         cancelled registrations (aircraft exported,
                                 retired or re-registered since the flights)
  data/raw/faa/ACFTREF.txt       aircraft model reference

Only three registry fields are used (N-number, model code, year of
manufacture); registrant names and addresses are never read into the
database.

A tail missing from MASTER is looked up in DEREG, but only if that
registration was cancelled on or after the start of the study window;
N-numbers are re-issued, so an older cancelled record could describe a
different airframe. Every tail seen in BTS gets an `aircraft` row so the
flight -> aircraft foreign key always holds; unmatched tails keep NULL
model and year (source = 'NONE').

Outputs: data/clean/aircraft.tsv, data/clean/aircraft_model.tsv
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

STUDY_START = "20250801"


def read_faa(name: str, cols: list[str]) -> pd.DataFrame:
    df = pd.read_csv(config.RAW_FAA / name, dtype=str, usecols=lambda c: c.strip() in cols,
                     encoding="utf-8-sig", keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    return df.apply(lambda s: s.str.strip())


def model_family(mfr: str, model: str) -> str:
    """Collapse FAA model strings (e.g. '737-8H4', 'A321-231') into families."""
    m = model.upper()
    if mfr.startswith("BOEING"):
        if re.match(r"737-[789]\s*MAX|737-[789]$|737-8200", m) or "MAX" in m:
            return "Boeing 737 MAX"
        if re.match(r"737-[6-9]", m):
            return "Boeing 737NG"
        mm = re.match(r"(7[0-9]7)", m)
        return f"Boeing {mm.group(1)}" if mm else f"Boeing {m}"
    if mfr.startswith("AIRBUS"):
        if "NEO" in m or re.search(r"-2[5-7][0-9]N", m) or m.endswith("N"):
            fam = re.match(r"A?(3[0-9]{2})", m)
            return f"Airbus A{fam.group(1)}neo" if fam else f"Airbus {m}"
        if m.startswith("BD-500") or m.startswith("A220"):
            return "Airbus A220"
        fam = re.match(r"A?(3[0-9]{2})", m)
        return f"Airbus A{fam.group(1)}" if fam else f"Airbus {m}"
    if mfr.startswith("C SERIES"):  # Bombardier C Series = Airbus A220
        return "Airbus A220"
    # Embraer registers some jets under its subsidiary Yabora or its legal name.
    if mfr.startswith(("EMBRAER", "YABORA", "EMPRESA BRASILEIRA")):
        if "ERJ 190" in m or "ERJ-190" in m or m.startswith("190"):
            return "Embraer E190"
        if re.search(r"170-200|ERJ 175|175", m):
            return "Embraer E175"
        if re.search(r"170-100|170", m):
            return "Embraer E170"
        if re.search(r"EMB-145|145", m):
            return "Embraer ERJ-145"
        if re.search(r"135|140", m):
            return "Embraer ERJ-135/140"
        return f"Embraer {m}"
    if mfr.startswith("BOMBARDIER") or mfr.startswith("CANADAIR") or mfr.startswith("MITSUBISHI"):
        if m.startswith("BD-500"):
            return "Airbus A220"
        if "CL-600-2D24" in m:
            return "CRJ-900"
        if "CL-600-2D15" in m or "CL-600-2C10" in m:
            return "CRJ-700"
        if "CL-600-2C11" in m:
            return "CRJ-550"
        if "CL-600-2B19" in m:
            return "CRJ-200"
        if "CL-600-2E25" in m:
            return "CRJ-1000"
        return f"Bombardier {m}"
    if mfr.startswith("DE HAVILLAND") or "DHC-8" in m:
        return "Dash 8"
    return f"{mfr.title()} {m}"


def main() -> None:
    tails = pd.read_csv(config.CLEAN / "tails_seen.csv")
    tail_set = pd.DataFrame({"tail_number": sorted(tails["tail"].unique())})
    tail_set["n_number"] = tail_set["tail_number"].str[1:]

    master = read_faa("MASTER.txt", ["N-NUMBER", "MFR MDL CODE", "YEAR MFR"])
    master.columns = ["n_number", "model_code", "year_mfr"]
    dereg = read_faa("DEREG.txt", ["N-NUMBER", "MFR-MDL-CODE", "YEAR-MFR", "CANCEL-DATE"])
    dereg.columns = ["n_number", "model_code", "year_mfr", "cancel_date"]
    dereg = dereg[dereg["cancel_date"] >= STUDY_START].sort_values("cancel_date").drop_duplicates(
        "n_number", keep="last")

    ref = read_faa("ACFTREF.txt", ["CODE", "MFR", "MODEL", "TYPE-ACFT", "TYPE-ENG", "NO-ENG", "NO-SEATS"])
    ref.columns = ["model_code", "manufacturer", "model", "aircraft_type", "engine_type", "num_engines", "num_seats"]
    # Airline flights need a fixed-wing multi-engine aircraft (TYPE-ACFT 5). A
    # registry hit of any other type (a helicopter, a single-engine jet) means the
    # N-number was re-issued after the airliner left the register.
    seats = pd.to_numeric(ref["num_seats"], errors="coerce")
    airliner_codes = set(ref.loc[(ref["aircraft_type"] == "5") & (seats >= 20), "model_code"])

    a = tail_set.merge(master, on="n_number", how="left")
    a.loc[~a["model_code"].isin(airliner_codes), ["model_code", "year_mfr"]] = pd.NA
    miss = a["model_code"].isna()
    d = tail_set[miss].merge(dereg.drop(columns="cancel_date"), on="n_number", how="left")
    a.loc[miss, ["model_code", "year_mfr"]] = d[["model_code", "year_mfr"]].values
    a.loc[~a["model_code"].isin(airliner_codes), ["model_code", "year_mfr"]] = pd.NA
    a["faa_source"] = "MASTER"
    a.loc[miss, "faa_source"] = "DEREG"
    a.loc[a["model_code"].isna(), "faa_source"] = "NONE"
    a["year_mfr"] = pd.to_numeric(a["year_mfr"], errors="coerce").astype("Int16")
    a.loc[(a["year_mfr"] < 1950) | (a["year_mfr"] > 2026), "year_mfr"] = pd.NA
    used = ref[ref["model_code"].isin(a["model_code"].dropna())].copy()
    # Codes referenced by aircraft but absent from ACFTREF would break the FK.
    unknown = set(a["model_code"].dropna()) - set(used["model_code"])
    a.loc[a["model_code"].isin(unknown), ["model_code", "faa_source"]] = [pd.NA, "NONE"]
    used["model_family"] = [model_family(m, mo) for m, mo in zip(used["manufacturer"], used["model"])]
    for c in ("num_engines", "num_seats", "engine_type"):
        used[c] = pd.to_numeric(used[c], errors="coerce").astype("Int16")
    used = used[["model_code", "manufacturer", "model", "model_family", "aircraft_type", "engine_type",
                 "num_engines", "num_seats"]].sort_values("model_code")

    a = a[["tail_number", "model_code", "year_mfr", "faa_source"]]
    a.to_csv(config.CLEAN / "aircraft.tsv", sep="\t", index=False, header=False, na_rep="\\N", lineterminator="\n")
    used.to_csv(config.CLEAN / "aircraft_model.tsv", sep="\t", index=False, header=False, na_rep="\\N",
                lineterminator="\n")
    print(a["faa_source"].value_counts().to_string())
    print(f"{len(a):,} aircraft, {len(used):,} models; families:")
    fam = a.merge(used, on="model_code", how="left").merge(
        tails.groupby("tail")["n"].sum().rename("flights"), left_on="tail_number", right_index=True)
    print(fam.groupby("model_family", dropna=False)["flights"].sum().sort_values(ascending=False).head(25).to_string())


if __name__ == "__main__":
    main()
