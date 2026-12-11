"""Create the `flightwx` database and bulk-load the cleaned files.

Usage
  python load/load_mysql.py --step all            # schema -> dims -> flights -> weather -> indexes -> fks -> validate
  python load/load_mysql.py --step weather        # any single step

Notes
* LOAD DATA LOCAL INFILE is used for every table. With LOCAL, MySQL turns
  conversion and constraint errors into warnings and skips or truncates the
  row instead of failing, so after each load we compare the affected-row
  count with the file's line count and print any warnings.
* foreign_key_checks / unique_checks are disabled during the load and the
  binary log is skipped for this session (nothing replicates from this
  server); referential integrity is verified afterwards by 04_validate.sql.
* --bulk-buffer-pool raises innodb_buffer_pool_size while loading and
  restores the original value at the end (SET GLOBAL, not persisted).
* Per-month load times go to experiments/results/load_times.csv: the
  monthly bulk load is part of the application workload.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

FLIGHT_COLS = ("flight_id, flight_date, carrier_code, flight_number, tail_number, origin_id, dest_id, "
               "crs_dep_time, sched_dep_utc, crs_arr_time, dep_delay, arr_delay, taxi_out, taxi_in, "
               "crs_elapsed, actual_elapsed, air_time, distance, cancelled, cancellation_code, diverted")

DIMENSIONS = [  # (table, file, column list or None)
    ("carrier", "carrier.tsv", None),
    ("airport", "airport.tsv", None),
    ("cancellation_reason", "cancellation_reason.tsv", None),
    ("weather_code", "weather_code.tsv", None),
    ("aircraft_model", "aircraft_model.tsv", None),
    ("aircraft", "aircraft.tsv", None),
]


def sql_statements(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"--[^\n]*", "", text)
    return [s.strip() for s in text.split(";") if s.strip()]


def run_sql_file(cur, path: Path, timed: bool = False) -> list[tuple[str, float]]:
    out = []
    for stmt in sql_statements(path):
        t0 = time.time()
        cur.execute(stmt)
        dt = time.time() - t0
        first = " ".join(stmt.split())[:90]
        if timed:
            print(f"  {dt:7.1f}s  {first}", flush=True)
        out.append((first, dt))
    return out


def count_lines(path: Path) -> int:
    with open(path, "rb") as fh:
        return sum(1 for _ in fh)


def load_file(cur, table: str, path: Path, cols: str | None = None) -> tuple[int, float]:
    expected = count_lines(path)
    col_sql = f"({cols})" if cols else ""
    t0 = time.time()
    cur.execute(
        f"LOAD DATA LOCAL INFILE %s INTO TABLE {table} CHARACTER SET utf8mb4 "
        f"FIELDS TERMINATED BY '\\t' LINES TERMINATED BY '\\n' {col_sql}",
        (path.as_posix(),),
    )
    dt = time.time() - t0
    loaded = cur.rowcount
    cur.execute("SHOW WARNINGS LIMIT 5")
    warns = cur.fetchall()
    status = "ok" if loaded == expected and not warns else "CHECK"
    print(f"  [{status}] {table:<20} {path.name:<34} {loaded:>9,} rows / {expected:,} lines  {dt:6.1f}s", flush=True)
    for w in warns:
        print("      warning:", w)
    if loaded != expected:
        raise SystemExit(f"Row count mismatch loading {path.name}")
    return loaded, dt


def session_for_bulk(cur) -> None:
    cur.execute("SET SESSION foreign_key_checks = 0")
    cur.execute("SET SESSION unique_checks = 0")
    cur.execute("SET SESSION sql_log_bin = 0")


def set_buffer_pool(cur, size: int) -> None:
    cur.execute("SET GLOBAL innodb_buffer_pool_size = %s", (size,))
    for _ in range(120):
        cur.execute("SHOW GLOBAL STATUS LIKE 'Innodb_buffer_pool_resize_status'")
        row = cur.fetchone()
        cur.execute("SELECT @@innodb_buffer_pool_size")
        now = cur.fetchone()[0]
        if now >= size * 0.95 or (row and "Completed" in (row[1] or "")):
            break
        time.sleep(1)
    print(f"  innodb_buffer_pool_size = {now/2**20:.0f} MB", flush=True)


# ----------------------------------------------------------------- steps
def step_schema(cur) -> None:
    print("== schema")
    cur.execute("DROP DATABASE IF EXISTS flightwx")
    run_sql_file(cur, config.SQL_DIR / "01_schema.sql")
    cur.execute("USE flightwx")


def step_dims(cur) -> None:
    print("== dimension tables")
    for table, fname, cols in DIMENSIONS:
        load_file(cur, table, config.CLEAN / fname, cols)


def step_flights(cur) -> None:
    print("== flights (monthly bulk loads)")
    rows = []
    for y, m in config.MONTHS:
        n, dt = load_file(cur, "flight", config.CLEAN / f"flight_{y}_{m:02d}.tsv", FLIGHT_COLS)
        n2, dt2 = load_file(cur, "flight_delay_cause", config.CLEAN / f"flight_delay_cause_{y}_{m:02d}.tsv")
        rows.append({"month": f"{y}-{m:02d}", "flight_rows": n, "flight_seconds": round(dt, 2),
                     "cause_rows": n2, "cause_seconds": round(dt2, 2)})
    with open(config.RESULTS / "load_times.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def step_weather(cur) -> None:
    print("== weather_hourly")
    load_file(cur, "weather_hourly", config.CLEAN / "weather_hourly.tsv")


def step_indexes(cur) -> None:
    print("== secondary indexes (sorted bulk build)")
    timings = run_sql_file(cur, config.SQL_DIR / "02_indexes.sql", timed=True)
    with open(config.RESULTS / "index_build_times.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["statement", "seconds"])
        w.writerows([(s, round(t, 2)) for s, t in timings if not s.upper().startswith("USE")])


def step_fks(cur) -> None:
    print("== foreign keys")
    run_sql_file(cur, config.SQL_DIR / "03_foreign_keys.sql", timed=True)


def step_validate(cur) -> None:
    print("== validation")
    for stmt in sql_statements(config.SQL_DIR / "04_validate.sql"):
        cur.execute(stmt)
        if cur.description:
            for name, n in cur.fetchall():
                print(f"  {'OK ' if n == 0 else 'NOTE'} {n:>9,}  {name}")
    print("== ANALYZE TABLE")
    cur.execute("ANALYZE TABLE carrier, airport, cancellation_reason, weather_code, aircraft_model, "
                "aircraft, flight, flight_delay_cause, weather_hourly")
    cur.fetchall()
    cur.execute("""
        SELECT table_name, table_rows, ROUND(data_length/1048576) data_mb, ROUND(index_length/1048576) index_mb
        FROM information_schema.tables WHERE table_schema = 'flightwx' ORDER BY data_length DESC""")
    print(f"  {'table':<22}{'rows(est)':>12}{'data MB':>9}{'index MB':>10}")
    for t, r, d, i in cur.fetchall():
        print(f"  {t:<22}{r:>12,}{d:>9}{i:>10}")


def step_production(cur) -> None:
    print("== production physical design (workload indexes + histograms)")
    run_sql_file(cur, config.SQL_DIR / "05_production_design.sql", timed=True)


STEPS = {"schema": step_schema, "dims": step_dims, "flights": step_flights, "weather": step_weather,
         "indexes": step_indexes, "fks": step_fks, "validate": step_validate, "production": step_production}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", default="all",
                    help=f"'all' or a comma-separated list of: {', '.join(STEPS)}")
    ap.add_argument("--bulk-buffer-pool", default="3G", help="buffer pool during load, e.g. 3G; 0 = leave as is")
    args = ap.parse_args()
    steps = list(STEPS) if args.step == "all" else [s.strip() for s in args.step.split(",")]
    unknown = [s for s in steps if s not in STEPS]
    if unknown:
        ap.error(f"unknown step(s): {unknown}")

    conn = config.connect(database=False)
    cur = conn.cursor()
    cur.execute("SELECT @@innodb_buffer_pool_size, @@local_infile")
    orig_bp, local_infile = cur.fetchone()
    if not local_infile:
        cur.execute("SET GLOBAL local_infile = 1")
    bulk = {"0": 0, "": 0}.get(args.bulk_buffer_pool, None)
    if bulk is None:
        num, unit = re.match(r"(\d+)([MG]?)", args.bulk_buffer_pool.upper()).groups()
        bulk = int(num) * {"": 1, "M": 2**20, "G": 2**30}[unit]
    try:
        if bulk and bulk > orig_bp:
            set_buffer_pool(cur, bulk)
        if "schema" not in steps:
            cur.execute("USE flightwx")
        session_for_bulk(cur)
        t0 = time.time()
        for s in steps:
            STEPS[s](cur)
        print(f"done in {time.time()-t0:.0f}s")
    finally:
        if bulk and bulk > orig_bp:
            set_buffer_pool(cur, orig_bp)
        if not local_infile:
            cur.execute("SET GLOBAL local_infile = 0")
        conn.close()


if __name__ == "__main__":
    main()
