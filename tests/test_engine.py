import copy
import json
import tempfile
import unittest
from pathlib import Path

from toolrex.dataset import Dataset
from toolrex.engine import Engine

ROOT = Path(__file__).resolve().parents[1]


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = Dataset(ROOT / "data")
        cls.engine = Engine(cls.dataset)

    def test_fixture_shape_and_fingerprint(self):
        self.assertEqual(len(self.dataset.tools), 48)
        self.assertEqual(len(self.dataset.queries), 24)
        self.assertEqual(len(self.dataset.fingerprint), 64)
        self.assertEqual(self.dataset.manifest["kind"], "educational")

    def test_reference_tool_names_match_positive_qrels(self):
        for query in self.engine.queries():
            with self.subTest(query=query["id"]):
                expected_ids = [tool_id for tool_id, relevance in self.dataset.qrels(query["id"]).items()
                                if relevance > 0]
                self.assertEqual(query["relevant_ids"], expected_ids)
                self.assertEqual([tool["id"] for tool in query["relevant_tools"]], expected_ids)
                for tool in query["relevant_tools"]:
                    self.assertEqual(set(tool), {"id", "name", "description"})
                    self.assertEqual(tool, {key: self.dataset.tool_by_id[tool["id"]][key] for key in tool})

    def test_reference_tools_exclude_zero_relevance_labels(self):
        dataset = copy.deepcopy(self.dataset)
        query = dataset.queries[0]
        tool_id = next(tool["id"] for tool in dataset.tools
                       if tool["id"] not in {label["id"] for label in query["labels"]})
        query["labels"].append({"id": tool_id, "relevance": 0})
        row = Engine(dataset).queries()[0]
        self.assertNotIn(tool_id, row["relevant_ids"])
        self.assertNotIn(tool_id, [tool["id"] for tool in row["relevant_tools"]])

    def test_reference_display_rows_cannot_change_retrieval_inputs(self):
        dataset = copy.deepcopy(self.dataset)
        engine = Engine(dataset)
        original_tools, original_queries = copy.deepcopy(dataset.tools), copy.deepcopy(dataset.queries)
        before = engine.search(query=dataset.queries[0]["text"])
        row = engine.queries()[0]
        row["relevant_tools"][0]["name"] = "altered reference name"
        row["relevant_tools"][0]["description"] = "altered reference description"
        row["relevant_ids"].clear()
        after = engine.search(query=dataset.queries[0]["text"])
        self.assertEqual(dataset.tools, original_tools)
        self.assertEqual(dataset.queries, original_queries)
        self.assertEqual(before["raw"], after["raw"])
        self.assertEqual(before["expanded"], after["expanded"])

    def test_rank_positions_are_actual_full_rankings(self):
        result = self.engine.search(query="cheap plane journey", k=3, fields=["when_to_use"])
        full_raw = {r["id"]: r["rank"] for r in self.engine.index(()).search("cheap plane journey", 48)}
        full_expanded = {r["id"]: r["rank"] for r in self.engine.index(("when_to_use",)).search("cheap plane journey", 48)}
        for tool_id, positions in result["rank_positions"].items():
            self.assertEqual(positions, {"raw": full_raw[tool_id], "expanded": full_expanded[tool_id]})

    def test_evidence_only_reports_actual_selected_term_overlap(self):
        result = self.engine.search(query="cheap plane journey", k=3, fields=["when_to_use"])
        hit = next(r for r in result["expanded"]["results"] if r["id"] == "flight_search")
        self.assertIn("cheap", hit["evidence"]["fields"]["when_to_use"])
        self.assertNotIn("cheap", hit["evidence"]["raw"])
        self.assertEqual(set(hit["evidence"]["fields"]), {"when_to_use"})

    def test_empty_fields_reproduce_raw_exactly(self):
        result = self.engine.search(query=self.dataset.queries[0]["text"], fields=[])
        self.assertEqual(result["raw"], result["expanded"])
        self.assertTrue(result["judgment"]["available"])
        self.assertTrue(all(change == 0 for change in result["rank_changes"].values()))

    def test_custom_queries_never_get_fabricated_metrics(self):
        result = self.engine.search(query="custom unseen wording", query_id="q01")
        self.assertIsNone(result["raw"]["metrics"])
        self.assertIsNone(result["expanded"]["metrics"])
        self.assertFalse(result["judgment"]["available"])
        self.assertTrue(all(row["relevant"] is None for row in result["raw"]["results"]))

    def test_unknown_id_does_not_reuse_qrels(self):
        result = self.engine.search(query=self.dataset.queries[0]["text"], query_id="does-not-exist")
        self.assertFalse(result["judgment"]["available"])

    def test_expansion_is_real_retrieval(self):
        tool = self.dataset.tool_by_id["flight_search"]
        self.assertIn("cheap", tool["profile"]["when_to_use"])
        raw = self.engine.index(()).search("cheap", 48)
        expanded = self.engine.index(("when_to_use",)).search("cheap", 48)
        self.assertTrue(all(row["score"] == 0 for row in raw))
        self.assertEqual(expanded[0]["id"], "flight_search")
        self.assertGreater(expanded[0]["score"], 0)

    def test_ablations_and_aggregate_are_computed(self):
        result = self.engine.evaluate(k=3, fields=["function", "tags"])
        self.assertEqual(result["query_count"], 24)
        self.assertEqual(len(result["ablations"]), 4)
        for key in ("recall", "ndcg", "completeness"):
            self.assertAlmostEqual(result["raw"][key], sum(row["raw"][key] for row in result["per_query"]) / 24)
            self.assertAlmostEqual(result["delta"][key], result["expanded"][key] - result["raw"][key])
        self.assertEqual(result["ablations"][2]["fields"], ["tags"])

    def test_batch_empty_fields_equal(self):
        result = self.engine.evaluate(fields=[])
        self.assertEqual(result["raw"], result["expanded"])
        self.assertEqual(result["delta"]["recall"], 0)

    def test_no_ablation_flag(self):
        self.assertEqual(self.engine.evaluate(ablation=False)["ablations"], [])

    def test_field_order_is_canonical(self):
        self.assertEqual(self.engine.validate_fields(["tags", "function", "tags"]), ("function", "tags"))

    def test_invalid_inputs(self):
        for kwargs in ({"query": ""}, {"query": "!?"}, {"query": "a", "fields": ["fake"]}, {"query": "a", "fields": "function"}, {"query": "a", "k": True}, {"query": "a", "k": 101}, {"query": "a", "query_id": []}, {"query": "a" * 20001}):
            with self.assertRaises(ValueError):
                self.engine.search(**kwargs)

    def test_no_match_warns(self):
        result = self.engine.search(query="zzzxxyyqqq")
        self.assertTrue(any("零分" in warning for warning in result["warnings"]))

    def test_tool_search_and_detail_content(self):
        rows = self.engine.tools("AIR")
        self.assertTrue(rows)
        self.assertEqual(self.engine.tools("zzzxxyy"), [])
        self.assertTrue(all("profile" in row for row in rows))


class DatasetValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)
        for name in ("tools.json", "queries.json", "manifest.json"):
            (self.path / name).write_bytes((ROOT / "data" / name).read_bytes())

    def tearDown(self):
        self.temp.cleanup()

    def change(self, filename, edit):
        path = self.path / filename
        value = json.loads(path.read_text(encoding="utf-8"))
        edit(value)
        path.write_text(json.dumps(value), encoding="utf-8")

    def test_missing_gold_tool_is_rejected(self):
        self.change("queries.json", lambda rows: rows[0]["labels"].append({"id": "missing", "relevance": 1}))
        with self.assertRaisesRegex(ValueError, "missing tool"):
            Dataset(self.path)

    def test_duplicate_tool_is_rejected(self):
        self.change("tools.json", lambda rows: rows.append(copy.deepcopy(rows[0])))
        with self.assertRaisesRegex(ValueError, "unique"):
            Dataset(self.path)

    def test_missing_positive_labels_is_rejected(self):
        self.change("queries.json", lambda rows: rows[0].update(labels=[{"id": "flight_search", "relevance": 0}]))
        with self.assertRaisesRegex(ValueError, "positive"):
            Dataset(self.path)

    def test_undeclared_field_is_rejected(self):
        self.change("tools.json", lambda rows: rows[0]["profile"].update(unexpected="x"))
        with self.assertRaisesRegex(ValueError, "undeclared"):
            Dataset(self.path)

    def test_nan_judgment_is_rejected(self):
        self.change("queries.json", lambda rows: rows[0]["labels"][0].update(relevance=float("nan")))
        with self.assertRaisesRegex(ValueError, "finite"):
            Dataset(self.path)


if __name__ == "__main__":
    unittest.main()
