import copy
import tempfile
import unittest
from pathlib import Path
from explanations.store import source_hash, fingerprint, write_json, read_json
from explanations.local_pipeline import make_plan, install_full, run_stages
from explanations.local_pipeline_metrics import pooled_metrics


def prepared():
    source = 'def first():\n    text("bootstrapping")\n    x = 1\n\ndef second():\n    y = 2\n'
    rows = {f'rl.py:{i}': {'line_number':i,'code':s,'hidden':False,'anchor':10 if i<4 else 30,
             'step_indices':[i]} for i,s in enumerate(source.splitlines(),1) if s.strip()}
    result={'source':source,'file':'rl.py','lecture':'rl','source_hash':source_hash(source),
            'captions':{'c1':{'text':'Future estimates permit early updates.','start':10}},
            'transcript_hash':fingerprint({'c1':{'text':'Future estimates permit early updates.','start':10}}),'lines':rows}
    result['artifact_id']=fingerprint(result)
    return result


class PipelineTests(unittest.TestCase):
    def test_installed_textbooks_keep_citations_without_shipping_excerpts(self):
        from explanations.local_pipeline import install_explanations
        from explanations.install import check_installable
        p=prepared()
        cards={k:{'what':['Concept: A useful insight.'],'lecture':[],
            'external':[{'id':'book-p4','kind':'external','url':'https://example.org/book.pdf',
                         'title':'A textbook','section':'A section','pdf_page':4,'span_sha256':'abc',
                         'text':'Private working excerpt.','quote':'Private working excerpt.'}],
            'evidence_map':[{'note':0,'sources':[{'kind':'external','index':0}]}]}
            for k in p['lines']}
        original=copy.deepcopy(cards)
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);out=root/'export'
            artifact=install_explanations('qwen_selected',p,cards,root/'data',out,{'model':'test'})
            check_installable(artifact,allow_unreviewed_preview=True)
            row=next(iter(artifact['lines'].values()))
            self.assertEqual(row['what'],['Concept: A useful insight.'])
            self.assertEqual(row['evidence_map'],next(iter(cards.values()))['evidence_map'])
            self.assertEqual(row['external'][0]['url'],'https://example.org/book.pdf')
            self.assertEqual(row['external'][0]['pdf_page'],4)
            self.assertNotIn('text',row['external'][0]);self.assertNotIn('quote',row['external'][0])
            self.assertEqual(cards,original)
            self.assertEqual(artifact['external_material_policy'],'citation_metadata_only')
            auth=read_json(out/'preview-authorization.json')
            self.assertEqual(auth['method'],'qwen_selected')
            self.assertEqual(artifact['preview_authorization_hash'],fingerprint(auth))

    def test_plan_covers_all_visible_lines_once_and_preserves_null_time(self):
        p=prepared(); p['lines']['rl.py:1']['anchor']=None
        groups,contexts=make_plan(p)
        keys=[k for g in groups for k in g['target_ids']]
        self.assertCountEqual(keys,p['lines']);self.assertEqual(len(keys),len(set(keys)))
        self.assertIsNone(contexts['rl.py:1']['anchor'])
        self.assertEqual(len(groups),2)


    def test_complete_install_is_full_only_hash_checked_and_backed_up(self):
        p=prepared();keys=list(p['lines']);cards={k:{'what':['Concept: A supported insight.'],'lecture':[],
                  'external':[],'primary_time':p['lines'][k]['anchor']} for k in keys}
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);data=root/'data';out=root/'run';write_json(data/'rl.json',{'lecture':'rl','file':'rl.py','source':p['source'],'transcript':[[int(c['start']),c['text']] for c in p['captions'].values()]})
            with self.assertRaises(ValueError):install_full('qwen_selected',p,cards,data,out,{'model':'test'})
            with self.assertRaises(ValueError):install_full('full',p,dict(list(cards.items())[:-1]),data,out,{'model':'test'})
            artifact=install_full('full',p,cards,data,out,{'model':'test'})
            self.assertEqual(set(artifact['lines']),{str(p['lines'][k]['line_number']) for k in keys})
            installed=read_json(data/'explanations/rl.json');self.assertEqual(installed,artifact)
            metadata=read_json(data/'rl.json')
            self.assertNotIn('explanations_file',metadata)
            self.assertEqual(metadata['source'],p['source'])
            bad=copy.deepcopy(p);bad['source_hash']='wrong'
            with self.assertRaises(ValueError):install_full('full',bad,cards,data,out,{'model':'test'})
            install_full('full',p,cards,data,out,{'model':'test'})
            self.assertEqual(len(list((out/'backups').glob('*.json'))),1)

    def test_generation_and_repair_precede_evaluation_without_budget_theft(self):
        events=[]
        result=run_stages(lambda:events.append('generate'),lambda:events.append('repair'),
                          lambda:events.append('evaluate'),lambda:events.append('install'))
        self.assertEqual(events,['generate','repair','evaluate','install'])
        self.assertEqual(result['status'],'complete')
        events=[]
        def broken():raise ValueError('partial generation')
        with self.assertRaises(ValueError):run_stages(broken,lambda:events.append('repair'),lambda:None,lambda:events.append('install'))
        self.assertEqual(events,[])

    def test_pooled_metric_counts_shared_notes_at_every_displayed_occurrence(self):
        units={'units':[{'id':'a','text':'New insight.','sources':['L:1']},
                        {'id':'b','text':'Another insight.','sources':['L:1']}],
               'lines':{'one':{'unit_ids':['a']},'two':{'unit_ids':['a','b']}}}
        contexts={'one':{'display':'x'},'two':{'display':'y'}}
        judged={'a':{'added_value':True,'faithful':True,'citation_correct':True,'duplicate_of':None,
                     'claims':[{'text':'New insight.','supported':True}]}}
        metrics=pooled_metrics(units,contexts,judged,{}, {})
        self.assertEqual(metrics['note_occurrences'],3)
        self.assertEqual(metrics['judged_note_occurrences'],2)
        value=metrics['qwen']['faithfulness']
        self.assertEqual(value['denominator'],3)
        self.assertIsNone(value['value'])
        self.assertAlmostEqual(value['lower_bound'],2/3);self.assertEqual(value['upper_bound'],1)
        self.assertEqual(metrics['qwen']['essential_fact_recall']['status'],'unavailable_incomplete_references')


if __name__=='__main__':unittest.main()

class EndToEndContractTests(unittest.TestCase):
    def test_both_methods_evaluate_and_install_full_with_mock_backend(self):
        from argparse import Namespace
        from explanations.local_pipeline import execute
        class Runner:
            def __init__(self,path,output,deadline):
                self.output=Path(output);self.deadline=deadline;self.calls=[]
                self.identity={'backend':'explicit_test_double'}
            def fits(self,*a):return True
            def complete(self,instruction,payload,max_tokens):
                self.deadline.check()
                self.calls.append({'cached':False,'receipt':{'input_tokens':1,'output_tokens':1,'wall_seconds':0}})
                if 'judgments' in instruction:
                    return {'judgments':[{'index':n['index'],
                        'claims':[{'text':n['text'],'supported':True,'cited_supported':True}],
                        'added_value_targets':[t['index'] for t in payload['targets'] if n['index'] in t['note_indices']],
                        'duplicate_of':None,'covered_reference_ids':[r['id'] for r in payload['references']]}
                        for n in payload['notes']]}
                if 'independent essential' in instruction:
                    return {'facts':[{'text':'Future estimates permit early updates.','sources':[0],
                                      'targets':[[0,len(payload['targets'])-1]]}]}
                if 'selected' in instruction:return {'selected':[0] if payload['candidates'] else []}
                if 'evidence' in payload and 'targets' not in payload:
                    return {'facts':[{'text':'Future estimates permit early updates.','sources':[0]}]}
                if 'topic' in payload:
                    return {'units':[{'focus':next(iter(payload['questions'])),'label':'Concept',
                                     'text':'The first and second function scopes use distinct local variables, so assigning x does not modify y.',
                                     'sources':['S0']}]}
                raise AssertionError('Unexpected test payload')
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);p=prepared()
            p['captions']['c2']={'text':'Remote essential mechanism beyond the nearby window.','start':500}
            p['transcript_hash']=fingerprint(p['captions'])
            p.pop('artifact_id',None);p['artifact_id']=fingerprint(p)
            write_json(root/'prepared.json',p);write_json(root/'book.json',{'passages':[]})
            write_json(root/'model/config.json',{})
            write_json(root/'extension/data/rl.json',{'lecture':'rl','file':'rl.py','source':p['source'],'transcript':[[int(c['start']),c['text']] for c in p['captions'].values()]})
            a=Namespace(prepared=root/'prepared.json',book=root/'book.json',out=root/'out',
                method='both',extractor_path=root/'model',writer_path=root/'model',
                generation_minutes=30,repair_seconds=0,evaluation_seconds=60,
                no_install=False,extension_data=root/'extension/data',resume=False,dry_run=False,
                wall_end=None,max_minutes=45)
            execute(a,Runner)
            result=read_json(root/'out/run.json');self.assertEqual(result['status'],'complete')
            self.assertEqual(result['installation']['lines'],len(p['lines']))
            self.assertEqual(result['installation']['status'],'installed_unreviewed')
            for m in ('full','qwen_selected'):
                artifact=read_json(root/f'out/{m}/draft/explanations.json')
                self.assertEqual(set(artifact['lines']),set(p['lines']))
            metrics=read_json(root/'out/metrics/metrics.json')
            selected_input=read_json(next((root/'out/qwen_selected/draft/libraries').glob('*-input.json')))
            self.assertIn('Remote essential mechanism beyond the nearby window.',
                          [r['text'] for r in selected_input['original_evidence']])
            self.assertTrue(metrics['evaluation']['references_complete'])
            self.assertEqual(metrics['full']['qwen']['faithfulness']['value'],1)
            self.assertTrue((root/'out/extension.zip').exists())
            a.resume=True
            execute(a,Runner)
            p['captions']['c1']['text']='changed';p['transcript_hash']=fingerprint(p['captions'])
            p.pop('artifact_id',None);p['artifact_id']=fingerprint(p)
            write_json(root/'prepared.json',p)
            with self.assertRaisesRegex(ValueError,'identity differs'):execute(a,Runner)
