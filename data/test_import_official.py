"""Offline tests for official-source parsing and output integrity."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_official as importer


class ImportTests(unittest.TestCase):
    def test_normal_and_double_encoded_document(self):
        original = {"name": "x", "description": "original"}
        self.assertEqual(importer.decode_document(json.dumps(original)), original)
        self.assertEqual(importer.decode_document(json.dumps(json.dumps(original))), original)

    def test_malformed_json_is_not_repaired(self):
        with self.assertRaises(ValueError):
            importer.decode_document('{"tags": ["x",]}')

    def test_profile_is_preserved_not_generated(self):
        self.assertEqual(importer.normalize_profile({}), {})
        profile = {"function": "Exact source", "tags": ["first", "second"]}
        self.assertEqual(importer.normalize_profile(profile), profile)
        with self.assertRaises(ValueError):
            importer.normalize_profile("not an object")

    @staticmethod
    def records(kind, relative, cache, ledger):
        raw = {"name": "test", "description": "original only"}
        if kind == "queries":
            return [{"id": "appbench_query_0", "query": "find a tool", "instruction": "preserved but separate",
                     "labels": json.dumps([{"id": "appbench_tool_0", "relevance": 1, "doc": {"name": "must not become a feature"}}])}]
        if kind == "original":
            return [{"id": "appbench_tool_0", "documentation": json.dumps(raw)}]
        return [{"id": "appbench_tool_0", "documentation": json.dumps({**raw, "tool_profile": {"function": "source function"}})}]

    def test_build_separates_qrels_and_preserves_raw(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(importer, "fetch_parquet", side_effect=self.records), \
                patch.object(importer, "TASKS", {"appbench": ("customized", "appbench_tool_")}), \
                patch.object(importer, "EXPECTED_TOOL_COUNT", 1), patch.object(importer, "EXPECTED_QUERY_COUNT", 1):
            root = Path(temporary)
            manifest = importer.build(root / "output", root / "cache")
            tools = json.loads((root / "output/tools.json").read_text())
            queries = json.loads((root / "output/queries.json").read_text())
            self.assertEqual(queries[0]["labels"], [{"id": "appbench_tool_0", "relevance": 1}])
            self.assertEqual(json.loads(tools[0]["raw_text"])["description"], "original only")
            self.assertNotIn("tool_profile", tools[0]["raw_text"])
            self.assertIn("1 任务", manifest["label"])
            self.assertNotIn("full_candidate_corpus", manifest)
            self.assertEqual(manifest["pairing"]["positive_qrels_missing"], 0)


if __name__ == "__main__":
    unittest.main()
