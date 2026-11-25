from explanations.teaching_precision import precision_errors

def test_sarsa_requires_operational_target_and_both_neighboring_methods():
 notes=[{'focus':'on_policy','text':'The behavior policy selects the continuation action.'},
        {'focus':'bootstrap','text':'It estimates the future.'},
        {'focus':'comparison','text':'It is like Monte Carlo.'}]
 errors=precision_errors('sarsa',notes)
 assert any('formula' in e for e in errors) and any('Q-learning' in e for e in errors)
 notes[1]['text']="The target is r + gamma Q(s_next,a_next): r is reward, gamma the discount, and Q the current estimate for the successor state and behavior-policy action."
 notes[2]['text']='Monte Carlo waits for complete returns; SARSA bootstraps a behavior-policy continuation; Q-learning uses a greedy continuation.'
 assert precision_errors('sarsa',notes)==[]

def test_other_ai_topics_do_not_receive_rl_specific_requirements():
 assert precision_errors('search_t00',[{'focus':'meaning','text':'A frontier stores candidate partial paths.'}])==[]

def test_rl_does_not_always_estimate_a_dynamics_model():
 for text in ['RL learns these dynamics through interaction and feedback.',
              'RL learns the model itself through trial and error because the agent does not know the MDP.']:
  assert precision_errors('interface',[{'focus':'known_vs_unknown','text':text}])
 for text in ['Model-based RL learns the model itself; model-free methods estimate values directly.',
              'RL learns from interaction; unknown dynamics and stochastic outcomes are different properties.']:
  assert precision_errors('interface',[{'focus':'known_vs_unknown','text':text}])==[]

def test_interface_does_not_invent_terminal_update_logic():
 bad=[{'focus':'implementation','text':'Learning agents use r + gamma Q and handle terminal states by skipping the update.'}]
 assert any('terminal' in e.lower() for e in precision_errors('interface',bad))
 good=[{'focus':'implementation','text':'Agent defines get_action and incorporate_feedback; each concrete learner implements its own update rule.'}]
 assert precision_errors('interface',good)==[]

def test_sarsa_must_not_claim_its_target_is_an_observed_complete_return():
 notes=[{'focus':'comparison','text':'SARSA estimates the value using observed returns during the episode, unlike MC.'}]
 assert any('observed' in e for e in precision_errors('sarsa',notes))

def test_sarsa_rejects_complete_return_claim_in_real_generated_wording():
 notes=[{'focus':'comparison','text':'Like episodic Monte Carlo, SARSA estimates Q-values from complete returns but updates them incrementally during the rollout via bootstrapping. Unlike Monte Carlo, it uses a behavior-policy continuation; unlike Q-learning, it does not use the greedy next action as the target.'}]
 assert any('observed' in e for e in precision_errors('sarsa',notes))

def test_qlearning_cannot_pass_greedy_check_by_negating_greedy():
 notes=[{'focus':'target','text':'The target is r + gamma * Q(next_state, next_action), where r is reward and gamma is the discount. The next action is selected by the behavior policy, not the greedy policy.'}]
 assert precision_errors('q_learning',notes)

def test_qlearning_cannot_use_behavior_target_with_greedy_only_in_contrast():
 notes=[{'focus':'target','text':'The update target is r + gamma * Q(s_next, a_next), where r is the reward and gamma the discount. The action a_next is sampled from the behavior policy, meaning it may differ from the greedy action used for evaluation.'}]
 assert precision_errors('q_learning',notes)

def test_qlearning_accepts_explicit_max_target_with_behavior_contrast():
 notes=[{'focus':'target','text':'The target is r + gamma * max_a Q(s_next,a), where r is reward, gamma is the discount and Q is the current estimate. Behavior may still explore.'}]
 assert precision_errors('q_learning',notes)==[]

def test_nash_existence_must_state_finite_mixed_strategy_scope():
 bad=[{'focus':'meaning','text':'A Nash equilibrium guarantees existence but not uniqueness or global optimality.'}]
 assert any('finite' in e for e in precision_errors('simultaneous_games_t01',bad))
 good=[{'focus':'meaning','text':'Every finite game allows a Nash equilibrium in mixed strategies; it need not be unique or socially optimal.'}]
 assert precision_errors('simultaneous_games_t01',good)==[]

def test_strict_order_is_valid_for_example_or_explicitly_negated_universal():
 for text in [
  'In the supplied Morra example, going first is strictly worse than going second; this is not true in every game.',
  'It is not true that going first is strictly worse in every game: equality is possible.',
  'Going first is strictly worse in this Morra example, but the general bound allows equality.',
 ]:
  assert precision_errors('simultaneous_games_t01',[{'focus':'example','text':text}])==[]

def test_pure_reply_is_conditional_not_a_pure_equilibrium_claim():
 bad=[{'focus':'mechanism','text':'The second player can always play a pure strategy to minimize loss in a simultaneous game.'}]
 assert any('fixed' in e for e in precision_errors('simultaneous_games_t01',bad))
 good=[{'focus':'mechanism','text':'Against a fixed opponent mixed strategy, the second player can choose a pure best reply because expected payoff is linear in its own probabilities. This does not imply a pure equilibrium.'}]
 assert precision_errors('simultaneous_games_t01',good)==[]

def test_pure_order_bound_does_not_imply_universal_strict_advantage():
 bad=[{'focus':'tradeoff','text':'In simultaneous pure-strategy games, going first is strictly worse than going second. This advantage vanishes with mixed strategies.'}]
 assert any('equality' in e for e in precision_errors('simultaneous_games_t01',bad))
 good=[{'focus':'tradeoff','text':'For the maximizing player, max_a min_b V(a,b) <= min_b max_a V(a,b): going second is no worse, and equality is possible. In the two-finger Morra example the inequality is strict.'}]
 assert precision_errors('simultaneous_games_t01',good)==[]

def test_mixed_strategy_guarantee_does_not_require_randomization_in_every_game():
 for text in [
  'Mixed strategies are required to achieve the theoretical game value in zero-sum games.',
  'For simultaneous games, this advantage disappears unless players randomize, requiring mixed strategies to guarantee equality in game value.',
 ]:
  assert precision_errors('simultaneous_games_t01',[{'focus':'tradeoff','text':text}])
 good='Allowing mixed strategies gives minimax equality in finite zero-sum games. Pure saddle-point games can attain that value without randomization; other games may require randomization.'
 assert precision_errors('simultaneous_games_t01',[{'focus':'tradeoff','text':good}])==[]
