"""Display-only translations cannot silently change the experiment corpus."""
import json
from pathlib import Path
import unittest

from toolrex.dataset import Dataset

ROOT = Path(__file__).resolve().parents[1]


class DisplayTranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = json.loads((ROOT / 'static/translations-demo.json').read_text(encoding='utf-8'))
        cls.official = json.loads((ROOT / 'static/translations-official.json').read_text(encoding='utf-8'))
        cls.dataset = Dataset(ROOT / 'data')

    def test_assets_are_explicitly_display_only(self):
        for asset in (self.demo, self.official):
            self.assertEqual(asset['locale'], 'zh-CN')
            self.assertTrue(asset['display_only'])
            self.assertEqual(asset['version'], 1)

    def test_every_demo_tool_matches_exact_original(self):
        self.assertEqual(set(self.demo['tools']), set(self.dataset.tool_by_id))
        for tool in self.dataset.tools:
            entry = self.demo['tools'][tool['id']]
            self.assertEqual(entry['source_name'], tool['name'])
            self.assertEqual(entry['source_description'], tool['description'])
            for key in ('name', 'description'):
                self.assertRegex(entry[key], r'[\u3400-\u9fff]')

    def test_every_demo_query_is_guarded_and_has_translation(self):
        self.assertEqual(set(self.demo['queries']['demo']), set(self.dataset.query_by_id))
        for query in self.dataset.queries:
            entry = self.demo['queries']['demo'][query['id']]
            self.assertEqual(entry['source_text'], query['text'])
            self.assertRegex(entry['text'], r'[\u3400-\u9fff]')

    def test_official_tools_use_hash_guards_and_explicit_summaries(self):
        self.assertEqual(len(self.official['tools']), 262)
        for entry in self.official['tools'].values():
            self.assertNotIn('source_description', entry, 'do not republish official source documents')
            self.assertRegex(entry['source_description_sha256'], r'^[a-f0-9]{64}$')
            self.assertEqual(entry['description_kind'], 'summary')
            for key in ('name', 'description'):
                self.assertRegex(entry[key], r'[\u3400-\u9fff]')

    def test_official_queries_use_hash_guards(self):
        entries = self.demo['queries']['official']
        self.assertEqual(len(entries), 36)
        for entry in entries.values():
            self.assertNotIn('source_text', entry)
            self.assertRegex(entry['source_text_sha256'], r'^[a-f0-9]{64}$')
            self.assertRegex(entry['text'], r'[\u3400-\u9fff]')

    def test_runtime_documents_do_not_include_display_translations(self):
        from toolrex.retrieval import document_text
        before = self.dataset.fingerprint
        for tool in self.dataset.tools:
            self.assertNotIn(self.demo['tools'][tool['id']]['description'], document_text(tool, tuple(self.dataset.field_by_key)))
        self.assertEqual(Dataset(ROOT / 'data').fingerprint, before)


if __name__ == '__main__':
    unittest.main()
