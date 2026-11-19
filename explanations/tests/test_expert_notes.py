import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from explanations.expert_evidence import target_context, retrieve_candidates, select_after_retrieval, select_external
from explanations.expert_notes import export_pair, pair_status, import_return, evaluation_preflight
from explanations.expert_metrics import aggregate_expert
from explanations.store import read_json, write_json
from explanations.atomic_evaluate import write_artifact, read_artifact
from explanations.expert_evaluate import evaluate, render_table, freeze_references, score_line
from explanations.book_section import extract_section
from explanations.web_evidence import fetch_passage
from explanations.expert_document import latex_escape, publish_document
from explanations.expert_contract import validate_expert_entry
from explanations.bundle import preview_bundle


def fixture():
    source='def main():\n    text("SARSA: on-policy, bootstrapping")\n    x = 1\n'
    return {'lecture':'test','file':'test.py','recording_id':'test','source':source,
            'source_hash':'s','transcript_hash':'t','config':{'seed':221},
            'captions':{'c1':{'start':100,'text':'Monte Carlo waits until the episode ends.'},
                        'c2':{'start':110,'text':'SARSA uses a current estimate of future return.'},
                        'c3':{'start':120,'text':'Q-learning instead uses the best next action.'},
                        'c4':{'start':900,'text':'An earlier on-policy definition.'}},
            'lines':{'test.py:2':{'line_number':2,'code':'    text("SARSA: on-policy, bootstrapping")',
                                 'hidden':False,'anchor':110,'step_indices':[99],'visits':[]},
                     'test.py:3':{'line_number':3,'code':'    x = 1','hidden':False,'anchor':120,
                                 'step_indices':[100],'visits':[]}},
            'groups':[{'id':'g0','target_ids':['test.py:2','test.py:3']}]}


class ExpertEvidenceTests(unittest.TestCase):
    def test_introduction_calls_are_teaching_transitions_not_runtime_filler(self):
        p=fixture();p['source']='def main():\n    introduce_model_free_monte_carlo()\n    x = 1\n'
        p['lines']['test.py:2']['code']='    introduce_model_free_monte_carlo()'
        context=target_context(p,'test.py:2')
        self.assertEqual(context['kind'],'section_introduction')
        self.assertEqual(context['teaching_role'],'introduction')
    def test_summary_role_is_not_lost_because_source_line_is_early(self):
        p=fixture();p['source']='def main():\n    text("Summary:")\n    text("SARSA: on-policy")\n'
        p['lines']['test.py:3']['code']='    text("SARSA: on-policy")'
        self.assertEqual(target_context(p,'test.py:3')['teaching_role'],'recap')

    def test_book_section_is_not_attached_to_unrelated_lines(self):
        section={'kind':'book_section','topics':['Sarsa'],'passages':[
            {'id':'b','text':'SARSA evaluates the current policy from experience.'}]}
        p=fixture();context=target_context(p,'test.py:3')
        context['neighbors']=[];context['scope']=[]
        self.assertEqual(select_external(section,context),[])
        self.assertEqual(len(select_external(section,target_context(p,'test.py:2'))),1)

    def test_display_and_execution_context_are_not_confused(self):
        context=target_context(fixture(),'test.py:2')
        self.assertEqual(context['kind'],'presentation_text')
        self.assertEqual(context['display'],'SARSA: on-policy, bootstrapping')
        self.assertEqual(context['anchor'],110)
        self.assertEqual(context['execution_steps'],[99])
        self.assertEqual(context['nearby_caption_ids'],['c1','c2','c3'])
        self.assertEqual(target_context(fixture(),'test.py:3')['kind'],'computation')

    def test_qwen_receives_candidates_not_the_full_transcript(self):
        prepared=fixture();context=target_context(prepared,'test.py:2')
        candidates=[{'id':'p1','caption_ids':['c4'],'text':'An earlier on-policy definition.'}]
        model=Mock();model.json.return_value={'selected':[{'candidate_index':0,'role':'definition'}]}
        result=select_after_retrieval(model,context,candidates)
        self.assertEqual(result[0]['caption_ids'],['c4'])
        payload=model.json.call_args.args[1]
        self.assertNotIn('transcript',payload)
        self.assertEqual(payload['candidates'],[{'candidate_index':0,'text':candidates[0]['text']}])

    def test_qwen_cannot_invent_ids_or_replace_primary_time(self):
        context=target_context(fixture(),'test.py:2')
        model=Mock();model.json.return_value={'selected':[{'span_id':'invented','role':'definition'}]}
        with self.assertRaises(ValueError):select_after_retrieval(model,context,[{'id':'p1','text':'A passage.'}])
        self.assertEqual(context['anchor'],110)

    def test_compact_qwen_indices_preserve_selection_without_inventing_roles(self):
        model=Mock();model.json.return_value={'selected':[0,1]}
        candidates=[{'id':'p10','text':'First.'},{'id':'p20','text':'Second.'}]
        rows=select_after_retrieval(model,target_context(fixture(),'test.py:2'),candidates)
        self.assertEqual([r['id'] for r in rows],['p10','p20'])
        self.assertTrue(all(r['role']=='supplementary' for r in rows))


class ExpertRunTests(unittest.TestCase):
    def make_pair(self,directory):
        prepared=fixture()
        selector=Mock();selector.json.return_value={'selected':[],'no_relevant_candidates':True}
        export_pair(prepared,directory,selector,section=None,target_ids=list(prepared['lines']))
        return prepared

    def response(self,directory,method='full'):
        run=directory/method
        manifest=read_json(run/'manifest.json')
        request=next(iter(manifest['requests'].values()))
        output={'request_id':request['id'],'lines':{}}
        for key in request['target_ids']:
            output['lines'][key]={'what':['Key idea: A supported explanatory statement.'],
                'lecture':[],'external':[],'evidence_map':[{'note':0,'sources':[{'kind':'code'}]}],
                'support_state':'code_only'}
        return output

    def test_export_is_paired_and_preserves_primary_context(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)/'pair';self.make_pair(directory)
            packets=[]
            for method in ('full','qwen_selected'):
                manifest=read_json(directory/method/'manifest.json')
                r=next(iter(manifest['requests'].values()))
                packet=read_json(directory/method/r['evidence_file'])
                packets.append(packet)
                prompt=(directory/method/r['prompt_file']).read_text()
                self.assertIn('expert notes',prompt)
                self.assertIn('Do not explain rendering mechanics',prompt)
                self.assertIn('110',prompt)
                self.assertTrue((directory/method/'response-templates/g0.r0.json').exists())
            for key in packets[0]['targets']:
                self.assertEqual(packets[0]['targets'][key]['context'],packets[1]['targets'][key]['context'])
                self.assertEqual(packets[0]['targets'][key]['external'],packets[1]['targets'][key]['external'])
            self.assertEqual(set(pair_status(directory)),{'full','qwen_selected'})

    def test_import_checks_provenance_and_evidence_role(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)/'pair';self.make_pair(directory)
            response=self.response(directory)
            entry=response['lines']['test.py:2']
            entry['what']=['Function: Displays a summary bullet.']
            self.assertFalse(import_return(directory,response)['valid'])
            entry['what']=['Key idea: An explanation.']
            entry['lecture']=[{'text':'Earlier definition.','caption_ids':['c4'],'t':900,
                               'quote':'An earlier on-policy definition.','role':'primary'}]
            entry['support_state']='lecture_supported'
            entry['evidence_map']=[{'note':0,'sources':[{'kind':'lecture','index':0}]}]
            report=import_return(directory,response)
            self.assertFalse(report['valid'])
            self.assertTrue(any('primary' in e for e in report['errors']))
            entry['lecture'][0]['role']='background'
            self.assertTrue(import_return(directory,response)['valid'])

    def test_no_evaluation_before_both_methods_are_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)/'pair';self.make_pair(directory)
            with self.assertRaises(ValueError):evaluation_preflight(directory)
            self.assertTrue(import_return(directory,self.response(directory))['valid'])
            with self.assertRaises(ValueError):evaluation_preflight(directory)
            self.assertTrue(import_return(directory,self.response(directory,'qwen_selected'))['valid'])
            self.assertEqual(len(evaluation_preflight(directory)['full']['outputs']),2)

    def test_bad_root_json_is_preserved_and_validated_edits_are_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)/'pair';self.make_pair(directory)
            with self.assertRaises(ValueError):import_return(directory,[])
            self.assertEqual(len(list((directory/'unassigned-returns').glob('*.json'))),1)
            response=self.response(directory);import_return(directory,response)
            path=directory/'full/validated'/f"{response['request_id']}.json"
            response['lines']['test.py:2']['what']=['A different valid-looking note.']
            write_json(path,response)
            with self.assertRaisesRegex(ValueError,'receipt'):pair_status(directory)

    def test_evaluator_waits_before_loading_models(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)/'pair';self.make_pair(directory)
            with patch('explanations.expert_evaluate.LocalModels') as models:
                with self.assertRaises(ValueError):evaluate(directory,Path(temp)/'refs',Path(temp)/'out',Path(temp)/'cache')
                models.assert_not_called()
                self.assertFalse((Path(temp)/'out').exists())

    def test_scoring_reaggregation_table_and_publication_guard(self):
        class Model:
            identity={'test':'fixture'}
            def json(self,instruction,payload,max_tokens=1000):return {'claims':[payload['bullet']]}
            def entail(self,pairs):return [.9 for _ in pairs]
            def token_count(self,text):return len(text.split())
            def close(self):pass
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory)
            for method in ('full','qwen_selected'):self.assertTrue(import_return(directory,self.response(directory,method))['valid'])
            spec=read_artifact(directory/'experiment.json')
            refs=root/'refs'
            write_artifact(refs/'references.json',{'status':'complete','experiment_hash':spec['artifact_hash'],
                'source_hash':'s','transcript_hash':'t',
                'target_ids':spec['plan']['target_ids'],
                'lines':{k:{'code_facts':['A code fact.'],'pedagogical_fact_ids':['f1']} for k in spec['plan']['target_ids']},
                'inventory':{'f1':{'text':'A teaching fact.','kind':'definition','caption_ids':['c2'],'external_ids':[]}}})
            with patch('explanations.expert_evaluate.LocalModels',return_value=Model()):
                reports=evaluate(directory,refs,root/'out',root/'cache')
            self.assertTrue(all(r['status']=='complete' for r in reports.values()))
            render_table(directory,root/'out',root/'table.tex')
            self.assertIn('Explanatory-fact recall',(root/'table.tex').read_text())
            with self.assertRaisesRegex(ValueError,'Pilot results'):
                render_table(directory,root/'out',root/'table.tex',update_document=True)
            row_path=next((root/'out/full/lines').glob('*.json'))
            row=read_artifact(row_path);row['claims'][0]['code_support']=0
            write_artifact(row_path,row)
            with self.assertRaises(ValueError):render_table(directory,root/'out',root/'table.tex')

    def test_independent_reference_pass_never_reads_returns_or_selection_packets(self):
        class Model:
            identity={'test':'references'}
            def __init__(self):self.payloads=[]
            def json(self,instruction,payload,max_tokens=1000):
                self.payloads.append(payload)
                if 'target' in payload:return {'code_facts':['Code meaning.'],'pedagogical_fact_ids':[]}
                return {'facts':[{'text':'A teaching fact.','kind':'definition','caption_ids':['c2'],'external_ids':[]}]}
            def entail(self,pairs):return [.9 for _ in pairs]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory)
            model=Model();freeze_references(directory,root/'refs',model)
            refs=read_artifact(root/'refs/references.json')
            self.assertEqual(refs['status'],'complete')
            self.assertTrue(all('outputs' not in p and 'selections' not in p and 'supplements' not in p for p in model.payloads))

    def test_reference_retry_identifies_missing_caption_provenance(self):
        class Model:
            identity={'test':'retry-provenance'}
            def __init__(self):self.instructions=[]
            def json(self,instruction,payload,max_tokens=1000):
                if 'target' in payload:return {'code_facts':['Code meaning.'],'pedagogical_fact_indices':[]}
                self.instructions.append(instruction)
                if len(self.instructions)==1:
                    return {'facts':[{'text':'Uncited claim.','kind':'definition','caption_ids':[]}]}
                if 'Invalid caption provenance' not in instruction:raise AssertionError('Retry lacks actual validation error')
                return {'facts':[{'text':'SARSA uses a current estimate.','kind':'mechanism','caption_ids':['c2']}]}
            def entail(self,pairs):return [.9 for _ in pairs]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory)
            freeze_references(directory,root/'refs',Model())
            facts=read_artifact(root/'refs/references.json')['inventory']
            self.assertEqual(len(facts),1)
            self.assertEqual(next(iter(facts.values()))['caption_ids'],['c2'])

    def test_reference_sparse_caption_selection_includes_intervening_source(self):
        class Model:
            identity={'test':'sparse-provenance'}
            def __init__(self):self.premises=[]
            def json(self,instruction,payload,max_tokens=1000):
                if 'target' in payload:return {'code_facts':['Code meaning.'],'pedagogical_fact_indices':[]}
                return {'facts':[{'text':'The algorithms use different return targets.','kind':'comparison','caption_ids':['c1','c3']}]}
            def entail(self,pairs):self.premises.extend(p for p,h in pairs);return [.9 for _ in pairs]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory);model=Model()
            freeze_references(directory,root/'refs',model)
            fact=next(iter(read_artifact(root/'refs/references.json')['inventory'].values()))
            self.assertEqual(fact['caption_ids'],['c1','c2','c3'])
            self.assertEqual(fact['extracted_caption_ids'],['c1','c3'])
            self.assertIn('SARSA uses a current estimate',model.premises[0])

    def test_reference_unknown_caption_is_not_expanded_into_valid_evidence(self):
        model=Mock(identity={'test':'unknown-caption'})
        model.json.return_value={'facts':[{'text':'An invented claim.','kind':'definition','caption_ids':['c1','c999']}]}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory)
            with self.assertRaisesRegex(ValueError,'Invalid caption provenance'):
                freeze_references(directory,root/'refs',model)
            self.assertFalse((root/'refs/references.json').exists())

    def test_reference_rejects_bad_facts_without_discarding_valid_neighbors(self):
        class Model:
            identity={'test':'fact-isolation'}
            def json(self,instruction,payload,max_tokens=1000):
                if 'target' in payload:return {'code_facts':['Code meaning.'],'pedagogical_fact_indices':[]}
                return {'facts':[
                    {'text':'An uncited claim.','kind':'definition','caption_ids':[]},
                    {'text':'A fact with an invented source.','kind':'definition','caption_ids':['c999']},
                    {'text':'Invalid category.','kind':'option','caption_ids':['c1']},
                    {'text':'SARSA uses a current estimate.','kind':'mechanism','caption_ids':['c2']}]}
            def entail(self,pairs):return [.9 for _ in pairs]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory)
            freeze_references(directory,root/'refs',Model())
            chunk=read_artifact(root/'refs/inventory_chunks/lecture-0000.json')
            self.assertEqual(len(chunk['facts']),1)
            self.assertEqual(len(chunk['rejected']),3)
            self.assertTrue(all('reason' in fact for fact in chunk['rejected']))
            self.assertEqual(next(iter(chunk['facts'].values()))['caption_ids'],['c2'])

    def test_external_inventory_prompt_uses_external_citation_schema(self):
        class Model:
            identity={'test':'external-schema'}
            def json(self,instruction,payload,max_tokens=1000):
                if 'target' in payload:return {'code_facts':['Code meaning.'],'pedagogical_fact_indices':[]}
                if payload['external']:
                    if '"caption_ids":[],"external_ids":["book..."]' not in instruction:
                        raise AssertionError('External extraction example incorrectly cites captions')
                    return {'facts':[{'text':'SARSA evaluates the current policy.','kind':'definition','caption_ids':[],'external_ids':['book']}]}
                return {'facts':[{'text':'SARSA uses a current estimate.','kind':'mechanism','caption_ids':['c2']}]}
            def entail(self,pairs):return [.9 for _ in pairs]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';prepared=fixture()
            section={'status':'complete','kind':'book_section','section':'6.4','topics':['SARSA'],'passages':[{'id':'book','text':'SARSA evaluates the current policy.'}]}
            selector=Mock();selector.json.return_value={'selected':[],'no_relevant_candidates':True}
            export_pair(prepared,directory,selector,section,list(prepared['lines']))
            freeze_references(directory,root/'refs',Model())
            facts=read_artifact(root/'refs/references.json')['inventory']
            self.assertEqual(sum(bool(f['external_ids']) for f in facts.values()),1)

    def test_reference_failure_never_publishes_successfully_empty_facts(self):
        model=Mock(identity={'test':'failed-references'})
        model.json.return_value={'facts':[]}
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair';self.make_pair(directory)
            with self.assertRaises(ValueError):freeze_references(directory,root/'refs',model)
            self.assertFalse((root/'refs/references.json').exists())

    def test_bundle_handoff_uses_frozen_external_urls_not_generated_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);directory=root/'pair'
            write_artifact(root/'section.json',{'status':'complete','kind':'book_section','section':'6.4','topics':['SARSA'],
                'passages':[{'id':'book','text':'SARSA evaluates the current policy.',
                             'url':'https://example.com/verified-book.pdf','section':'6.4','pdf_page':151}]})
            selector=Mock();selector.json.return_value={'selected':[],'no_relevant_candidates':True}
            export_pair(fixture(),directory,selector,read_artifact(root/'section.json'),list(fixture()['lines']))
            response=self.response(directory)
            response['lines']['test.py:2']={'what':['[Textbook] SARSA evaluates the current policy.'],
                'lecture':[],'external':[{'source_id':'book','text':'Policy evaluation.','quote':'SARSA evaluates the current policy.'}],
                'evidence_map':[{'note':0,'sources':[{'kind':'external','index':0}]}],'support_state':'code_only'}
            self.assertTrue(import_return(directory,response)['valid'])
            artifact=preview_bundle(directory/'full','C',root/'out',True,'Fixture local preview')
            self.assertEqual(artifact['lines']['2']['external_sources']['book']['url'],'https://example.com/verified-book.pdf')


class ExpertMetricTests(unittest.TestCase):
    def test_complementary_lecture_quotes_support_a_comparison_jointly(self):
        left='Monte Carlo waits until the episode ends.'
        right='SARSA can update after each transition.'
        class Model:
            def json(self,*args,**kwargs):return {'claims':['SARSA can update earlier than Monte Carlo.']}
            def entail(self,pairs):return [.9 if left in premise and right in premise else .1 for premise,_ in pairs]
        entry={'what':['Connection: SARSA can update earlier than Monte Carlo.'],
            'lecture':[{'text':left,'quote':left,'caption_ids':['c1'],'role':'primary'},
                       {'text':right,'quote':right,'caption_ids':['c2'],'role':'primary'}],
            'external':[],'evidence_map':[{'note':0,'sources':[{'kind':'lecture','index':0},{'kind':'lecture','index':1}]}]}
        request={'line_evidence':{'x:1':{'external':[],'allowed_caption_ids':['c1','c2'],
            'context':{'anchor':100,'display':'SARSA bootstraps.','nearby_caption_ids':['c1','c2']}}}}
        row=score_line(Model(),'x:1',entry,request,{'code_facts':[left+' '+right],'pedagogical_fact_ids':[]},{})
        self.assertEqual(row['claims'][0]['lecture_support'],.9)
        self.assertEqual(row['claims'][0]['sources'],['lecture'])

    def row(self,key,claims):
        return {'line_id':key,'status':'complete','code_facts':[{'score':.5}],
                'lecture_facts':[{'score':.8,'available':True}],
                'explanatory_facts':[{'id':'d','kind':'definition','score':.7}],
                'claims':claims,'primary_consistency':[True]}

    def test_pool_all_claims_not_line_or_group_means(self):
        claim={'support':.9,'relevance':.9,'line_entailment':.1,'sources':['lecture']}
        repeated={'support':.9,'relevance':.9,'line_entailment':.9,'sources':['lecture']}
        rows=[self.row('a',[claim]),self.row('b',[repeated]*3)]
        report=aggregate_expert(rows,[{'request_id':'r','input':100,'output':20}],['a','b'],selection_tokens=40)
        self.assertEqual(report['metrics']['grounded_added_value_rate']['micro'],.25)
        self.assertEqual(report['metrics']['grounded_added_value_rate']['denominator'],4)
        self.assertEqual(report['token_efficiency']['tokens_per_requested_line'],60)
        self.assertEqual(report['token_efficiency']['end_to_end_tokens_per_line'],80)

    def test_external_claims_do_not_become_unsupported_code_or_lecture_claims(self):
        claim={'support':.9,'relevance':.9,'line_entailment':.1,'sources':['external'],
               'external_support':.9}
        report=aggregate_expert([self.row('a',[claim])],[],['a'])
        self.assertIsNone(report['metrics']['lecture_attribution_precision']['micro'])
        self.assertIsNone(report['metrics']['unsupported_code_claim_rate']['micro'])
        self.assertEqual(report['metrics']['external_attribution_precision']['micro'],.9)

    def test_metric_rejects_ambiguous_mixed_claim_provenance(self):
        claim={'support':.9,'relevance':.9,'line_entailment':.1,'sources':['lecture','external']}
        with self.assertRaisesRegex(ValueError,'provenance'):aggregate_expert([self.row('a',[claim])],[],['a'])

    def test_missing_or_failed_targets_cannot_be_complete(self):
        report=aggregate_expert([self.row('a',[])],[],['a','b'])
        self.assertEqual(report['status'],'incomplete')
        self.assertEqual(report['missing_lines'],['b'])

    def test_nonfinite_claim_scores_cannot_be_hidden_by_thresholds(self):
        claim={'support':float('nan'),'relevance':.9,'line_entailment':.1,'sources':['code']}
        with self.assertRaises(ValueError):aggregate_expert([self.row('a',[claim])],[],['a'])


class ExternalSourceTests(unittest.TestCase):
    def test_external_material_is_visible_and_bad_source_ids_fail_cleanly(self):
        evidence={'context':{'kind':'presentation_text','nearby_caption_ids':[]},'allowed_caption_ids':[],
                  'external':[{'id':'b','text':'Bootstrapping uses an existing estimate.'}]}
        entry={'what':['Bootstrapping uses an estimate.'],'lecture':[],
               'external':[{'source_id':'b','text':'A definition.','quote':'Bootstrapping uses an existing estimate.'}],
               'evidence_map':[{'note':0,'sources':[{'kind':'external','index':0}]}]}
        self.assertTrue(any('visible' in e for e in validate_expert_entry('x:1',entry,evidence)))
        entry['what']=['[Textbook] Bootstrapping uses an estimate.']
        self.assertEqual(validate_expert_entry('x:1',entry,evidence),[])
        entry['lecture']=[{'text':'A lecture claim.','caption_ids':[],'role':'background'}]
        entry['evidence_map'][0]['sources'].append({'kind':'lecture','index':0})
        self.assertTrue(any('mixed source' in e for e in validate_expert_entry('x:1',entry,evidence)))
        entry['evidence_map'][0]['sources'].pop()
        entry['external'][0]['source_id']=[]
        self.assertTrue(validate_expert_entry('x:1',entry,evidence))
    def test_section_excludes_next_section_and_preserves_verified_pages(self):
        class Page:
            def __init__(self,text):self.text=text
            def extract_text(self):return self.text
        reader=Mock();reader.pages=[Page('6.4. Sarsa: On-policy TD Control 129\n6.4 Sarsa: On-policy TD Control\nSARSA uses the acting policy.\n'),
            Page('130 Chapter 6: Temporal-Difference Learning\nA continuation estimate allows immediate updates.\n6.5 Q-learning: Off-policy TD Control\nEXCLUDED NEXT SECTION')]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);pdf=root/'book.pdf';pdf.write_bytes(b'fixture')
            with patch.dict('sys.modules',{'pypdf':Mock(PdfReader=Mock(return_value=reader))}):
                extract_section(pdf,1,2,r'^6\.4 Sarsa:',r'^6\.5 Q-learning:',
                    'http://example.com/book.pdf','6.4',root/'section.json',129)
            section=read_artifact(root/'section.json')
            combined=' '.join(p['text'] for p in section['passages'])
            self.assertIn('immediate updates',combined)
            self.assertNotIn('EXCLUDED',combined)
            self.assertNotIn('Q-learning',combined)
            self.assertEqual(section['passages'][0]['printed_page'],129)

    def test_web_quotes_are_verified_not_arbitrary_model_assertions(self):
        response=Mock();response.headers={'Content-Type':'text/html'}
        response.read.return_value=b'<p>SARSA uses the current acting policy.</p><script>Fabricated claim here.</script>'
        response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        with patch('explanations.web_evidence.urlopen',return_value=response):
            p=fetch_passage('https://example.com/notes','SARSA uses the current acting policy.','Notes')
            self.assertEqual(p['url'],'https://example.com/notes')
            with self.assertRaises(ValueError):fetch_passage('https://example.com/notes','Fabricated claim here.','Notes')

    def test_generated_document_escapes_user_notes(self):
        self.assertEqual(latex_escape('Q(s,a) & 10%_x'),r'Q(s,a) \& 10\%\_x')

    def test_future_document_has_four_sections_and_does_not_expand_note_markers(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);table=root/'table.tex';table.write_text('TABLE CONTENT')
            runs={'full':{'outputs':{'reinforcement_learning.py:35':{'what':['Keep literal @@TABLE@@ and 10%_x.']}}}}
            publish_document(root/'experiment',runs,table,root/'document.tex',root)
            text=(root/'document.tex').read_text()
            self.assertEqual(text.count('\\section{'),5)  # four numbered sections plus appendix
            self.assertIn('Keep literal @@TABLE@@',text)
            self.assertIn(r'10\%\_x',text)
            self.assertEqual(text.count('TABLE CONTENT'),1)
