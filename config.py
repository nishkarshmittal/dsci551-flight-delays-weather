"""Shared settings for the Flight Delays & Weather project.

Every script imports this module, so paths, the study window and the MySQL
connection live in one place. MySQL credentials come from environment
variables or from a git-ignored `.env` file in the project root (see
`.env.example`); they are never hard-coded.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RAW = DATA / "raw"
RAW_BTS = RAW / "bts"
RAW_FAA = RAW / "faa"
RAW_WEATHER = RAW / "weather"
RAW_REF = RAW / "ref"
CLEAN = DATA / "clean"
SQL_DIR = ROOT / "sql"
RESULTS = ROOT / "experiments" / "results"

for _p in (RAW_BTS, RAW_FAA, RAW_WEATHER, RAW_REF, CLEAN, RESULTS):
    _p.mkdir(parents=True, exist_ok=True)

# Study window: August 2025 to July 2026 (12 BTS monthly releases).
MONTHS: list[tuple[int, int]] = [(2025, m) for m in range(8, 13)] + [(2026, m) for m in range(1, 8)]

# Weather window in UTC. A flight scheduled on the first local day can depart
# before 1 Aug UTC (Guam is UTC+10) and one on the last local day can depart
# after 31 Jul UTC (Hawaii is UTC-10), so the window is padded by a day each side.
WEATHER_START = date(2025, 7, 31)
WEATHER_END = date(2026, 8, 1)

# Generic client name for outbound HTTP requests (no personal details).
USER_AGENT = "dsci551-course-project/1.0 (python-requests)"


def _load_dotenv() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

MYSQL = {
    "host": os.environ.get("MYSQL_HOST", "127.0.0.1"),
    "port": int(os.environ.get("MYSQL_PORT", "3306")),
    "user": os.environ.get("MYSQL_USER", "root"),
    "password": os.environ.get("MYSQL_PASSWORD", ""),
    "database": os.environ.get("MYSQL_DB", "flightwx"),
}


def connect(database: bool = True, **kwargs):
    """Open a PyMySQL connection using the project settings."""
    import pymysql

    params = dict(
        host=MYSQL["host"],
        port=MYSQL["port"],
        user=MYSQL["user"],
        password=MYSQL["password"],
        charset="utf8mb4",
        autocommit=True,
        local_infile=True,
    )
    if database:
        params["database"] = MYSQL["database"]
    params.update(kwargs)
    return pymysql.connect(**params)
