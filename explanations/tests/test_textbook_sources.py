from explanations.textbook_sources import select_package,chunk_page,BOOKS

def test_four_named_books_and_bounded_passages():
 assert set(BOOKS)=={'aima','pgm','rl','esl'}
 rows=chunk_page(' '.join('word'+str(i) for i in range(350)), 'aima',3,'search')
 assert all(len(r['text'].split())<=100 for r in rows)
 assert all(r['pdf_page']==3 and r['url'].startswith('https://') for r in rows)

def test_source_package_does_not_leak_unrelated_books():
 registry={'passages':[{'id':'x','lectures':['search'],'text':'A frontier'}, {'id':'y','lectures':['bayes'],'text':'A graph'}], 'resources':{'esl':{'status':'unavailable'}}}
 p=select_package(registry,'search')
 assert [r['id'] for r in p['passages']]==['x']
 assert p['resources']['esl']['status']=='unavailable'

def test_registry_checksum_detects_changed_evidence():
 from explanations.textbook_sources import validate_registry
 from explanations.store import fingerprint
 import pytest
 r={'resources':{},'passages':[]};r['artifact_hash']=fingerprint(r)
 validate_registry(r)
 r['passages'].append({'text':'changed'})
 with pytest.raises(ValueError):validate_registry(r)
