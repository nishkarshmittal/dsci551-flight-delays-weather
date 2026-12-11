"""Run physical-design experiments and write experiments/results/*.json.

  python experiments/run_experiments.py                 # every experiment
  python experiments/run_experiments.py --only E1,E4b   # a subset
  python experiments/run_experiments.py --list

The buffer pool should be at its experiment setting (128 MB, smaller than the
flight table) and nothing else should be loading data while this runs.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from experiments import definitions  # noqa: E402
from experiments.harness import run_experiment  # noqa: E402


def all_experiments() -> dict:
    exps = dict(definitions.NO_WEATHER)
    exps.update(getattr(definitions, "WEATHER", {}))
    return exps


def write_summary() -> None:
    rows = []
    for f in sorted(config.RESULTS.glob("E*.json")):
        exp = json.loads(f.read_text(encoding="utf-8"))
        for v in exp.get("variants", []):  # E8 (bulk load) has its own layout
            sf = v["status_first"]
            sw = v["status_warm"]
            rows.append({
                "experiment": exp["id"], "query": exp["query"], "design": v["design"],
                "condition": v["condition"], "plan": v["plan"], "est_cost": v["est_cost"],
                "first_s": v["first_s"], "median_s": v["median_s"], "rows_returned": v["rows_returned"],
                "rows_read_first": sf.get("Innodb_rows_read"),
                "mb_read_warm": round((sw.get("Innodb_data_read", 0) % 2**32) / 2**20, 1),
                "random_page_reads_warm": sw.get("Innodb_buffer_pool_reads"),
                "page_requests_warm": sw.get("Innodb_buffer_pool_read_requests"),
                "sort_merge_passes": sw.get("Sort_merge_passes"),
                "tmp_disk_tables": sw.get("Created_tmp_disk_tables"),
            })
    if rows:
        with open(config.RESULTS / "summary.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"summary.csv: {len(rows)} variants")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()
    exps = all_experiments()
    if args.list:
        for k, fn in exps.items():
            e = fn()
            print(f"{k:<5} {e.query:<16} {len(e.variants):>3} variants  {e.title}")
        return
    chosen = [s.strip() for s in args.only.split(",") if s.strip()] or list(exps)
    for k in chosen:
        run_experiment(exps[k]())
    write_summary()


if __name__ == "__main__":
    main()
