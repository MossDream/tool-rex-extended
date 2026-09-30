import copy, importlib.util, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from toolrex.dataset import Dataset
S=importlib.util.spec_from_file_location('import_official',Path(__file__).resolve().parents[1]/'data/import_official.py'); M=importlib.util.module_from_spec(S); S.loader.exec_module(M)
class ImportAudit(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.out=Path(self.temp.name)/'out';self.cache=Path(self.temp.name)/'cache';self.rows={}
  for cat,id in [('customized','appbench_tool_1'),('web','t_eval_step_tool_1'),('code','craft_Tabmwp_tool_1')]:
   raw={'name':id,'description':'original'}
   self.rows['original',cat+'/tools-00000-of-00001.parquet']=[{'id':id,'documentation':json.dumps(raw)}]
   self.rows['expanded',cat+'/tools-00000-of-00001.parquet']=[{'id':id,'documentation':json.dumps({**raw,'tool_profile':{'function':'expanded'}})}]
  self.rows['queries','appbench/queries-00000-of-00001.parquet']=[{'id':'q1','query':'text','labels':[{'id':'appbench_tool_1','relevance':1}]}]
 def tearDown(self):self.temp.cleanup()
 def build(self,full=False):
  with patch.object(M,'fetch_parquet',side_effect=lambda kind,relative,*args:copy.deepcopy(self.rows[kind,relative])):
   return M.build(self.out,self.cache,12,['appbench'],full)
 def test_fractional_relevance_is_preserved(self):
  self.rows['queries','appbench/queries-00000-of-00001.parquet'][0]['labels'][0]['relevance']=.5
  self.build();d=Dataset(self.out);self.assertEqual(d.qrels('q1'),{'appbench_tool_1':.5})
 def test_unknown_profile_field_is_declared_without_becoming_a_default(self):
  key=('expanded','customized/tools-00000-of-00001.parquet');r=json.loads(self.rows[key][0]['documentation']);r['tool_profile']['extra']='source text';self.rows[key][0]['documentation']=json.dumps(r)
  m=self.build();d=Dataset(self.out);self.assertEqual(d.tools[0]['profile']['extra'],'source text');self.assertIn('extra',d.field_by_key);self.assertNotIn('extra',m['default_fields'])
 def test_invalid_relevance_rejected(self):
  for value in (True,-1,float('nan'),float('inf')):
   with self.assertRaises(ValueError):M.normalize_relevance(value)
 def test_paired_valid(self):
  self.build();d=Dataset(self.out);self.assertEqual(len(d.tools),1);self.assertEqual(d.tools[0]['profile'],{'function':'expanded'})
 def test_full_loads_three_splits_regardless_query_task(self):
  m=self.build(True);d=Dataset(self.out);self.assertEqual(len(d.tools),3);self.assertTrue(m['full_candidate_corpus']);self.assertIn('1 任务',m['label']);self.assertIn('全量',m['label'])
 def test_malformed_profile_retains_raw_and_qrels(self):
  self.rows['expanded','customized/tools-00000-of-00001.parquet'][0]['documentation']='broken'
  m=self.build();d=Dataset(self.out);self.assertEqual(d.tools[0]['profile'],{});self.assertEqual(len(m['profile_parse_errors']),1);self.assertEqual(d.qrels('q1'),{'appbench_tool_1':1})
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
  key=('expanded','customized/tools-00000-of-00001.parquet');self.rows[key][0]['documentation']=json.dumps(self.rows[key][0]['documentation']);self.build();d=Dataset(self.out);self.assertEqual(d.tools[0]['profile'],{'function':'expanded'})
 def test_raw_vs_expanded_nonprofile_differences_recorded(self):
  key=('expanded','customized/tools-00000-of-00001.parquet');r=json.loads(self.rows[key][0]['documentation']);r['description']='modified';self.rows[key][0]['documentation']=json.dumps(r);m=self.build();d=Dataset(self.out);self.assertEqual(m['pairing']['original_vs_expanded_without_profile_differences'],['appbench_tool_1']);self.assertEqual(d.tools[0]['description'],'original')
if __name__=='__main__':unittest.main(verbosity=2)
