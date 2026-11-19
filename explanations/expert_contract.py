"""Validation for student-facing notes with explicit evidence provenance."""
import re


def validate_expert_entry(key, entry, evidence):
    errors=[]
    def fail(message):errors.append(f'{key}: {message}')
    what=entry.get('what',[]);lecture=entry.get('lecture',[]);external=entry.get('external')
    if not isinstance(what,list):return [f'{key}: what must be an array']
    context=evidence['context'];allowed=set(evidence['allowed_caption_ids'])
    for field in ('anchor','timestamp','primary_time'):
        if field in entry:fail('primary timestamp is frozen; do not generate '+field)
    if (context['kind'].startswith('presentation') or context['kind']=='section_introduction') and isinstance(what,list):
        if any(isinstance(b,str) and re.match(r'^\s*(Function|Outcome):',b,re.I) for b in what):
            fail('presentation notes must explain the idea, not Function/Outcome rendering')
    if isinstance(lecture,list):
        for bullet in lecture:
            if not isinstance(bullet,dict):continue
            ids=bullet.get('caption_ids',[])
            if isinstance(ids,list) and all(isinstance(x,str) for x in ids):
                if not set(ids)<=allowed:fail('lecture citation not supplied for this target')
                if bullet.get('role')=='primary' and not set(ids)<=set(context['nearby_caption_ids']):
                    fail('primary evidence must belong to the aligned nearby occurrence')
            if bullet.get('role') not in ('primary','background','comparison'):fail('invalid lecture evidence role')
    sources={p['id']:p for p in evidence['external']}
    if not isinstance(external,list):fail('external must be an array');external=[]
    for bullet in external:
        if not isinstance(bullet,dict):fail('invalid external evidence');continue
        if any(field in bullet for field in ('url','section','page','pdf_page','printed_page')):
            fail('external URL/section/page metadata is fixed; return the supplied source_id instead')
        sid=bullet.get('source_id');source=sources.get(sid) if isinstance(sid,str) else None
        quote=bullet.get('quote')
        if not source or not isinstance(quote,str) or not quote.strip():
            fail('unknown external source or missing quote');continue
        norm=' '.join(quote.split());text=' '.join(source['text'].split())
        if norm not in text or (len(norm.split())<3 and norm!=text):fail('external quote is not a verbatim supplied passage')
        if not isinstance(bullet.get('text'),str) or not bullet['text'].strip():fail('external claim is empty')
    mappings=entry.get('evidence_map');seen=set()
    if not isinstance(mappings,list):fail('evidence_map must cover every note');return errors
    for mapping in mappings:
        if not isinstance(mapping,dict):fail('invalid evidence mapping');continue
        index=mapping.get('note')
        if type(index) is not int or not 0<=index<len(what) or index in seen:fail('invalid/duplicate note index');continue
        seen.add(index);refs=mapping.get('sources')
        if not isinstance(refs,list) or not refs:fail('each note needs evidence sources');continue
        kinds={ref.get('kind') for ref in refs if isinstance(ref,dict) and isinstance(ref.get('kind'),str)}
        if len(kinds)>1:fail('mixed source kinds in one note: split lecture, code and external assertions into separate linked notes')
        for ref in refs:
            if not isinstance(ref,dict):fail('invalid source reference');continue
            kind=ref.get('kind')
            if kind=='code':continue
            seq=lecture if kind=='lecture' else external if kind=='external' else None
            n=ref.get('index')
            if not isinstance(seq,list) or type(n) is not int or not 0<=n<len(seq):fail('invalid provenance source/index')
        if any(isinstance(ref,dict) and ref.get('kind')=='external' for ref in refs):
            note=what[index]
            if isinstance(note,str) and not re.search(r'\[(?:Textbook|External)\b|(?:Textbook|External) insight:',note,re.I):
                fail('externally supported notes need a visible Textbook/External marker')
        elif isinstance(what[index],str) and re.search(r'\[(?:Textbook|External)\b|(?:Textbook|External) insight:',what[index],re.I):
            fail('a Textbook/External marker needs external provenance, not lecture or code attribution')
    if seen!=set(range(len(what))):fail('evidence_map omitted a student-facing note')
    return errors
