from explanations.lecture_metrics import reference_code

def test_evaluator_snapshot_uses_active_scoring_helpers(tmp_path):
 from explanations.lecture_metrics import evaluate
 from explanations.store import write_json,read_json
 write_json(tmp_path/'inputs/prepared.json',{'source':'x=1'})
 result=evaluate({},[],{},{},None,tmp_path/'metrics',0,None)
 assert result['status']=='unavailable_time_budget'
 identity=read_json(tmp_path/'metrics/evaluator-identity.json')
 assert 'semantic_scoring.py' in identity and 'compare_saved.py' not in identity

def test_rl_reference_code_uses_actual_owners_not_a_giant_span_starting_at_recap():
 source='text("Summary SARSA")\n\nclass SARSA:\n    def update(self):\n        self.q += 1\n'
 prepared={'source':source,'lines':{'x:1':{'line_number':1},'x:5':{'line_number':5}}}
 rows=reference_code(prepared,['x:1','x:5'],{'code':['SARSA']})
 assert list(rows)==['C:3-5']
 assert rows['C:3-5']['line_start']==3 and 'class SARSA' in rows['C:3-5']['text']
