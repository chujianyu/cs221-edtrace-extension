import unittest
from explanations.archive.strict_evaluate import validate_claims, report_markdown


class ArchivedStrictContractTests(unittest.TestCase):
    def test_report_does_not_render_unknown_as_zero(self):
        report = {'status': 'incomplete', 'requested_lines': 1, 'evaluated_lines': 0,
                  'metrics': {'code_fact_recall': {'micro': None, 'macro': None, 'denominator': 0}},
                  'token_efficiency': {'tokens_per_requested_line': None},
                  'code_claim_labels': {'supported': 0, 'contradicted': 0, 'unknown': 0}}
        self.assertIn('N/A', report_markdown(report))

    def test_claim_extraction_cannot_omit_original_bullets(self):
        answer = {'lines': {'x:1': {'code_claims': [{'source_bullet': 0, 'text': 'first', 'label': 'supported'}], 'lecture_claims': []}}}
        with self.assertRaises(ValueError):
            validate_claims(answer, ['x:1'], {'x:1': {'what': ['first', 'second'], 'lecture': []}})

    def test_null_claim_row_and_claim_rejected_cleanly(self):
        outputs = {'x:1': {'what': ['first'], 'lecture': []}}
        for value in [None, {'code_claims': [None], 'lecture_claims': []}]:
            with self.assertRaises(ValueError):
                validate_claims({'lines': {'x:1': value}}, ['x:1'], outputs)
