import copy
import tempfile
import unittest
from pathlib import Path
from explanations.store import read_json,write_json,fingerprint
from explanations.local_pipeline import validate_prepared, fit_plan, validate_repaired
from explanations.local_pipeline_metrics import original_sources, pooled_metrics
from explanations.local_teaching import checked_completion
from explanations.local_repair import apply_repairs

def test_implementation_identity_includes_extracted_runtime_helpers():
    from explanations.local_pipeline import implementation_identity
    identity=implementation_identity()
    for name in ('generation_json.py','semantic_scoring.py','install.py','added_value.py','store.py'):
        assert 'explanations/'+name in identity
from explanations.tests.test_local_pipeline import prepared


class ReviewRegressionTests(unittest.TestCase):
    def test_prepared_inventory_cannot_omit_a_nonempty_source_line(self):
        p=prepared();p.pop('artifact_id',None);p['transcript_hash']=fingerprint(p['captions']);p['artifact_id']=fingerprint(p)
        validate_prepared(p)
        p['lines'].pop('rl.py:3');p.pop('artifact_id');p['artifact_id']=fingerprint(p)
        with self.assertRaisesRegex(ValueError,'inventory'):validate_prepared(p)

    def test_cpu_preflight_splits_before_any_model_calls(self):
        class Budget:
            def fits(self,instruction,payload,output):return len(payload['targets'])<=2
        p=prepared();groups,contexts,catalog,cores=fit_plan(p,{'passages':[]},Budget())
        self.assertEqual(sum(len(g['target_ids']) for g in groups),len(p['lines']))
        self.assertTrue(all(len(g['target_ids'])<=2 for g in groups))

    def test_synthesized_core_prose_is_not_original_evaluation_evidence(self):
        c={'V:1':{'kind':'code','text':'Synthesized answer.','code_source_id':'C:1'},
           'C:1':{'kind':'code','text':'x += alpha*(target-x)'}}
        result=original_sources(c,['V:1'])
        self.assertEqual(set(result),{'C:1'})
        self.assertNotIn('Synthesized',str(result))

    def test_rejected_completions_get_new_attempts_after_resume(self):
        class Runner:
            def __init__(self,p):self.output=p;self.prompts=[];self.n=0
            def complete(self,instruction,payload,tokens):
                self.prompts.append(instruction);self.n+=1
                return {'valid':self.n>2}
        with tempfile.TemporaryDirectory() as t:
            r=Runner(Path(t))
            def valid(v):
                if not v['valid']:raise ValueError('bad structure')
                return v
            with self.assertRaises(ValueError):checked_completion(r,'task',{},20,valid)
            self.assertTrue(checked_completion(r,'task',{},20,valid)['valid'])
            self.assertEqual(len(set(r.prompts)),3)

    def test_shared_unit_cannot_be_deleted_when_another_binding_loses_its_fact(self):
        units={'units':[{'id':'a','label':'Concept','text':'Important shared fact.','sources':['C:1']},
                        {'id':'b','label':'Concept','text':'Important shared fact.','sources':['C:1']},
                        {'id':'c','label':'Concept','text':'Another useful point.','sources':['C:1']}],
               'lines':{'x':{'unit_ids':['b','a']},'y':{'unit_ids':['a','c']}}}
        contexts={k:{'minimum_notes':1,'kind':'computation'} for k in ('x','y')}
        with self.assertRaisesRegex(ValueError,'shared'):
            apply_repairs(units,[{'unit':0,'action':'delete'}],[],contexts,{'C:1':{'kind':'code','text':'code'}})

    def test_semantic_duplicate_stays_redundant_when_binding_order_differs(self):
        u={'units':[{'id':'a','text':'Same fact.','sources':['C:1']},{'id':'b','text':'Equivalent wording.','sources':['C:1']}],
           'lines':{'x':{'unit_ids':['b','a']}}}
        j={'a':{'added_value':True,'faithful':True,'citation_correct':True,'duplicate_of':None},
           'b':{'added_value':True,'faithful':True,'citation_correct':True,'duplicate_of':'a'}}
        m=pooled_metrics(u,{'x':{'display':'code'}},j,{}, {'C:1':{}})
        self.assertEqual(m['qwen']['nonredundancy']['value'],.5)

class ArtifactBoundaryTests(unittest.TestCase):
    def test_repair_from_selected_cannot_be_reused_as_full(self):
        from explanations.tests.test_local_repair import fixture
        from explanations.local_repair import run_repair
        def unavailable(deadline):raise TimeoutError('No model in contract test')
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);source=root/'source';fixture(source)
            inputs=read_json(source/'inputs.json')
            inputs['contexts']['rl.py:1']['allowed_source_ids']=list(inputs['evidence'])
            write_json(source/'inputs.json',inputs)
            run_repair(source,root/'full',unavailable,1)
            validate_repaired(source,root/'full')
            inputs['method']='qwen_selected';write_json(source/'inputs.json',inputs)
            run_repair(source,root/'selected',unavailable,1)
            inputs['method']='full';write_json(source/'inputs.json',inputs)
            with self.assertRaisesRegex(ValueError,'exact draft/method'):
                validate_repaired(source,root/'selected')

    def test_extension_transcript_must_match_even_for_identical_code(self):
        from explanations.local_pipeline import install_full
        p=prepared();cards={k:{'what':['Concept: A supported insight.'],'lecture':[],
                            'primary_time':v['anchor']} for k,v in p['lines'].items()}
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);write_json(root/'data/rl.json',{'lecture':'rl','file':'rl.py','source':p['source'],
                                                       'transcript':[[999,'Different recording']]})
            with self.assertRaisesRegex(ValueError,'recording/transcript'):
                install_full('full',p,cards,root/'data',root/'out',{})

    def test_nested_repair_worker_inherits_pipeline_process_group(self):
        import os,sys
        from unittest.mock import patch
        from explanations.tests.test_local_repair import fixture
        from explanations.local_repair_budget import supervised_repair
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);fixture(root/'source');path=root/'group.txt'
            script='import os,pathlib; pathlib.Path('+repr(str(path))+').write_text(str(os.getpgrp())); raise SystemExit(7)'
            with patch.dict(os.environ,{'EDTRACE_PIPELINE_WORKER':'1'}):
                supervised_repair(root/'source',root/'out','/unused',2,
                                  worker_command=[sys.executable,'-c',script])
            self.assertEqual(int(path.read_text()),os.getpgrp())

class WriterRelevanceTests(unittest.TestCase):
    def test_distant_module_statements_are_separate_blocks(self):
        from explanations.local_pipeline import make_plan
        p=prepared();p['source']='import numpy as np\n'+p['source']+'\nfirst()\n'
        p['lines']={f'rl.py:{i}':{'line_number':i,'code':s,'hidden':False,'anchor':None,'step_indices':[]}
                    for i,s in enumerate(p['source'].splitlines(),1) if s.strip()}
        groups,_=make_plan(p)
        module=[g for g in groups if g['owner'].startswith('module:')]
        self.assertEqual(len(module),2)
        self.assertEqual(len(module[0]['target_ids']),1)
        self.assertEqual(len(module[1]['target_ids']),1)


class BindingCompilerTests(unittest.TestCase):
    def test_singleton_nested_range_is_lossless(self):
        from explanations.local_pipeline import expanded_targets
        self.assertEqual(expanded_targets([['T1']],3),[1])


class CompactEvidenceTests(unittest.TestCase):
    def test_sampler_top_p_is_part_of_the_cache_contract(self):
        from explanations.local_teaching import generation_signature,receipt_valid
        identity={'backend':'test','top_p':.9}
        receipt={'identity':identity,'prompt':'p'};receipt['receipt_hash']=fingerprint(receipt)
        self.assertTrue(receipt_valid(receipt,'p',identity))
        self.assertFalse(receipt_valid(receipt,'p',{**identity,'top_p':.2}))
        self.assertEqual(generation_signature({'backend':'test'})['top_p'],.9)

    def test_interrupted_local_receipt_does_not_block_fresh_completion(self):
        import json,sys,types
        from unittest.mock import patch
        from types import SimpleNamespace
        from explanations.local_teaching import LocalRunner,Deadline
        class Tokenizer:
            def encode(self,text,**kwargs):return list(text.encode())
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);r=LocalRunner.__new__(LocalRunner);r.output=root/'run';r.cache_root=root/'cache'
            r.deadline=Deadline(10);r.tokenizer=Tokenizer();r.calls=[];r.model=None
            r.mx=SimpleNamespace(get_peak_memory=lambda:0)
            r.identity={'backend':'test'};r.format_prompt=lambda instruction,payload:instruction+json.dumps(payload)
            prompt=r.format_prompt('task',{});receipt={'identity':r.identity,'prompt':prompt,'response':'',
                'finish_reason':'interrupted','input_tokens':len(prompt),'output_tokens':0,'wall_seconds':1}
            receipt['receipt_hash']=fingerprint(receipt)
            path=r.output/'calls'/(fingerprint([r.identity,prompt,20])+'.json');write_json(path,receipt)
            r.calls=[{'path':str(path),'cached':False,'receipt':receipt}]
            write_json(r.output/'call-access.json',{path.name:{'file':'calls/'+path.name,'fresh':True,
                'input_tokens':receipt['input_tokens'],'output_tokens':receipt['output_tokens']}})
            def stream(*args,**kwargs):
                yield SimpleNamespace(text='{"ok":true}',generation_tokens=7,finish_reason='stop')
            fake=types.ModuleType('mlx_lm');fake.stream_generate=stream
            sampling=types.ModuleType('mlx_lm.sample_utils');sampling.make_sampler=lambda **kwargs:None
            with patch.dict(sys.modules,{'mlx_lm':fake,'mlx_lm.sample_utils':sampling}):
                self.assertTrue(r.complete('task',{},20)['ok'])
            self.assertFalse(r.calls[-1]['cached'])
            self.assertEqual(read_json(path)['finish_reason'],'stop')
            self.assertTrue(any(read_json(p).get('receipt_hash')==receipt['receipt_hash'] for p in (r.output/'calls/unfinished').glob('*.json')))
            self.assertNotEqual(r.calls[0]['path'],str(path))
            self.assertEqual(read_json(r.calls[0]['path'])['receipt_hash'],receipt['receipt_hash'])
            access=read_json(r.output/'call-access.json')
            self.assertTrue(any(key.startswith('unfinished/') for key in access))

    def test_exact_raw_call_cache_survives_non_generation_implementation_changes(self):
        import json
        from explanations.local_teaching import LocalRunner,Deadline,generation_signature
        class Tokenizer:
            def encode(self,text,**kwargs):return list(text.encode())
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);r=LocalRunner.__new__(LocalRunner);r.output=root/'run';r.cache_root=root/'cache'
            r.deadline=Deadline(10);r.tokenizer=Tokenizer();r.calls=[]
            r.identity={'backend':'local_mlx','model_path':'/fake','revision':'r','thinking':False,
                        'temperature':.3,'mlx_lm':'test','implementation':'new-parser'}
            r.format_prompt=lambda instruction,payload:instruction+json.dumps(payload)
            prompt=r.format_prompt('task',{});identity={**r.identity,'implementation':'old-parser'}
            receipt={'identity':identity,'prompt':prompt,'response':'{"ok":true}','finish_reason':'stop',
                     'input_tokens':len(prompt),'output_tokens':5,'wall_seconds':1}
            receipt['receipt_hash']=fingerprint(receipt)
            write_json(r.cache_root/(fingerprint([generation_signature(identity),prompt])+'.json'),receipt)
            self.assertTrue(r.complete('task',{},20)['ok']);self.assertTrue(r.calls[0]['cached'])
            path=next((r.output/'calls').glob('*.json'));tampered=read_json(path);tampered['response']='changed';write_json(path,tampered)
            with self.assertRaisesRegex(ValueError,'receipt'):r.complete('task',{},20)


class CompleteMetricProvenanceTests(unittest.TestCase):
    def test_duplicate_cluster_counts_once_without_unbound_ancestor(self):
        u={'units':[{'id':k,'text':k,'sources':['C:1']} for k in ('a','b','c')],
           'lines':{'x':{'unit_ids':['c','b']}}}
        j={k:{'added_value':True,'faithful':True,'citation_correct':True,
              'duplicate_of':'a' if k!='a' else None} for k in ('a','b','c')}
        self.assertEqual(pooled_metrics(u,{'x':{'display':'code'}},j,{}, {'C:1':{}})['qwen']['nonredundancy']['value'],.5)

    def test_original_caption_reference_is_available_in_joined_passage(self):
        u={'units':[{'id':'a','text':'A fact.','sources':['P:1,2']}],
           'lines':{'x':{'unit_ids':['a']}}}
        c={'x':{'display':'code','writer_source_ids':['P:1,2']}}
        refs={'x':[{'id':'r','sources':['L:2']}]}
        sources={'L:2':{'kind':'lecture','caption_ids':['2']},
                 'P:1,2':{'kind':'lecture','caption_ids':['1','2']}}
        self.assertEqual(pooled_metrics(u,c,{},refs,sources)['deterministic']['reference_evidence_availability']['value'],1)
