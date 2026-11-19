"""Contracts for independent Qwen generation and source-bound citations."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from explanations.qwen_backend import endpoint_configuration, resolve_backend, check_budget
from explanations.qwen_pipeline import bind_response, export_pilot, export_full, reuse_references, generate_run, verified_generation_usage
from explanations.atomic_evaluate import read_artifact, write_artifact
from explanations.expert_notes import verified_experiment
from explanations.import_outputs import verified_run, validate_response
from test_expert_notes import fixture


def transport_output(job,entry):
    if job.get('stage')=='ground':
        return {'notes':[{'text':text,'source_indices':[0]} for text in entry['what']]}
    return entry


class BackendTests(unittest.TestCase):
    def test_no_config_uses_local_without_network(self):
        factory=Mock(return_value='local')
        remote=Mock()
        self.assertEqual(resolve_backend({},factory,remote),'local')
        remote.assert_not_called()
    def test_bad_remote_uses_local_and_secrets_not_exposed(self):
        env={'LLM_BASE_URL':'https://example.com/v1','LLM_API_KEY':'private-key','LLM_MODEL':'qwen'}
        config=endpoint_configuration(env)
        remote=Mock(side_effect=RuntimeError('failure private-key'))
        self.assertEqual(resolve_backend(env,lambda:'local',remote),'local')
        self.assertNotIn('private-key',json.dumps(config.public()))
    def test_context_budget_reserves_output(self):
        check_budget(30000,2000,32768)
        with self.assertRaises(ValueError):check_budget(31000,2000,32768)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.p=fixture()
        self.entry={'what':['Mechanism: SARSA uses a current estimate.'],'lecture':[
            {'text':'SARSA uses an estimate.','caption_ids':['c2'],'role':'primary'}],
            'external':[],'evidence_map':[{'note':0,'sources':[{'kind':'lecture','index':0}]}],
            'support_state':'lecture_supported'}
    def test_binding_uses_original_caption_not_generated_quote_or_time(self):
        request={'id':'r','target_ids':['test.py:2'],'line_evidence':{'test.py:2':{
            'allowed_caption_ids':['c1','c2','c3'],'context':{'nearby_caption_ids':['c2']},'external':[]}}}
        entry=copy.deepcopy(self.entry);entry['lecture'][0].update(t=999,quote='wrong transcription')
        result=bind_response(entry,request,self.p,{'model':'qwen','temperature':0,'top_p':1})
        self.assertEqual(result['lines']['test.py:2']['lecture'][0]['quote'],self.p['captions']['c2']['text'])
        self.assertEqual(result['lines']['test.py:2']['lecture'][0]['t'],110)
        entry['lecture'][0]['caption_ids']=['c999']
        with self.assertRaises(ValueError):bind_response(entry,request,self.p,{})
        entry['lecture'][0]['caption_ids']=['c3']
        with self.assertRaises(ValueError):bind_response(entry,request,self.p,{})
    def test_export_pilot_keeps_all_full_captions_and_selected_policy(self):
        from explanations.expert_notes import export_pair
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);original=root/'original';selector=Mock()
            selector.json.return_value={'selected':[],'no_relevant_candidates':True}
            export_pair(self.p,original,selector,None,list(self.p['lines']))
            pair=root/'qwen';export_pilot(original,pair)
            spec=verified_experiment(pair)
            self.assertEqual(spec['plan']['target_ids'],list(self.p['lines']))
            for method in ('full','qwen_selected'):
                manifest,p=verified_run(pair/method)
                self.assertEqual(len(manifest['requests']),2)
                r=next(iter(manifest['requests'].values()));prompt=(pair/method/r['prompt_file']).read_text()
                self.assertIn('FINAL LENGTH RULE',prompt.rsplit('Read nearby_speech',1)[-1])
                self.assertIn('at most 25 words',prompt.rsplit('Read nearby_speech',1)[-1])
                if method=='full':
                    for cid in self.p['captions']:self.assertIn(f'[{cid} @',prompt)
                    self.assertIn(self.p['captions']['c2']['text'],prompt.split('ONE TARGET, PRIMARY CONTEXT',1)[1])
                else:self.assertNotIn('[c4 @',prompt)
                response=bind_response(self.entry,r,p,{'model':'qwen','temperature':0,'top_p':1})
                self.assertEqual(validate_response(response,r,p),[])
            with self.assertRaises(ValueError):export_pilot(original,pair)
    def test_full_export_contains_every_visible_target_and_no_selector_needed(self):
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(self.p,run,None)
            m,p=verified_run(run)
            self.assertEqual(len(m['requests']),2)
            self.assertEqual({k for r in m['requests'].values() for k in r['target_ids']},set(self.p['lines']))
            self.assertEqual(m['method'],'full')

    def test_generation_is_resumable_and_receipts_detect_tampering(self):
        from explanations.expert_notes import export_pair
        class Backend:
            identity={'backend':'test','model':'qwen','model_snapshot':'test','temperature':0,'top_p':1,'seed':0}
            def __init__(self,entry):self.entry=entry;self.count=0
            def generate(self,jobs):
                for job in jobs:
                    self.count+=1
                    yield {'identity':self.identity,'prompt':job['prompt'],'response':json.dumps(transport_output(job,self.entry)),'finish_reason':'stop','input_tokens':100,'output_tokens':50}
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(self.p,run,None)
            # Code-only entry works for every target, without invented citations.
            entry={'what':['Mechanism: A source-grounded note.'],'lecture':[],'external':[],
                   'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}],'support_state':'code_only'}
            backend=Backend(entry);generate_run(run,backend)
            self.assertEqual(backend.count,4)
            generate_run(run,backend);self.assertEqual(backend.count,4)
            m,p=verified_run(run);r=next(iter(m['requests'].values()))
            response=json.loads((run/'validated'/f"{r['id']}.json").read_text())
            self.assertEqual(verified_generation_usage(run,r,response)['input'],200)
            digest=read_artifact(run/'generation-receipts'/f"{r['id']}.json")['call_hashes'][0]
            call=run/'generation-calls'/f'{digest}.json';value=json.loads(call.read_text());value['input_tokens']=999;call.write_text(json.dumps(value))
            with self.assertRaises(ValueError):verified_generation_usage(run,r,response)

    def test_reference_reuse_rejects_changed_sources(self):
        from explanations.expert_notes import export_pair
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);original=root/'original';selector=Mock()
            selector.json.return_value={'selected':[],'no_relevant_candidates':True}
            export_pair(self.p,original,selector,None,list(self.p['lines']))
            export_pilot(original,root/'qwen');old=verified_experiment(original)
            write_artifact(root/'refs/references.json',{'status':'complete','experiment_hash':old['artifact_hash'],
                'identity':'source-only','source_hash':'s','transcript_hash':'t','target_ids':list(self.p['lines']),
                'lines':{},'inventory':{}})
            ref=reuse_references(root/'refs',original,root/'qwen',root/'newrefs')
            self.assertIn('reference_reuse',ref)
            write_artifact(root/'refs/references.json',{**read_artifact(root/'refs/references.json'),'source_hash':'changed'})
            with self.assertRaises(ValueError):reuse_references(root/'refs',original,root/'qwen',root/'badrefs')

    def test_partial_generation_cannot_replace_installed_bundle(self):
        from explanations.install import install
        from explanations.store import source_hash,write_json,fingerprint
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);run=root/'full';prepared=copy.deepcopy(self.p);prepared['source_hash']=source_hash(prepared['source'])
            export_full(prepared,run,None)
            data=root/'data';write_json(data/'test.json',{'file':'test.py','source':prepared['source']})
            old={'lines':{'2':{'what':['Keep existing notes']}}};old['artifact_id']=fingerprint(old)
            write_json(data/'explanations/test.json',old)
            with self.assertRaises(FileNotFoundError):install(run,root/'out',data,'User authorized full replacement')
            self.assertEqual(json.loads((data/'explanations/test.json').read_text()),old)

    def test_metrics_use_verified_actual_tokens_including_retries(self):
        from unittest.mock import patch
        from explanations.expert_evaluate import generation_tokens
        models=Mock()
        with patch('explanations.qwen_pipeline.verified_generation_usage',return_value={'request_id':'r','input':234,'output':56}):
            result=generation_tokens(Path('unused'),{'id':'r'}, {},models)
        self.assertEqual(result,{'request_id':'r','input':234,'output':56})
        models.token_count.assert_not_called()

    def test_pair_pins_backend_even_when_model_names_match(self):
        from explanations.expert_notes import export_pair
        class Backend:
            identity={'backend':'local_mlx','model':'same-name','temperature':0,'top_p':1,'seed':0}
            def generate(self,jobs):
                for job in jobs:yield {'identity':self.identity,'prompt':job['prompt'],'response':json.dumps(transport_output(job,{'what':['Key idea: Note.'],'lecture':[],'external':[],'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}]})),'finish_reason':'stop','input_tokens':10,'output_tokens':20}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);selector=Mock();selector.json.return_value={'selected':[],'no_relevant_candidates':True}
            export_pair(self.p,root/'old',selector,None,list(self.p['lines']));export_pilot(root/'old',root/'pair')
            backend=Backend();generate_run(root/'pair/full',backend)
            backend.identity={**backend.identity,'backend':'compatible_endpoint'}
            with self.assertRaisesRegex(ValueError,'backend'):generate_run(root/'pair/qwen_selected',backend)

    def test_interrupted_import_recovers_receipt_without_regeneration(self):
        from unittest.mock import patch
        class Backend:
            identity={'backend':'test','model':'qwen','temperature':0,'top_p':1,'seed':0}
            def __init__(self):self.calls=0
            def generate(self,jobs):
                for job in jobs:
                    self.calls+=1
                    yield {'identity':self.identity,'prompt':job['prompt'],'response':json.dumps(transport_output(job,{'what':['Key idea: Note.'],'lecture':[],'external':[],'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}]})),'finish_reason':'stop','input_tokens':10,'output_tokens':20}
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(self.p,run,None);backend=Backend()
            with patch('explanations.qwen_pipeline.import_response',side_effect=RuntimeError('simulated interruption')):
                with self.assertRaises(RuntimeError):generate_run(run,backend)
            self.assertTrue(list((run/'generation-receipts').glob('*.json')))
            generate_run(run,backend)
            self.assertEqual(backend.calls,4)  # one recovered, second target draft + grounding

    def test_retry_cursor_advances_after_a_failed_invocation(self):
        class Backend:
            identity={'backend':'test','model':'qwen','temperature':0,'top_p':1,'seed':0}
            def __init__(self):self.prompts=[]
            def generate(self,jobs):
                for job in jobs:
                    self.prompts.append(job['prompt'])
                    yield {'identity':self.identity,'prompt':job['prompt'],'response':'bad JSON','finish_reason':'stop','input_tokens':10,'output_tokens':20}
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(self.p,run,None);backend=Backend()
            for _ in range(2):
                with self.assertRaises(ValueError):generate_run(run,backend,rounds=1)
            self.assertNotEqual(backend.prompts[0],backend.prompts[2])
            self.assertTrue(list((run/'attempts').glob('*.1.json')))


class RemoteContracts(unittest.TestCase):
    def test_probe_rejects_wrong_model_or_missing_usage(self):
        from unittest.mock import patch
        from explanations.qwen_backend import RemoteGenerator,Endpoint
        with tempfile.TemporaryDirectory() as temp:
            generator=RemoteGenerator(Endpoint('https://example.com/v1','secret','qwen'),temp)
            response={'model':'different','choices':[{'message':{'content':'{"ready":true}'},'finish_reason':'stop'}],'usage':{'prompt_tokens':10,'completion_tokens':5}}
            with patch.object(generator,'_call',return_value=response):
                with self.assertRaises(ValueError):generator.probe()
            response['model']='qwen';response['usage']={}
            with patch.object(generator,'_call',return_value=response):
                with self.assertRaises(ValueError):generator.probe()

class InstallationReceiptTests(unittest.TestCase):
    def test_structurally_valid_entries_without_qwen_receipts_cannot_install(self):
        from explanations.bundle import collect_lines
        from explanations.import_outputs import import_response
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'full';export_full(fixture(),run,None);m,p=verified_run(run)
            for request in m['requests'].values():
                entry={'what':['Key idea: Source-grounded note.'],'lecture':[],'external':[],
                       'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}],'support_state':'code_only'}
                self.assertTrue(import_response(run,{'request_id':request['id'],'lines':{request['target_ids'][0]:entry}})['valid'])
            with self.assertRaisesRegex(ValueError,'receipt'):collect_lines(run,'C',m,p)

class SimpleNoteTransportTests(unittest.TestCase):
    def test_notes_compile_to_standard_evidence_without_model_indices(self):
        p=fixture();r={'id':'r','target_ids':['test.py:2'],'line_evidence':{'test.py:2':{
            'allowed_caption_ids':['c1','c2','c3'],'context':{'nearby_caption_ids':['c2']},
            'external':[{'id':'book','text':'SARSA evaluates the current policy.','section':'6.4'}]}}}
        value={'notes':[{'text':'Mechanism: SARSA uses a current estimate.','caption_ids':['c2']},
                        {'text':'It evaluates the current policy.','caption_ids':[],'external_id':'book'},
                        {'text':'The displayed statement contrasts two algorithms.','caption_ids':[]}]}
        result=bind_response(value,r,p,{})['lines']['test.py:2']
        self.assertEqual(len(result['what']),3)
        self.assertEqual([x['sources'][0]['kind'] for x in result['evidence_map']],['lecture','external','code'])
        self.assertEqual(result['lecture'][0]['quote'],p['captions']['c2']['text'])
        self.assertTrue(result['what'][1].startswith('[Textbook]'))
        self.assertEqual(result['external'][0]['source_id'],'book')
        value['notes'][0]['external_id']='book'
        with self.assertRaises(ValueError):bind_response(value,r,p,{})

class Qwen3FormattingTests(unittest.TestCase):
    def test_generation_template_disables_thinking_for_json_output(self):
        from explanations.qwen_backend import LocalGenerator
        backend=LocalGenerator.__new__(LocalGenerator)
        backend.tokenizer=Mock();backend.tokenizer.apply_chat_template.return_value='chat';backend.tokenizer.encode.return_value=[1,2,3]
        backend.context_tokens=32768;backend.output=Path('/tmp/qwen-test');backend.identity={'model':'qwen3'}
        backend.request({'prompt':'Write notes.','max_tokens':20})
        self.assertIs(backend.tokenizer.apply_chat_template.call_args.kwargs.get('enable_thinking'),False)

class GeneratorDownloadTests(unittest.TestCase):
    def test_complete_pinned_model_cache_needs_no_network(self):
        from unittest.mock import patch
        from explanations.qwen_backend import generator_snapshot,GENERATOR_MODEL,GENERATOR_REVISION
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/('models--'+GENERATOR_MODEL.replace('/','--'))/'snapshots'/GENERATOR_REVISION
            p.mkdir(parents=True)
            for name in ('config.json','tokenizer.json','model.safetensors'):(p/name).write_text('{}')
            download=Mock(side_effect=AssertionError('No network needed'))
            with patch.dict('sys.modules',{'huggingface_hub':Mock(snapshot_download=download)}):
                self.assertEqual(generator_snapshot(Path(temp)),p)
            download.assert_not_called()
