import unittest
from explanations.archive.atomic_fallback import split_claims, fallback_labels


class FallbackTests(unittest.TestCase):
    def test_every_original_bullet_retains_claims_and_parent_identity(self):
        rows=split_claims(['Function: Updates Q. It does not update the policy.', 'Outcome: Clears history; learned values remain.'])
        self.assertEqual([r['source_bullet'] for r in rows],[0,0,1,1])
        self.assertEqual(rows[0]['text'],'Updates Q.')

    def test_decimal_is_not_a_sentence_boundary(self):
        self.assertEqual(len(split_claims(['Uses 0.95 as the decay factor.'])),1)

    def test_absent_reference_support_is_unknown_not_contradiction(self):
        self.assertEqual(fallback_labels([.9,.2],.5),['supported','unknown'])


if __name__=='__main__':unittest.main()
