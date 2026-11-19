"""Pooled metrics for complete requested expert-note sets, with explicit denominators."""
import math
from .atomic_metrics import aggregate, _summary


def aggregate_expert(records, token_counts, expected_ids, selection_tokens=0, threshold=.5):
    if not 0<=threshold<=1 or (selection_tokens is not None and selection_tokens<0):raise ValueError('Invalid metric configuration')
    legacy=[]
    for row in records:
        claims=row.get('claims',[])
        for claim in claims:
            if len(set(claim['sources']))!=1 or not set(claim['sources'])<={'code','lecture','external'}:raise ValueError('Ambiguous or unknown claim provenance')
            for field in ('support','relevance','line_entailment'):
                value=claim[field]
                if not isinstance(value,(float,int)) or not math.isfinite(value) or not 0<=value<=1:raise ValueError('Invalid semantic claim score')
        legacy.append({**row,
            'code_claims':[{'label':'supported' if c.get('code_support',c['support'])>=threshold else 'unknown'}
                           for c in claims if 'code' in c['sources']],
            'lecture_claims':[{'score':c.get('lecture_support',c['support']),'citation_valid':True}
                              for c in claims if 'lecture' in c['sources']]})
    result=aggregate(legacy,token_counts,expected_ids)
    rows=[r for r in records if r['status']=='complete']
    metric=result['metrics']
    metric['external_attribution_precision']=_summary([
        [c.get('external_support',c['support']) for c in r.get('claims',[]) if 'external' in c['sources']] for r in rows])
    metric['external_fact_recall']=_summary([[f['score'] for f in r.get('explanatory_facts',[]) if f.get('external_ids')] for r in rows])
    metric['explanatory_fact_recall']=_summary([[f['score'] for f in r.get('explanatory_facts',[])] for r in rows])
    metric['grounded_added_value_rate']=_summary([
        [int(c['support']>=threshold and c['relevance']>=threshold and c['line_entailment']<threshold)
         for c in r.get('claims',[])] for r in rows])
    metric['restatement_rate']=_summary([[int(c['line_entailment']>=threshold) for c in r.get('claims',[])] for r in rows])
    metric['primary_evidence_sequence_consistency']=_summary([[int(v) for v in r.get('primary_consistency',[])] for r in rows])
    if any(r.get('grounding_catalog_applied') for r in rows):
        metric['grounding_evidence_retrieval_recall']=_summary([[int(f['grounding_available']) for f in r.get('lecture_facts',[]) if 'grounding_available' in f] for r in rows])
    result['evidence_metadata_support']=_summary([r.get('evidence_metadata_support',[]) for r in rows])
    result['explanatory_categories']={kind:_summary([[f['score'] for f in r.get('explanatory_facts',[]) if f['kind']==kind] for r in rows])
        for kind in ('definition','motivation','mechanism','benefit','comparison','limitation')}
    tokens=result['token_efficiency'];tokens['selection_tokens']=selection_tokens
    tokens['end_to_end_tokens_per_line']=(tokens['total_tokens']+selection_tokens)/len(expected_ids) if expected_ids and token_counts and selection_tokens is not None else None
    result['scope_policy']='all requested targets; full_lecture_complete must be checked before publishing a complete RL table'
    result['claim_scope']='student-facing what notes only; evidence metadata is not extra student-facing content'
    result['threshold']=threshold
    result['limits']=['NLI and automatic source-reference judgments are uncalibrated.',
        'Reference-unsupported does not establish falsehood.',
        'Added information is a diagnostic, not proof of pedagogical insight or learning.',
        'Temporal consistency measures conformance to frozen alignment, not independent timestamp accuracy.',
        'Long NLI premises use windows; complementary evidence can be missed across windows.',
        'Reconstructed generation tokens are not historical billing; shared external ingestion is reported separately.']
    return result


def verify_pooled(report, records, expected_ids):
    """Independent fsum proof for the new quality denominator, not a mean of line means."""
    if report['status']!='complete' or set(r['line_id'] for r in records)!=set(expected_ids):
        raise ValueError('Complete requested target coverage required')
    values=[int(c['support']>=report['threshold'] and c['relevance']>=report['threshold'] and c['line_entailment']<report['threshold'])
            for row in records for c in row['claims']]
    metric=report['metrics']['grounded_added_value_rate']
    if metric['denominator']!=len(values):raise ValueError('Claim denominator mismatch')
    value=math.fsum(values)/len(values) if values else None
    if value!=metric['micro']:raise ValueError('Pooled added-value mean mismatch')
