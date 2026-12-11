"""E8 - the monthly bulk load under alternative physical designs.

Every month BTS publishes ~600k new rows; loading them is the write side of
the workload. This experiment loads July 2026 (631,970 rows) into a scratch
copy of `flight` (CREATE TABLE ... LIKE flight, no foreign keys) and measures
how the cost depends on the indexes that must be maintained:

  A  clustered PK only
  B  PK + the 5 base secondary indexes (production keys / FK indexes)
  C  PK + all 17 secondary indexes (base + every experiment candidate)
  D  PK only, then build the 5 base indexes afterwards (sorted bulk build)
  E  PK only, rows shuffled (random primary-key order -> page splits)

Run with the experiment buffer pool (128 MB). Results:
experiments/results/E8.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from experiments.indexes import BASE_FLIGHT  # noqa: E402
from load.load_mysql import FLIGHT_COLS  # noqa: E402

MONTH_FILE = config.CLEAN / "flight_2026_07.tsv"
SHUFFLED_FILE = config.CLEAN / "flight_2026_07_shuffled.tsv"
SCRATCH = "flight_load_test"

DESIGNS = {
    "A": ("PK only", "pk", False),
    "B": ("PK + 5 base indexes", "base", False),
    "C": ("PK + all 17 secondary indexes", "all", False),
    "D": ("PK only, then build 5 base indexes", "pk_then_base", False),
    "E": ("PK only, rows in random PK order", "pk", True),
}


def _index_defs(cur) -> dict[str, str]:
    cur.execute("""SELECT index_name, non_unique, GROUP_CONCAT(column_name ORDER BY seq_in_index)
                   FROM information_schema.statistics
                   WHERE table_schema = DATABASE() AND table_name = 'flight' AND index_name <> 'PRIMARY'
                   GROUP BY index_name, non_unique""")
    return {n: f"ADD {'UNIQUE ' if nu == 0 else ''}INDEX {n} ({cols})" for n, nu, cols in cur.fetchall()}


def ensure_shuffled() -> None:
    if not SHUFFLED_FILE.exists():
        lines = MONTH_FILE.read_text(encoding="utf-8").splitlines()
        s = pd.Series(lines).sample(frac=1.0, random_state=551)
        SHUFFLED_FILE.write_text("\n".join(s) + "\n", encoding="utf-8")


def load_test(cur, key: str) -> dict:
    label, mode, shuffled = DESIGNS[key]
    defs = _index_defs(cur)
    cur.execute(f"DROP TABLE IF EXISTS {SCRATCH}")
    cur.execute(f"CREATE TABLE {SCRATCH} LIKE flight")
    keep = {"pk": [], "pk_then_base": [], "base": BASE_FLIGHT, "all": list(defs)}[mode]
    drops = [f"DROP INDEX {n}" for n in defs if n not in keep]
    if drops:
        cur.execute(f"ALTER TABLE {SCRATCH} " + ", ".join(drops))
    if shuffled:
        ensure_shuffled()
    path = SHUFFLED_FILE if shuffled else MONTH_FILE
    cur.execute("SET SESSION sql_log_bin = 0")
    cur.execute("SHOW GLOBAL STATUS LIKE 'Innodb_data_written'")
    w0 = int(cur.fetchone()[1])
    t0 = time.perf_counter()
    cur.execute(f"LOAD DATA LOCAL INFILE %s INTO TABLE {SCRATCH} FIELDS TERMINATED BY '\\t' "
                f"LINES TERMINATED BY '\\n' ({FLIGHT_COLS})", (path.as_posix(),))
    rows = cur.rowcount
    load_s = time.perf_counter() - t0
    build_s = 0.0
    if mode == "pk_then_base":
        t1 = time.perf_counter()
        cur.execute(f"ALTER TABLE {SCRATCH} " + ", ".join(defs[n] for n in BASE_FLIGHT))
        build_s = time.perf_counter() - t1
    cur.execute("SHOW GLOBAL STATUS LIKE 'Innodb_data_written'")
    written = int(cur.fetchone()[1]) - w0
    cur.execute(f"ANALYZE TABLE {SCRATCH}")
    cur.fetchall()
    cur.execute("""SELECT data_length, index_length FROM information_schema.tables
                   WHERE table_schema = DATABASE() AND table_name = %s""", (SCRATCH,))
    data_len, idx_len = cur.fetchone()
    cur.execute(f"DROP TABLE {SCRATCH}")
    return {"key": key, "design": label, "rows": rows, "secondary_indexes": len(keep) or (5 if build_s else 0),
            "load_s": round(load_s, 2), "index_build_s": round(build_s, 2), "total_s": round(load_s + build_s, 2),
            "rows_per_s": round(rows / (load_s + build_s)), "mb_written": round(written / 2**20),
            "data_mb": round(data_len / 2**20), "index_mb": round(idx_len / 2**20)}


def main() -> None:
    conn = config.connect()
    cur = conn.cursor()
    cur.execute("SELECT @@local_infile, @@innodb_buffer_pool_size")
    local_infile, bp = cur.fetchone()
    if not local_infile:
        cur.execute("SET GLOBAL local_infile = 1")
    results = []
    try:
        for key in DESIGNS:
            r = load_test(cur, key)
            results.append(r)
            print(f"  {key} {r['design']:<38} load {r['load_s']:7.1f}s  build {r['index_build_s']:6.1f}s  "
                  f"total {r['total_s']:7.1f}s  {r['rows_per_s']:>8,} rows/s  written {r['mb_written']:>6} MB",
                  flush=True)
    finally:
        if not local_infile:
            cur.execute("SET GLOBAL local_infile = 0")
        conn.close()
    out = {"id": "E8", "title": "Monthly bulk load: cost of maintaining B+ tree indexes", "query": "monthly load",
           "month": "2026-07", "buffer_pool_mb": bp / 2**20, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "results": results}
    (config.RESULTS / "E8.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
