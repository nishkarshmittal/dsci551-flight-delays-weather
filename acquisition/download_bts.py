"""Download BTS Reporting Carrier On-Time Performance monthly ZIPs.

Source: https://www.transtats.bts.gov/Fields.asp?gnoyr_VQ=FGJ
Pre-zipped monthly files are served from https://transtats.bts.gov/PREZIP/.
Each ZIP holds one CSV (~110 columns, ~550-650k rows). BTS publishes no rate
limit; the script downloads sequentially and skips files already on disk.
"""
from __future__ import annotations

import sys
import time
import zipfile
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

URL = ("https://transtats.bts.gov/PREZIP/"
       "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip")


def zip_path(year: int, month: int) -> Path:
    return config.RAW_BTS / f"ontime_{year}_{month:02d}.zip"


def is_valid_zip(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as zf:
            return zf.testzip() is None and any(n.lower().endswith(".csv") for n in zf.namelist())
    except (zipfile.BadZipFile, OSError):
        return False


def download(year: int, month: int, session: requests.Session) -> None:
    dest = zip_path(year, month)
    if dest.exists() and is_valid_zip(dest):
        print(f"[skip] {dest.name} already downloaded ({dest.stat().st_size/1e6:.1f} MB)")
        return
    url = URL.format(y=year, m=month)
    tmp = dest.with_suffix(".part")
    for attempt in range(1, 4):
        try:
            t0 = time.time()
            with session.get(url, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        fh.write(chunk)
            tmp.replace(dest)
            if not is_valid_zip(dest):
                raise IOError("downloaded file is not a valid ZIP")
            print(f"[ok]   {dest.name} {dest.stat().st_size/1e6:.1f} MB in {time.time()-t0:.0f}s")
            return
        except Exception as exc:  # retry on network hiccups
            print(f"[retry {attempt}] {url}: {exc}")
            time.sleep(10 * attempt)
    raise SystemExit(f"Failed to download {url}")


def main() -> None:
    with requests.Session() as s:
        s.headers["User-Agent"] = config.USER_AGENT
        for y, m in config.MONTHS:
            download(y, m, s)


if __name__ == "__main__":
    main()
