import math
import unittest

from toolrex.retrieval import BM25Index, document_text, tokenize


class RetrievalTests(unittest.TestCase):
    def test_tokenization(self):
        self.assertEqual(tokenize("Python3, API!"), ["python3", "api"])
        self.assertIn("天气", tokenize("今天天气"))
        self.assertIn("天", tokenize("天"))
        self.assertEqual(tokenize("!?"), [])

    def test_exact_bm25_score(self):
        index = BM25Index({"a": "apple apple", "b": "pear"})
        results = index.search("apple", 2)
        expected = math.log(1 + 1.5 / 1.5) * 2 * 2.5 / (2 + 1.5 * (.25 + .75 * 2 / 1.5))
        self.assertEqual(results[0]["id"], "a")
        self.assertAlmostEqual(results[0]["score"], expected)
        self.assertEqual(results[1]["score"], 0)

    def test_case_and_query_duplicates(self):
        index = BM25Index({"a": "apple pear", "b": "orange"})
        self.assertEqual(index.search("Apple", 2), index.search("apple apple", 2))

    def test_stable_ties_use_id(self):
        index = BM25Index({"z": "same", "a": "same"})
        self.assertEqual([row["id"] for row in index.search("none", 2)], ["a", "z"])
        self.assertEqual([row["id"] for row in index.search("same", 2)], ["a", "z"])

    def test_selected_fields_only(self):
        tool = {"id": "secret", "name": "name", "description": "raw", "profile": {"function": "enriched", "tags": ["synonym"]}, "labels": ["leak"]}
        self.assertEqual(document_text(tool), "name\nraw")
        self.assertEqual(document_text(tool, ["tags"]), "name\nraw\nsynonym")
        self.assertNotIn("secret", document_text(tool, ["function"]))
        self.assertNotIn("leak", document_text(tool, ["function"]))

    def test_raw_text_preserved(self):
        self.assertEqual(document_text({"name": "n", "description": "d", "raw_text": "actual original JSON"}), "actual original JSON")

    def test_empty_documents_and_parameters(self):
        self.assertEqual(BM25Index({"a": "", "b": ""}).search("apple", 2)[0]["score"], 0)
        with self.assertRaises(ValueError):
            BM25Index({})
        with self.assertRaises(ValueError):
            BM25Index({"a": "x"}, b=2)


if __name__ == "__main__":
    unittest.main()
