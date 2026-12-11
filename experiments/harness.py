"""Experiment harness: run one query under alternative physical designs.

For every variant the harness
  1. makes exactly the requested secondary indexes visible,
  2. applies session settings (sort_buffer_size, join_buffer_size, ...),
     and optional setup SQL (e.g. creating histograms),
  3. records EXPLAIN (tabular), EXPLAIN FORMAT=TREE and the optimizer's
     estimated cost (EXPLAIN FORMAT=JSON),
  4. executes the query once "cold" (first run after the design change)
     and then N timed "warm" runs, capturing handler / sort / temp-table /
     InnoDB counters for the first and last run,
  5. records EXPLAIN ANALYZE (actual rows, loops and per-iterator time),
  6. optionally captures the optimizer trace's filesort summary.
Results are written to experiments/results/<experiment id>.json.
"""
from __future__ import annotations

import json
import re
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from experiments.indexes import experiment_lock, production, set_visible  # noqa: E402

SESSION_COUNTERS = ["Handler_read_first", "Handler_read_key", "Handler_read_last", "Handler_read_next",
                    "Handler_read_prev", "Handler_read_rnd", "Handler_read_rnd_next", "Sort_merge_passes",
                    "Sort_range", "Sort_rows", "Sort_scan", "Created_tmp_tables", "Created_tmp_disk_tables",
                    "Select_scan", "Select_full_join", "Select_range"]
GLOBAL_COUNTERS = ["Innodb_buffer_pool_read_requests", "Innodb_buffer_pool_reads", "Innodb_data_read",
                   "Innodb_rows_read"]


def query_text(name: str) -> str:
    """SQL from sql/queries/<name>.sql without the leading comment block."""
    text = (config.SQL_DIR / "queries" / f"{name}.sql").read_text(encoding="utf-8")
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("--")).strip()


@dataclass
class Variant:
    design: str
    condition: str
    sql: str
    params: dict
    visible: dict[str, list[str]]                 # table -> visible secondary indexes
    session: dict = field(default_factory=dict)   # SET SESSION name = value
    setup: list[str] = field(default_factory=list)
    teardown: list[str] = field(default_factory=list)
    trace: bool = False
    runs: int = 5
    note: str = ""


@dataclass
class Experiment:
    id: str
    title: str
    query: str
    question: str
    focus: str
    variants: list[Variant]


def _status(cur) -> dict[str, int]:
    out = {}
    cur.execute("SHOW SESSION STATUS WHERE Variable_name IN (%s)" % ",".join(["%s"] * len(SESSION_COUNTERS)),
                SESSION_COUNTERS)
    out.update({k: int(v) for k, v in cur.fetchall()})
    cur.execute("SHOW GLOBAL STATUS WHERE Variable_name IN (%s)" % ",".join(["%s"] * len(GLOBAL_COUNTERS)),
                GLOBAL_COUNTERS)
    out.update({k: int(v) for k, v in cur.fetchall()})
    return out


def _delta(a: dict, b: dict, base: dict) -> dict:
    out = {k: b[k] - a[k] - base.get(k, 0) for k in a}
    # Innodb_data_read is a 32-bit byte counter on this build and wraps at 4 GiB.
    if out.get("Innodb_data_read", 0) < 0:
        out["Innodb_data_read"] += 2 ** 32
    return out


def _calibrate(cur) -> dict:
    """Counter changes caused by the SHOW STATUS statements themselves."""
    a = _status(cur)
    cur.execute("SELECT 1")
    cur.fetchall()
    b = _status(cur)
    return {k: b[k] - a[k] for k in a if k in SESSION_COUNTERS}


def _explain(cur, sql: str, params: dict) -> tuple[list[dict], str, float | None]:
    cur.execute("EXPLAIN " + sql, params)
    cols = [d[0] for d in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        r["filtered"] = float(r["filtered"]) if r.get("filtered") is not None else None
    cur.execute("EXPLAIN FORMAT=TREE " + sql, params)
    tree = cur.fetchone()[0]
    cur.execute("EXPLAIN FORMAT=JSON " + sql, params)
    cost = None
    try:
        doc = json.loads(cur.fetchone()[0])
        cost = float(doc["query_block"]["cost_info"]["query_cost"])
    except (KeyError, ValueError, TypeError):
        pass
    return rows, tree, cost


def _filesort_summary(cur, sql: str, params: dict) -> list[dict]:
    cur.execute("SET SESSION optimizer_trace = 'enabled=on'")
    cur.execute("SET SESSION optimizer_trace_max_mem_size = 16777216")
    cur.execute(sql, params)
    cur.fetchall()
    cur.execute("SELECT TRACE FROM information_schema.OPTIMIZER_TRACE")
    trace = cur.fetchone()[0]
    cur.execute("SET SESSION optimizer_trace = 'enabled=off'")
    found = []

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("filesort_summary", "filesort_priority_queue_optimization"):
                    found.append({k: v})
                walk(v)
        elif isinstance(node, list):
            for x in node:
                walk(x)
    try:
        walk(json.loads(trace))
    except ValueError:
        pass
    return found


def run_variant(cur, v: Variant, base: dict) -> dict:
    for table, names in v.visible.items():
        set_visible(cur, table, names)
    for stmt in v.setup:
        cur.execute(stmt)
        if cur.description:
            cur.fetchall()
    for k, val in v.session.items():
        cur.execute(f"SET SESSION {k} = {val}")

    rows, tree, cost = _explain(cur, v.sql, v.params)

    times, n_rows = [], 0
    s0 = _status(cur)
    t0 = time.perf_counter()
    cur.execute(v.sql, v.params)
    n_rows = len(cur.fetchall())
    times.append(time.perf_counter() - t0)
    s1 = _status(cur)
    status_first = _delta(s0, s1, base)
    runs = v.runs if times[0] < 20 else min(v.runs, 2)
    status_warm = {}
    for i in range(runs):
        a = _status(cur)
        t0 = time.perf_counter()
        cur.execute(v.sql, v.params)
        cur.fetchall()
        times.append(time.perf_counter() - t0)
        b = _status(cur)
        if i == runs - 1:
            status_warm = _delta(a, b, base)

    cur.execute("EXPLAIN ANALYZE " + v.sql, v.params)
    analyze = cur.fetchone()[0]
    filesort = _filesort_summary(cur, v.sql, v.params) if v.trace else []

    for k in v.session:
        cur.execute(f"SET SESSION {k} = DEFAULT")
    for stmt in v.teardown:
        cur.execute(stmt)
        if cur.description:
            cur.fetchall()

    warm = times[1:] or times
    return {
        **{k: val for k, val in asdict(v).items() if k not in ("setup", "teardown")},
        "setup": v.setup,
        "explain": rows, "explain_tree": tree, "explain_analyze": analyze, "est_cost": cost,
        "rows_returned": n_rows, "times_s": [round(t, 4) for t in times],
        "first_s": round(times[0], 4), "median_s": round(statistics.median(warm), 4),
        "min_s": round(min(warm), 4), "max_s": round(max(warm), 4),
        "status_first": status_first, "status_warm": status_warm, "filesort": filesort,
    }


def summarize_plan(explain_rows: list[dict]) -> str:
    """Compact access-path string, e.g. 'f:range(ix_date) o:const(uq_airport_iata)'."""
    parts = []
    for r in explain_rows:
        extra = r.get("Extra") if isinstance(r.get("Extra"), str) else ""  # NaN when read via pandas
        flags = [f for f, pat in (("filesort", "filesort"), ("temp", "temporary"), ("covering", "Using index$|Using index;"),
                                  ("ICP", "index condition"), ("hash join", "hash join"), ("backward", "Backward"))
                 if re.search(pat, extra)]
        key = r.get("key") if isinstance(r.get("key"), str) else "-"
        parts.append(f"{r.get('table')}:{r.get('type')}({key}){'[' + ','.join(flags) + ']' if flags else ''}")
    return " ".join(parts)


def run_experiment(exp: Experiment, restore: bool = True) -> dict:
    conn = config.connect()
    cur = conn.cursor()
    cur.execute("SET SESSION max_execution_time = 900000")
    cur.execute("SELECT @@innodb_buffer_pool_size")
    bp = cur.fetchone()[0]
    base = _calibrate(cur)
    print(f"\n=== {exp.id}: {exp.title}  (buffer pool {bp/2**20:.0f} MB)", flush=True)
    results = []
    try:
        with experiment_lock(exp.id):
            for v in exp.variants:
                r = run_variant(cur, v, base)
                r["plan"] = summarize_plan(r["explain"])
                results.append(r)
                print(f"  {v.design:<34} {v.condition:<26} first {r['first_s']:8.3f}s  median {r['median_s']:8.3f}s"
                      f"  rows {r['rows_returned']:>5}  {r['plan']}", flush=True)
    finally:
        if restore:
            production(cur)
        conn.close()
    out = {"id": exp.id, "title": exp.title, "query": exp.query, "question": exp.question,
           "focus": exp.focus, "buffer_pool_mb": bp / 2**20, "run_at": time.strftime("%Y-%m-%d %H:%M:%S"),
           "variants": results}
    (config.RESULTS / f"{exp.id}.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    return out
