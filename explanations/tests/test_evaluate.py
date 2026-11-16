import unittest
from explanations.evaluate import paired_interval, quality_decision

class EvaluationTests(unittest.TestCase):
    def test_interval_and_inconclusive(self):
        self.assertIsNone(paired_interval([]))
        self.assertEqual(paired_interval([0]*15), [0,0])
        self.assertEqual(quality_decision({}, {} )['status'],'inconclusive')
        result=quality_decision({'B':{'correctness':[-1]*15},'C':{'correctness':[0]*15}}, {})
        self.assertEqual(result['arms']['B']['status'],'fails_quality')
        self.assertIn('C',result['arms'])
