from explanations.token_accounting import summarize_calls

def event(id,method,stage='generation',cached=False,complete=True):
 return dict(call_id=id,method=method,stage=stage,input_tokens=100,output_tokens=20,cached=cached,complete=complete)

def test_standalone_and_physical_totals_do_not_average_methods():
 rows=[event('shared','shared','preparation'),event('a','full'),event('b','qwen_selected'),event('eval','shared','evaluation')]
 r=summarize_calls(rows,['full','qwen_selected'],10)
 assert r['methods']['full']['tokens_per_target']==24
 assert r['methods']['qwen_selected']['tokens_per_target']==24
 assert r['combined']['logical_tokens']==360 and r['evaluation']['logical_tokens']==120

def test_cache_dedup_and_missing_counts_are_explicit():
 rows=[event('a','full',cached=True),event('a','full',cached=True),{**event('b','qwen_selected',complete=False),'output_tokens':None}]
 r=summarize_calls(rows,['full','qwen_selected'],10)
 assert r['methods']['full']['logical_tokens']==120 and r['methods']['full']['fresh_tokens']==0
 assert r['methods']['qwen_selected']['logical_tokens'] is None
 assert r['methods']['qwen_selected']['tokens_per_target'] is None
 assert r['methods']['qwen_selected']['known_input_tokens']==100
 assert summarize_calls([],['full'],0)['methods']['full']['tokens_per_target'] is None

def test_same_cached_call_shared_by_both_methods_is_charged_once_each():
 r=summarize_calls([event('a','full'),event('a','qwen_selected',cached=True)],['full','qwen_selected'],1)
 assert r['methods']['full']['logical_tokens']==120 and r['methods']['qwen_selected']['logical_tokens']==120
 assert r['combined']['logical_tokens']==120

def test_interrupted_attempt_is_not_erased_by_later_success_of_same_prompt():
 rows=[{**event('a','full',complete=False),'output_tokens':None,'started_ns':1},
       {**event('a','full'),'started_ns':2}]
 r=summarize_calls(rows,['full'],10)
 assert r['methods']['full']['logical_tokens'] is None
 assert r['methods']['full']['incomplete_calls']==1

def test_cooperative_timeout_preserves_the_exact_partial_generation_count():
 from explanations.local_teaching import consume_stream
 from types import SimpleNamespace
 import pytest
 class Deadline:
  def check(self):raise TimeoutError('budget')
 saved=[]
 with pytest.raises(TimeoutError):
  consume_stream(iter([SimpleNamespace(text='partial',generation_tokens=7,finish_reason=None)]),Deadline(),{'identity':{},'prompt':'p','input_tokens':100},saved.append)
 assert saved[0]['output_tokens']==7 and saved[0]['input_tokens']==100
 assert saved[0]['finish_reason']=='interrupted'

def test_complete_and_partial_receipts_with_same_request_remain_distinct():
 rows=[{**event('a','full'),'receipt_hash':'partial'}, {**event('a','full'),'receipt_hash':'final'}]
 assert summarize_calls(rows,['full'],1)['methods']['full']['logical_tokens']==240

def test_prefill_timeout_records_zero_before_any_output_token():
 from explanations.local_teaching import consume_stream,check_prefill_deadline
 import pytest
 class Deadline:
  def check(self):raise TimeoutError('prefill budget')
 def stream():
  check_prefill_deadline(Deadline(),2048,6000)
  yield None
 saved=[]
 with pytest.raises(TimeoutError):
  consume_stream(stream(),Deadline(),{'input_tokens':6000},saved.append)
 assert saved[0]['input_tokens']==6000 and saved[0]['output_tokens']==0
 # MLX reports total,total after computing its first token. Allow that token
 # to reach consume_stream, which captures its counter before timing out.
 check_prefill_deadline(Deadline(),6000,6000)

def test_final_accounting_adds_fifth_metric_without_including_evaluation(tmp_path):
 from explanations.token_accounting import finalize_accounting
 from explanations.store import write_json,read_json
 write_json(tmp_path/'accounting/calls/a.json',event('a','qwen_selected'))
 write_json(tmp_path/'accounting/calls/e.json',event('e','shared','evaluation'))
 write_json(tmp_path/'metrics/metrics.json',{'methods':{'qwen_selected':{'Added value':{'value':.5}}}})
 (tmp_path/'metrics/table.md').write_text('| Metric | qwen_selected |\n|---|---:|\n| Added value | 0.500 |\n')
 finalize_accounting(tmp_path,['qwen_selected'],10)
 assert read_json(tmp_path/'metrics/metrics.json')['methods']['qwen_selected']['End-to-end tokens per target']['value']==12

def test_supervisor_finalization_replaces_stale_complete_counts(tmp_path):
 from explanations.token_accounting import finalize_persisted
 from explanations.store import write_json,read_json
 write_json(tmp_path/'identity.json',{'methods':['full']})
 write_json(tmp_path/'plan.json',{'target_ids':['a','b']})
 write_json(tmp_path/'token-accounting.json',{'complete':True,'stale':True})
 write_json(tmp_path/'accounting/calls/active.json',{**event('active','full',complete=False),'output_tokens':None})
 finalize_persisted(tmp_path)
 assert read_json(tmp_path/'token-accounting.json')['methods']['full']['logical_tokens'] is None

def test_targeted_arm_in_the_metrics_table_reports_its_methods_tokens(tmp_path):
 # --targeted-notes adds a 'qwen_selected+targeted' column: same model calls, only re-bound.
 import json
 from explanations.token_accounting import finalize_accounting
 calls=tmp_path/'accounting/calls';calls.mkdir(parents=True)
 (calls/'a.json').write_text(json.dumps(event('a','qwen_selected')))
 (tmp_path/'metrics').mkdir()
 (tmp_path/'metrics/metrics.json').write_text(json.dumps({'methods':{'qwen_selected':{},'qwen_selected+targeted':{}}}))
 (tmp_path/'metrics/table.md').write_text('| Metric | qwen_selected | qwen_selected+targeted |\n')
 finalize_accounting(tmp_path,['qwen_selected'],10)
 assert '| End-to-end tokens per target | 12.0 | 12.0 |' in (tmp_path/'metrics/table.md').read_text()
