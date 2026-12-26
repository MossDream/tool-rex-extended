"""Offline regression tests for the paired queries and BM25 diagnostics."""
import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from toolrex.dataset import Dataset
from toolrex.diagnostics import export_pairs, field_study, paired_queries, profile_study, term_check
from toolrex.engine import Engine
from toolrex.server import DatasetRegistry, DatasetSelectionError


ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "data" / "contrast_pairs.json"


class PairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = Dataset(ROOT / "data")
        cls.spec = json.loads(SPEC.read_text(encoding="utf-8"))
        cls.pairs = export_pairs(cls.base, SPEC, Path(tmp.name) / "pairs")
        cls.study = field_study(cls.pairs)

    def test_triples_partition_tools_and_swap_one_label(self):
        self.assertEqual((self.study["pairs"], self.study["queries"]), (16, 32))
        members = []
        for pair in self.spec["pairs"]:
            a, b = [self.pairs.query_by_id[pair["id"] + side] for side in "ab"]
            members.extend([a["shared"], a["target"], b["target"]])
            for row, other in ((a, b), (b, a)):
                self.assertEqual(row["shared"], pair["shared"])
                self.assertEqual(row["alternative"], other["target"])
                self.assertEqual(self.pairs.qrels(row["id"]), {pair["shared"]: 1, row["target"]: 1})
        self.assertCountEqual(members, self.base.tool_by_id)

    def test_reject_invalid_pairs(self):
        first, second = self.spec["pairs"][:2]
        for change in ({"shared": "unknown"}, {"shared": first["a"][0]}, {"shared": "geo_forward"},
                       {"shared": second["shared"]}, {"id": second["id"]}, {"stem": " "},
                       {"a": [first["a"][0], first["b"][1]]}):
            spec = copy.deepcopy(self.spec)
            spec["pairs"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                paired_queries(self.base, spec)

    def test_export_preserves_corpus_and_reuses_identical_files(self):
        again = export_pairs(self.base, SPEC, self.pairs.directory)
        self.assertEqual(again.fingerprint, self.pairs.fingerprint)
        self.assertEqual(again.manifest["base_fingerprint"], self.base.fingerprint)
        self.assertEqual(again.manifest["spec_sha256"], hashlib.sha256(SPEC.read_bytes()).hexdigest())
        self.assertEqual((again.directory / "tools.json").read_bytes(), (ROOT / "data/tools.json").read_bytes())

    def test_export_checks_all_conflicts_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            original = dest / "manifest.json"
            original.write_bytes(b"keep this file")
            with self.assertRaises(ValueError):
                export_pairs(self.base, SPEC, dest)
            self.assertEqual(list(dest.iterdir()), [original])
            self.assertEqual(original.read_bytes(), b"keep this file")

    def test_export_rejects_dangling_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "pairs"
            dest.mkdir()
            target = Path(tmp) / "unrelated.json"
            try:
                (dest / "queries.json").symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks unavailable")
            with self.assertRaises(ValueError):
                export_pairs(self.base, SPEC, dest)
            self.assertFalse(target.exists())

    def test_two_strict_wins_required_even_when_both_queries_are_complete(self):
        raw, full = [self.study["conditions"][key] for key in ("raw", "full")]
        self.assertCountEqual(raw["ties"], ["p01a", "p01b"])
        for qid in raw["ties"]:
            self.assertFalse(raw["queries"][qid]["preferred"])
        self.assertNotIn("p01", raw["both_preferred"])
        self.assertIn("p03", full["both_complete"])
        self.assertNotIn("p03", full["both_preferred"])
        self.assertIn("p02", full["both_preferred"])
        self.assertNotIn("p02", self.study["conditions"]["without_tags"]["both_preferred"])

    def test_all_conditions_match_regular_evaluator(self):
        engine = Engine(self.pairs)
        expected = {"raw": (4, 7), "full": (13, 11), "without_function": (12, 12),
                    "without_tags": (13, 10), "without_when_to_use": (12, 10), "without_limitation": (14, 11)}
        self.assertEqual(self.study["conditions"].keys(), expected.keys())
        for name, result in self.study["conditions"].items():
            with self.subTest(name=name):
                self.assertEqual((len(result["both_complete"]), len(result["both_preferred"])), expected[name])
                reference = engine.evaluate(k=5, fields=result["fields"], ablation=False)
                self.assertEqual(result["macro"], reference["expanded"])
                for row in reference["per_query"]:
                    self.assertEqual(result["queries"][row["id"]]["metrics"], row["expanded"])

    def test_dashboard_matches_export_at_three_cutoffs(self):
        registry = DatasetRegistry(Engine(self.base))
        self.assertEqual(registry.default_key, "demo")
        _, engine = registry.select({"dataset": ["pairs"]})
        self.assertEqual(engine.dataset.fingerprint, self.pairs.fingerprint)
        self.assertNotIn("pair_diagnostics", registry.select({})[1].evaluate())
        for k in (1, 5, 10):
            report = engine.evaluate(k=k, ablation=False)["pair_diagnostics"]
            self.assertEqual(report["pairs"], 16)
            for variant, name in (("raw", "raw"), ("expanded", "full")):
                self.assertEqual(report[variant]["both_preferred"], self.study["conditions"][name]["both_preferred"])
                if k == 1:
                    self.assertEqual(report[variant]["both_complete"], [])
                if k == 5:
                    self.assertEqual(report[variant]["both_complete"], self.study["conditions"][name]["both_complete"])
        empty = engine.evaluate(fields=[])["pair_diagnostics"]
        self.assertEqual(empty["raw"], empty["expanded"])
        exported = DatasetRegistry(Engine(self.pairs))
        self.assertEqual(exported.default_key, "pairs")
        self.assertEqual(exported.select({"dataset": ["pairs"]})[1].dataset.fingerprint, self.pairs.fingerprint)

    def test_group_metrics_have_their_own_denominator_and_appear_in_ablations(self):
        engine = Engine(self.pairs)
        evaluation = engine.evaluate()
        self.assertEqual(evaluation["raw"]["pair_coverage"], 4 / 16)
        self.assertEqual(evaluation["expanded"]["pair_coverage"], 13 / 16)
        self.assertEqual(evaluation["delta"]["pair_order"], (11 - 7) / 16)
        self.assertEqual(evaluation["expanded"]["completeness"], 29 / 32)
        for row in evaluation["per_query"]:
            self.assertNotIn("pair_order", row["expanded"])
            self.assertNotIn("pair_coverage", row["delta"])
        for row, condition in zip(evaluation["ablations"], self.study["conditions"].values(), strict=True):
            self.assertEqual(row["metrics"], condition["macro"])
            for key in ("pair_coverage", "pair_order"):
                self.assertEqual(row["delta"][key], row["metrics"][key] - evaluation["raw"][key])
                self.assertEqual(row["delta_from_selected"][key], row["metrics"][key] - evaluation["expanded"][key])
        self.assertNotIn("pair_order", Engine(self.base).meta()["metrics"])

    def test_pair_source_change_and_recovery_are_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for filename in ("manifest.json", "tools.json", "queries.json", "contrast_pairs.json"):
                (root / filename).write_bytes((self.base.directory / filename).read_bytes())
            registry = DatasetRegistry(Engine(Dataset(root)), {"demo": root})
            _, old = registry.select({"dataset": ["pairs"]})
            source = root / "contrast_pairs.json"
            source.write_text("{}", encoding="utf-8")
            with self.assertRaises(DatasetSelectionError):
                registry.select({"dataset": ["pairs"]})
            self.assertEqual(registry.select({"dataset": ["demo"]})[1].dataset.fingerprint, self.base.fingerprint)
            source.write_bytes(SPEC.read_bytes() + b" ")
            _, current = registry.select({"dataset": ["pairs"]})
            self.assertNotEqual(old.dataset.fingerprint, current.dataset.fingerprint)
            self.assertEqual(old.dataset.queries, current.dataset.queries)

    def test_reject_inconsistent_labels_in_export(self):
        payload = {n: (self.pairs.directory / n).read_bytes() for n in ("manifest.json", "tools.json", "queries.json")}
        for patch in ({"target": "rail_search"}, {"alternative": "hotel_search"}, {"pair": "p04"}):
            rows = copy.deepcopy(self.pairs.queries)
            rows[0].update(patch)
            payload["queries.json"] = json.dumps(rows).encode()
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                Dataset(self.pairs.directory, files=payload)

    def test_cli_exports_offline_report_to_chosen_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            subprocess.run([sys.executable, "-B", str(ROOT / "diagnose.py"), "--output", str(out)],
                           cwd=tmp, check=True, capture_output=True, timeout=20)
            report = json.loads((out / "diagnostics.json").read_text(encoding="utf-8"))
            self.assertEqual(set(report), {"teaching", "paired"})
            self.assertEqual(report["paired"], self.study)
            self.assertEqual(Dataset(out / "pairs").fingerprint, self.pairs.fingerprint)


class SensitivityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tools = [{"id": key, "name": key, "description": "blue", "raw_text": "blue", "profile": profile}
                 for key, profile in (("a", {"tags": ["amber", "amber"]}), ("b", {"tags": ["amber"]}), ("c", {}))]
        queries = [{"id": "q", "text": "blue amber amber", "labels": [{"id": "a", "relevance": 1}]}]
        manifest = {"fields": [{"key": "tags"}], "default_fields": ["tags"]}
        for name, value in (("manifest", manifest), ("tools", tools), ("queries", queries)):
            (Path(tmp.name) / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
        self.data = Dataset(Path(tmp.name))

    def test_one_profile_restored_at_a_time_without_changing_source(self):
        original = copy.deepcopy(self.data.tools)
        result = profile_study(self.data, k=1)
        self.assertEqual(self.data.tools, original)
        self.assertEqual(result["empty"], ["c"])
        self.assertEqual(set(result["masks"]), {"a", "b"})
        self.assertEqual(result["counts"]["recall"]["below_raw"], ["a"])
        self.assertEqual(result["masks"]["a"]["changes"]["q"]["masked_ranks"], {"a": 2})
        self.assertEqual(result["masks"]["b"]["changes"], {})

    def test_fixed_index_subtracts_one_summand_and_preserves_lengths(self):
        result = term_check(self.data, "q", "a", "amber")
        self.assertEqual((result["raw_tf"], result["full_tf"], result["df"]), (0, 2, 2))
        # Expanded document lengths are 3, 2 and 1. Only the target score changes.
        norm = 1.5 * (0.25 + 0.75 * 3 / 2)
        self.assertAlmostEqual(result["term_contribution"], math.log(4 / 2.5) * 5 / (2 + norm))
        self.assertAlmostEqual(result["adjusted_score"], math.log(4 / 3.5) * 2.5 / (1 + norm))
        self.assertEqual((result["full_rank"], result["adjusted_rank"]), (1, 3))
        for term in ("absent", "blue amber", "AMBER"):
            with self.subTest(term=term), self.assertRaises(ValueError):
                term_check(self.data, "q", "a", term)


if __name__ == "__main__":
    unittest.main()
