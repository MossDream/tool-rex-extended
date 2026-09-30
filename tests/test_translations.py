"""Display-only translations cannot silently change the experiment corpus."""
import json
import hashlib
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

    def test_demo_profile_fields_have_exact_hash_guards(self):
        for tool in self.dataset.tools:
            entry = self.demo['tools'][tool['id']]
            self.assertEqual(set(entry['profile']), set(tool['profile']))
            self.assertEqual(set(entry['source_profile_sha256']), set(tool['profile']))
            for key, value in tool['profile'].items():
                serialized = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
                self.assertEqual(entry['source_profile_sha256'][key], hashlib.sha256(serialized.encode()).hexdigest())
                translated = entry['profile'][key]
                self.assertIsInstance(translated, type(value))
                if isinstance(value, list):
                    self.assertEqual(len(translated), len(value))
                self.assertRegex('、'.join(translated) if isinstance(translated, list) else translated, r'[\u3400-\u9fff]')

    def test_official_profile_translation_coverage_and_no_source_republication(self):
        expected = {'function': 261, 'tags': 261, 'when_to_use': 215, 'limitation': 183}
        counts = {key: 0 for key in expected}
        for entry in self.official['tools'].values():
            self.assertNotIn('source_profile', entry, 'official field sources use hashes, not redistributed source text')
            self.assertEqual(set(entry['profile']), set(entry['source_profile_sha256']))
            for key, translated in entry['profile'].items():
                counts[key] += 1
                self.assertRegex(entry['source_profile_sha256'][key], r'^[a-f0-9]{64}$')
                self.assertRegex('、'.join(translated) if isinstance(translated, list) else translated, r'[\u3400-\u9fff]')
        self.assertEqual(counts, expected)
        self.assertEqual(self.official['tools']['craft_Tabmwp_tool_143']['profile'], {})

    def test_cached_official_profile_hashes_match_each_original_field(self):
        source = ROOT / 'data/official/tools.json'
        if not source.is_file():
            return  # Official files are intentionally not distributed with the source.
        for tool in json.loads(source.read_text(encoding='utf-8')):
            if tool['id'] not in self.official['tools']:
                continue  # Full-corpus unknown tools retain original-text fallback.
            entry = self.official['tools'][tool['id']]
            self.assertEqual(set(entry['profile']), set(tool['profile']))
            for key, value in tool['profile'].items():
                serialized = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
                self.assertEqual(entry['source_profile_sha256'][key], hashlib.sha256(serialized.encode()).hexdigest())
                self.assertIsInstance(entry['profile'][key], type(value))
                if isinstance(value, list):
                    self.assertEqual(len(entry['profile'][key]), len(value))

    def test_profile_display_text_never_enters_retrieval_documents(self):
        from toolrex.retrieval import document_text
        before = self.dataset.fingerprint
        for tool in self.dataset.tools:
            indexed = document_text(tool, tuple(self.dataset.field_by_key))
            for value in self.demo['tools'][tool['id']]['profile'].values():
                text = '、'.join(value) if isinstance(value, list) else value
                self.assertNotIn(text, indexed)
        self.assertEqual(Dataset(ROOT / 'data').fingerprint, before)

    def test_runtime_documents_do_not_include_display_translations(self):
        from toolrex.retrieval import document_text
        before = self.dataset.fingerprint
        for tool in self.dataset.tools:
            self.assertNotIn(self.demo['tools'][tool['id']]['description'], document_text(tool, tuple(self.dataset.field_by_key)))
        self.assertEqual(Dataset(ROOT / 'data').fingerprint, before)


if __name__ == '__main__':
    unittest.main()
