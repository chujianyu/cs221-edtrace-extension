from explanations.semantic_scoring import ratio,provenance,note_text,sentences

def test_pooled_mean_uses_all_occurrences_not_mean_of_group_means():
    value=ratio([1,1,0]);assert value['denominator']==3
    assert value['value']==2/3 and value['value']!=(1+.5)/2

def test_canonical_provenance_resolves_code_spans_and_original_captions():
    evidence={'V:1':{'kind':'code','code_source_id':'C:3-5'},
              'P:a,b':{'kind':'lecture','caption_ids':['a','b']},'E:book':{'kind':'external'}}
    assert provenance('V:1',evidence)=={'C:3','C:4','C:5'}
    assert provenance('P:a,b',evidence)=={'L:a','L:b'}
    assert provenance('E:book',evidence)=={'E:book'}

def test_metadata_labels_are_removed_consistently_and_decimals_are_preserved():
    assert note_text('Concept: A new idea.')=='A new idea.'
    assert note_text('Key idea: A new idea.')=='A new idea.'
    assert sentences('Mechanism: The estimate is 1.5. The target changes.')==['The estimate is 1.5.','The target changes.']
