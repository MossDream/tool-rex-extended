#!/usr/bin/env python3
"""Import a pinned, real Tool-REX/ToolRet classroom slice (optional pyarrow).

Only data is downloaded. Tool code, API calls, and model weights are never run.
The resulting local data/official cache is deliberately not redistributed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
# Keep the documented direct invocation (python data/import_official.py) working.
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
from toolrex.terminal import print_rows, print_summary

UPSTREAM_COMMIT = "7ac8eac8215efc4d743e0b0247a3b94577d02d28"
SOURCES = {
    "expanded": ("Lux1997/Tool-REX-Tools", "89a6d1eb463976a12febbbda0c4df6377d1bc067"),
    "original": ("mangopy/ToolRet-Tools", "e06c38c75612b6536bd959e08cdd345894aba6a7"),
    "queries": ("Lux1997/Tool-REX-Queries", "199fc50f6423ce24958a34e78a90ae5f9e80ccdf"),
}
TASKS = {
    "appbench": ("customized", "appbench_tool_"),
    "t-eval-step": ("web", "t_eval_step_tool_"),
    "craft-tabmwp": ("code", "craft_Tabmwp_tool_"),
}
FIELDS = [
    {"key": "function", "label": "功能说明", "description": "官方 tool_profile.function"},
    {"key": "tags", "label": "关键词", "description": "官方 tool_profile.tags"},
    {"key": "when_to_use", "label": "使用场景", "description": "官方 tool_profile.when_to_use；缺失时不补写"},
    {"key": "limitation", "label": "限制条件", "description": "官方 tool_profile.limitation；缺失时不补写"},
]


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def fetch_parquet(kind, relative, cache, ledger):
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError("Official import needs optional pyarrow: python -m pip install pyarrow. The demo itself has no third-party dependency.") from exc
    repo, revision = SOURCES[kind]
    url = f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{relative}"
    destination = cache / kind / revision / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        print_rows([("下载文件", f"{repo}/{relative}")])
        request = urllib.request.Request(url, headers={"User-Agent": "Tool-REX-Extended-classroom/1.0"})
        with urllib.request.urlopen(request, timeout=90) as response:
            payload = response.read(64 * 1024 * 1024 + 1)
        if len(payload) > 64 * 1024 * 1024:
            raise RuntimeError("Unexpectedly large source shard; refusing import")
        temporary = destination.with_suffix(".download")
        temporary.write_bytes(payload)
        temporary.replace(destination)
    payload = destination.read_bytes()
    ledger.append({"kind": kind, "dataset": repo, "revision": revision, "file": relative,
                   "url": url, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()})
    return pq.read_table(destination).to_pylist()


def normalize_profile(profile):
    if not isinstance(profile, dict):
        raise ValueError("tool_profile must be an object")
    # Retain exact source field names/content, including optional unknown fields.
    return profile


def decode_document(value):
    """Decode normal or double-encoded JSON without executing document content."""
    for _ in range(3):
        if isinstance(value, dict):
            return value
        if not isinstance(value, str):
            break
        value = json.loads(value)
    raise ValueError("Documentation does not decode to a JSON object")


def normalize_relevance(value):
    """Preserve graded judgments instead of silently truncating fractions."""
    if isinstance(value, bool):
        raise ValueError("relevance must be numeric, not boolean")
    grade = float(value)
    if not math.isfinite(grade) or grade < 0 or grade > 30:
        raise ValueError("relevance must be finite and between 0 and 30")
    return int(grade) if grade.is_integer() else grade


def build(output, cache, query_limit, selected_tasks, full_corpus=False):
    ledger, queries, categories, prefixes = [], [], {}, []
    for task in selected_tasks:
        category, prefix = TASKS[task]
        prefixes.append(prefix)
        categories[category] = True
        rows = fetch_parquet("queries", f"{task}/queries-00000-of-00001.parquet", cache, ledger)
        for row in rows[:query_limit] if query_limit else rows:
            labels = json.loads(row["labels"]) if isinstance(row["labels"], str) else row["labels"]
            queries.append({"id": row["id"], "text": row["query"], "instruction": row.get("instruction", ""),
                            "category": row.get("category", category), "task": task,
                            "labels": [{"id": str(label["id"]), "relevance": normalize_relevance(label["relevance"])} for label in labels]})

    if full_corpus:
        categories = {category: True for category in ("code", "web", "customized")}
    required_ids = {label["id"] for query in queries for label in query["labels"] if label["relevance"] > 0}
    tools, mismatches, profile_fields, raw_records, profile_errors = [], [], set(), [], []
    for category in sorted(categories):
        relative = f"{category}/tools-00000-of-00001.parquet"
        original = {row["id"]: row for row in fetch_parquet("original", relative, cache, ledger)}
        expanded = {row["id"]: row for row in fetch_parquet("expanded", relative, cache, ledger)}
        if set(original) != set(expanded):
            raise ValueError(f"Original/expanded IDs differ in {category}; refusing unpaired comparison")
        selected = sorted(tool_id for tool_id in original if full_corpus or any(tool_id.startswith(p) for p in prefixes) or tool_id in required_ids)
        for tool_id in selected:
            original_record, expanded_record = original[tool_id], expanded[tool_id]
            raw = decode_document(original_record["documentation"])
            try:
                enriched = decode_document(expanded_record["documentation"])
                profile = normalize_profile(enriched.pop("tool_profile", {}))
                if enriched != raw:
                    mismatches.append(tool_id)
            except (ValueError, TypeError) as exc:
                # Preserve this tool and its judgments, but do not invent/repair
                # a profile or silently remove a difficult candidate.
                profile = {}
                profile_errors.append({"id": tool_id, "error": str(exc)})
            profile_fields.update(profile)
            tools.append({"id": tool_id, "name": str(raw.get("name", tool_id)),
                          "description": str(raw.get("description", raw.get("functionality", ""))),
                          "category": category, "raw_text": original_record["documentation"],
                          "profile": profile})
            raw_records.append({"id": tool_id, "original": original_record, "expanded": expanded_record})
    available = {tool["id"] for tool in tools}
    missing = sorted(required_ids - available)
    if missing:
        raise ValueError(f"Missing positive qrels: {missing}; no output written")
    if not queries or not tools:
        raise ValueError("Import produced empty data")
    candidate_label = "全量候选库" if full_corpus else "受限候选库"
    declared_keys = {field["key"] for field in FIELDS}
    manifest_fields = FIELDS + [{"key": key, "label": key, "description": f"官方 tool_profile.{key}（额外来源字段，原样保留）"} for key in sorted(profile_fields - declared_keys)]
    manifest = {
        "id": "official-tool-rex-classroom-slice", "label": f"官方 Tool-REX · {len(selected_tasks)} 任务查询子集 · {candidate_label}", "kind": "official_subset",
        "source": "https://github.com/EIT-NLP/Tool-REX", "upstream_commit": UPSTREAM_COMMIT,
        "provenance": f"固定版本官方 ToolRet 原文档 + Tool-REX 画像和查询；按工具 ID 配对，保留原始 qrels。{len(selected_tasks)} 个任务的查询子集、{candidate_label}；使用独立 BM25 配置，不能与论文全量结果直接比较。",
        "fields": manifest_fields, "default_fields": [field["key"] for field in FIELDS],
        "source_profile_fields": sorted(profile_fields), "tasks": selected_tasks,
        "profile_parse_errors": profile_errors,
        "profile_error_policy": "Retain original tool with empty profile; never drop its qrels or invent replacement text",
        "query_selection": f"Each task's first {query_limit} source-order queries" if query_limit else "All queries in selected tasks",
        "candidate_selection": "Full paired 44,453-tool corpus; same candidate IDs across methods" if full_corpus else "Every tool from selected tasks, plus all positive qrels if needed; same candidate IDs across methods",
        "full_candidate_corpus": full_corpus,
        "query_count": len(queries), "tool_count": len(tools),
        "pairing": {"key": "id", "positive_qrels_missing": 0, "original_vs_expanded_without_profile_differences": mismatches,
                    "raw_baseline": "Actual mangopy/ToolRet-Tools documentation, not a reconstructed short description"},
        "license": "No explicit dataset license found in the pinned dataset cards. Download locally; do not apply the code's Apache-2.0 license to this data or redistribute without checking source terms.",
        "paper_results_reproduced": False, "sources": ledger,
    }
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "tools.json", tools)
    write_json(output / "queries.json", queries)
    write_json(output / "manifest.json", manifest)
    write_json(output / "source_records.json", raw_records)
    print_summary("Tool-REX 官方数据导入完成", [
        ("工具数量", len(tools)),
        ("查询数量", len(queries)),
        ("候选范围", candidate_label),
        ("输出目录", output),
        ("正相关标注", "全部保留"),
        ("源文档差异", f"{len(mismatches)} 个工具（不含扩展字段）"),
        ("扩展字段解析异常", f"{len(profile_errors)} 个工具（保留原始文档，扩展字段留空）"),
    ])
    return manifest


def main():
    parser = argparse.ArgumentParser(
        description="导入固定版本的官方 Tool-REX / ToolRet 数据，需要可选依赖 pyarrow。仅下载数据，不执行工具或下载模型。",
        add_help=False,
    )
    options = parser.add_argument_group("选项")
    options.add_argument("-h", "--help", action="help", help="显示帮助信息并退出")
    options.add_argument("--output", type=Path, default=ROOT / "official", help="导入结果目录，默认为 data/official")
    options.add_argument("--cache", type=Path, default=ROOT / ".source_cache", help="源数据缓存目录，默认为 data/.source_cache")
    options.add_argument("--queries-per-task", type=int, default=12, help="每个任务导入的查询数，默认为 12；0 表示全部查询")
    options.add_argument("--tasks", nargs="+", choices=TASKS, default=list(TASKS), help="选择查询任务，默认使用所列全部任务")
    options.add_argument("--full-corpus", action="store_true", help="保留全量配对工具，查询任务范围保持不变")
    args = parser.parse_args()
    if args.queries_per_task < 0:
        parser.error("--queries-per-task 不能小于 0")
    try:
        build(args.output, args.cache, args.queries_per_task, args.tasks, args.full_corpus)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"官方数据导入失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
