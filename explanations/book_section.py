"""Extract and seal one explicitly bounded section; never build a whole-book index."""
import argparse
import hashlib
import logging
import re
from pathlib import Path
from .atomic_evaluate import write_artifact


def extract_section(pdf, start_page, end_page, heading, next_heading, url, section, output, printed_start=None):
    from pypdf import PdfReader
    if start_page<1 or end_page<start_page or end_page-start_page>8:
        raise ValueError('Specify one bounded section of at most nine PDF pages')
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    reader=PdfReader(str(pdf))
    pages=[]
    for n in range(start_page,end_page+1):
        text=reader.pages[n-1].extract_text() or ''
        # Running headers are not section content (e.g. the next section's title
        # printed above the final exercises on the same physical page).
        text=re.sub(r'\A(?:\d+\.\d+\. [^\n]+|\d+ Chapter [^\n]+)\n','',text)
        pages.append(text)
    combined='\n\f\n'.join(pages)
    first=re.search(heading,combined,re.M)
    last=re.search(next_heading,combined[first.end():],re.M) if first else None
    if not first or not last:raise ValueError('Section boundaries not found; do not export unverified book text')
    lo=first.start();hi=first.end()+last.start()
    selected=combined[lo:hi]
    tokens=list(re.finditer(r'\S+',selected));passages=[]
    for start in range(0,len(tokens),65):
        group=tokens[start:start+80]
        if not group:continue
        text=selected[group[0].start():group[-1].end()]
        offset=lo+group[0].start();page=start_page+combined[:offset].count('\f')
        end_page_number=start_page+combined[:lo+group[-1].end()].count('\f')
        passages.append({'id':f'book-{section}-{len(passages):03d}','kind':'external','url':url,
                         'section':section,'pdf_page':page,
                         'pdf_pages':[page,end_page_number],
                         'printed_page':printed_start+(page-start_page) if printed_start is not None else None,
                         'text':text})
    write_artifact(output,{'kind':'book_section','section':section,'source_url':url,
        'pdf_sha256':hashlib.sha256(Path(pdf).read_bytes()).hexdigest(),
        'pdf_pages':[start_page,end_page],'heading_pattern':heading,'next_heading_pattern':next_heading,
        'topics':re.findall(r'[A-Za-z]{4,}',heading)[:1],
        'passages':passages,'status':'complete'})
    return passages


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('pdf',type=Path);p.add_argument('--start-page',type=int,required=True)
    p.add_argument('--end-page',type=int,required=True);p.add_argument('--heading',required=True)
    p.add_argument('--next-heading',required=True);p.add_argument('--url',required=True)
    p.add_argument('--section',required=True);p.add_argument('--printed-start',type=int)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    rows=extract_section(a.pdf,a.start_page,a.end_page,a.heading,a.next_heading,a.url,a.section,a.out,a.printed_start)
    print(f'Sealed {len(rows)} passages from section {a.section} only: {a.out}')


if __name__=='__main__':main()
