import copy
import tempfile
import unittest
from pathlib import Path

from explanations.prepare import prepare
from explanations.export import export_run
from explanations.import_outputs import validate_response, import_response
from explanations.bundle import bundle

ROOT = Path(__file__).resolve().parents[2]

class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared = prepare(ROOT, 'reinforcement_learning')

    def test_coverage_and_visits(self):
        p = self.prepared
        self.assertEqual(len(p['lines']), sum(bool(s.strip()) for s in p['source'].splitlines()))
        targets = [line for group in p['groups'] for line in group['target_ids']]
        self.assertEqual(len(targets), len(set(targets)))
        self.assertEqual(set(targets), {k for k,v in p['lines'].items() if not v['hidden']})
        self.assertTrue(any(len(v['step_indices']) > 1 for v in p['lines'].values()))

    def test_export_import_and_release_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / 'pilot'
            manifest = export_run(self.prepared, run, count=2, replicates=1)
            self.assertEqual(len(manifest['requests']), 6)
            requests = list(manifest['requests'].values())
            request = next(r for r in requests if r['arm'] == 'B')
            response = {'request_id':request['id'], 'lines':{k:{'what':['This statement has a role in the code.'], 'lecture':[], 'support_state':'code_only'} for k in request['target_ids']}}
            self.assertEqual(validate_response(response, request, self.prepared), [])
            bad = copy.deepcopy(response)
            bad['lines'][request['target_ids'][0]]['what'] = []
            self.assertTrue(validate_response(bad, request, self.prepared))
            import_response(run, response)
            with self.assertRaises(ValueError):
                bundle(run, 'B', Path(tmp)/'out', private_demo=True)
            a = next(r for r in requests if r['arm']=='A_adapted' and r['group_id']==request['group_id'])
            c = next(r for r in requests if r['arm']=='C' and r['group_id']==request['group_id'])
            btext=(run/request['prompt_file']).read_text()
            ctext=(run/c['prompt_file']).read_text()
            self.assertNotIn('FULL RECORDED SOURCE', btext)
            self.assertIn('RELEVANT SOURCE CONTEXT', btext)
            self.assertLess(len(request['context_line_numbers']),len(self.prepared['source'].splitlines()))
            self.assertTrue((run/request['code_context_file']).exists())
            self.assertNotIn('Tentative timing hint', btext)
            self.assertIn('Tentative timing hint', ctext)
            self.assertEqual(a['code_hash'],request['code_hash'])
            self.assertEqual(c['code_hash'],request['code_hash'])
            self.assertTrue((run/'RETURN_INSTRUCTIONS.txt').exists())

    def test_invented_quote_and_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            m=export_run(self.prepared,Path(tmp)/'run',count=1,replicates=1)
            r=next(v for v in m['requests'].values() if v['arm']=='A_adapted')
            response={'request_id':r['id'],'lines':{k:{'what':['Code explanation.'],'lecture':[], 'support_state':'code_only'} for k in r['target_ids']}}
            entry=response['lines'][r['target_ids'][0]]
            entry.update(support_state='lecture_supported',lecture=[{'text':'Claim','caption_ids':['madeup'],'t':0,'quote':'invented words here'}])
            self.assertTrue(validate_response(response,r,self.prepared))

if __name__=='__main__':unittest.main()

class JudgeWorkflowTests(unittest.TestCase):
    def test_incremental_judge_and_tamper(self):
        from explanations.evaluate import export_judges, import_judgment, report_run
        from explanations.store import read_json, write_json
        prepared=prepare(ROOT,'reinforcement_learning')
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp)/'run'
            manifest=export_run(prepared,run,count=1,replicates=1)
            requests=list(manifest['requests'].values())
            for request in requests[:2]:
                response={'request_id':request['id'],'lines':{k:{'what':['Code explanation.'],'lecture':[],'support_state':'code_only'} for k in request['target_ids']}}
                import_response(run,response)
            self.assertEqual(export_judges(run)['cases'],2)
            request=requests[2]
            import_response(run,{'request_id':request['id'],'lines':{k:{'what':['Code explanation.'],'lecture':[],'support_state':'code_only'} for k in request['target_ids']}})
            self.assertEqual(export_judges(run)['cases'],6)
            jm=read_json(run/'judge/manifest.json')
            cid,case=next(iter(jm['cases'].items()))
            judgment={'case_id':cid,'winner':'tie','rationale':'Both explain the code.','critical_errors':[],
                'scores':{label:{key:{'correctness':4,'faithfulness':None,'relevance':None,'specificity':4,'completeness':4,'abstention':'appropriate','omitted_caption_ids':[]} for key in case['target_ids']} for label in ['X','Y']}}
            import_judgment(run,judgment)
            for other_id, other_case in jm['cases'].items():
                other = copy.deepcopy(judgment)
                other['case_id'] = other_id
                import_judgment(run, other)
            report = report_run(run)
            self.assertEqual(report['decision'],'inconclusive_pending_review')
            self.assertEqual(report['primary_B_vs_C']['correctness']['group_count'],1)
            self.assertEqual(report['order_consistency']['paired_cases'],3)
            prompt=run/'judge/prompts'/f'{cid}.txt'
            prompt.write_text(prompt.read_text()+'tamper')
            with self.assertRaises(ValueError):import_judgment(run,judgment)

    def test_no_statement_is_split(self):
        p=prepare(ROOT,'reinforcement_learning')
        owners={key:g['id'] for g in p['groups'] for key in g['target_ids']}
        statements={}
        for key,line in p['lines'].items():
            if not line['hidden']:
                statements.setdefault(line['statement_start'],set()).add(owners[key])
        self.assertTrue(all(len(groups)==1 for groups in statements.values()))

class ValidationEdges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared=prepare(ROOT,'reinforcement_learning')

    def test_invalid_response_variants(self):
        p=self.prepared
        key=next(iter(p['lines']))
        ids=list(p['captions'])
        request={'id':'test','target_ids':[key],'allowed_caption_ids':ids[:3]}
        base={'request_id':'test','lines':{key:{'what':['Explain code.'],'lecture':[],'support_state':'code_only'}}}
        changes=[('empty what',lambda e:e.update(what=[])),('bad state',lambda e:e.update(support_state='lecture_supported')),
                 ('outside evidence',lambda e:e.update(support_state='lecture_supported',lecture=[{'text':'claim','caption_ids':[ids[4]],'t':p['captions'][ids[4]]['start'],'quote':p['captions'][ids[4]]['text']}])),
                 ('nonadjacent',lambda e:e.update(support_state='lecture_supported',lecture=[{'text':'claim','caption_ids':[ids[0],ids[2]],'t':p['captions'][ids[0]]['start'],'quote':p['captions'][ids[0]]['text']+' '+p['captions'][ids[2]]['text']}]))]
        for name,change in changes:
            with self.subTest(name=name):
                response=copy.deepcopy(base);change(response['lines'][key])
                self.assertTrue(validate_response(response,request,p))
        response=copy.deepcopy(base);response['lines']['extra.py:1']=response['lines'][key]
        self.assertTrue(validate_response(response,request,p))
