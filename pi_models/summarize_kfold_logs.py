#!/usr/bin/env python3
"""Parse RF_kfold.log / XGB_kfold.log and summarize the test results into a CSV.

Usage:
    python summarize_kfold_logs.py --last 4 --out kfold_results_summary.csv
    python summarize_kfold_logs.py --since "2026-08-08 17:49:00"

--last N  takes the most recent N blocks of each log; --since takes every block
with a timestamp >= the given time. With neither option, all blocks are used.
"""

import argparse
import re

import pandas as pd


def parse_log(path):
    """Return all result blocks of a log (one dict per block)."""
    txt = open(path, encoding="utf-8").read()
    rows = []
    for part in re.split(r"\n(?====+)", txt):
        ts = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", part)
        cfg = re.search(
            r"config: base_method=(\S+), mode=(\S+), use_base_energy=(\w+)", part)
        ntr = re.search(r"n_train=(\d+), n_oos=(\d+)", part)
        if not (cfg and ntr):
            continue
        fields = {
            "timestamp": ts.group(1) if ts else "",
            "model": path.split("_kfold")[0],
            "base_method": cfg.group(1),
            "mode": cfg.group(2),
            "use_base_energy": cfg.group(3).lower(),
            "n_train": int(ntr.group(1)),
            "n_oos": int(ntr.group(2)),
        }
        for key, pat in (
            ("test_mae", r"test_mae: \[.*?\]  mean=([\d.]+) std=([\d.]+)"),
            ("test_r2", r"test_r2: \[.*?\]  mean=([\d.]+) std=([\d.]+)"),
            ("oos_mae", r"oos_mae: \[.*?\]  mean=([\d.]+) std=([\d.]+)"),
            ("oos_r2", r"oos_r2: \[.*?\]  mean=([\d.]+) std=([\d.]+)"),
        ):
            m = re.search(pat, part, re.S)
            if m:
                fields[f"{key}_mean"] = float(m.group(1))
                fields[f"{key}_std"] = float(m.group(2))
            else:
                fields[f"{key}_mean"] = None
                fields[f"{key}_std"] = None
        rows.append(fields)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--last", type=int, default=0,
                        help="most recent N blocks per log; 0 means all")
    parser.add_argument("--since", default=None,
                        help="only blocks with timestamp >= this time (YYYY-MM-DD HH:MM:SS)")
    parser.add_argument("--out", default="kfold_results_summary.csv")
    args = parser.parse_args()

    all_rows = []
    for path in ("RF_kfold.log", "XGB_kfold.log"):
        rows = parse_log(path)
        if args.since:
            rows = [r for r in rows if r["timestamp"] >= args.since]
        elif args.last > 0:
            rows = rows[-args.last:]
        all_rows.extend(rows)

    if not all_rows:
        print("No result blocks parsed", file=__import__("sys").stderr)
        return

    df = pd.DataFrame(all_rows)
    df["_mode_rank"] = df["mode"].map({"direct": 0, "delta": 1})
    df = df.sort_values(
        ["model", "base_method", "_mode_rank", "use_base_energy"],
        kind="stable").drop(columns="_mode_rank").reset_index(drop=True)
    df.to_csv(args.out, index=False, encoding="utf-8")
    print(f"Wrote {args.out}: {len(df)} rows")


if __name__ == "__main__":
    main()
