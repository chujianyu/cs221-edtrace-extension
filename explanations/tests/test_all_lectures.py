from pathlib import Path
from explanations.lecture_catalog import discover_lectures,prepare_lecture,assign_topics
from explanations.store import write_json,fingerprint

def fixture(root):
 d=root/'alignment/data/search';source='def search():\n    text("Uniform cost search")\n    frontier = []\n'
 trace={'files':{'search.py':source},'steps':[{'stack':[{'path':'search.py','line_number':2,'code':'    text("Uniform cost search")','function_name':'search'}],'env':{}}],'hidden_line_numbers':{}}
 write_json(d/'trace.json',trace);(d/'transcript.txt').write_text('0:00\nWe expand the cheapest path first.\n')
 write_json(root/'extension/data/panopto/search.json',{'lecture':'search','file':'search.py','recordings':[{'panopto':{'session':'abc'},'lines':[{'code':'text("Uniform cost search")','t':0}]}]})
 return source

def test_discovery_excludes_combined_helper_and_needs_mapping(tmp_path):
 fixture(tmp_path);write_json(tmp_path/'alignment/data/helper/trace.json',{'files':{'other.py':'x'}})
 assert discover_lectures(tmp_path)==['search']

def test_preparation_uses_mapping_anchors_and_all_original_source_lines(tmp_path):
 source=fixture(tmp_path);p=prepare_lecture(tmp_path,'search')
 assert p['source']==source and p['lines']['search.py:2']['anchor']==0
 check=dict(p);assert check.pop('artifact_id')==fingerprint(check)
 assert p['recording_id']=='abc'

def test_generic_topics_cover_each_line_without_rl_topic_leakage(tmp_path):
 fixture(tmp_path);p=prepare_lecture(tmp_path,'search')
 contexts={k:{'display':v['code'],'scope':['search'],'code':v['code']} for k,v in p['lines'].items()}
 topics=assign_topics(p,contexts)
 assert topics and all(c['teaching_topic'] in topics for c in contexts.values())
 assert all('search' in t['title'].lower() for t in topics.values())

def test_resume_identity_refuses_a_different_method_or_changed_source():
 from explanations.run_lectures import check_resume_identity
 saved={'prepared':'a','methods':['qwen_selected'],'install_full':False}
 import pytest
 with pytest.raises(ValueError):check_resume_identity(saved,{**saved,'methods':['full','qwen_selected']})
 with pytest.raises(ValueError):check_resume_identity(saved,{**saved,'prepared':'b'})
 check_resume_identity(saved,dict(saved))

def test_clock_does_not_grant_extra_time_on_resume(tmp_path):
 from explanations.token_accounting import original_deadline
 assert original_deadline(tmp_path,45,False,100)==2800
 assert original_deadline(tmp_path,45,True,200)==2800

def test_unvisited_duplicate_text_does_not_inherit_another_lines_anchor(tmp_path):
 fixture(tmp_path)
 trace_path=tmp_path/'alignment/data/search/trace.json';trace=__import__('json').loads(trace_path.read_text())
 trace['files']['search.py']+='\ndef unseen():\n    text("Uniform cost search")\n'
 write_json(trace_path,trace)
 p=prepare_lecture(tmp_path,'search')
 assert p['lines']['search.py:2']['anchor']==0
 assert p['lines']['search.py:6']['anchor'] is None

def test_only_requested_comparison_lecture_generates_both_methods():
 from explanations.run_lectures import method_for
 assert method_for('reinforcement_learning','qwen_selected','reinforcement_learning')=='both'
 assert method_for('search','qwen_selected','reinforcement_learning')=='qwen_selected'

def test_generic_model_heading_is_normalized_as_metadata_not_rewritten_prose():
 from explanations.local_lecture_library import decode_library
 topic={'generic':True,'questions':{'meaning':'Explain the idea.'}}
 text='The Turing Test replaces a philosophical definition with an operational comparison of conversational behavior.'
 row=decode_library({'units':[{'focus':'meaning','label':'Turing Test','text':text,'sources':['S0']}]}, {'C:1':{'kind':'code','text':'Source.'}},topic)[0]
 assert row['label']=='Concept' and row['text']==text and row['generator_heading']=='Turing Test'

def test_distinct_insights_do_not_need_four_different_category_names():
 from explanations.local_lecture_library import decode_library
 topic={'generic':True,'questions':{'meaning':'Define.','mechanism':'Explain.','tradeoff':'Qualify.'}}
 texts=['A model assigns truth values to symbols.','Interpretation recursively evaluates a formula in a model.',
        'A knowledge base represents the intersection of its formulas model sets.',
        'Enumerating all assignments has exponential cost in the number of symbols.']
 rows=[{'focus':focus,'label':'Concept','text':text,'sources':['S0']} for focus,text in zip(['meaning','mechanism','mechanism','tradeoff'],texts)]
 result=decode_library({'units':rows},{'C:1':{'kind':'code','text':'source '*401}},topic)
 assert len(result)==4 and [r['text'] for r in result]==texts

def test_generic_concept_and_definition_are_lossless_meaning_aliases():
 from explanations.local_lecture_library import decode_library
 for focus in ['concept','definition']:
  topic={'generic':True,'questions':{'meaning':'Define.'}}
  row=decode_library({'units':[{'focus':focus,'label':'Nash Equilibrium','text':'A strategy profile admits no profitable unilateral deviation.','sources':['S0']}]},
        {'C:1':{'kind':'code','text':'Source.'}},topic)[0]
  assert row['focus']=='meaning' and row['generator_focus']==focus
  assert row['text']=='A strategy profile admits no profitable unilateral deviation.'

def test_duplicate_text_with_different_categories_and_citations_is_not_diversity():
 import pytest
 from explanations.local_lecture_library import decode_library
 topic={'generic':True,'questions':{k:k for k in ['meaning','mechanism','comparison','tradeoff']}}
 evidence={f'C:{i}':{'kind':'code','text':'source '*101} for i in range(4)}
 rows=[{'focus':focus,'label':'Concept','text':'The exact same fact.','sources':[f'S{i}']} for i,focus in enumerate(topic['questions'])]
 with pytest.raises(ValueError,match='distinct'):
  decode_library({'units':rows},evidence,topic)

def test_live_source_is_frozen_separately_without_changing_main_trace(tmp_path):
 fixture(tmp_path)
 source='def search():\n    text("Uniform cost search")\n    frontier = [1]\n'
 import json
 trace=json.loads((tmp_path/'alignment/data/search/trace.json').read_text())
 trace['files']['search.py']=source
 write_json(tmp_path/'explanations/.cache/live-traces/search.json',trace)
 p=prepare_lecture(tmp_path,'search',source_version='live')
 assert p['source']==source and p['trace_origin']['kind']=='live_trace'
 assert 'frontier = []' in json.loads((tmp_path/'alignment/data/search/trace.json').read_text())['files']['search.py']
 assert (tmp_path/p['trace_origin']['cache_file']).exists()

def test_packaging_requires_the_exact_artifact_generated_for_the_run(tmp_path):
 from explanations.run_lectures import verify_bundle
 from explanations.store import source_hash
 import pytest
 source=fixture(tmp_path)
 a={'schema_version':1,'lecture':'search','file':'search.py','source_hash':source_hash(source),
    'publication_mode':'unreviewed_private_preview','preview_authorization_hash':'explicit','private_demo':True,
    'quality_review':'not_completed','generation_method':'qwen_selected',
    'lines':{str(i):{'what':['Concept: Source-backed note.'],'review_status':'unreviewed'} for i in (1,2,3)}}
 a['artifact_id']=fingerprint(a);write_json(tmp_path/'extension/data/explanations/search.json',a)
 assert verify_bundle(tmp_path,['search'])['search']['artifact_id']==a['artifact_id']
 with pytest.raises(ValueError):verify_bundle(tmp_path,['search'],expected={'search':'different-artifact'})

def test_packaging_checks_multiple_expected_artifacts_without_shadowing_ids(tmp_path):
 from explanations.run_lectures import verify_bundle
 from explanations.store import source_hash
 source=fixture(tmp_path)
 a={'schema_version':1,'private_demo':True,'lecture':'search','file':'search.py','source_hash':source_hash(source),
    'publication_mode':'unreviewed_private_preview','preview_authorization_hash':'explicit',
    'quality_review':'not_completed','generation_method':'qwen_selected',
    'lines':{str(i):{'what':['Concept: Source-backed note.'],'lecture':[],'review_status':'unreviewed'} for i in (1,2,3)}}
 a['artifact_id']=fingerprint(a);write_json(tmp_path/'extension/data/explanations/search.json',a)
 b={k:v for k,v in a.items() if k!='artifact_id'};b.update(lecture='second',file='second.py');b['artifact_id']=fingerprint(b)
 write_json(tmp_path/'extension/data/explanations/second.json',b)
 write_json(tmp_path/'alignment/data/second/trace.json',{'files':{'second.py':source}})
 result=verify_bundle(tmp_path,['search','second'],expected={'search':a['artifact_id'],'second':b['artifact_id']})
 assert set(result)=={'search','second'}
