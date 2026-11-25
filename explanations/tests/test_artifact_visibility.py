"""Current pipeline inputs and products must remain visible to Git."""
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]


def test_current_inputs_caches_and_outputs_are_not_ignored():
    paths=[
        'explanations/.cache/textbooks/registry.json',
        'explanations/.cache/local-raw-calls/current.json',
        'explanations/.cache/huggingface/blobs/current.safetensors',
        'explanations/.cache/local-expert-venv/lib/current.so',
        'explanations/.cache/metrics-venv/lib/current.so',
        'explanations/output/current/lecture.log',
        'explanations/output/current/extension.zip',
        'explanations/__pycache__/local_pipeline.cpython-312.pyc',
    ]
    result=subprocess.run(['git','check-ignore','--no-index',*paths],cwd=ROOT,text=True,capture_output=True)
    assert result.returncode==1,result.stdout+result.stderr


def test_retired_pipeline_is_ignored():
    result=subprocess.run(['git','check-ignore','--no-index','explanations/archive/retired/example.json'],
                          cwd=ROOT,text=True,capture_output=True)
    assert result.returncode==0


def test_pipeline_has_no_historical_output_bootstrap():
    source=(ROOT/'explanations/local_pipeline.py').read_text()
    assert 'seed_raw_cache' not in source


def test_runtime_bytecode_stays_in_visible_pipeline_cache():
    import os
    import sys
    expected=str(ROOT/'explanations/.cache/python-bytecode')
    assert sys.pycache_prefix==expected
    assert os.environ.get('PYTHONPYCACHEPREFIX')==expected


def test_test_runner_cache_is_a_visible_pipeline_product(pytestconfig):
    assert Path(pytestconfig.cache._cachedir).resolve()==ROOT/'explanations/.cache/pytest'
