"""Frozen page-bounded official textbook excerpts, filtered to the lecture before retrieval."""
import argparse
import hashlib
import logging
import re
import unicodedata
from pathlib import Path
from .store import read_json,write_json,fingerprint

BOOKS={
 'aima':{'title':'Artificial Intelligence: A Modern Approach (official algorithm supplement)', 'url':'https://aima.cs.berkeley.edu/algorithms.pdf'},
 'pgm':{'title':'Probabilistic Graphical Models: Principles and Techniques (authors public introduction)', 'url':'https://pgm.stanford.edu/intro.pdf'},
 'rl':{'title':'Reinforcement Learning: An Introduction, second edition','url':'http://incompleteideas.net/book/RLbook2020.pdf'},
 'esl':{'title':'The Elements of Statistical Learning, second edition','url':'https://hastie.su.domains/ElemStatLearn/printings/ESLII_print12.pdf'}}
# Each range is an explicitly bounded PDF excerpt, NOT a whole-book index.
SECTIONS={
 'aima':[(4,7,'Search algorithms',['search','ucs_astar']),
         (11,12,'Adversarial search',['games','simultaneous_games']),
         (16,21,'Logical agents',['propositional_logic']),
         (33,35,'Probabilistic inference',['bayes','bayes_learning','gibbs_sampling']),
         (42,43,'Decision processes',['mdp']),
         (46,47,'Learning algorithms',['linear_regression','linear_classification','backpropagation','deep_learning','tensors']),
         (50,51,'Reinforcement learning algorithms',['reinforcement_learning','td_learning','function_approximation','policy_gradient','improved_policy_gradient'])],
 'pgm':[(1,6,'Introduction: representation, inference and learning',['bayes','bayes_learning','gibbs_sampling'])],
 'rl':[(69,71,'3.1 Agent-environment interface',['mdp','reinforcement_learning']),
       (80,83,'3.5 Policies and value functions',['mdp','reinforcement_learning']),
       (104,106,'4.4 Value iteration',['mdp']),
       (142,145,'6.1 TD prediction',['td_learning','reinforcement_learning']),
       (151,153,'6.4 Sarsa',['reinforcement_learning','td_learning']),
       (223,226,'9.3 Stochastic gradient methods',['function_approximation']),
       (344,347,'13.1-13.2 Policy approximation and gradients',['policy_gradient','improved_policy_gradient']),
       (348,353,'13.3-13.5 REINFORCE, baselines and actor-critic excerpts',['policy_gradient','improved_policy_gradient'])],
 # Correct pages must be verified for an imported ESL edition before extraction.
 'esl':[]}

def chunk_page(text,book,page,section):
    text=unicodedata.normalize('NFKC',text).replace('\x00',' ')
    tokens=list(re.finditer(r'\S+',text));rows=[]
    # Exact bounded spans with overlap preserve local context and page attribution.
    for start in range(0,len(tokens),80):
        group=tokens[start:start+100]
        if len(group)<8:continue
        snippet=text[group[0].start():group[-1].end()]
        rows.append({'id':f'{book}-p{page}-{start}','kind':'external','text':snippet,
                     'url':BOOKS[book]['url'],'title':BOOKS[book]['title'],
                     'section':section,'pdf_page':page,'pdf_pages':[page,page],
                     'extraction':'original PDF text','span_sha256':hashlib.sha256(snippet.encode()).hexdigest()})
    return rows

def validate_registry(registry):
    body=dict(registry)
    if body.pop('artifact_hash',None)!=fingerprint(body):raise ValueError('Textbook registry checksum mismatch')
    for row in registry['passages']:
        if row.get('span_sha256')!=hashlib.sha256(row['text'].encode()).hexdigest():raise ValueError('Textbook excerpt checksum mismatch')


def select_package(registry,lecture):
    package={'kind':'lecture_textbook_excerpts','lecture':lecture,
             'resources':registry['resources'],'passages':[p for p in registry['passages'] if lecture in p.get('lectures',[])]}
    package['artifact_hash']=fingerprint(package);return package

def prepare(directory,out):
    from pypdf import PdfReader
    logging.getLogger('pypdf').setLevel(logging.CRITICAL)
    directory=Path(directory);resources={};passages=[]
    for book,meta in BOOKS.items():
        path=directory/(book+'.pdf');ranges=SECTIONS[book]
        if not path.exists() or not ranges:
            resources[book]={**meta,'status':'unavailable' if not path.exists() else 'needs_verified_page_ranges',
                'reason':'No readable local PDF or no page ranges verified for this edition; never used as claim evidence.'}
            continue
        reader=PdfReader(path);digest=hashlib.sha256(path.read_bytes()).hexdigest();used=[]
        for lo,hi,section,lectures in ranges:
            assert 1<=lo<=hi<=len(reader.pages) and hi-lo<8
            for page in range(lo,hi+1):
                ocr=directory/f'{book}-ocr-p{page}.txt'
                proof=directory/'pgm-ocr-source.sha256'
                verified_ocr=ocr.exists() and (book!='pgm' or (proof.exists() and proof.read_text().strip()==digest))
                text=ocr.read_text() if verified_ocr else reader.pages[page-1].extract_text() or ''
                if book=='pgm' and not verified_ocr:continue  # Embedded font has no reliable Unicode map.
                rows=chunk_page(text,book,page,section)
                for r in rows:r.update(lectures=lectures,pdf_sha256=digest,extraction='Vision OCR of official PDF page' if ocr.exists() else r['extraction'])
                passages.extend(rows);used.append(page)
        resources[book]={**meta,'status':'ready' if used else 'unreadable_text',
                         'pdf_sha256':digest,'pdf_pages':sorted(set(used))}
    previews=[]
    for chapter,lectures in [(3,['linear_regression','backpropagation']),
                             (4,['linear_classification']),
                             (11,['deep_learning','backpropagation','tensors'])]:
        path=directory/f'esl-ch{chapter}.pdf'
        if not path.exists():continue
        reader=PdfReader(path);assert len(reader.pages)<=2
        for page in range(1,len(reader.pages)+1):
            for row in chunk_page(reader.pages[page-1].extract_text() or '', 'esl',page,f'Chapter {chapter}, public two-page preview'):
                row.update(id=f'esl-ch{chapter}-'+row['id'],lectures=lectures,
                           url=f'https://page-one.springer.com/pdf/preview/10.1007/978-0-387-84858-7_{chapter}',
                           pdf_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                passages.append(row)
        previews.append(chapter)
    if previews:resources['esl']={**BOOKS['esl'],'status':'ready_public_previews','chapters':previews,
                                  'scope':'Only publisher public two-page previews; full book was not retrieved.'}
    registry={'schema_version':1,'resources':resources,'passages':passages,'scope':'Only explicit bounded ranges; no whole-book indexing.'}
    registry['artifact_hash']=fingerprint(registry);write_json(out,registry)
    return registry

def download_sources(directory):
    import requests
    import shutil
    import subprocess
    import tempfile
    import sys
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    downloads={k+'.pdf':v['url'] for k,v in BOOKS.items() if k!='esl'}
    downloads.update({f'esl-ch{ch}.pdf':f'https://page-one.springer.com/pdf/preview/10.1007/978-0-387-84858-7_{ch}' for ch in (3,4,11)})
    errors={}
    for name,url in downloads.items():
        path=directory/name
        if path.exists():continue
        try:
            response=requests.get(url,timeout=60);response.raise_for_status()
            if not response.content.startswith(b'%PDF'):raise ValueError('Endpoint did not return a PDF')
            path.write_bytes(response.content)
        except (requests.RequestException,ValueError) as error:errors[name]=str(error)
    pgm=directory/'pgm.pdf';proof=directory/'pgm-ocr-source.sha256'
    if pgm.exists() and sys.platform=='darwin' and shutil.which('pdftoppm') and shutil.which('swift'):
        digest=hashlib.sha256(pgm.read_bytes()).hexdigest()
        if not (proof.exists() and proof.read_text().strip()==digest):
            with tempfile.TemporaryDirectory(prefix='edtrace-book-ocr-') as temp:
                prefix=Path(temp)/'page'
                subprocess.run(['pdftoppm','-f','1','-l','6','-r','130','-png',str(pgm),str(prefix)],check=True)
                images=sorted(Path(temp).glob('page-*.png'))
                subprocess.run(['swift','-module-cache-path',str(Path(temp)/'swift-cache'),str(Path(__file__).with_name('ocr_pages.swift')),*map(str,images)],check=True)
                for i,image in enumerate(images,1):(directory/f'pgm-ocr-p{i}.txt').write_text(image.with_suffix('.txt').read_text())
                proof.write_text(digest)
    write_json(directory/'download-report.json',{'sources':downloads,'errors':errors})


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--directory',type=Path,default=Path('explanations/.cache/textbooks'))
    p.add_argument('--out',type=Path,default=Path('explanations/.cache/textbooks/registry.json'))
    p.add_argument('--download',action='store_true',help='Fetch public official sources; only bounded excerpts enter the registry')
    a=p.parse_args()
    if a.download:download_sources(a.directory)
    r=prepare(a.directory,a.out);print({k:v['status'] for k,v in r['resources'].items()})
if __name__=='__main__':main()
