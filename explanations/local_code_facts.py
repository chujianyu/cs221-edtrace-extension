"""Deterministic code explanations backed by AST checks and small CPU probes.

These checks cover stated syntax and synthetic cases, not formal verification or
actual lecture outcomes. Only selected original class ASTs execute, in a child
interpreter; the complete lecture is never imported or executed.
"""
import ast
import hashlib
import json
import subprocess
import sys


_CLASS_NAMES = ('Agent', 'EstimatedMDP', 'ModelFreeMonteCarlo', 'SARSA', 'QLearning')
_SCOPE = ('Synthetic controlled probes of original class ASTs with minimal dependency '
          'stubs (MDP base and Step dataclass), stdlib defaultdict/partial, and actual '
          'NumPy. These are not observed lecture outcomes or formal verification.')

# This harness executes only the selected classes supplied through stdin. No
# lecture imports, display functions, graph setup, or full rollouts are loaded.
_PROBE_SCRIPT = r'''
import ast
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from functools import partial
import numpy as np

class MDP:
    pass

@dataclass
class Step:
    action: object
    prob: float
    reward: float
    state: object

payload = json.load(sys.stdin)
module = ast.parse(payload['classes'])
assert all(isinstance(node, ast.ClassDef) for node in module.body)
assert [node.name for node in module.body] == ['Agent', 'EstimatedMDP', 'ModelFreeMonteCarlo', 'SARSA', 'QLearning']
module.body.insert(0, ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0))
exec(compile(ast.fix_missing_locations(module), '<frozen-probe-classes>', 'exec'), globals())

model = EstimatedMDP(discount=0.5)
unseen = model.successors('unseen')
assert unseen == []
model.incorporate_feedback('s', 'a', 2, 'x', False)
model.incorporate_feedback('s', 'a', 8, 'x', False)
model.incorporate_feedback('s', 'a', 4, 'y', True)
steps = model.successors('s')
probabilities = [step.prob for step in steps]
assert model.rewards[('s', 'a', 'x')] == 8
assert model.transitions['s']['a']['x'] == 2
assert [step.state for step in steps] == ['x', 'y']
assert np.allclose(probabilities, [2/3, 1/3]) and np.isclose(sum(probabilities), 1)

mc = ModelFreeMonteCarlo(lambda state: 'a', epsilon=0, discount=0.5)
mc.Q['s1']['a'] = 999
mc.incorporate_feedback('s0', 'a', 2, 's1', False)
before_end = mc.Q['s0']['a']
assert before_end == 0 and mc.Q['s1']['a'] == 999
assert mc.num_updates['s0']['a'] == 0
mc.incorporate_feedback('s1', 'a', 4, 'end', True)
q_values = [mc.Q['s0']['a'], mc.Q['s1']['a']]
assert q_values == [4, 4]
assert mc.rollout == [] and mc.start_state is None

mc_mean = ModelFreeMonteCarlo(lambda state: 'a', epsilon=0, discount=0.5)
means = []
for reward in [2, 4, 8]:
    mc_mean.incorporate_feedback('s', 'a', reward, 'end', True)
    means.append(mc_mean.Q['s']['a'])
assert np.allclose(means, [2, 3, 14/3])
assert mc_mean.num_updates['s']['a'] == 3
# The source walks every visit, including repeated pairs in one episode.
mc_repeat = ModelFreeMonteCarlo(lambda state: 'a', epsilon=0, discount=0.5)
mc_repeat.incorporate_feedback('s', 'a', 2, 's', False)
mc_repeat.incorporate_feedback('s', 'a', 4, 'end', True)
assert mc_repeat.num_updates['s']['a'] == 2

sarsa = SARSA(lambda state: 'explore', epsilon=1, discount=0.5)
qlearning = QLearning(lambda state: 'explore', epsilon=1, discount=0.5)
behavior_actions = []
for agent in [sarsa, qlearning]:
    agent.Q['next']['explore'] = 2
    agent.Q['next']['greedy'] = 9
    assert agent.pi('next') == 'greedy'
    behavior_actions.append(agent.get_action('next'))
    agent.incorporate_feedback('s', 'a', 1, 'next', False)
assert behavior_actions == ['explore', 'explore']
assert sarsa.Q['s']['a'] == 2
assert qlearning.Q['s']['a'] == 5.5

print(json.dumps({
    'estimated_model': {'unseen_successors': unseen, 'repeated_reward': model.rewards[('s', 'a', 'x')],
                        'repeated_count': model.transitions['s']['a']['x'], 'probabilities': probabilities},
    'mc_returns': {'before_end': before_end, 'preset_next_q': 999, 'rewards': [2, 4],
                   'discount': 0.5, 'q_values': q_values},
    'mc_mean': {'rewards': [2, 4, 8], 'means': means, 'repeated_pair_updates': 2},
    'td_policies': {'epsilon': 1, 'reward': 1, 'discount': 0.5,
                    'continuation_q': {'explore': 2, 'greedy': 9},
                    'behavior_actions': behavior_actions,
                    'sarsa_q': sarsa.Q['s']['a'], 'qlearning_q': qlearning.Q['s']['a']}
}))
'''

_TEXTS = (
    'For each state-action pair, count/total_count normalizes observed next-state counts into empirical transition probabilities. An unseen state produces no successors, so this loop performs no division before observations exist.',
    'Feedback overwrites the reward stored for this exact (state, action, next_state) tuple; it does not average repeated rewards. The transition count increments separately, so repeated observations still accumulate probability evidence.',
    'After the episode ends, the backward recurrence builds discounted returns from observed rewards, starting with a zero terminal return. It uses the next return, not a next-state Q estimate; no Q update occurs before termination.',
    'Each visited state-action pair moves toward its sampled return by target minus current estimate. With learning rate 1/num_updates, its Q value is the arithmetic mean of observed returns; repeated visits each receive an update.',
    'SARSA samples the continuation action with epsilon-greedy get_action and bootstraps from that action’s Q value. This auxiliary sample enters the update target; the code does not guarantee it is the next action actually executed.',
    'Q-learning selects the greedy continuation action with pi for its bootstrap target. Behavior still uses epsilon-greedy get_action, so an exploratory behavior action can differ from the action whose Q value supplies the target.',
)
_PROBES = ('estimated_model', 'estimated_model', 'mc_returns', 'mc_mean', 'td_policies', 'td_policies')


def build_verified_code_facts(prepared: dict) -> dict:
    """Return six JSON-serializable facts; reject changed syntax or failed probes.

    The caller supplies a frozen ``source`` string plus ``file`` and visible
    ``lines`` metadata compatible with local_teaching.code_demo_targets. Nothing
    is persisted. Probe execution has a 20-second subprocess timeout and uses
    this interpreter (which must have NumPy installed).
    """
    # Lazy import avoids a cycle when local_teaching consumes this fact bank.
    from .local_teaching import CODE_DEMO, code_demo_targets

    source = prepared['source']
    targets = code_demo_targets(prepared)  # exact operator/statement AST matching
    tree = ast.parse(source)
    classes = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name in _CLASS_NAMES:
            if node.name in classes:
                raise ValueError('Ambiguous probe class: ' + node.name)
            classes[node.name] = node
    if set(classes) != set(_CLASS_NAMES):
        raise ValueError('Missing original probe classes')
    expected_rate = ast.dump(ast.parse('learning_rate = 1 / self.num_updates[state][action]').body[0])
    rates = [node for node in ast.walk(classes['ModelFreeMonteCarlo'])
             if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'learning_rate' for t in node.targets)]
    if len(rates) != 1 or ast.dump(rates[0]) != expected_rate:
        raise ValueError('Monte Carlo arithmetic-mean learning-rate AST changed')
    selected = ast.Module(body=[classes[name] for name in _CLASS_NAMES], type_ignores=[])
    try:
        completed = subprocess.run(
            [sys.executable, '-c', _PROBE_SCRIPT],
            input=json.dumps({'classes': ast.unparse(selected)}),
            text=True, capture_output=True, timeout=20, check=True,
        )
        observations = json.loads(completed.stdout)
    except (subprocess.SubprocessError, ValueError) as exc:
        raise ValueError('Controlled original-class probe failed; no verified facts emitted') from exc
    source_hash = hashlib.sha256(source.encode('utf-8')).hexdigest()
    facts = {}
    for key, spec, text, probe in zip(targets, CODE_DEMO, _TEXTS, _PROBES):
        node = classes[spec[0]]
        facts[key] = {
            'id': 'V:' + source_hash[:16] + ':' + key,
            'kind': 'code', 'source_type': 'verified_code_fact', 'name': spec[0], 'text': text,
            'code_source_id': f'C:{node.lineno}-{node.end_lineno}', 'probe': probe,
        }
    return {'source_hash': source_hash, 'facts': facts,
            'probe_results': {'scope': _SCOPE, 'observations': observations}}
