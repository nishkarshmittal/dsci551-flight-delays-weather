"""Index catalogue for the physical-design experiments.

* BASE indexes come from sql/02_indexes.sql (foreign keys + natural key).
* CANDIDATE indexes exist only for experiments. They are built once, all in
  one ALTER TABLE (one pass over the table), as INVISIBLE indexes.
* `set_visible()` makes exactly the named secondary indexes of a table
  visible and every other one invisible. Invisible indexes are still
  maintained on writes and still back foreign keys, but the optimizer cannot
  use them, so toggling visibility is an instant way to compare designs
  without rebuilding 7M-row B+ trees.

Usage:  python experiments/indexes.py --create     # build candidates (INVISIBLE)
        python experiments/indexes.py --production # restore the production design
        python experiments/indexes.py --drop       # drop all candidates
        python experiments/indexes.py --status
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402

BASE_FLIGHT = ["uq_flight_natural", "ix_flight_origin_date", "ix_flight_dest",
               "ix_flight_tail_date_dep", "ix_flight_cancel_code"]

CANDIDATES: dict[str, tuple[str, str, str]] = {
    # name: (table, columns, purpose)
    "ix_origin":            ("flight", "origin_id", "Q1 single-column alternative"),
    "ix_date":              ("flight", "flight_date", "Q1/Q8 date range"),
    "ix_date_origin":       ("flight", "flight_date, origin_id", "Q1 column-order alternative"),
    "ix_carrier":           ("flight", "carrier_code", "Q2 low-selectivity index"),
    "ix_carrier_cover":     ("flight", "carrier_code, flight_date, arr_delay, cancelled", "Q2 covering"),
    "ix_cancelled":         ("flight", "cancelled", "Q5b boolean flag index"),
    "ix_dep_delay":         ("flight", "dep_delay", "Q8 index-provided order"),
    "ix_date_delay":        ("flight", "flight_date, dep_delay", "Q8 range + delay"),
    "ix_tail":              ("flight", "tail_number", "Q6 single-column alternative"),
    "ix_origin_hour_cover": ("flight", "origin_id, sched_dep_hour, dep_delay, cancelled", "Q9 covering"),
    "ix_origin_dephour":    ("flight", "origin_id, dep_hour_utc", "weather join from the flight side"),
    "ix_route_cover":       ("flight", "origin_id, dest_id, cancelled, diverted, arr_delay, flight_date",
                             "Q3 covering + grouping order"),
}

# Production design chosen from the experiment results (see report section E).
PRODUCTION = {
    "flight": BASE_FLIGHT + ["ix_carrier_cover", "ix_origin_hour_cover", "ix_dep_delay", "ix_origin_dephour"],
}


LOCK_FILE = config.RESULTS / ".experiment_running"


class experiment_lock:
    """Marks that an experiment owns index visibility (the app checks this).

    Changing visibility needs an exclusive metadata lock on `flight`; if the app
    did that during an experiment it would wait behind the running query and
    then silently change the design the experiment is measuring.
    """

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        LOCK_FILE.write_text(self.name, encoding="utf-8")
        return self

    def __exit__(self, *exc):
        LOCK_FILE.unlink(missing_ok=True)
        return False


def experiment_running() -> str | None:
    return LOCK_FILE.read_text(encoding="utf-8") if LOCK_FILE.exists() else None


def existing_indexes(cur, table: str) -> dict[str, bool]:
    """Secondary index name -> is_visible."""
    cur.execute("""SELECT index_name, MAX(is_visible) FROM information_schema.statistics
                   WHERE table_schema = DATABASE() AND table_name = %s AND index_name <> 'PRIMARY'
                   GROUP BY index_name""", (table,))
    return {n: v == "YES" for n, v in cur.fetchall()}


def set_visible(cur, table: str, visible: list[str] | set[str]) -> None:
    visible = set(visible)
    current = existing_indexes(cur, table)
    missing = visible - set(current)
    if missing:
        raise ValueError(f"indexes not found on {table}: {missing}")
    changes = [f"ALTER INDEX {n} {'VISIBLE' if n in visible else 'INVISIBLE'}"
               for n, vis in current.items() if vis != (n in visible)]
    if changes:
        cur.execute(f"ALTER TABLE {table} " + ", ".join(changes))


def create_candidates(cur) -> None:
    by_table: dict[str, list[str]] = {}
    current = {t: existing_indexes(cur, t) for t in {t for t, _, _ in CANDIDATES.values()}}
    for name, (table, cols, _) in CANDIDATES.items():
        if name not in current[table]:
            by_table.setdefault(table, []).append(f"ADD INDEX {name} ({cols}) INVISIBLE")
    for table, adds in by_table.items():
        t0 = time.time()
        cur.execute(f"ALTER TABLE {table} " + ", ".join(adds))
        print(f"built {len(adds)} candidate indexes on {table} in {time.time()-t0:.0f}s")


def drop_candidates(cur) -> None:
    for name, (table, _, _) in CANDIDATES.items():
        if name in existing_indexes(cur, table):
            cur.execute(f"ALTER TABLE {table} DROP INDEX {name}")


def production(cur) -> None:
    for table, names in PRODUCTION.items():
        set_visible(cur, table, [n for n in names if n in existing_indexes(cur, table)])


def status(cur) -> None:
    cur.execute("""SELECT s.index_name, GROUP_CONCAT(s.column_name ORDER BY s.seq_in_index) cols,
                          MAX(s.is_visible) visible, ROUND(MAX(st.stat_value) * 16 / 1024) size_mb
                   FROM information_schema.statistics s
                   LEFT JOIN mysql.innodb_index_stats st ON st.database_name = s.table_schema
                        AND st.table_name = s.table_name AND st.index_name = s.index_name
                        AND st.stat_name = 'size'
                   WHERE s.table_schema = DATABASE() AND s.table_name = 'flight'
                   GROUP BY s.index_name ORDER BY s.index_name""")
    for row in cur.fetchall():
        print(f"  {row[0]:<24} {row[2]:<4} {row[3] or 0:>6} MB  ({row[1]})")


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--create", action="store_true")
    g.add_argument("--drop", action="store_true")
    g.add_argument("--production", action="store_true")
    g.add_argument("--status", action="store_true")
    ap.add_argument("--bulk-buffer-pool", default="3G")
    args = ap.parse_args()
    conn = config.connect()
    cur = conn.cursor()
    if args.create:
        cur.execute("SELECT @@innodb_buffer_pool_size")
        orig = cur.fetchone()[0]
        size = int(args.bulk_buffer_pool.rstrip("G")) * 2**30
        cur.execute("SET GLOBAL innodb_buffer_pool_size = %s", (size,))
        time.sleep(5)
        try:
            create_candidates(cur)
            cur.execute("ANALYZE TABLE flight")
            cur.fetchall()
        finally:
            cur.execute("SET GLOBAL innodb_buffer_pool_size = %s", (orig,))
        production(cur)
    elif args.drop:
        drop_candidates(cur)
    elif args.production:
        production(cur)
    status(cur)


if __name__ == "__main__":
    main()
