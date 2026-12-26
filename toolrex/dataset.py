"""Load and validate the portable, versioned local dataset format."""
from __future__ import annotations

import hashlib
from collections import Counter
import json
import math
from pathlib import Path


DATASET_FILES = ("manifest.json", "tools.json", "queries.json")


class Dataset:
    def __init__(self, directory: Path, *, files: dict[str, bytes] | None = None):
        self.directory = directory.resolve()
        # The bytes parsed and the bytes fingerprinted describe the same snapshot.
        if files is None:
            files = {name: (self.directory / name).read_bytes() for name in DATASET_FILES}
        self.manifest, self.tools, self.queries = (json.loads(files[name].decode("utf-8")) for name in DATASET_FILES)
        self._validate()
        self.tool_by_id = {tool["id"]: tool for tool in self.tools}
        self.query_by_id = {query["id"]: query for query in self.queries}
        self.field_by_key = {field["key"]: field for field in self.manifest["fields"]}
        digest = hashlib.sha256()
        for name in DATASET_FILES:
            digest.update(files[name])
        self.fingerprint = digest.hexdigest()

    def _validate(self):
        if not isinstance(self.manifest, dict) or not isinstance(self.manifest.get("fields"), list):
            raise ValueError("manifest.fields must be an array")
        fields = self.manifest["fields"]
        field_keys = [row["key"] for row in fields]
        if any(not isinstance(key, str) or not key for key in field_keys) or len(field_keys) != len(set(field_keys)):
            raise ValueError("field keys must be unique, nonempty strings")
        if not set(self.manifest.get("default_fields", field_keys)) <= set(field_keys):
            raise ValueError("default_fields contains an unknown field")
        if not isinstance(self.tools, list) or not self.tools:
            raise ValueError("tools must be a nonempty array")
        tool_ids = set()
        for tool in self.tools:
            if not isinstance(tool.get("id"), str) or not tool["id"] or tool["id"] in tool_ids:
                raise ValueError("tool IDs must be unique, nonempty strings")
            tool_ids.add(tool["id"])
            for key in ("name", "description"):
                if not isinstance(tool.get(key), str):
                    raise ValueError(f"tool.{key} must be a string")
            if "raw_text" in tool and not isinstance(tool["raw_text"], str):
                raise ValueError("tool.raw_text must be a string")
            if not isinstance(tool.get("profile", {}), dict):
                raise ValueError("tool.profile must be an object")
            if not set(tool.get("profile", {})) <= set(field_keys):
                raise ValueError("tool.profile contains an undeclared field")
        if not isinstance(self.queries, list) or not self.queries:
            raise ValueError("queries must be a nonempty array")
        query_ids = set()
        for query in self.queries:
            if not isinstance(query.get("id"), str) or not query["id"] or query["id"] in query_ids:
                raise ValueError("query IDs must be unique, nonempty strings")
            query_ids.add(query["id"])
            if not isinstance(query.get("text"), str) or not query["text"].strip():
                raise ValueError("query.text must be a nonempty string")
            labels = query.get("labels")
            if not isinstance(labels, list) or not labels:
                raise ValueError("query.labels must be a nonempty array")
            label_ids = set()
            for label in labels:
                if label.get("id") not in tool_ids:
                    raise ValueError(f"query {query['id']} references a missing tool")
                if label["id"] in label_ids:
                    raise ValueError("duplicate label ID")
                label_ids.add(label["id"])
                rel = label.get("relevance")
                if isinstance(rel, bool) or not isinstance(rel, (float, int)) or not math.isfinite(rel) or rel < 0 or rel > 30:
                    raise ValueError("relevance must be finite, numeric and between 0 and 30")
            if not any(label["relevance"] > 0 for label in labels):
                raise ValueError("every evaluation query requires positive judgments")

        if self.manifest.get("kind") == "contrast_pairs":
            self._validate_pairs()

    def _validate_pairs(self):
        groups = {}
        for row in self.queries:
            if not all(isinstance(row.get(key), str) and row[key] for key in ("pair", "target", "shared", "alternative")):
                raise ValueError("Missing paired-query metadata")
            expected = {row["shared"], row["target"]}
            if (len(expected) != 2 or row["alternative"] in expected or
                    {label["id"] for label in row["labels"] if label["relevance"] > 0} != expected):
                raise ValueError("Invalid relevance labels for paired query")
            groups.setdefault(row["pair"], []).append(row)
        for pair in groups.values():
            if (len(pair) != 2 or pair[0]["shared"] != pair[1]["shared"] or
                    pair[0]["target"] != pair[1]["alternative"] or pair[0]["alternative"] != pair[1]["target"]):
                raise ValueError("A pair needs one shared tool and two reciprocal alternatives")

    def summary(self) -> dict:
        return {
            **{key: value for key, value in self.manifest.items() if key not in {"fields", "default_fields"}},
            "tool_count": len(self.tools), "query_count": len(self.queries),
            "fingerprint": self.fingerprint,
        }

    def qrels(self, query_id: str) -> dict[str, float]:
        return {label["id"]: float(label["relevance"]) for label in self.query_by_id[query_id]["labels"]}


OFFICIAL_TASKS = ("appbench", "t-eval-step", "craft-tabmwp")
OFFICIAL_SCOPE_ERROR = "官方数据集范围不受支持，仅支持 262 个工具、36 条查询的固定教学子集"


class UnsupportedOfficialScope(ValueError):
    pass


def is_official_dataset(dataset):
    return str(dataset.manifest.get("kind", "")).startswith("official_") or str(dataset.manifest.get("id", "")).startswith("official-tool-rex")


def validate_official_scope(dataset):
    """Validate actual rows, not claimed manifest counts; never rewrite files."""
    if (len(dataset.tools) != 262 or len(dataset.queries) != 36
            or Counter(query.get("task") for query in dataset.queries) != Counter({task: 12 for task in OFFICIAL_TASKS})
            or dataset.manifest.get("tasks") != list(OFFICIAL_TASKS)
            or dataset.manifest.get("full_candidate_corpus") is True
            or dataset.manifest.get("kind") == "official_full_candidates"):
        raise UnsupportedOfficialScope(OFFICIAL_SCOPE_ERROR)

