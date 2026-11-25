import unittest

class GenerationJsonTests(unittest.TestCase):
    def test_repairs_only_invalid_backslash_escapes_and_preserves_math(self):
        from explanations.generation_json import parse_generation_json
        raw=r'{"notes":[{"text":"The target uses \\Q and \gamma plus \(x\).","source_indices":[0]}]}'
        result=parse_generation_json(raw)
        self.assertEqual(result['notes'][0]['text'],r'The target uses \Q and \gamma plus \(x\).')
    def test_preserves_existing_valid_json_escapes(self):
        import json
        from explanations.generation_json import parse_generation_json
        value={'notes':[{'text':'First\nSecond \u03b3 and \\gamma with a "quote"','source_indices':[0]}]}
        self.assertEqual(parse_generation_json(json.dumps(value)),value)
    def test_does_not_accept_truncated_or_structurally_invalid_json(self):
        from explanations.generation_json import parse_generation_json
        for raw in [r'{"notes":[{"text":"\gamma"',r'{"notes":unquoted}',r'{"notes":[0,]}']:
            with self.subTest(raw=raw),self.assertRaises(ValueError):parse_generation_json(raw)
