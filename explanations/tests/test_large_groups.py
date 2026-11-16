import tempfile
import unittest
from pathlib import Path
from explanations.prepare import prepare
from explanations.export import export_run
from explanations.code_context import relevant_context

ROOT=Path(__file__).resolve().parents[2]

class LargeGroupTests(unittest.TestCase):
    def test_full_lecture_in_eight_c_requests(self):
        p=prepare(ROOT,'reinforcement_learning')
        self.assertEqual(len(p['groups']),8)
        targets=[k for g in p['groups'] for k in g['target_ids']]
        self.assertEqual(len(targets),len(set(targets)))
        self.assertEqual(set(targets),{k for k,v in p['lines'].items() if not v['hidden']})
        with tempfile.TemporaryDirectory() as tmp:
            run=Path(tmp)/'c-selected'
            m=export_run(p,run,count=0,replicates=1,arms=('C',))
            self.assertEqual(len(m['requests']),8)
            for r in m['requests'].values():
                text=(run/r['prompt_file']).read_text()
                self.assertIn('Function:',text)
                self.assertIn('Outcome:',text)
                self.assertIn('Concept:',text)
                self.assertIn('Tentative timing hint',text)
                self.assertNotIn('"visits":',text)
                self.assertNotIn('{{',text)

    def test_inherited_helper_body_included(self):
        source='class Base:\n    def update(self, x):\n        self.value = x\n\nclass Child(Base):\n    def run(self):\n        self.update(3)\n'
        result=relevant_context(source,[7],'lesson.py')
        self.assertIn('self.value = x',result['text'])
