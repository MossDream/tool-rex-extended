#!/usr/bin/env python3
"""Reproduce batch metrics from the terminal, optionally exporting JSON/CSV."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from app import default_dataset
from toolrex.dataset import Dataset
from toolrex.engine import Engine
from toolrex.metrics import METRIC_KEYS


def spreadsheet_safe(value):
    """Keep untrusted dataset text from being executed as a spreadsheet formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=default_dataset())
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--fields", nargs="*", default=None, help="selected profile fields; use --fields alone for raw-only")
    parser.add_argument("--output", type=Path, help="JSON output (contains reproducibility metadata)")
    parser.add_argument("--csv", type=Path, help="per-query CSV output")
    parser.add_argument("--no-ablation", action="store_true")
    args = parser.parse_args()
    try:
        result = Engine(Dataset(args.dataset)).evaluate(k=args.k, fields=args.fields, ablation=not args.no_ablation)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Evaluation failed: {exc}\n")
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        columns = ["query_id", "query", "relevant_ids"] + [f"{variant}_{key}" for variant in ("raw", "expanded", "delta") for key in METRIC_KEYS]
        with args.csv.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            for row in result["per_query"]:
                writer.writerow({"query_id": spreadsheet_safe(row["id"]), "query": spreadsheet_safe(row["text"]), "relevant_ids": spreadsheet_safe(";".join(row["relevant_ids"])), **{f"{variant}_{key}": row[variant][key] for variant in ("raw", "expanded", "delta") for key in METRIC_KEYS}})
    print(f"{result['dataset']['label']} | {result['query_count']} queries | {result['tool_count']} tools | K={args.k}")
    print("Metric              Raw      Expanded     Delta")
    for key in METRIC_KEYS:
        print(f"{key:16s} {result['raw'][key]:.6f}  {result['expanded'][key]:.6f}  {result['delta'][key]:+.6f}")
    print(f"SHA256 {result['dataset']['fingerprint']}")
    print("Values above were computed on the selected local dataset, not copied from paper results.")


if __name__ == "__main__":
    main()
