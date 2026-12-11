"""Download the small reference datasets.

* OurAirports airports.csv - names, coordinates and elevation by IATA code
  https://ourairports.com/data/ (public domain)
* FAA Releasable Aircraft Database - aircraft registry (tail number, model
  code, year of manufacture) and the aircraft model reference table
  https://www.faa.gov/licenses_certificates/aircraft_certification/aircraft_registry/releasable_aircraft_download

Time zones come from the `airportsdata` Python package (installed with pip),
so they need no download here.
"""
from __future__ import annotations

import sys
import time
import zipfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

OURAIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
FAA_URL = "https://registry.faa.gov/database/ReleasableAircraft.zip"


def fetch(url: str, dest: Path, session: requests.Session) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[skip] {dest.name} already downloaded ({dest.stat().st_size/1e6:.1f} MB)")
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, 4):
        try:
            t0 = time.time()
            with session.get(url, stream=True, timeout=180) as r:
                r.raise_for_status()
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        fh.write(chunk)
            tmp.replace(dest)
            print(f"[ok]   {dest.name} {dest.stat().st_size/1e6:.1f} MB in {time.time()-t0:.0f}s")
            return
        except Exception as exc:
            print(f"[retry {attempt}] {url}: {exc}")
            time.sleep(10 * attempt)
    raise SystemExit(f"Failed to download {url}")


def main() -> None:
    with requests.Session() as s:
        s.headers["User-Agent"] = config.USER_AGENT
        fetch(OURAIRPORTS_URL, config.RAW_REF / "ourairports_airports.csv", s)
        faa_zip = config.RAW_FAA / "ReleasableAircraft.zip"
        fetch(FAA_URL, faa_zip, s)
        with zipfile.ZipFile(faa_zip) as zf:
            for name in ("MASTER.txt", "ACFTREF.txt", "DEREG.txt"):
                if name in zf.namelist():
                    zf.extract(name, config.RAW_FAA)
                    print(f"[unzip] {name}")


if __name__ == "__main__":
    main()
