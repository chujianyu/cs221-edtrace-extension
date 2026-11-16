"""Pure aggregation for auditable automatic atomic-fact evaluation."""
import math
from collections import Counter


def citation_valid(item, captions):
    ids = item.get('caption_ids')
    if not isinstance(ids, list) or not ids or any(i not in captions for i in ids):
        return False
    positions = {key: n for n, key in enumerate(captions)}
    ix = [positions[i] for i in ids]
    if ix != list(range(ix[0], ix[0] + len(ix))):
        return False
    speech = ' '.join(' '.join(captions[i]['text'] for i in ids).split())
    quote = item.get('quote', '')
    if not isinstance(quote, str):
        return False
    quote = ' '.join(quote.split())
    return bool(quote and quote in speech and
                (len(quote.split()) >= 3 or quote == speech) and
                not isinstance(item.get('t'), bool) and
                item.get('t') == captions[ids[0]]['start'])


def _summary(per_line):
    values = [v for row in per_line for v in row]
    if any(not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 1
           for v in values):
        raise ValueError('Semantic scores must be finite and in [0, 1]')
    means = [sum(row) / len(row) for row in per_line if row]
    return {'micro': sum(values) / len(values) if values else None,
            'macro': sum(means) / len(means) if means else None,
            'sum': sum(values), 'denominator': len(values), 'eligible_lines': len(means)}


def aggregate(records, token_counts, expected_ids):
    expected = set(expected_ids)
    if len(expected) != len(expected_ids):
        raise ValueError('Duplicate expected lines')
    by_id = {r['line_id']: r for r in records}
    if len(by_id) != len(records) or set(by_id) - expected:
        raise ValueError('Duplicate or unexpected metric records')
    missing = sorted(expected - set(by_id))
    failed = sorted(r['line_id'] for r in records if r['status'] != 'complete')
    rows = [r for r in records if r['status'] == 'complete']
    labels = Counter(c['label'] for r in rows for c in r['code_claims'])
    if set(labels) - {'supported', 'contradicted', 'unknown'}:
        raise ValueError('Unknown verification label')
    metrics = {
        'lecture_attribution_precision': _summary([
            [c['score'] if c['citation_valid'] else 0 for c in r['lecture_claims']] for r in rows]),
        'code_fact_recall': _summary([[f['score'] for f in r['code_facts']] for r in rows]),
        'unsupported_code_claim_rate': _summary([
            [int(c['label'] != 'supported') for c in r['code_claims']] for r in rows]),
        'lecture_fact_recall': _summary([[f['score'] for f in r['lecture_facts']] for r in rows]),
        'evidence_retrieval_recall': _summary([
            [int(f['available']) for f in r['lecture_facts']] for r in rows]),
    }
    requests = [t['request_id'] for t in token_counts]
    if len(set(requests)) != len(requests):
        raise ValueError('Duplicate token request')
    input_tokens = sum(t['input'] for t in token_counts)
    output_tokens = sum(t['output'] for t in token_counts)
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError('Negative token count')
    total = input_tokens + output_tokens
    return {'status': 'incomplete' if missing or failed else 'complete',
            'requested_lines': len(expected), 'evaluated_lines': len(rows),
            'missing_lines': missing, 'failed_lines': failed,
            'metrics': metrics,
            'code_claim_labels': {k: labels[k] for k in ('supported', 'contradicted', 'unknown')},
            'token_efficiency': {'input_tokens': input_tokens, 'output_tokens': output_tokens,
                                 'total_tokens': total,
                                 'tokens_per_requested_line': total / len(expected) if expected and token_counts else None,
                                 'covered_reference_facts_per_1000_tokens':
                                     1000 * (metrics['code_fact_recall']['sum'] + metrics['lecture_fact_recall']['sum']) / total
                                     if total and not missing and not failed else None,
                                 'request_count': len(token_counts),
                                 'historical_billed_usage': None}}
