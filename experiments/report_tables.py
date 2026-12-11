"""Print compact markdown tables from experiments/results/*.json (for the report).

  python experiments/report_tables.py E1 E2      # design x condition matrix of warm medians
  python experiments/report_tables.py E1 --plans # plus the access path per variant
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402


def fmt_s(s: float) -> str:
    return f"{s*1000:,.0f} ms" if s < 10 else f"{s:,.1f} s"


def matrix(exp: dict, plans: bool = False) -> str:
    designs, conds = [], []
    for v in exp["variants"]:
        if v["design"] not in designs:
            designs.append(v["design"])
        if v["condition"] not in conds:
            conds.append(v["condition"])
    cell = {(v["design"], v["condition"]): v for v in exp["variants"]}
    lines = ["| Design | " + " | ".join(conds) + " |", "| --- |" + " --- |" * len(conds)]
    for d in designs:
        row = []
        for c in conds:
            v = cell.get((d, c))
            if not v:
                row.append("")
                continue
            s = fmt_s(v["median_s"]) if v["median_s"] >= 0.001 else "<1 ms"
            if plans:
                s += f" `{v['plan']}`"
            row.append(s)
        lines.append(f"| {d} | " + " | ".join(row) + " |")
    return "\n".join(lines)


def mb_read(status: dict) -> float:
    """MB read from disk; Innodb_data_read wraps at 4 GiB on this server."""
    return (status.get("Innodb_data_read", 0) % 2 ** 32) / 2 ** 20


def detail(exp: dict) -> str:
    out = []
    for v in exp["variants"]:
        sf, sw = v["status_first"], v["status_warm"]
        out.append(f"- {v['design']} / {v['condition']}: median {v['median_s']:.4f}s first {v['first_s']:.3f}s "
                   f"MB_read_warm {mb_read(sw):.0f} hr_next {sw.get('Handler_read_next')} "
                   f"hr_key {sw.get('Handler_read_key')} rnd_next {sw.get('Handler_read_rnd_next')} "
                   f"cost {v['est_cost']} rows_read {sf.get('Innodb_rows_read'):,} disk_pages {sf.get('Innodb_buffer_pool_reads'):,} "
                   f"warm_page_req {sw.get('Innodb_buffer_pool_read_requests'):,} merge_passes {sw.get('Sort_merge_passes')} "
                   f"tmp_disk {sw.get('Created_tmp_disk_tables')} returned {v['rows_returned']} | {v['plan']}")
        for fs in v.get("filesort") or []:
            out.append(f"    filesort: {json.dumps(fs)[:400]}")
    return "\n".join(out)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    plans = "--plans" in sys.argv
    for eid in args:
        exp = json.loads((config.RESULTS / f"{eid}.json").read_text(encoding="utf-8"))
        print(f"\n## {eid} {exp['title']}\n")
        print(matrix(exp, plans))
        if "--detail" in sys.argv:
            print()
            print(detail(exp))


if __name__ == "__main__":
    main()
