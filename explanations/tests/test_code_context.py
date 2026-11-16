"""Behavior checks for structural groups and bounded source selection."""
import ast
import unittest
from explanations.code_context import relevant_context, structural_groups


class ContextTests(unittest.TestCase):
    def test_dependencies_and_scope_without_unrelated_code(self):
        source = '''import math
SCALE = 2

def helper(value):
    return math.sqrt(value) * SCALE

def unrelated():
    value = "UNRELATED_SECRET"
    return value

def target(value):
    result = helper(value)
    return result
'''
        context = relevant_context(source, [12], 'lesson.py')
        self.assertIn('return math.sqrt(value) * SCALE', context['text'])
        self.assertIn('import math', context['text'])
        self.assertIn('SCALE = 2', context['text'])
        self.assertNotIn('UNRELATED_SECRET', context['text'])
        self.assertIn('lesson.py:12:', context['text'])
        self.assertEqual(context, relevant_context(source, [12], 'lesson.py'))

    def test_self_method_and_class_header(self):
        source = '''class Counter:
    factor = 2
    def helper(self, value):
        return value * self.factor
    def run(self):
        return self.helper(3)
'''
        text = relevant_context(source,[6],'lesson.py')['text']
        self.assertIn('class Counter:',text)
        self.assertIn('return value * self.factor',text)
        self.assertIn('factor = 2',text)

    def test_large_dependency_disclosed_not_full_file(self):
        source = 'def large():\n' + ''.join(f'    x{i} = {i}\n' for i in range(60)) + '\ndef target():\n    return large()\n'
        context=relevant_context(source,[64],'lesson.py')
        self.assertIn('def large():',context['text'])
        self.assertNotIn('x30 = 30',context['text'])
        self.assertTrue(context['omitted_dependency_bodies'])

    def test_short_function_keeps_nested_control_flow(self):
        source = '''def example(values):
    result = 0
    for value in values:
        if value > 0:
            result += value
    return result
'''
        records={f'lesson.py:{i}':{'hidden':False,'line_number':i} for i,s in enumerate(source.splitlines(),1) if s.strip()}
        groups=structural_groups(source,records,24)
        self.assertEqual(len(groups),1)
        self.assertEqual(groups[0]['target_ids'],list(records))
