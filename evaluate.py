#!/usr/bin/env python3
"""Reproduce batch metrics from the terminal, optionally exporting JSON/CSV."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from app import default_dataset
from toolrex.dataset import Dataset, is_official_dataset, validate_official_scope
from toolrex.engine import Engine
from toolrex.metrics import METRIC_KEYS
from toolrex.terminal import dataset_rows, print_summary, print_table


def spreadsheet_safe(value):
    """Keep untrusted dataset text from being executed as a spreadsheet formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def main():
    parser = argparse.ArgumentParser(description="基于本地数据批量评估检索结果，可导出 JSON 和 CSV 文件。", add_help=False)
    options = parser.add_argument_group("选项")
    options.add_argument("-h", "--help", action="help", help="显示帮助信息并退出")
    options.add_argument("--dataset", type=Path, default=default_dataset(), help="本地数据目录，默认优先使用已导入的官方数据")
    options.add_argument("--k", type=int, default=5, help="每个查询返回的工具数量，默认为 5")
    options.add_argument("--fields", nargs="*", default=None, help="选用的扩展字段；仅指定 --fields 时不使用扩展字段")
    options.add_argument("--output", type=Path, help="评估结果 JSON 文件，包含可复现元数据")
    options.add_argument("--csv", type=Path, help="逐查询评估结果 CSV 文件")
    options.add_argument("--no-ablation", action="store_true", help="跳过逐字段移除评估")
    args = parser.parse_args()
    try:
        dataset = Dataset(args.dataset)
        if dataset.directory == (Path(__file__).resolve().parent / "data" / "official").resolve() or is_official_dataset(dataset):
            validate_official_scope(dataset)
        result = Engine(dataset).evaluate(k=args.k, fields=args.fields, ablation=not args.no_ablation)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        parser.exit(1, f"评估失败：{exc}\n")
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
    rows = [*dataset_rows(result["dataset"]), ("返回数量", f"Top-{args.k}")]
    if args.output:
        rows.append(("JSON 文件", args.output))
    if args.csv:
        rows.append(("CSV 文件", args.csv))
    print_summary("Tool-REX Lab 批量评估", rows)
    print()
    metric_labels = {
        "recall": f"召回率（Recall@{args.k}）",
        "ndcg": f"排序质量（NDCG@{args.k}）",
        "completeness": f"完整覆盖率（Completeness@{args.k}）",
        "pair_coverage": f"成对查询完整覆盖率（Top {args.k}）",
        "pair_order": "成对查询排序正确率",
    }
    print_table(
        ["指标", "原始文档", "扩展文档", "变化值"],
        [[metric_labels[key], f"{result['raw'][key]:.6f}", f"{result['expanded'][key]:.6f}", f"{result['delta'][key]:+.6f}"]
         for key in result["raw"]],
        right_columns=(1, 2, 3),
    )
    print("\n以上结果基于当前本地数据和所选字段。")


if __name__ == "__main__":
    main()
