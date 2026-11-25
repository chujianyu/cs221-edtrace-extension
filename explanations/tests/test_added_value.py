from explanations.added_value import containment,display_premise,supported_novelty,literal_displays

def test_copy_with_tiny_addition_is_mostly_repetition_not_fully_novel():
    display='Model-based RL: estimate the MDP, then compute the optimal policy'
    copy='Model-based RL estimates the MDP and then computes the optimal policy using value iteration.'
    assert containment(display,copy)>.7
    assert supported_novelty(1,1,containment(display,copy))<.3

def test_tag_is_not_an_explanation_and_metadata_is_not_new_information():
    d='Model-free Monte Carlo: estimate Q-values directly from rollouts (on-policy)'
    h='[Textbook] Model-free Monte Carlo estimates Q-values directly from rollouts using on-policy updates.'
    assert containment(d,h)>.8
    assert 'is on-policy.' in display_premise(d)

def test_grounded_definition_can_add_value_but_contradiction_or_unsupported_text_cannot():
    d='SARSA: estimate Q-values of the current policy (on-policy, bootstrapping)'
    h='The continuation estimate uses the next action selected by the policy the agent follows, including exploration.'
    assert containment(d,h)<=.3
    assert supported_novelty(1,.99,containment(d,h))>=.7
    assert supported_novelty(1,0,0)==0
    assert supported_novelty(0,1,0)==0

def test_whole_docstring_is_used_for_each_line_including_delimiters():
    assert literal_displays('"""\nAn agent selects actions.\n"""\nx=1\n')=={1:'\nAn agent selects actions.\n',2:'\nAn agent selects actions.\n',3:'\nAn agent selects actions.\n'}

def test_verbose_repetition_does_not_escape_directional_containment():
    d="SARSA is on-policy and uses bootstrapping."
    assert containment(d,d+" "+d)==1


def test_aggregation_pools_content_occurrences_not_line_means():
    from explanations.added_value import aggregate
    class Fake:
        cache={'new':{'neutral':1.,'entailment':0.},'copy':{'neutral':0.,'entailment':1.}}
    rows=[{'notes':[{'claims':[{'support_score':1.,'added_value':{'pairs':['new'],'containment':0.,'weight':2}},
                              {'support_score':1.,'added_value':{'pairs':['copy'],'containment':1.,'weight':8}}]}]}]
    result=aggregate(rows,Fake())
    assert result['denominator']==10 and result['value']==.2
    assert result['restatement_fraction']==.8

def test_novelty_and_faithfulness_remain_distinct_dimensions():
    from explanations.added_value import aggregate
    class Fake:
        cache={'new':{'neutral':1.,'entailment':0.}}
    rows=[{'notes':[{'claims':[{'support_score':0.,'added_value':{'pairs':['new'],'containment':0.,'weight':2}}]}]}]
    result=aggregate(rows,Fake())
    assert result['value']==1 and result['source_supported_novelty']==0
