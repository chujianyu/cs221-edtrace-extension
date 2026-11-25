import numpy as np
from explanations.selected_evidence import diverse_indices,expand_selected

def test_retrieval_covers_distinct_questions_instead_of_duplicate_mentions():
 passages=[{'caption_ids':['a','b']},{'caption_ids':['b','c']},{'caption_ids':['d','e']}]
 scores=np.array([[.9,.89,.1],[.1,.1,.8]])
 assert diverse_indices(passages,scores,2)==[0,2]

def test_selected_context_expands_only_adjacent_contiguous_original_captions():
 p={'captions':{'a':{'start':0,'text':'before'},'b':{'start':10,'text':'selected'},'c':{'start':20,'text':'after'},'d':{'start':100,'text':'unrelated'}}}
 assert expand_selected(p,{'b'})=={'a','b','c'}

def test_binding_keeps_complete_notes_within_total_word_budget():
 from explanations.local_lecture_library import bind_library
 text=' '.join(['bootstrapping']*50)
 units=[{'id':str(i),'label':label,'focus':focus,'text':text+f' {i}','sources':['C:1-1']} for i,(label,focus) in enumerate([('Concept','on_policy'),('Mechanism','bootstrap'),('Connection','comparison'),('Trade-off','tradeoff')])]
 contexts={'x':{'display':'- SARSA bootstrapping','code':'text("SARSA")','scope':['sarsa'],'teaching_role':'recap','kind':'presentation_text','minimum_notes':1}}
 result=bind_library('sarsa',units,['x'],contexts,{'C:1-1':{'kind':'code','text':'x=1'}},{})
 assert sum(len(u['text'].split()) for u in result['units'])<=190
