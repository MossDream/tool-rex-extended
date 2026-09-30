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
    "recall": "Recall@K = Top-K 中命中的相关工具数 / 全部相关工具数；逐查询计算后取宏平均。",
    "ndcg": "NDCG@K = DCG@K / IDCG@K；gain = relevance（与上游 trec_eval 一致），discount = log₂(rank + 1)。",
    "completeness": "Completeness@K = 1 当且仅当全部相关工具都出现在 Top-K，否则为 0；宏平均表示完全覆盖的查询比例。对应上游 Comprehensiveness。",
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
    return {key: after[key] - before[key] for key in METRIC_KEYS}
