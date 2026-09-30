import copy, importlib.util, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from toolrex.dataset import Dataset
S=importlib.util.spec_from_file_location('import_official',Path(__file__).resolve().parents[1]/'data/import_official.py'); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)
class ImportAudit(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.out=Path(self.temp.name)/'out';self.cache=Path(self.temp.name)/'cache';self.rows={}
  for task, (cat, prefix) in M.TASKS.items():
   count = 88 if task == 'appbench' else 87
   original, expanded = [], []
   for index in range(1, count + 1):
    id = f'{prefix}{index}'
    raw={'name':id,'description':'original'}
    original.append({'id':id,'documentation':json.dumps(raw)})
    expanded.append({'id':id,'documentation':json.dumps({**raw,'tool_profile':{'function':'expanded'}})})
   self.rows['original',cat+'/tools-00000-of-00001.parquet']=original
   self.rows['expanded',cat+'/tools-00000-of-00001.parquet']=expanded
   self.rows['queries',task+'/queries-00000-of-00001.parquet']=[{'id': 'q1' if task == 'appbench' and index == 0 else f'{task}_q{index}', 'query':'text','labels':[{'id':prefix+'1','relevance':1}]} for index in range(13)]
 def tearDown(self):self.temp.cleanup()
 def build(self):
  with patch.object(M,'fetch_parquet',side_effect=lambda kind,relative,*args:copy.deepcopy(self.rows[kind,relative])):
   return M.build(self.out,self.cache)
 def test_fractional_relevance_is_preserved(self):
  self.rows['queries','appbench/queries-00000-of-00001.parquet'][0]['labels'][0]['relevance']=.5
  self.build();d=Dataset(self.out);self.assertEqual(d.qrels('q1'),{'appbench_tool_1':.5})
 def test_unknown_profile_field_is_declared_without_becoming_a_default(self):
  key=('expanded','customized/tools-00000-of-00001.parquet');r=json.loads(self.rows[key][0]['documentation']);r['tool_profile']['extra']='source text';self.rows[key][0]['documentation']=json.dumps(r)
  m=self.build();d=Dataset(self.out);self.assertEqual(next(tool for tool in d.tools if tool['id'] == 'appbench_tool_1')['profile']['extra'],'source text');self.assertIn('extra',d.field_by_key);self.assertNotIn('extra',m['default_fields'])
 def test_invalid_relevance_rejected(self):
  for value in (True,-1,float('nan'),float('inf')):
   with self.assertRaises(ValueError):M.normalize_relevance(value)
 def test_paired_valid(self):
  self.build();d=Dataset(self.out);self.assertEqual(len(d.tools),262);self.assertEqual(next(tool for tool in d.tools if tool['id'] == 'appbench_tool_1')['profile'],{'function':'expanded'})
 def test_fixed_scope_preserves_source_order_and_three_tasks(self):
  m=self.build();d=Dataset(self.out)
  self.assertEqual(len(d.tools),262);self.assertEqual(len(d.queries),36)
  self.assertEqual(m['tasks'],list(M.TASKS))
  self.assertEqual(m['query_selection'],"Each task's first 12 source-order queries")
  self.assertNotIn('full_candidate_corpus',m)
  self.assertEqual([q['id'] for q in d.queries][:2],['q1','appbench_q1'])
  self.assertNotIn('appbench_q12',[q['id'] for q in d.queries])
 def test_wrong_scope_fails_without_overwriting_existing_output(self):
  self.out.mkdir(); sentinel=self.out/'tools.json';sentinel.write_text('existing local data')
  for kind in ('original','expanded'):
   self.rows[kind,'customized/tools-00000-of-00001.parquet'].pop()
  with self.assertRaisesRegex(ValueError,'262'):self.build()
  self.assertEqual(sentinel.read_text(),'existing local data')
 def test_short_query_source_fails_before_output(self):
  self.rows['queries','appbench/queries-00000-of-00001.parquet']=self.rows['queries','appbench/queries-00000-of-00001.parquet'][:11]
  with self.assertRaisesRegex(ValueError,'36'):self.build()
  self.assertFalse(self.out.exists())
 def test_malformed_profile_retains_raw_and_qrels(self):
  self.rows['expanded','customized/tools-00000-of-00001.parquet'][0]['documentation']='broken'
  m=self.build();d=Dataset(self.out);self.assertEqual(next(tool for tool in d.tools if tool['id'] == 'appbench_tool_1')['profile'],{});self.assertEqual(len(m['profile_parse_errors']),1);self.assertEqual(d.qrels('q1'),{'appbench_tool_1':1})
 def test_malformed_raw_fails_before_output(self):
  self.rows['original','customized/tools-00000-of-00001.parquet'][0]['documentation']='broken'
  with self.assertRaises(ValueError):self.build()
  self.assertFalse(self.out.exists())
 def test_id_mismatch_fails_before_output(self):
  self.rows['expanded','customized/tools-00000-of-00001.parquet'][0]['id']='wrong'
  with self.assertRaises(ValueError):self.build()
  self.assertFalse(self.out.exists())
 def test_missing_positive_fails_before_output(self):
  self.rows['queries','appbench/queries-00000-of-00001.parquet'][0]['labels'][0]['id']='missing'
  with self.assertRaises(ValueError):self.build()
  self.assertFalse(self.out.exists())
 def test_double_encoded_profile_decoded(self):
  key=('expanded','customized/tools-00000-of-00001.parquet');self.rows[key][0]['documentation']=json.dumps(self.rows[key][0]['documentation']);self.build();d=Dataset(self.out);self.assertEqual(next(tool for tool in d.tools if tool['id'] == 'appbench_tool_1')['profile'],{'function':'expanded'})
 def test_raw_vs_expanded_nonprofile_differences_recorded(self):
  key=('expanded','customized/tools-00000-of-00001.parquet');r=json.loads(self.rows[key][0]['documentation']);r['description']='modified';self.rows[key][0]['documentation']=json.dumps(r);m=self.build();d=Dataset(self.out);self.assertEqual(m['pairing']['original_vs_expanded_without_profile_differences'],['appbench_tool_1']);self.assertEqual(next(tool for tool in d.tools if tool['id'] == 'appbench_tool_1')['description'],'original')
if __name__=='__main__':unittest.main(verbosity=2)
