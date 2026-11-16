"""Verify corpus-wide denominators and write the Section 4 LaTeX table."""
import argparse
import math
from pathlib import Path
from types import SimpleNamespace

from .atomic_evaluate import read_artifact
from .atomic_metrics import aggregate
from .compare_concept import preflight, line_identity
from .store import fingerprint, read_json, write_json


def render(directory, results, output):
    _, runs = preflight(directory)
    reports, audit = {}, {}
    for arm, data in runs.items():
        _, prepared, requests, responses_by_line, request_by_line, responses = data
        report = read_json(results / arm / 'report.json')
        snapshot = results / 'implementation-final' / 'compare_concept.py'
        implementation_source = snapshot.read_text() if snapshot.exists() else Path(__file__).with_name('compare_concept.py').read_text()
        if fingerprint(implementation_source) != report['implementation_hash']:
            raise ValueError('Missing or mismatched immutable evaluator snapshot')
        records = [read_artifact(p) for p in (results / arm / 'lines').glob('*.json')]
        if len(records) != 559 or set(r['line_id'] for r in records) != set(responses_by_line):
            raise ValueError('Section 4 requires all 559 target lines in both methods')
        if report['status'] != 'complete' or report['evaluated_lines'] != report['requested_lines'] or report['requested_lines'] != 559:
            raise ValueError('The saved report must also certify complete target coverage')
        for record in records:
            key = record['line_id']
            expected_identity = line_identity(responses_by_line[key],
                {'artifact_hash': report['evaluation_reference_hash']},
                {'artifact_hash': report['evaluation_inventory_hash']},
                SimpleNamespace(identity=report['provenance']), prepared, request_by_line[key],
                implementation_source=implementation_source)
            if record['evaluation_identity'] != expected_identity:
                raise ValueError('Per-line score identity does not match the current inputs and implementation')
        if report['response_hashes'] != {k: fingerprint(v) for k, v in responses.items()}:
            raise ValueError('Report does not evaluate the currently selected complete returns')
        if len(requests) != 8 or len(report['token_counts']) != 8:
            raise ValueError('All eight generation requests must be counted once')
        if {c['request_id'] for c in report['token_counts']} != {r['id'] for r in requests}:
            raise ValueError('Token count request mismatch')
        reproduced = aggregate(records, report['token_counts'], list(responses_by_line))
        if reproduced['status'] != 'complete':
            raise ValueError('Partial evaluation cannot populate full-lecture results')
        for metric, summary in reproduced['metrics'].items():
            actual = report['metrics'][metric]
            for field in ('micro', 'sum', 'denominator', 'eligible_lines'):
                a, b = summary[field], actual[field]
                if a is None or b is None:
                    if a != b:
                        raise ValueError('Empty denominator mismatch')
                elif not math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12):
                    raise ValueError('Corpus aggregate mismatch')
        if reproduced['token_efficiency'] != report['token_efficiency']:
            raise ValueError('Token totals or denominator mismatch')
        # Separate math.fsum calculation, independent of aggregate's sum implementation.
        values = {
            'lecture_attribution_precision': [c['score'] if c['citation_valid'] else 0 for r in records for c in r['lecture_claims']],
            'code_fact_recall': [f['score'] for r in records for f in r['code_facts']],
            'unsupported_code_claim_rate': [int(c['label'] != 'supported') for r in records for c in r['code_claims']],
            'lecture_fact_recall': [f['score'] for r in records for f in r['lecture_facts']],
            'evidence_retrieval_recall': [int(f['available']) for r in records for f in r['lecture_facts']],
        }
        for name, entries in values.items():
            expected = math.fsum(entries) / len(entries) if entries else None
            observed = report['metrics'][name]['micro']
            if expected is None or observed is None:
                if expected != observed:
                    raise ValueError('Empty claim/fact set mismatch')
            elif not math.isclose(expected, observed, rel_tol=1e-12, abs_tol=1e-12):
                raise ValueError('Independent pooled mean differs from report')
        reports[arm] = report
        audit[arm] = {'lines': len(records), 'requests': len(requests),
                      'denominators': {k: len(v) for k, v in values.items()},
                      'token_denominator': 559, 'verification': 'reaggregated records and independent math.fsum pooled means'}
    if reports['C']['evaluation_reference_hash'] != reports['fact_guided']['evaluation_reference_hash']:
        raise ValueError('Methods must share frozen scoring references')
    if reports['C']['evaluation_inventory_hash'] != reports['fact_guided']['evaluation_inventory_hash']:
        raise ValueError('Methods must share the same lecture fact inventory')
    labels = [
        ('lecture_attribution_precision', 'Lecture attribution precision'),
        ('code_fact_recall', 'Code-fact recall'),
        ('unsupported_code_claim_rate', 'Reference-unsupported code-claim rate'),
        ('lecture_fact_recall', 'Lecture-fact recall'),
        ('evidence_retrieval_recall', 'Evidence retrieval recall'),
    ]
    text = [r'Both methods cover all 559 visible nonblank target lines in eight requests.',
            r'Each semantic result pools every eligible claim or reference instance across',
            r'the complete explanation; it is not an average of group or per-line averages.',
            r'Parentheses give the full-corpus denominator $n$.',
            r'\begin{center}\small', r'\begin{tabular}{lrr}', r'\toprule',
            r'Metric & C: full transcript & Fact-guided\\', r'\midrule']
    for name, label in labels:
        cells = []
        for arm in ('C', 'fact_guided'):
            s = reports[arm]['metrics'][name]
            value = 'N/A' if s['micro'] is None else f"{s['micro']:.6f}"
            cells.append(f"{value} ({s['denominator']:,})")
        text.append(f'{label} & {cells[0]} & {cells[1]}' + r'\\')
    te = [reports[a]['token_efficiency'] for a in ('C', 'fact_guided')]
    text += [f"Tokens per target line & {te[0]['tokens_per_requested_line']:.6f} (559) & {te[1]['tokens_per_requested_line']:.6f} (559)" + r'\\',
             r'\bottomrule', r'\end{tabular}', r'\end{center}',
             f"Token totals are {te[0]['total_tokens']:,} for C and {te[1]['total_tokens']:,} for fact-guided,",
             r'counting each saved prompt and compact response once with the frozen Qwen tokenizer.',
             r'They exclude selection/evaluation costs and are not historical billing.',
             r'Concept and separate lecture assertions both enter transcript metrics;',
             r'Function/Outcome assertions enter code metrics. Empty transcript text receives',
             r'zero lecture recall wherever a reference exists. Lines without claims do not',
             r'create artificial precision successes; empty eligible sets are N/A.',
             r'Code facts were source-only and never supplied as generation guidance;',
             r'lecture references use a fresh full-transcript inventory and fresh line selections.',
             r'Automatic references, extraction and NLI remain uncalibrated; these scores',
             r'measure reference agreement, not factual accuracy or student learning.',
             r'The submitted citation corrections are included; the additional fact-guided',
             r'group-5 attempt is excluded.']
    output.write_text('\n'.join(text) + '\n', encoding='utf-8')
    write_json(results / 'aggregation_audit.json', audit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    render(args.directory, args.results, args.out)


if __name__ == '__main__':
    main()
