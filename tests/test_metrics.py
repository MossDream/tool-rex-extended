import math
import unittest

from toolrex.metrics import difference, evaluate_ranking, macro_average


class MetricTests(unittest.TestCase):
    def test_perfect_ranking(self):
        self.assertEqual(evaluate_ranking(["a", "b"], {"a": 1, "b": 1}, 2), {"recall": 1.0, "ndcg": 1.0, "completeness": 1.0})

    def test_partial_recall_is_not_completeness(self):
        result = evaluate_ranking(["a", "x"], {"a": 1, "b": 1}, 2)
        self.assertEqual(result["recall"], .5)
        self.assertEqual(result["completeness"], 0)
        self.assertAlmostEqual(result["ndcg"], 1 / (1 + 1 / math.log2(3)))

    def test_graded_ndcg_uses_linear_gain_like_trec_eval(self):
        result = evaluate_ranking(["b", "a"], {"a": 3, "b": 1}, 2)
        expected = (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))
        self.assertAlmostEqual(result["ndcg"], expected)
        self.assertEqual(result["recall"], 1)

    def test_k_truncates(self):
        self.assertEqual(evaluate_ranking(["x", "a"], {"a": 1}, 1), {"recall": 0.0, "ndcg": 0.0, "completeness": 0.0})

    def test_duplicate_consumes_rank_without_gain(self):
        result = evaluate_ranking(["a", "a", "b"], {"a": 1, "b": 1}, 2)
        self.assertEqual(result["recall"], .5)
        self.assertLess(result["ndcg"], 1)

    def test_zero_qrels_do_not_count_as_relevant(self):
        result = evaluate_ranking(["x", "a"], {"a": 1, "x": 0}, 2)
        self.assertEqual(result["recall"], 1)
        self.assertAlmostEqual(result["ndcg"], 1 / math.log2(3))

    def test_empty_ranked_list(self):
        self.assertEqual(evaluate_ranking([], {"a": 1}, 5)["recall"], 0)

    def test_short_corpus_does_not_shrink_recall_denominator(self):
        result = evaluate_ranking(["a"], {"a": 1, "b": 1}, 10)
        self.assertEqual(result["recall"], .5)

    def test_empty_judgments_are_rejected(self):
        for qrels in ({}, {"a": 0}):
            with self.assertRaises(ValueError):
                evaluate_ranking(["a"], qrels, 1)

    def test_invalid_k_and_relevance(self):
        for k in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                evaluate_ranking(["a"], {"a": 1}, k)
        for rel in (-1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                evaluate_ranking(["a"], {"a": rel}, 1)

    def test_macro_is_query_average(self):
        avg = macro_average([{"recall": 1, "ndcg": .8, "completeness": 1}, {"recall": .5, "ndcg": .4, "completeness": 0}])
        self.assertEqual(avg["recall"], .75)
        self.assertEqual(avg["completeness"], .5)
        self.assertAlmostEqual(difference(avg, avg)["ndcg"], 0)
        with self.assertRaises(ValueError):
            macro_average([])


if __name__ == "__main__":
    unittest.main()
