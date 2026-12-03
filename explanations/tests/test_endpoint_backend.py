"""EDTRACE_MODEL_BACKEND=endpoint: Alisha's LocalRunner with the same prompts and receipts, answered over HTTP."""
import http.server
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

from explanations import local_teaching as lt
from explanations.local_pipeline import EXTRACTOR, WRITER


class FakeTokenizer:
    """Stands in for the pinned Qwen tokenizer: formats and counts prompts without model files."""
    def apply_chat_template(self, messages, tokenize, add_generation_prompt, enable_thinking):
        return ''.join(f'<{m["role"]}>{m["content"]}' for m in messages) + '<assistant>'

    def encode(self, text, add_special_tokens=False):
        return text.split()


class Endpoint:
    """A local OpenAI-compatible server that records requests and replays canned answers."""
    def __init__(self, answers):
        self.answers, self.requests = list(answers), []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def reply(self, status, body):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append({'path': self.path, 'auth': self.headers['Authorization']})
                self.reply(200, {'data': [{'id': 'b-model'}, {'id': 'a-model'}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                outer.requests.append({'path': self.path, 'auth': self.headers['Authorization'], 'body': body})
                status, answer = outer.answers.pop(0)
                self.reply(status, answer)

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f'http://127.0.0.1:{self.server.server_port}/v1'

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def completion(content, finish='stop'):
    return 200, {'choices': [{'message': {'content': content}, 'finish_reason': finish}],
                 'usage': {'prompt_tokens': 40, 'completion_tokens': 7}}


class EndpointBackendTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        fake = types.ModuleType('transformers')
        fake.AutoTokenizer = types.SimpleNamespace(from_pretrained=lambda path, local_files_only: FakeTokenizer())
        self.patches = [mock.patch.dict(sys.modules, {'transformers': fake}),
                        mock.patch.object(lt.LocalRunner, 'cache_root', None, create=True)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def env(self, endpoint, **extra):
        return mock.patch.dict(os.environ, {'EDTRACE_MODEL_BACKEND': 'endpoint', 'LLM_BASE_URL': endpoint.base,
                                            'LLM_API_KEY': 'test-key', 'LLM_MODEL': 'writer-model', **extra})

    def runner(self, path=WRITER):
        r = lt.LocalRunner(path, self.tmp.name, lt.Deadline(60))
        r.cache_root = None   # no shared cross-run cache in tests
        return r

    def test_default_stays_local(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('EDTRACE_MODEL_BACKEND', None)
            self.assertIsNone(lt.endpoint_settings())
            self.assertIsNone(lt.endpoint_identity())

    def test_same_prompt_sent_to_the_endpoint_and_kept_as_a_receipt(self):
        endpoint = Endpoint([completion('{"selected": [1, 2]}')])
        try:
            with self.env(endpoint):
                runner = self.runner()
                value = runner.complete('Return {"selected": [...]}', {'topic': 'minimax'}, 180)
                self.assertEqual(value, {'selected': [1, 2]})
                sent = endpoint.requests[0]
                self.assertEqual(sent['path'], '/v1/chat/completions')
                self.assertEqual(sent['auth'], 'Bearer test-key')
                self.assertEqual(sent['body']['model'], 'writer-model')
                self.assertEqual(sent['body']['messages'], lt.LocalRunner.messages('Return {"selected": [...]}', {'topic': 'minimax'}))
                self.assertEqual((sent['body']['temperature'], sent['body']['top_p'], sent['body']['max_tokens']), (0.3, 0.9, 180))
                self.assertNotIn('chat_template_kwargs', sent['body'])   # only sent to Qwen models
                receipt = runner.calls[-1]['receipt']
                self.assertEqual((receipt['input_tokens'], receipt['output_tokens'], receipt['finish_reason']), (40, 7, 'stop'))
                self.assertTrue(lt.receipt_valid(receipt, runner.format_prompt('Return {"selected": [...]}', {'topic': 'minimax'}), runner.identity))
                self.assertNotIn('test-key', json.dumps(receipt))
                # Same call again: answered from the saved receipt, no request.
                self.assertEqual(self.runner().complete('Return {"selected": [...]}', {'topic': 'minimax'}, 180), {'selected': [1, 2]})
                self.assertEqual(len(endpoint.requests), 1)
        finally:
            endpoint.close()

    def test_extractor_role_and_qwen_thinking_off(self):
        endpoint = Endpoint([completion('{"facts": []}')])
        try:
            with self.env(endpoint, LLM_EXTRACTOR_MODEL='Qwen/Qwen3.5-4B'):
                runner = self.runner(EXTRACTOR)
                self.assertEqual(runner.identity['role'], 'extractor')
                runner.complete('Return {"facts": [...]}', {'evidence': []}, 650)
                body = endpoint.requests[0]['body']
                self.assertEqual(body['model'], 'Qwen/Qwen3.5-4B')
                self.assertEqual(body['chat_template_kwargs'], {'enable_thinking': False})
        finally:
            endpoint.close()

    def test_cut_off_answer_is_kept_but_not_accepted(self):
        endpoint = Endpoint([completion('{"selected": [1', finish='length')])
        try:
            with self.env(endpoint):
                with self.assertRaisesRegex(ValueError, 'Unfinished model response'):
                    self.runner().complete('Return {"selected": [...]}', {'t': 1}, 20)
        finally:
            endpoint.close()

    def test_rate_limit_is_retried_then_errors_stop_the_run(self):
        endpoint = Endpoint([(429, {'error': 'slow down'}), completion('{"selected": []}'), (401, {'error': 'bad key'})])
        try:
            with self.env(endpoint), mock.patch.object(lt.time, 'sleep', lambda s: None):
                self.assertEqual(self.runner().complete('Return {"selected": [...]}', {'t': 2}, 20), {'selected': []})
                with self.assertRaisesRegex(RuntimeError, 'HTTP 401'):
                    self.runner().complete('Return {"selected": [...]}', {'t': 3}, 20)
        finally:
            endpoint.close()

    def test_local_and_endpoint_answers_never_mix(self):
        endpoint = Endpoint([])
        try:
            with self.env(endpoint):
                remote = self.runner().identity
            local = {'backend': 'local_mlx', 'model_path': str(WRITER), 'revision': WRITER.name, 'thinking': False,
                     'temperature': 0.3, 'top_p': 0.9, 'mlx_lm': '0.32.2'}
            self.assertNotEqual(lt.generation_signature(remote), lt.generation_signature(local))
        finally:
            endpoint.close()

    def test_missing_settings_fail_early_and_list_models(self):
        with mock.patch.dict(os.environ, {'EDTRACE_MODEL_BACKEND': 'endpoint', 'LLM_BASE_URL': '', 'LLM_API_KEY': ''}):
            with self.assertRaises(SystemExit):
                lt.endpoint_settings()
        endpoint = Endpoint([])
        try:
            with mock.patch.dict(os.environ, {'LLM_BASE_URL': endpoint.base, 'LLM_API_KEY': 'k'}):
                os.environ.pop('EDTRACE_MODEL_BACKEND', None)
                self.assertEqual(lt.endpoint_models(), ['a-model', 'b-model'])
            self.assertEqual(endpoint.requests[0]['path'], '/v1/models')
        finally:
            endpoint.close()

    def test_releasing_an_endpoint_runner_between_stages(self):
        from explanations.local_pipeline import release
        endpoint = Endpoint([])
        try:
            with self.env(endpoint):
                runner = self.runner()
            release(runner)   # the pipeline frees each stage's runner; there is no MLX cache to clear
            self.assertIsNone(runner.tokenizer)
        finally:
            endpoint.close()

    def test_run_identity_records_the_endpoint_without_the_key(self):
        endpoint = Endpoint([])
        try:
            with self.env(endpoint, LLM_EXTRACTOR_MODEL='small'):
                identity = lt.endpoint_identity()
            self.assertEqual(identity, {'backend': 'endpoint', 'host': endpoint.base.split('/')[2],
                                        'writer_model': 'writer-model', 'extractor_model': 'small'})
        finally:
            endpoint.close()


if __name__ == '__main__':
    unittest.main()
