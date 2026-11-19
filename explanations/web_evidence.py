"""Freeze a short, verified web passage for identical use in both methods."""
import argparse
import hashlib
import io
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from .atomic_evaluate import read_artifact, write_artifact
from .store import fingerprint


class VisibleText(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'):self.skip+=1
        if tag in ('p','div','br','li','h1','h2','h3'):self.parts.append(' ')
    def handle_endtag(self,tag):
        if tag in ('script','style'):self.skip=max(0,self.skip-1)
        self.parts.append(' ')
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)


def fetch_passage(url,quote,title):
    parsed=urlsplit(url)
    if parsed.scheme not in ('http','https') or parsed.username or parsed.password:
        raise ValueError('Use a public HTTP(S) source URL without credentials')
    if 'incompleteideas.net' in parsed.netloc and '/book/' in parsed.path:
        raise ValueError('Use the bounded book_section loader for textbook material')
    normalized=' '.join(quote.split())
    if not 3<=len(normalized.split())<=180:raise ValueError('Freeze a specific passage of 3-180 words')
    with urlopen(Request(url,headers={'User-Agent':'CS221-explanation-research/1.0'}),timeout=30) as response:
        raw=response.read(10*1024*1024+1);content_type=response.headers.get('Content-Type','')
    if len(raw)>10*1024*1024:raise ValueError('Source too large; supply a bounded public source')
    page=None
    if 'pdf' in content_type or raw.startswith(b'%PDF'):
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(raw))
        if len(reader.pages)>64:raise ValueError('Long documents require explicitly bounded section ingestion')
        texts=[p.extract_text() or '' for p in reader.pages]
        text=' '.join(texts)
        page=next((n+1 for n,t in enumerate(texts) if normalized in ' '.join(t.split())),None)
    else:
        parser=VisibleText();parser.feed(raw.decode('utf-8',errors='replace'));text=' '.join(parser.parts)
    if normalized not in ' '.join(text.split()):raise ValueError('Passage is not verbatim in the fetched source')
    return {'id':'web-'+fingerprint([url,normalized])[:16],'kind':'external','source_type':'web',
            'url':url,'title':title,'section':None,'pdf_page':page,'printed_page':None,
            'text':normalized,'document_sha256':hashlib.sha256(raw).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',required=True);p.add_argument('--title',required=True)
    p.add_argument('--quote-file',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--existing',type=Path);a=p.parse_args()
    rows=read_artifact(a.existing)['passages'] if a.existing else []
    row=fetch_passage(a.url,a.quote_file.read_text(),a.title)
    if row['id'] in {r['id'] for r in rows}:raise ValueError('Duplicate research passage')
    if a.out.exists():raise ValueError('Use a new external-source package path')
    write_artifact(a.out,{'kind':'web_passages','status':'complete','passages':rows+[row]})
    print(f'Verified and froze {len(rows)+1} short research passages: {a.out}')


if __name__=='__main__':main()
