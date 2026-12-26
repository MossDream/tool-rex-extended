"""Retrieval metrics with explicit judgment and duplicate-handling semantics.

Recall and Completeness treat positive qrels as relevant. NDCG uses graded
relevance, linear gain=relevance (trec_eval), and a log2(rank + 1) discount. Completeness
is 1 only when every relevant tool is in the top-k, not the fraction recovered.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

METRIC_KEYS = ("recall", "ndcg", "completeness")
METRIC_DEFINITIONS = {
    "recall": "召回率（Recall@K）衡量前 K 个结果对相关工具的覆盖程度。数值为检出的相关工具数占该查询全部已标注相关工具数的比例，取值 0～1；1 表示全部检出，0 表示均未检出。批量评估取查询等权平均。",
    "ndcg": "NDCG（归一化折损累积增益）衡量前 K 个结果中相关工具的排序质量。相关程度越高的工具越靠前，得分越高；与理想排序比较后归一化为 0～1，1 表示达到理想排序。界面显示小数，不是概率或置信度。NDCG@K = DCG@K / IDCG@K；线性增益为相关性等级，位置折扣为 log₂(rank + 1)，与上游 trec_eval 一致。DCG 为折损累积增益，IDCG 为理想排序下的 DCG。",
    "completeness": "完整覆盖率（Completeness@K）衡量单条查询的相关工具是否被完整覆盖。该查询全部已标注相关工具均进入前 K 个结果时为 1，否则为 0。批量评估取查询等权平均，表示完整覆盖查询的比例；例如 0.6 表示 60% 的查询被完整覆盖。对应上游 Comprehensiveness。",
}


PAIR_DEFINITIONS = {
    "pair_coverage": "每组包含两次查询。两次查询所需的工具都进入各自的前 K 名时，该组计为完整覆盖。成对查询完整覆盖率为完整覆盖的组数占总组数的比例。",
    "pair_order": "每组两次查询共用一个工具，另一个随需求变化。比较两个备选工具在全部候选中的得分。两次查询中所需工具的得分都更高时，该组计为排序正确。成对查询排序正确率为排序正确的组数占总组数的比例。",
}


def evaluate_ranking(ranked_ids: Iterable[str], qrels: Mapping[str, float], k: int) -> dict[str, float]:
    """Score one judged query. Duplicate predictions consume rank but no gain.

    No-positive-qrel queries have undefined recall and are rejected rather than
    silently included in a macro average. The dataset validator enforces this.
    """
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise ValueError("k must be a positive integer")
    if any(not math.isfinite(float(value)) or float(value) < 0 for value in qrels.values()):
        raise ValueError("relevance must be finite and non-negative")
    relevant = {key: float(value) for key, value in qrels.items() if float(value) > 0}
    if not relevant:
        raise ValueError("metrics require at least one positive relevance judgment")
    seen: set[str] = set()
    hits: set[str] = set()
    dcg = 0.0
    for rank, tool_id in enumerate(list(ranked_ids)[:k], 1):
        if tool_id in seen:
            continue
        seen.add(tool_id)
        if tool_id in relevant:
            hits.add(tool_id)
            dcg += relevant[tool_id] / math.log2(rank + 1)
    ideal = sorted(relevant.values(), reverse=True)[:k]
    idcg = sum(rel / math.log2(rank + 1) for rank, rel in enumerate(ideal, 1))
    return {
        "recall": len(hits) / len(relevant),
        "ndcg": dcg / idcg,
        "completeness": float(len(hits) == len(relevant)),
    }


def macro_average(rows: Iterable[Mapping[str, float]]) -> dict[str, float]:
    rows = list(rows)
    if not rows:
        raise ValueError("cannot average an empty evaluation")
    return {key: sum(row[key] for row in rows) / len(rows) for key in METRIC_KEYS}


def difference(after: Mapping[str, float], before: Mapping[str, float]) -> dict[str, float]:
    return {key: after[key] - before[key] for key in after}
