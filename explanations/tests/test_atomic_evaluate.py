import tempfile
import unittest
from pathlib import Path
from explanations.atomic_evaluate import load_run, batch_context, build_inventory, write_artifact, read_artifact, build_references, syntax_facts


class RunnerContractTests(unittest.TestCase):
    def test_unknown_run_cannot_be_evaluated(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises((ValueError, FileNotFoundError)):
                load_run(Path(directory), 'C')


    def test_source_context_includes_class_initialization(self):
        source = 'class A:\n    def __init__(self):\n        self.x = 0\n    def update(self):\n        self.x += 1\n'
        prepared = {'source': source, 'file': 'x.py', 'lines': {'x.py:5': {'line_number': 5}}}
        self.assertIn('self.x = 0', batch_context(prepared, ['x.py:5'])['text'])



    def test_inventory_rejected_facts_are_incomplete_and_can_resume(self):
        class Model:
            identity = {'test': 1}
            repair = False
            def json(self, instruction, payload, max_tokens):
                return {'facts': [{'text': 'Update.', 'caption_ids': ['c1' if self.repair else 'invented']}]}
            def entail(self, pairs):
                return [.9] * len(pairs)
        model = Model()
        prepared = {'captions': {'c1': {'text': 'Update.', 'start': 0}}, 'transcript_hash': 't'}
        with tempfile.TemporaryDirectory() as directory:
            result = build_inventory(model, prepared, Path(directory))
            self.assertEqual(result['status'], 'incomplete')
            model.repair = True
            result = build_inventory(model, prepared, Path(directory))
            self.assertEqual(result['status'], 'complete')
            self.assertEqual(len(result['facts']), 1)

    def test_edited_reference_artifact_rejected(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'reference.json'
            write_artifact(path, {'facts': ['actual']})
            data = json.loads(path.read_text());data['facts']=['edited'];path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                read_artifact(path)

    def test_syntax_facts_do_not_borrow_neighbor_imports_or_execute_definitions(self):
        source='from edtrace import text\nfrom typing import Any\ndef main():\n    text("Hello")\n# explanation\n'
        self.assertEqual(syntax_facts(source,1), ['Imports text from edtrace.'])
        self.assertEqual(syntax_facts(source,3), ['Defines the callable main without executing its body.'])
        self.assertEqual(syntax_facts(source,5), ['This comment has no Python execution effect.'])

    def test_model_may_select_any_fact_actually_supplied_in_batch(self):
        from unittest.mock import patch
        class Model:
            identity={}
            def json(self, instruction, payload, max_tokens):
                return {'lines': {key: {'code_facts': ['Assigns a value.'], 'lecture_fact_ids': ['f2'] if key=='x.py:1' else []} for key in payload['targets']}}
        p={'source':'x=1\ny=2\n','file':'x.py','source_hash':'s','transcript_hash':'t',
           'lines':{'x.py:1':{'line_number':1,'code':'x=1'},'x.py:2':{'line_number':2,'code':'y=2'}}}
        inventory={'identity':'i','facts':{'f1':{'text':'First.'},'f2':{'text':'Second.'}}}
        with tempfile.TemporaryDirectory() as directory, patch('explanations.atomic_evaluate.reference_candidates',return_value={'x.py:1':['f1'],'x.py:2':['f2']}):
            result=build_references(Model(),p,['x.py:1','x.py:2'],inventory,Path(directory),2)
            self.assertEqual(result['status'],'complete')


if __name__ == '__main__':
    unittest.main()
