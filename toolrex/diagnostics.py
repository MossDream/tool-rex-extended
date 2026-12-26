"""Controlled query pairs and one-profile-at-a-time BM25 sensitivity checks."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from .dataset import Dataset
from .metrics import evaluate_ranking, macro_average
from .retrieval import BM25Index, document_text, flatten, tokenize


def paired_queries(base: Dataset, spec: dict) -> list[dict]:
    """Use each teaching tool in a single triple. Only the query suffix varies."""
    rows, members, ids, texts = [], [], set(), set()
    for pair in spec["pairs"]:
        shared, a, b = pair["shared"], pair["a"][0], pair["b"][0]
        group = {shared, a, b}
        if len(group) != 3 or not group <= base.tool_by_id.keys():
            raise ValueError("Each pair needs three distinct tools in the teaching collection")
        if len({base.tool_by_id[tool]["category"] for tool in group}) != 1:
            raise ValueError("Tools within a pair must belong to one category")
        members.extend(group)
        for side, foil in (("a", b), ("b", a)):
            target, ending = pair[side]
            qid = pair["id"] + side
            text = f'{pair["stem"]} {ending}'
            if not pair["id"].strip() or qid in ids or text in texts or not pair["stem"].strip() or not ending.strip():
                raise ValueError("Pair IDs and query texts must be distinct and nonempty")
            ids.add(qid)
            texts.add(text)
            rows.append({
                "id": qid, "text": text, "pair": pair["id"], "shared": shared,
                "target": target, "alternative": foil,
                "labels": [{"id": tool, "relevance": 1} for tool in (shared, target)],
            })
    if Counter(members) != Counter(base.tool_by_id.keys()):
        raise ValueError("Triples must cover every teaching tool exactly once")
    return rows


def pair_files(base: Dataset, source: Path) -> dict[str, bytes]:
    """Use the same named byte streams for the web snapshot and the CLI export."""
    spec_bytes = source.read_bytes()
    spec = json.loads(spec_bytes.decode("utf-8"))
    queries = paired_queries(base, spec)
    manifest = {
        "id": "toolrex-contrast-pairs-v1", "kind": "contrast_pairs",
        "label": "成对查询实验", "version": spec["version"], "language": "en",
        "source": spec["source"], "provenance": spec["design"],
        "annotation_rule": spec["annotation_rule"],
        "base_fingerprint": base.fingerprint,
        "spec_sha256": hashlib.sha256(spec_bytes).hexdigest(),
        "fields": base.manifest["fields"], "default_fields": base.manifest["default_fields"],
    }
    files = {"tools.json": (base.directory / "tools.json").read_bytes()}
    for name, obj in (("queries.json", queries), ("manifest.json", manifest)):
        files[name] = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    return files


def export_pairs(base: Dataset, source: Path, directory: Path) -> Dataset:
    """Materialize the same dataset for evaluate.py."""
    files = pair_files(base, source)
    directory.mkdir(parents=True, exist_ok=True)
    # A mistyped export path must never replace the source or another dataset.
    for name, content in files.items():
        path = directory / name
        if path.is_symlink() or (path.exists() and path.read_bytes() != content):
            raise ValueError(f"Choose a fresh export directory. Existing file differs: {path}")
    for name, content in files.items():
        path = directory / name
        if not path.exists():
            path.write_bytes(content)
    return Dataset(directory)


def corpus(dataset: Dataset, fields: tuple[str, ...]) -> dict[str, str]:
    return {t["id"]: document_text(t, fields) for t in dataset.tools}


def score(dataset: Dataset, documents: dict[str, str], k: int) -> dict:
    """Keep full ranks for diagnostics, but truncate all retrieval metrics at k."""
    return score_index(dataset, BM25Index(documents), k)


def score_index(dataset: Dataset, index: BM25Index, k: int) -> dict:
    rows = {}
    for query in dataset.queries:
        qid = query["id"]
        ranking = index.search(query["text"], len(dataset.tools))
        by_id = {item["id"]: item for item in ranking}
        labels = dataset.qrels(qid)
        rows[qid] = {
            "metrics": evaluate_ranking([item["id"] for item in ranking], labels, k),
            "ranks": {tid: by_id[tid]["rank"] for tid, rel in labels.items() if rel > 0},
        }
        if dataset.manifest.get("kind") == "contrast_pairs":
            target = by_id[query["target"]]
            other = by_id[query["alternative"]]
            rows[qid].update({
                "alternative_rank": other["rank"], "target_score": target["score"],
                "alternative_score": other["score"],
                "preferred": target["score"] > other["score"],
            })
    return rows


def average(rows: dict) -> dict:
    return macro_average(row["metrics"] for row in rows.values())


def condition(dataset: Dataset, fields: tuple[str, ...], k: int) -> dict:
    rows = score(dataset, corpus(dataset, fields), k)
    result = {
        "fields": list(fields), "macro": average(rows),
        "complete_queries": sum(int(r["metrics"]["completeness"]) for r in rows.values()),
        "queries": rows,
    }
    if dataset.manifest.get("kind") == "contrast_pairs":
        summary = pair_summary(dataset, rows)
        result.update(summary)
        result["macro"].update(pair_rates(summary, len(dataset.queries) // 2))
    return result


def pair_summary(dataset: Dataset, rows: dict) -> dict:
    groups = {}
    for query in dataset.queries:
        groups.setdefault(query["pair"], []).append(rows[query["id"]])
    if any(len(pair) != 2 for pair in groups.values()):
        raise ValueError("Expected two queries per pair")
    covered = [pid for pid, pair in groups.items() if all(r["metrics"]["completeness"] for r in pair)]
    preferred = [pid for pid, pair in groups.items() if all(r["preferred"] for r in pair)]
    return {
        "both_complete": covered, "both_preferred": preferred,
        "ties": [qid for qid, r in rows.items() if r["target_score"] == r["alternative_score"]],
    }


def pair_rates(summary: dict, pairs: int) -> dict[str, float]:
    """Each group has one vote, irrespective of its individual query scores."""
    return {
        "pair_coverage": len(summary["both_complete"]) / pairs,
        "pair_order": len(summary["both_preferred"]) / pairs,
    }


def field_study(dataset: Dataset, k: int = 5) -> dict:
    fields = tuple(dataset.manifest["default_fields"])
    variants = {"raw": (), "full": fields}
    for field in fields:
        variants[f"without_{field}"] = tuple(key for key in fields if key != field)
    result = {
        "dataset_id": dataset.manifest["id"], "fingerprint": dataset.fingerprint,
        "tools": len(dataset.tools), "queries": len(dataset.queries), "k": k,
        "conditions": {name: condition(dataset, active, k) for name, active in variants.items()},
    }
    if dataset.manifest.get("kind") == "contrast_pairs":
        result["pairs"] = len(dataset.queries) // 2
    return result


def profile_study(dataset: Dataset, k: int = 5) -> dict:
    """Restore one document at a time and rebuild the index from a fresh mapping."""
    fields = tuple(dataset.manifest["default_fields"])
    raw, full = corpus(dataset, ()), corpus(dataset, fields)
    baseline = score(dataset, raw, k)
    reference = score(dataset, full, k)
    raw_mean, full_mean = average(baseline), average(reference)
    scans, empty = {}, []
    for tool in dataset.tools:
        tid = tool["id"]
        if not any(flatten(tool.get("profile", {}).get(key)).strip() for key in fields):
            empty.append(tid)
            continue
        masked = score(dataset, {**full, tid: raw[tid]}, k)
        changes = {}
        for qid, row in masked.items():
            if row["metrics"] != reference[qid]["metrics"]:
                changes[qid] = {
                    "raw_ranks": baseline[qid]["ranks"], "full_ranks": reference[qid]["ranks"],
                    "masked_ranks": row["ranks"], "masked_metrics": row["metrics"],
                }
        scans[tid] = {"macro": average(masked), "changes": changes}
    counts = {}
    for metric, value in full_mean.items():
        values = [item["macro"][metric] for item in scans.values()]
        same = sum(math.isclose(x, value, rel_tol=0, abs_tol=1e-12) for x in values)
        up = sum(x > value + 1e-12 for x in values)
        below = [tid for tid, item in scans.items() if item["macro"][metric] < raw_mean[metric] - 1e-12]
        counts[metric] = {
            "higher_than_full": up, "same_as_full": same, "lower_than_full": len(values) - same - up,
            "below_raw_count": len(below),
        }
        if metric == "recall":
            counts[metric]["below_raw"] = below
    return {"k": k, "raw": raw_mean, "full": full_mean, "empty": empty, "counts": counts, "masks": scans}


def term_check(dataset: Dataset, query_id: str, tool_id: str, term: str) -> dict:
    """Remove just one BM25 summand for one candidate, keeping the index fixed."""
    query = dataset.query_by_id[query_id]["text"]
    if tokenize(term) != [term] or term not in tokenize(query):
        raise ValueError("Term must be one normalized token in the query")
    raw = corpus(dataset, ())
    full = corpus(dataset, tuple(dataset.manifest["default_fields"]))
    index = BM25Index(full)
    ranked = index.search(query, len(full))
    original = {r["id"]: r["score"] for r in ranked}
    contribution = next(r["score"] for r in index.search(term, len(full)) if r["id"] == tool_id)
    adjusted = {**original, tool_id: original[tool_id] - contribution}
    order = sorted(adjusted, key=lambda tid: (-adjusted[tid], tid))
    return {
        "query_id": query_id, "tool_id": tool_id, "term": term,
        "raw_tf": tokenize(raw[tool_id]).count(term), "full_tf": tokenize(full[tool_id]).count(term),
        "df": len(index.postings.get(term, [])), "full_score": original[tool_id],
        "term_contribution": contribution, "adjusted_score": adjusted[tool_id],
        "full_rank": list(original).index(tool_id) + 1, "adjusted_rank": order.index(tool_id) + 1,
        "top_raw": BM25Index(raw).search(query, 1)[0]["id"], "top_full": ranked[0]["id"],
    }


def mode_example(dataset: Dataset) -> dict | None:
    """Check that the known mode/addition discrepancy is present before explaining it."""
    qid, tid = "craft_Tabmwp_query_10", "craft_Tabmwp_tool_10"
    tool = dataset.tool_by_id.get(tid)
    if not tool or qid not in dataset.query_by_id:
        return None
    if ("most_common(1)" not in document_text(tool) or
            "sum of two numbers" not in flatten(tool.get("profile", {}).get("function")).lower() or
            "numbers" not in tokenize(dataset.query_by_id[qid]["text"]) or dataset.qrels(qid).get(tid, 0) <= 0):
        return None
    return term_check(dataset, qid, tid, "numbers")
