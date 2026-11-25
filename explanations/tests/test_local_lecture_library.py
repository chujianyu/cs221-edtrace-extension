import unittest
from explanations.local_lecture_library import TOPICS,evidence_for_topic,bind_library,decode_library,passage_pool
from explanations.local_pipeline_metrics import pooled_metrics


class LectureLibraryTests(unittest.TestCase):
    def test_selected_library_does_not_receive_full_facts_or_remote_captions(self):
        p={'captions':{'c1':{'start':10,'text':'Local SARSA policy explanation.'},
                       'c2':{'start':500,'text':'Remote full-only material.'}}}
        ctx={'x':{'display':'SARSA','code':'SARSA','scope':['SARSA'],'nearby_caption_ids':['c1']}}
        groups=[{'id':'g0','target_ids':['x']}]
        catalog={'L:'+k:{'kind':'lecture','text':v['text'],'t':v['start'],'caption_ids':[k]} for k,v in p['captions'].items()}
        facts=[{'text':'Full-only fact.','sources':['L:c2']}]
        full=evidence_for_topic('full',p,groups,ctx,catalog,{},facts,{},'sarsa')
        selected=evidence_for_topic('qwen_selected',p,groups,ctx,catalog,{},facts,{'sarsa':{'caption_ids':['c1']}},'sarsa')
        self.assertTrue(full[2]);self.assertEqual(selected[2],[])
        self.assertNotIn('Remote full-only material.',[r['text'] for r in selected[1].values()])
        self.assertEqual(selected[3],{'c1'})

    def test_passage_does_not_join_across_a_long_speech_gap(self):
        p={'captions':{'a':{'start':0,'text':'one'},'b':{'start':500,'text':'two'}}}
        pool=passage_pool(p,['a','b'])
        self.assertTrue(all(len(r['caption_ids'])==1 for r in pool))

    def test_sarsa_summary_gets_definition_target_comparison_and_tradeoff(self):
        units=[{'id':focus,'label':label,'focus':focus,'text':text,'sources':['C:1']} for focus,label,text in [
            ('on_policy','Concept','On-policy continuation follows the behavior policy, including exploration.'),
            ('bootstrap','Mechanism','The target combines observed reward with a learned continuation estimate.'),
            ('comparison','Contrast','Monte Carlo waits for observed returns; the TD methods bootstrap with different policy targets.'),
            ('tradeoff','Trade-off','Earlier feedback depends on imperfect estimates and is not universally superior.')]]
        ctx={'x':{'display':'- SARSA: estimates Q values','scope':['main'],'teaching_role':'recap',
                  'kind':'presentation_text','minimum_notes':1,'maximum_notes':3}}
        notes=bind_library('sarsa',units,['x'],ctx,{'C:1':{'kind':'code','text':'actual source'}},{})
        self.assertEqual(notes['lines']['x']['unit_ids'],['on_policy','bootstrap','comparison','tradeoff'])
        self.assertEqual(ctx['x']['maximum_notes'],4)

    def test_shared_note_judgments_do_not_overwrite_other_target_groups(self):
        units={'units':[{'id':'a','text':'A useful insight.','sources':['C:1']}],
               'lines':{'x':{'unit_ids':['a']},'y':{'unit_ids':['a']}}}
        verdict={'added_value_targets':['x'],'faithful':True,'citation_correct':True,'duplicate_of':None}
        judged={'a':{'per_target':{'x':verdict}}}
        result=pooled_metrics(units,{'x':{'display':'x'},'y':{'display':'y'}},judged,{}, {'C:1':{}})
        self.assertEqual(result['judged_note_occurrences'],1)
        self.assertIsNone(result['qwen']['faithfulness']['value'])
        self.assertEqual(result['qwen']['faithfulness']['lower_bound'],.5)


if __name__=='__main__':unittest.main()

class FocusMetadataTests(unittest.TestCase):
    def test_label_synonym_normalizes_without_changing_claim_or_sources(self):
        evidence={'C:1':{'kind':'code','text':'source'}}
        rows=decode_library({'units':[{'focus':'connection','label':'Connection',
            'text':'A source-backed relationship.','sources':['S0']}]},evidence,TOPICS['sarsa'])
        self.assertEqual(rows[0]['focus'],'comparison')
        self.assertEqual(rows[0]['text'],'A source-backed relationship.')

class SelectedEvidenceRetentionTests(unittest.TestCase):
    def test_every_permitted_caption_reaches_selected_writer_without_reranking(self):
        captions={f'c{i}':{'text':f'Original passage {i}.','start':i*100} for i in range(13)}
        p={'captions':captions};permitted=list(captions)[:12]
        ctx={'x':{'display':'SARSA','code':'SARSA','scope':['SARSA'],
                  'nearby_caption_ids':permitted[:6]}}
        catalog={'L:'+k:{'kind':'lecture','text':v['text'],'t':v['start'],'caption_ids':[k]}
                 for k,v in captions.items()}
        _,originals,_,_=evidence_for_topic('qwen_selected',p,[],ctx,catalog,{},[],
                              {'sarsa':{'caption_ids':permitted}},'sarsa')
        actual={cid for r in originals.values() if r['kind']=='lecture' for cid in r['caption_ids']}
        self.assertEqual(actual,set(permitted))

    def test_extra_valid_citations_are_retained_instead_of_regenerating_prose(self):
        evidence={f'C:{i}':{'kind':'code','text':'source'} for i in range(5)}
        rows=decode_library({'units':[{'focus':'comparison','label':'Connection',
           'text':'A source-backed relationship.','sources':[f'S{i}' for i in range(5)]}]},evidence,TOPICS['sarsa'])
        self.assertEqual(rows[0]['sources'],list(evidence))
        context={'x':{'display':'SARSA','scope':['SARSA'],'minimum_notes':1,'kind':'computation'}}
        bound=bind_library('sarsa',rows,['x'],context,evidence,{})
        self.assertEqual(bound['units'][0]['sources'],list(evidence))

class TypedTopicEvaluationTests(unittest.TestCase):
    def test_topic_batches_preserve_every_target_once(self):
        from explanations.local_pipeline_metrics import evaluation_groups
        names=['SARSA','QLearning','ModelFreeMonteCarlo','EstimatedMDP','Agent']
        contexts={f'reinforcement_learning.py:{i}':{'display':name,'code':name,'scope':[]}
                  for i,name in enumerate(names,1)}
        groups=evaluation_groups([],contexts)
        self.assertEqual(len(groups),5)
        self.assertCountEqual([k for g in groups for k in g['target_ids']],contexts)

    def test_typed_reference_ids_resolve_to_original_caption_provenance(self):
        from explanations.local_pipeline_metrics import decode_reference
        source={'P:a,b':{'kind':'lecture','text':'Original source.','caption_ids':['a','b']}}
        value={'facts':[{'text':'A fact.','sources':['S0'],'targets':[['T0','T1']]}]}
        rows=decode_reference(value,source,2)
        self.assertEqual(rows[0]['sources'],['L:a','L:b'])
        self.assertEqual(rows[0]['target_indices'],[0,1])
        value['facts'][0]['sources']=['T0']
        with self.assertRaises(ValueError):decode_reference(value,source,2)

    def test_source_reference_packet_separates_target_and_evidence_namespaces(self):
        from explanations.local_pipeline_metrics import reference_packet
        context={'x':{'display':'SARSA','code':'SARSA','scope':['SARSA'],'nearby_caption_ids':['a']}}
        catalog={'L:a':{'kind':'lecture','text':'A supported SARSA statement.','caption_ids':['a'],'t':10},
                 'C:1':{'kind':'code','name':'SARSA','text':'actual source code'}}
        payload,original=reference_packet({'topic':'sarsa','target_ids':['x']},context,catalog)
        self.assertNotIn('targets',payload)
        self.assertIsInstance(payload['target_binding_hash'],str)
        self.assertTrue(all(r['index'].startswith('S') for r in payload['original_evidence']))
        self.assertNotIn('source_facts',payload)

class CanonicalReferenceCacheTests(unittest.TestCase):
    def test_cached_caption_atoms_validate_and_bad_target_mapping_is_rejected(self):
        from explanations.local_pipeline_metrics import validate_reference_cache
        from explanations.store import fingerprint
        original={'P:a,b':{'kind':'lecture','text':'one two','caption_ids':['a','b']}}
        catalog={**original,'L:a':{'kind':'lecture','text':'one','caption_ids':['a']},
                 'L:b':{'kind':'lecture','text':'two','caption_ids':['b']}}
        payload={'targets':[{'index':'T0'}]}
        rows=[{'text':'A supported fact.','sources':['L:a','L:b'],
               'targets':['T0'],'target_indices':[0]}]
        cached={'input_hash':fingerprint(payload),'facts':rows,'facts_hash':fingerprint(rows)}
        self.assertEqual(validate_reference_cache(cached,payload,original,catalog,1),rows)
        bad=[{**rows[0],'target_indices':[1]}]
        with self.assertRaises(ValueError):
            validate_reference_cache({**cached,'facts':bad,'facts_hash':fingerprint(bad)},payload,original,catalog,1)

class CompactEvaluationTests(unittest.TestCase):
    def test_compact_defaults_exceptions_and_unknowns_keep_per_target_verdicts(self):
        from explanations.local_pipeline_metrics import validate_judgments,pooled_metrics
        units=[{'id':'a','text':'One insight.','sources':['C:1']},{'id':'b','text':'Another insight.','sources':['C:1']}]
        bindings={'x':{'unit_ids':['a']},'y':{'unit_ids':['a','b']},'z':{'unit_ids':['b']}}
        claims=[{'text':'An assertion.','supported':True,'cited_supported':True}]
        rows=[{'index':0,'claims':claims,'added_value_default':True,'added_value_exceptions':['T1'],'duplicate_of':None,'covered_reference_ids':[]},
              {'index':1,'claims':claims,'added_value_default':None,'added_value_exceptions':[],'duplicate_of':None,'covered_reference_ids':[]}]
        judged=validate_judgments({'judgments':rows},units,list(bindings),{},bindings)
        self.assertEqual(judged['a']['added_value_by_target'],{'x':True,'y':False})
        self.assertEqual(judged['b']['added_value_by_target'],{'y':None,'z':None})
        result=pooled_metrics({'units':units,'lines':bindings},{k:{'display':k} for k in bindings},judged,{}, {'C:1':{}})
        self.assertEqual(result['qwen']['added_value']['denominator'],4)
        self.assertEqual(result['qwen']['added_value']['lower_bound'],.25)
        self.assertEqual(result['qwen']['added_value']['upper_bound'],.75)
        rows[0]['added_value_exceptions']=['T2']
        with self.assertRaises(ValueError):validate_judgments({'judgments':rows},units,list(bindings),{},bindings)

    def test_source_only_reference_binding_never_uses_candidate_explanations(self):
        from explanations.local_pipeline_metrics import bind_reference_facts
        facts=[{'text':'SARSA bootstraps from a continuation estimate.','sources':['C:1']},
               {'text':'Monte Carlo waits for completed returns.','sources':['C:2']}]
        ctx={'a':{'display':'SARSA update','scope':['SARSA']},'b':{'display':'Monte Carlo','scope':['ModelFreeMonteCarlo']},
             'c':{'display':'unrelated zebra','scope':[]}}
        rows=bind_reference_facts(facts,ctx,list(ctx))
        self.assertIn(0,rows[0]['target_indices']);self.assertIn(1,rows[1]['target_indices'])
        self.assertTrue(all(2 not in r['target_indices'] for r in rows))
        self.assertTrue(all(r['binding_method']=='source_only_tfidf_top3_positive_v1' for r in rows))

class ReferenceInventoryDisclosureTests(unittest.TestCase):
    def test_unbound_facts_are_disclosed_and_not_treated_as_covered(self):
        from explanations.local_pipeline_metrics import reference_inventory_stats
        stats=reference_inventory_stats({'topic':[{'target_indices':[0,1]},{'target_indices':[]}]})
        self.assertEqual(stats['extracted_facts'],2)
        self.assertEqual(stats['bound_facts'],1)
        self.assertEqual(stats['unbound_facts'],1)
        self.assertEqual(stats['fact_line_associations'],2)
        self.assertIn('No exhaustive',stats['unbound_handling'])

class GroundedScopeGuardTests(unittest.TestCase):
    def test_book_attribution_requires_external_source(self):
        row={'focus':'known_vs_unknown','label':'Contrast','text':'Textbook example distinguishes known and unknown models.','sources':['S0']}
        fixed=decode_library({'units':[row]},{'L:a':{'kind':'lecture','text':'original'}},TOPICS['interface'])
        self.assertNotIn('Textbook example',fixed[0]['text'])
        self.assertEqual(len(decode_library({'units':[row]},{'E:a':{'kind':'external','text':'original'}},TOPICS['interface'])),1)

    def test_generic_rl_does_not_require_dynamics_estimation(self):
        row={'focus':'known_vs_unknown','label':'Contrast','text':'RL requires the agent to learn dynamics from interactions.','sources':['S0']}
        evidence={'C:a':{'kind':'code','text':'original code'}}
        with self.assertRaisesRegex(ValueError,'does not always'):
            decode_library({'units':[row]},evidence,TOPICS['interface'])
        row['text']='Model-based RL requires the agent to learn dynamics from interactions.'
        self.assertEqual(len(decode_library({'units':[row]},evidence,TOPICS['interface'])),1)

    def test_episode_requirement_is_not_generalized_to_all_model_free_methods(self):
        row={'focus':'motivation','label':'Connection','text':'Model-free approaches are popular despite requiring complete episode returns.','sources':['S0']}
        evidence={'C:a':{'kind':'code','text':'original code'}}
        with self.assertRaisesRegex(ValueError,'specific to this Monte Carlo'):
            decode_library({'units':[row]},evidence,TOPICS['monte_carlo'])
        row['text']='The Monte Carlo approach waits for complete episode returns.'
        self.assertEqual(len(decode_library({'units':[row]},evidence,TOPICS['monte_carlo'])),1)

    def test_whole_multi_sentence_note_is_not_accepted_as_atomic_claim(self):
        from explanations.local_pipeline_metrics import validate_judgments
        note={'id':'u','text':'The counter increments. The step size is 1/n.'}
        row={'index':0,'claims':[{'text':note['text'],'supported':True,'cited_supported':True}],
             'added_value_default':True,'added_value_exceptions':[],'duplicate_of':None,'covered_reference_ids':[]}
        with self.assertRaisesRegex(ValueError,'multi-sentence'):
            validate_judgments({'judgments':[row]},[note],['x'],{}, {'x':{'unit_ids':['u']}})
        row['claims']=[{'text':t,'supported':True,'cited_supported':True} for t in ('The counter increments.','The step size is 1/n.')]
        self.assertTrue(validate_judgments({'judgments':[row]},[note],['x'],{}, {'x':{'unit_ids':['u']}})['u']['faithful'])

class MalformedEvaluationInputTests(unittest.TestCase):
    def test_bad_claim_text_and_fact_rows_fail_with_retryable_value_error(self):
        from explanations.local_pipeline_metrics import validate_judgments,decode_reference
        note={'id':'u','text':'First assertion. Second assertion.'}
        for bad in (None,42,[]):
            row={'index':0,'claims':[{'text':bad,'supported':True,'cited_supported':True}],
                 'added_value_default':True,'added_value_exceptions':[],'duplicate_of':None,'covered_reference_ids':[]}
            with self.assertRaises(ValueError):validate_judgments({'judgments':[row]},[note],['x'],{}, {'x':{'unit_ids':['u']}})
            with self.assertRaises(ValueError):decode_reference({'facts':[bad]},{},1)
