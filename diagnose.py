#!/usr/bin/env python3
"""Rebuild the paper's teaching, paired-query and optional official diagnostics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from toolrex.dataset import Dataset, validate_official_scope
from toolrex.diagnostics import export_pairs, field_study, mode_example, profile_study
from toolrex.terminal import print_table, print_title

ROOT = Path(__file__).resolve().parent


def print_study(title, study):
    print_title(f"{title}（{study['tools']} 个工具，{study['queries']} 条查询）")
    columns = ["文档条件", "Recall@5", "NDCG@5", "完整覆盖查询"]
    if "pairs" in study:
        columns.extend(["完整覆盖组数", "排序正确组数"])
    labels = {"raw": "原始文档", "full": "全部字段", "without_function": "移除功能说明",
              "without_tags": "移除关键词", "without_when_to_use": "移除使用场景", "without_limitation": "移除限制条件"}
    rows = []
    for label, condition in study["conditions"].items():
        values = condition["macro"]
        row = [labels.get(label, label), f'{values["recall"]:.6f}', f'{values["ndcg"]:.6f}',
               f'{condition["complete_queries"]}/{study["queries"]}']
        if "pairs" in study:
            row.extend(f'{len(condition[key])}/{study["pairs"]}' for key in ("both_complete", "both_preferred"))
        rows.append(row)
    print_table(columns, rows, right_columns=range(1, len(columns)))
    if "pairs" in study:
        print("  完整覆盖要求两次查询都在前 5 名中召回各自所需的全部工具。")
        print("  排序正确要求两次查询中所需工具的得分都高于另一备选工具，比较范围为全部候选。")
    print()


def print_sensitivity(study, example):
    print_title("单个工具画像对检索结果的影响")
    print(f'  从完整扩展文档出发，每次将一个工具还原为原文，独立检验 {len(study["masks"])} 份画像。')
    rows = []
    for metric, label in [("recall", "Recall@5"), ("ndcg", "NDCG@5"), ("completeness", "完整覆盖率")]:
        counts = study["counts"][metric]
        rows.append([label, counts["higher_than_full"], counts["same_as_full"], counts["lower_than_full"]])
    print_table(["相对全部字段", "上升", "持平", "下降"], rows, right_columns=(1, 2, 3))
    below = study["counts"]["recall"]["below_raw"]
    print(f'  其中 {len(below)} 次检验的平均 Recall@5 低于原始文档基线。')
    for tid in below:
        mask = study["masks"][tid]
        print(f'  {tid}    Recall@5 = {mask["macro"]["recall"]:.6f}')
        for qid, change in mask["changes"].items():
            for target, rank in change["masked_ranks"].items():
                if change["full_ranks"][target] <= study["k"] < rank:
                    print(f'    {qid} 中 {target} 的排名（原始、扩展、移除画像）'
                          f' {change["raw_ranks"][target]} → {change["full_ranks"][target]} → {rank}')
    if example:
        print(f'  固定扩展索引，扣除 {example["term"]} 对 {example["tool_id"]} 的得分贡献'
              f' {example["term_contribution"]:.6f} 后，该工具从第 {example["full_rank"]} 名降至第 {example["adjusted_rank"]} 名。')
    print()


def main():
    parser = argparse.ArgumentParser(description="复算教学数据、成对查询和可选的官方子集画像检验。")
    parser.add_argument("--official", action="store_true", help="使用已导入的 data/official，逐一检验各工具画像对检索结果的影响")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs", help="保存结果及成对数据集的目录")
    args = parser.parse_args()
    try:
        base = Dataset(ROOT / "data")
        if args.official:
            official = Dataset(ROOT / "data" / "official")
            validate_official_scope(official)
        pairs = export_pairs(base, ROOT / "data" / "contrast_pairs.json", args.output / "pairs")
        report = {"teaching": field_study(base), "paired": field_study(pairs)}
        if args.official:
            report["official"] = field_study(official)
            report["profile_sensitivity"] = profile_study(official)
            report["mode_case"] = mode_example(official)
        for name, title in [("teaching", "原创教学样例"), ("paired", "成对查询实验"), ("official", "官方 Tool-REX 子集")]:
            if name in report:
                print_study(title, report[name])
        if args.official:
            print_sensitivity(report["profile_sensitivity"], report["mode_case"])
        filename = "diagnostics-official.json" if args.official else "diagnostics.json"
        path = args.output / filename
        if path.is_symlink():
            raise ValueError("请为结果选择普通文件或新的输出目录。")
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"实验记录已写入 {path}")
    except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
        parser.exit(1, f"实验失败。{exc}\n")


if __name__ == "__main__":
    main()
