import tempfile
import unittest
from pathlib import Path

from explanations.qwen_grounding import evidence_catalog, compile_grounded, grounding_prompt
from explanations.qwen_pipeline import bind_response
from explanations.expert_evidence import target_context
from test_expert_notes import fixture


class GroundingTests(unittest.TestCase):
    def setUp(self):
        self.p=fixture();self.key='test.py:2';context=target_context(self.p,self.key)
        self.r={'id':'r','target_ids':[self.key],'line_evidence':{self.key:{'context':context,'external':[],
            'allowed_caption_ids':['c1','c2','c3']}}}
    def test_catalog_never_retrieves_unavailable_transcript(self):
        catalog=evidence_catalog(self.p,self.r,['SARSA uses a next-state estimate.'])
        ids=[c for s in catalog if s['kind']=='lecture' for c in s['caption_ids']]
        self.assertEqual(set(ids),{'c1','c2','c3'})
        self.assertNotIn('c4',ids)
        prompt=grounding_prompt(self.p,self.r,catalog,['Bad draft: SARSA uses maximum Q.'])
        self.assertIn('maximum',prompt)
        self.assertIn('Correct',prompt)
        self.assertIn('source_indices',prompt)
    def test_indices_bind_only_real_sources_and_preserve_one_kind(self):
        catalog=evidence_catalog(self.p,self.r,[])
        i=next(n for n,s in enumerate(catalog) if s.get('caption_ids')==['c2'])
        result=compile_grounded({'notes':[{'text':'SARSA uses a current estimate.','source_indices':[i]}]},catalog,self.r,self.p,{})
        entry=result['lines'][self.key]
        self.assertEqual(entry['lecture'][0]['caption_ids'],['c2'])
        self.assertEqual(entry['lecture'][0]['quote'],self.p['captions']['c2']['text'])
        self.assertEqual(entry['evidence_map'][0]['sources'],[{'kind':'lecture','index':0}])
        with self.assertRaises(ValueError):compile_grounded({'notes':[{'text':'x','source_indices':[999]}]},catalog,self.r,self.p,{})
        with self.assertRaises(ValueError):compile_grounded({'notes':[{'text':'x','source_indices':[0,i]}]},catalog,self.r,self.p,{})

    def test_invalid_source_feedback_distinguishes_the_target_line(self):
        catalog=evidence_catalog(self.p,self.r,[])
        with self.assertRaises(ValueError) as error:
            compile_grounded({'notes':[{'text':'A factual note.','source_indices':[999]}]},catalog,self.r,self.p,{})
        self.assertIn('999',str(error.exception))
        self.assertIn('line_number',str(error.exception))
        self.assertIn("'code': [0]",str(error.exception))

    def test_pipeline_publishes_grounded_revision_not_the_incorrect_draft(self):
        import json
        from explanations.qwen_pipeline import export_full,generate_run,verified_generation_usage
        from explanations.import_outputs import verified_run
        from explanations.store import read_json
        class Backend:
            identity={'backend':'test','model':'qwen','temperature':0,'top_p':1,'seed':0}
            def generate(self,jobs):
                for job in jobs:
                    value={'notes':[{'text':'Incorrect draft: SARSA always uses maximum Q.','caption_ids':['not-a-caption']}]} if job['stage']=='draft' else {'notes':[{'text':'The grounded code note uses a next-action estimate.','source_indices':[0]}]}
                    yield {'identity':self.identity,'prompt':job['prompt'],'response':json.dumps(value),
                           'finish_reason':'stop','input_tokens':100,'output_tokens':50}
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(self.p,run,None);generate_run(run,Backend())
            m,p=verified_run(run)
            for request in m['requests'].values():
                response=read_json(run/'validated'/f"{request['id']}.json")
                text=response['lines'][request['target_ids'][0]]['what'][0]
                self.assertNotIn('Incorrect draft',text)
                self.assertEqual(verified_generation_usage(run,request,response)['input'],200)

    def test_revision_cannot_bypass_the_numbered_source_catalog(self):
        catalog=evidence_catalog(self.p,self.r,[])
        entry={'what':['Unverified assertion.'],'lecture':[],'external':[],
               'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}]}
        with self.assertRaises(ValueError):compile_grounded(entry,catalog,self.r,self.p,{})

    def test_instructions_do_not_supply_target_algorithm_facts(self):
        from explanations.qwen_grounding import REVIEW
        from explanations.qwen_pipeline import BINDING
        for text in (REVIEW,BINDING):
            self.assertNotIn('Monte Carlo',text)
            self.assertNotIn('SARSA',text)
            self.assertNotIn('Q-learning',text)

    def test_revision_retains_exact_line_and_frozen_occurrence(self):
        import json
        catalog=evidence_catalog(self.p,self.r,[])
        payload,_=json.JSONDecoder().raw_decode(grounding_prompt(self.p,self.r,catalog,[]).split('\nINPUT\n',1)[1])
        self.assertEqual(payload['target']['line_id'],self.key)
        self.assertEqual(payload['target']['line_number'],2)
        self.assertEqual(payload['target']['primary_time'],110)
        self.assertIn('display',payload['target'])

class AuditBackend:
    identity={'backend':'test','model':'qwen','temperature':0,'top_p':1,'seed':0}
    def generate(self,jobs):
        import json
        for job in jobs:
            value={'notes':[{'text':'Draft source note.','caption_ids':[]}]} if job['stage']=='draft' else {'notes':[{'text':'Grounded code note.','source_indices':[0]}]}
            yield {'identity':self.identity,'prompt':job['prompt'],'response':json.dumps(value),
                   'finish_reason':'stop','input_tokens':100,'output_tokens':50}


class GroundingAuditTests(unittest.TestCase):
    def test_pair_pins_output_limit_across_arms(self):
        from unittest.mock import Mock
        from explanations.expert_notes import export_pair
        from explanations.qwen_pipeline import export_pilot,generate_run
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);p=fixture();selector=Mock();selector.json.return_value={'selected':[],'no_relevant_candidates':True}
            export_pair(p,root/'old',selector,None,list(p['lines']));export_pilot(root/'old',root/'pair')
            generate_run(root/'pair/full',AuditBackend(),max_tokens=2000)
            with self.assertRaises(ValueError):generate_run(root/'pair/qwen_selected',AuditBackend(),max_tokens=1000)

    def test_accepted_catalog_is_bound_to_generation_receipt(self):
        from explanations.qwen_pipeline import export_full,generate_run,verified_generation_usage
        from explanations.import_outputs import verified_run
        from explanations.atomic_evaluate import read_artifact,write_artifact
        from explanations.store import read_json
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(fixture(),run,None);generate_run(run,AuditBackend())
            m,p=verified_run(run);r=next(iter(m['requests'].values()))
            response=read_json(run/'validated'/f"{r['id']}.json")
            receipt=read_artifact(run/'generation-receipts'/f"{r['id']}.json")
            path=run/receipt['grounding']['path'];artifact=read_artifact(path)
            artifact['catalog'].append({'kind':'lecture','caption_ids':['c999'],'text':'Invented.'})
            write_artifact(path,artifact)
            with self.assertRaises(ValueError):verified_generation_usage(run,r,response)

    def test_metrics_separate_draft_and_accepted_grounding_availability(self):
        from explanations.expert_evaluate import score_line
        from explanations.expert_metrics import aggregate_expert
        p=fixture();context=target_context(p,'test.py:2')
        request={'line_evidence':{'test.py:2':{'context':context,'external':[],'allowed_caption_ids':list(p['captions'])}}}
        entry={'what':['SARSA uses a current estimate.'],'lecture':[{'text':'Supported.','quote':p['captions']['c2']['text'],'caption_ids':['c2'],'role':'primary'}],
               'external':[],'evidence_map':[{'note':0,'sources':[{'kind':'lecture','index':0}]}]}
        class Model:
            def json(self,*args,**kwargs):return {'claims':['SARSA uses a current estimate.']}
            def entail(self,pairs):return [.9 for _ in pairs]
        inventory={f'f{n}':{'text':p['captions'][cid]['text'],'kind':'mechanism','caption_ids':[cid],'external_ids':[]} for n,cid in enumerate(('c1','c2'))}
        reference={'code_facts':['Code meaning.'],'pedagogical_fact_ids':list(inventory)}
        row=score_line(Model(),'test.py:2',entry,request,reference,inventory,grounding_catalog=[{'kind':'lecture','caption_ids':['c2']}])
        report=aggregate_expert([row],[{'request_id':'r','input':1,'output':1}],['test.py:2'])
        self.assertEqual(report['metrics']['evidence_retrieval_recall']['micro'],1)
        metric=report['metrics']['grounding_evidence_retrieval_recall']
        self.assertEqual(metric['micro'],.5)
        self.assertEqual(metric['denominator'],2)

class PartialDraftTests(unittest.TestCase):
    def test_bounded_unfinished_private_draft_can_be_grounded_but_final_cannot(self):
        from explanations.qwen_pipeline import export_full,generate_run
        from explanations.import_outputs import verified_run
        from explanations.store import read_json
        class Backend(AuditBackend):
            partial_final=False
            def generate(self,jobs):
                for job in jobs:
                    if job['stage']=='draft':
                        self_outer.assertEqual(job['max_tokens'],512)
                        yield {'identity':self.identity,'prompt':job['prompt'],'response':'{"notes":[{"text":"Unfinished private draft',
                               'finish_reason':'length','input_tokens':100,'output_tokens':512}
                    else:
                        for call in super().generate([job]):
                            if self.partial_final:call['finish_reason']='length'
                            yield call
        self_outer=self
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);run=root/'full';export_full(fixture(),run,None)
            generate_run(run,Backend())
            m,p=verified_run(run)
            self.assertEqual(len(list((run/'validated').glob('*.json'))),2)
            bad=root/'bad';export_full(fixture(),bad,None);backend=Backend();backend.partial_final=True
            with self.assertRaises(ValueError):generate_run(bad,backend,rounds=1)
            self.assertFalse(list((bad/'validated').glob('*.json')))

class MixedSourceDiagnostics(unittest.TestCase):
    def test_error_identifies_exact_source_groups_for_repair(self):
        p=fixture();key='test.py:2';r={'id':'r','target_ids':[key],'line_evidence':{key:{
            'context':target_context(p,key),'external':[],'allowed_caption_ids':['c1','c2','c3']}}}
        catalog=evidence_catalog(p,r,[])
        with self.assertRaises(ValueError) as error:
            compile_grounded({'notes':[{'text':'A mixed note.','source_indices':[0,1]}]},catalog,r,p,{})
        message=str(error.exception)
        self.assertIn('[0]',message)
        self.assertIn('[1]',message)
        self.assertIn('code',message)
        self.assertIn('lecture',message)

class UnsupportedRankingTests(unittest.TestCase):
    def test_vague_algorithm_efficiency_rankings_are_revised(self):
        p=fixture();key='test.py:2';r={'id':'r','target_ids':[key],'line_evidence':{key:{
            'context':target_context(p,key),'external':[],'allowed_caption_ids':['c1','c2','c3']}}}
        catalog=evidence_catalog(p,r,[])
        with self.assertRaisesRegex(ValueError,'concrete|ranking|efficiency'):
            compile_grounded({'notes':[{'text':'This algorithm is more efficient than the other method.','source_indices':[0]}]},catalog,r,p,{})

class ConservativeWordingTests(unittest.TestCase):
    def compile_text(self,text):
        p=fixture();key='test.py:2';r={'id':'r','target_ids':[key],'line_evidence':{key:{
            'context':target_context(p,key),'external':[],'allowed_caption_ids':['c1','c2','c3']}}}
        return compile_grounded({'notes':[{'text':text,'source_indices':[0]}]},evidence_catalog(p,r,[]),r,p,{})['lines'][key]['what'][0]
    def test_keeps_the_mechanism_and_removes_a_vague_ranking_clause(self):
        text=self.compile_text('Key idea: The target combines the reward and a next-state estimate. This allows an early update, making it more efficient than another method.')
        self.assertIn('reward and a next-state estimate',text)
        self.assertIn('This allows an early update.',text)
        self.assertNotIn('more efficient',text)
    def test_drops_a_vague_pronoun_causal_policy_clause_without_adding_facts(self):
        text=self.compile_text('Key idea: The target uses a next-state estimate. This allows an update before termination, making it off-policy.')
        self.assertEqual(text,'Key idea: The target uses a next-state estimate. This allows an update before termination.')

class GenerationJsonTests(unittest.TestCase):
    def test_repairs_only_invalid_backslash_escapes_and_preserves_math(self):
        from explanations.qwen_grounding import parse_generation_json
        raw=r'{"notes":[{"text":"The target uses \\Q and \gamma plus \(x\).","source_indices":[0]}]}'
        result=parse_generation_json(raw)
        self.assertEqual(result['notes'][0]['text'],r'The target uses \Q and \gamma plus \(x\).')
    def test_preserves_existing_valid_json_escapes(self):
        import json
        from explanations.qwen_grounding import parse_generation_json
        value={'notes':[{'text':'First\nSecond \u03b3 and \\gamma with a "quote"','source_indices':[0]}]}
        self.assertEqual(parse_generation_json(json.dumps(value)),value)
    def test_does_not_accept_truncated_or_structurally_invalid_json(self):
        from explanations.qwen_grounding import parse_generation_json
        for raw in [r'{"notes":[{"text":"\gamma"',r'{"notes":unquoted}',r'{"notes":[0,]}']:
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse_generation_json(raw)
