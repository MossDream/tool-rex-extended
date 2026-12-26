"""Application service: indices, judged comparisons and batch ablations."""
from __future__ import annotations

from functools import lru_cache
from time import perf_counter

from .dataset import Dataset
from .diagnostics import pair_rates, pair_summary, score_index
from .metrics import METRIC_DEFINITIONS, PAIR_DEFINITIONS, difference, evaluate_ranking, macro_average
from .retrieval import BM25Index, document_text, flatten, tokenize


class Engine:
    def __init__(self, dataset: Dataset):
        self.dataset = dataset
        self.is_paired = dataset.manifest.get("kind") == "contrast_pairs"
        self.metric_definitions = {**METRIC_DEFINITIONS, **(PAIR_DEFINITIONS if self.is_paired else {})}

    def meta(self):
        return {
            "name": "Tool-REX Lab", "description": "工具文档扩展检索实验平台",
            "dataset": self.dataset.summary(),
            "fields": self.dataset.manifest["fields"],
            "default_fields": self.dataset.manifest.get("default_fields", list(self.dataset.field_by_key)),
            "metrics": self.metric_definitions, "k_values": [1, 3, 5, 10, 20],
            "retriever": {"name": "BM25", "k1": 1.5, "b": 0.75, "implementation": "independent standard-library baseline"},
        }

    def validate_fields(self, fields):
        if fields is None:
            fields = self.dataset.manifest.get("default_fields", list(self.dataset.field_by_key))
        if not isinstance(fields, list) or any(not isinstance(field, str) for field in fields):
            raise ValueError("fields 必须是字段名称数组")
        unknown = set(fields) - set(self.dataset.field_by_key)
        if unknown:
            raise ValueError("未知扩展字段：" + ", ".join(sorted(unknown)))
        return tuple(field for field in self.dataset.field_by_key if field in fields)

    @staticmethod
    def validate_k(k):
        if isinstance(k, bool) or not isinstance(k, int) or not 1 <= k <= 100:
            raise ValueError("k 必须是 1–100 的整数")
        return k

    @lru_cache(maxsize=128)
    def index(self, fields: tuple[str, ...]):
        return BM25Index({tool["id"]: document_text(tool, fields) for tool in self.dataset.tools})

    def queries(self):
        rows = []
        for query in self.dataset.queries:
            relevant_ids = [label["id"] for label in query["labels"] if label["relevance"] > 0]
            # Display-only reference answers. Keep source descriptions so the
            # browser can validate its existing Chinese name translations.
            relevant_tools = [{key: self.dataset.tool_by_id[tool_id][key]
                               for key in ("id", "name", "description")}
                              for tool_id in relevant_ids]
            rows.append({"id": query["id"], "text": query["text"],
                         "relevant_ids": relevant_ids, "relevant_tools": relevant_tools})
        return rows

    def tools(self, query=""):
        needle = query.casefold().strip()
        return [tool for tool in self.dataset.tools if not needle or needle in (tool["id"] + " " + tool["name"] + " " + tool["description"] + " " + tool.get("category", "")).casefold()]

    def _rank(self, query, fields, k, qrels=None):
        result = []
        for row in self.index(fields).search(query, k):
            tool = self.dataset.tool_by_id[row["id"]]
            query_terms = set(tokenize(query))
            evidence = {"raw": sorted(query_terms & set(tokenize(document_text(tool)))), "fields": {field: sorted(query_terms & set(tokenize(flatten(tool.get("profile", {}).get(field, ""))))) for field in fields}}
            result.append({**row, "name": tool["name"], "description": tool["description"], "category": tool.get("category", ""), "relevant": None if qrels is None else qrels.get(row["id"], 0) > 0, "evidence": evidence})
        metrics = None if qrels is None else evaluate_ranking([row["id"] for row in result], qrels, k)
        return {"results": result, "metrics": metrics}

    def search(self, *, query, query_id=None, k=5, fields=None):
        started = perf_counter()
        if not isinstance(query, str) or not query.strip():
            raise ValueError("请输入查询内容")
        query = query.strip()
        if len(query) > 20_000:
            raise ValueError("查询不能超过 20,000 个字符")
        if not tokenize(query):
            raise ValueError("查询须包含可检索的文字或数字")
        k, fields = self.validate_k(k), self.validate_fields(fields)
        if query_id is not None and not isinstance(query_id, str):
            raise ValueError("query_id 必须是字符串")
        # Judgments are valid only for an exact dataset query. Never reuse gold
        # labels after the user edits its wording or for an arbitrary new query.
        known = self.dataset.query_by_id.get(query_id)
        if known is None and query_id is None:
            known = next((row for row in self.dataset.queries if row["text"].strip() == query), None)
        judged = known is not None and known["text"].strip() == query
        qrels = self.dataset.qrels(known["id"]) if judged else None
        raw = self._rank(query, (), k, qrels)
        expanded = self._rank(query, fields, k, qrels)
        raw_all = {row["id"]: row["rank"] for row in self.index(()).search(query, len(self.dataset.tools))}
        expanded_all = {row["id"]: row["rank"] for row in self.index(fields).search(query, len(self.dataset.tools))}
        rank_changes = {row["id"]: raw_all[row["id"]] - row["rank"] for row in expanded["results"]}
        visible_ids = {row["id"] for side in (raw, expanded) for row in side["results"]}
        rank_positions = {tool_id: {"raw": raw_all[tool_id], "expanded": expanded_all[tool_id]} for tool_id in sorted(visible_ids)}
        warnings = []
        if not judged:
            warnings.append("未标注查询不计算评估指标。")
        if len(self.dataset.tools) < k:
            warnings.append(f"候选工具共 {len(self.dataset.tools)} 个，返回全部工具；指标仍按请求的 K 计算。")
        if not any(row["score"] > 0 for row in expanded["results"]):
            warnings.append("无词项匹配；零分结果按工具 ID 排列，不表示语义相关。")
        if not fields:
            warnings.append("未选择扩展字段：两侧使用相同原始文档，结果应完全一致。")
        return {
            "query": query, "query_id": known["id"] if judged else None,
            "k": k, "fields": list(fields), "raw": raw, "expanded": expanded,
            "rank_changes": rank_changes, "rank_positions": rank_positions,
            "judgment": {"available": judged, "source": "dataset qrels" if judged else "unjudged custom query", "relevant_ids": [tool_id for tool_id, relevance in (qrels or {}).items() if relevance > 0]},
            "timing_ms": round((perf_counter() - started) * 1000, 2), "warnings": warnings,
            "dataset": self.dataset.summary(),
        }

    def _batch(self, fields, k):
        index = self.index(fields)
        if self.is_paired:
            # Only the pair-order measure needs scores outside the top k.
            details = score_index(self.dataset, index, k)
            rows = [details[q["id"]]["metrics"] for q in self.dataset.queries]
            summary = pair_summary(self.dataset, details)
            rates = pair_rates(summary, len(rows) // 2)
            return {**macro_average(rows), **rates}, rows, summary
        rows = []
        for query in self.dataset.queries:
            ranked = index.search(query["text"], k)
            rows.append(evaluate_ranking([row["id"] for row in ranked], self.dataset.qrels(query["id"]), k))
        return macro_average(rows), rows, None

    def evaluate(self, *, k=5, fields=None, ablation=True):
        started = perf_counter()
        k, fields = self.validate_k(k), self.validate_fields(fields)
        if not isinstance(ablation, bool):
            raise ValueError("ablation 必须是布尔值")
        # The raw and selected conditions also appear in the ablation chart.
        @lru_cache(maxsize=None)
        def batch(subset):
            return self._batch(subset, k)

        raw, raw_rows, raw_pairs = batch(())
        expanded, expanded_rows, expanded_pairs = batch(fields)
        rows = []
        for query, raw_score, expanded_score in zip(self.dataset.queries, raw_rows, expanded_rows):
            rows.append({
                "id": query["id"], "text": query["text"],
                "relevant_ids": [key for key, rel in self.dataset.qrels(query["id"]).items() if rel > 0],
                "raw": raw_score, "expanded": expanded_score,
                "delta": difference(expanded_score, raw_score),
            })
        ablations = []
        if ablation:
            variants = [("原始文档", ())]
            if fields:
                variants.append(("当前配置", fields))
                for excluded in fields:
                    subset = tuple(field for field in fields if field != excluded)
                    variants.append(("移除 " + self.dataset.field_by_key[excluded].get("label", excluded), subset))
            for label, subset in variants:
                metrics, _, _ = batch(subset)
                ablations.append({"label": label, "fields": list(subset), "metrics": metrics, "delta": difference(metrics, raw), "delta_from_selected": difference(metrics, expanded)})
        pair_results = {}
        if self.is_paired:
            pair_results["pair_diagnostics"] = {
                "pairs": len(self.dataset.queries) // 2,
                "raw": raw_pairs,
                "expanded": expanded_pairs,
            }
        return {
            **pair_results,
            "k": k, "fields": list(fields), "query_count": len(self.dataset.queries), "tool_count": len(self.dataset.tools),
            "raw": raw, "expanded": expanded, "delta": difference(expanded, raw),
            "per_query": rows, "ablations": ablations,
            "timing_ms": round((perf_counter() - started) * 1000, 2),
            "dataset": self.dataset.summary(),
            "metric_definitions": self.metric_definitions,
            "protocol": "same candidate corpus and tokenizer; independent BM25 indices; macro query average; leave-one-field-out ablations; no training",
        }
