"""Independent read-only audit. Run from project root with PYTHONPATH=."""
import copy
import itertools
import json
import math
import random
import tempfile
import unittest
from pathlib import Path
from toolrex.dataset import Dataset
from toolrex.engine import Engine
from toolrex.metrics import evaluate_ranking, macro_average
from toolrex.retrieval import BM25Index, document_text, tokenize

ROOT = Path(__file__).resolve().parents[1]

class MetricsAudit(unittest.TestCase):
    def test_multitool_completeness_is_not_recall(self):
        m=evaluate_ranking(['a','x','b'],{'a':1,'b':1,'c':1},3)
        self.assertAlmostEqual(m['recall'],2/3)
        self.assertEqual(m['completeness'],0)
        self.assertEqual(evaluate_ranking(['c','a','b'],{'a':1,'b':1,'c':1},3)['completeness'],1)
    def test_graded_ndcg_linear_upstream_gain(self):
        q={'a':3,'b':1,'x':0}
        expected=(1+3/math.log2(3))/(3+1/math.log2(3))
        self.assertAlmostEqual(evaluate_ranking(['b','a'],q,2)['ndcg'],expected)
    def test_empty_rankings(self):
        self.assertEqual(evaluate_ranking([],{'a':1},5),{'recall':0,'ndcg':0,'completeness':0})
    def test_duplicates_consume_rank_without_repeat_gain(self):
        m=evaluate_ranking(['a','a','b'],{'a':1,'b':1},3)
        self.assertAlmostEqual(m['ndcg'],1.5/(1+1/math.log2(3)))
        self.assertEqual(m['recall'],1)
    def test_positive_qrels_only(self):
        self.assertEqual(evaluate_ranking(['x','a'],{'a':1,'x':0},2)['recall'],1)
        self.assertEqual(evaluate_ranking(['x','a'],{'a':1,'x':0},2)['completeness'],1)
    def test_invalid_and_unjudged(self):
        for k in (0,-1,True,1.5):
            with self.assertRaises(ValueError): evaluate_ranking(['a'],{'a':1},k)
        for q in ({},{'a':0},{'a':-1},{'a':float('nan')},{'a':float('inf')}):
            with self.assertRaises(ValueError): evaluate_ranking(['a'],q,1)
        with self.assertRaises(ValueError): macro_average([])
    def test_exhaustive_bounds_monotonic_recall(self):
        q={'a':3,'b':2,'c':1,'x':0}
        for r in itertools.permutations(q):
            prior=0
            for k in range(1,6):
                m=evaluate_ranking(r,q,k)
                self.assertTrue(all(0 <= v <= 1.0000000001 for v in m.values()))
                self.assertGreaterEqual(m['recall'],prior)
                prior=m['recall']

class RetrievalAudit(unittest.TestCase):
    def test_bm25_manual_reference(self):
        docs={'a':'cat cat dog','b':'cat','c':'bird'}
        ix=BM25Index(docs)
        r={r['id']:r for r in ix.search('cat',3)}
        idf=math.log(1+(3-2+.5)/(2+.5))
        avg=5/3
        self.assertAlmostEqual(r['a']['score'],idf*2*2.5/(2+1.5*(.25+.75*3/avg)))
        self.assertAlmostEqual(r['b']['score'],idf*1*2.5/(1+1.5*(.25+.75*1/avg)))
        self.assertEqual(r['c']['score'],0)
    def test_zero_scores_ties_use_ids(self):
        ix=BM25Index({'z':'cat','a':'cat','b':'dog'})
        self.assertEqual([r['id'] for r in ix.search('unknown',20)],['a','b','z'])
        self.assertEqual([r['id'] for r in ix.search('cat',20)],['a','z','b'])
    def test_document_uses_only_raw_and_selected_fields(self):
        t={'id':'hidden-id','name':'name','description':'description','raw_text':'RAW','profile':{'function':'FUNC','tags':['TAGS'],'limitation':'LIMIT'},'labels':['SECRET']}
        self.assertEqual(document_text(t,()),'RAW')
        self.assertEqual(document_text(t,('function',)),'RAW\nFUNC')
        self.assertNotIn('SECRET',document_text(t,('function','tags','limitation')))

class EngineAudit(unittest.TestCase):
    def setUp(self):
        self.d=Dataset(ROOT/'data'); self.e=Engine(self.d)
    def test_no_fields_identity_every_query_and_batch(self):
        for q in self.d.queries:
            r=self.e.search(query=q['text'],query_id=q['id'],fields=[])
            self.assertEqual(r['raw'],r['expanded'])
            self.assertTrue(all(v==0 for v in r['rank_changes'].values()))
        r=self.e.evaluate(fields=[])
        self.assertEqual(r['raw'],r['expanded'])
        self.assertTrue(all(v==0 for v in r['delta'].values()))
    def test_edited_and_arbitrary_queries_are_unjudged(self):
        q=self.d.queries[0]
        for text,qid in ((q['text']+' added',q['id']),('unknown query',None),(q['text'],'wrong-id')):
            r=self.e.search(query=text,query_id=qid)
            self.assertIsNone(r['raw']['metrics']); self.assertIsNone(r['expanded']['metrics'])
            self.assertFalse(r['judgment']['available'])
    def test_query_labels_do_not_change_rankings(self):
        q=self.d.queries[0]
        a=self.e.search(query=q['text'],query_id=q['id'])
        original=copy.deepcopy(q['labels'])
        try:
            q['labels']=[{'id':self.d.tools[-1]['id'],'relevance':3}]
            b=self.e.search(query=q['text'],query_id=q['id'])
        finally:q['labels']=original
        for key in ('raw','expanded'):
            for left,right in zip(a[key]['results'],b[key]['results']):
                self.assertEqual((left['id'],left['score']),(right['id'],right['score']))
    def test_zero_judged_ids_not_claimed_relevant(self):
        q=self.d.queries[0]; original=copy.deepcopy(q['labels'])
        nonrel=next(t['id'] for t in self.d.tools if t['id'] not in {r['id'] for r in q['labels']})
        try:
            q['labels'].append({'id':nonrel,'relevance':0})
            r=self.e.search(query=q['text'],query_id=q['id'])
            self.assertNotIn(nonrel,r['judgment']['relevant_ids'])
        finally:q['labels']=original
    def test_ablation_matches_independent_runs_and_macro(self):
        r=self.e.evaluate(k=5)
        for name in ('raw','expanded'):
            self.assertEqual(r[name],macro_average(row[name] for row in r['per_query']))
        for variant in r['ablations']:
            check=self.e.evaluate(k=5,fields=variant['fields'],ablation=False)
            self.assertEqual(variant['metrics'],check['expanded'])
            self.assertEqual(variant['delta'],check['delta'])
    def test_field_order_and_duplicates_canonicalized(self):
        fs=list(self.d.field_by_key)
        self.assertEqual(self.e.validate_fields(fs[::-1]+fs),tuple(fs))
    def test_original_fixture_label_honest(self):
        self.assertEqual(self.d.manifest['kind'],'educational')
        self.assertIn('not held-out',self.d.manifest['provenance'])

if __name__=='__main__':unittest.main(verbosity=2)
