import unittest

from evaluate import spreadsheet_safe


class ExportTests(unittest.TestCase):
    def test_csv_text_formula_escaped_without_changing_numeric_metrics(self):
        for value in ("=1+1", "+SUM(1,2)", "@name", "-cmd", " \t=1+1"):
            self.assertEqual(spreadsheet_safe(value), "'" + value)
        for value in ("ordinary query", "q01", -0.5, 0, 1.0):
            self.assertEqual(spreadsheet_safe(value), value)


if __name__ == "__main__":
    unittest.main()
