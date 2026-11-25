"""Controlled checks catch false claims when source behavior changes."""
import hashlib
import json
from pathlib import Path

import pytest

from explanations.local_code_facts import build_verified_code_facts


def prepared_source(source=None):
    if source is None:
        path = Path(__file__).resolve().parents[2] / 'alignment/data/reinforcement_learning/trace.json'
        source = json.loads(path.read_text())['files']['reinforcement_learning.py']
    return {'source': source, 'file': 'rl.py', 'lines': {
        f'rl.py:{i}': {'hidden': False} for i in range(1, len(source.splitlines()) + 1)}}


def test_original_source_yields_six_scoped_code_facts_and_probe_observations():
    prepared = prepared_source()
    result = build_verified_code_facts(prepared)
    assert result['source_hash'] == hashlib.sha256(prepared['source'].encode()).hexdigest()
    assert len(result['facts']) == 6
    assert set(result['facts']) == {'rl.py:368', 'rl.py:386', 'rl.py:533', 'rl.py:538', 'rl.py:644', 'rl.py:701'}
    for row in result['facts'].values():
        assert row['id'].startswith('V:')
        assert row['kind'] == 'code'
        assert row['source_type'] == 'verified_code_fact'
        assert row['name'] in {'EstimatedMDP','ModelFreeMonteCarlo','SARSA','QLearning'}
        assert row['code_source_id'].startswith('C:')
        assert 0 < len(row['text'].split()) <= 45
        assert row['probe'] in result['probe_results']['observations']
    probes = result['probe_results']
    assert 'synthetic' in probes['scope'].lower()
    assert 'stub' in probes['scope'].lower()
    observations = probes['observations']
    assert observations['estimated_model']['unseen_successors'] == []
    assert observations['estimated_model']['repeated_reward'] == 8
    assert observations['estimated_model']['repeated_count'] == 2
    assert observations['estimated_model']['probabilities'] == pytest.approx([2/3, 1/3])
    assert observations['mc_returns']['before_end'] == 0
    assert observations['mc_returns']['q_values'] == [4, 4]
    assert observations['mc_mean']['means'] == pytest.approx([2, 3, 14/3])
    assert observations['td_policies']['sarsa_q'] == 2
    assert observations['td_policies']['qlearning_q'] == 5.5
    assert observations['td_policies']['behavior_actions'] == ['explore', 'explore']
    from explanations.local_lecture_library import _payload
    mc=result['facts']['rl.py:533'];sarsa=result['facts']['rl.py:644']
    packet=_payload({'title':'SARSA','questions':{}},{mc['id']:mc,sarsa['id']:sarsa},[])
    assert [r['name'] for r in packet['original_evidence']]==['ModelFreeMonteCarlo','SARSA']
    json.dumps(result)


def test_line_shift_is_discovered_and_unrelated_top_level_code_never_executes():
    source = prepared_source()['source']
    shifted = "raise RuntimeError('full lecture must never execute')\n\n" + source
    result = build_verified_code_facts(prepared_source(shifted))
    assert 'rl.py:370' in result['facts']
    assert 'rl.py:703' in result['facts']


@pytest.mark.parametrize('old,new', [
    ('prob = count / total_count', 'prob = total_count / count'),
    ('learning_rate = 1 / self.num_updates[state][action]', 'learning_rate = 0.5'),
    ('utilities = [0] * (T + 1)', 'utilities = [100] * (T + 1)'),
    ('self.transitions[state][action][next_state] += 1', 'self.transitions[state][action][next_state] += 2'),
])
def test_changed_operator_or_failed_probe_refuses_verified_facts(old, new):
    source = prepared_source()['source'].replace(old, new)
    with pytest.raises(ValueError):
        build_verified_code_facts(prepared_source(source))


def test_hidden_target_refuses_facts():
    prepared = prepared_source()
    prepared['lines']['rl.py:368']['hidden'] = True
    with pytest.raises(ValueError):
        build_verified_code_facts(prepared)
