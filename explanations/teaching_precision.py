"""Small explicit writing checks for the verified RL implementations; not an LLM judge."""
import re

def _sarsa_complete_return_claim(text):
    # Match an affirmative SARSA predicate, including generated "from complete
    # returns" wording. Merely mentioning MC's complete returns is legitimate.
    return bool(re.search(
        r'\bSARSA\s+(?:(?:estimates|learns|updates)[^.;]{0,65}?\b(?:from|using|based on)|uses)'
        r'\s+(?:actual|observed|complete|completed)\s+(?:complete\s+)?returns',text,re.I))

def _greedy_target(text):
    # The writing contract requires an explicit max expression. Merely saying
    # "greedy" elsewhere can coexist with a contradictory behavior-policy target.
    return bool(re.search(r'\bmax(?=[_\W]|$)',text,re.I))

def precision_errors(topic_id,units):
    if topic_id=='interface':
        errors=[]
        for unit in units:
            text=unit['text']
            if re.search(r'(?<!based )\bRL\s+learns\s+(?:these dynamics|the model itself)',text,re.I):
                errors.append('RL learns from interaction, but not every RL method estimates dynamics. Only model-based RL explicitly estimates a transition model; Monte Carlo and TD can learn values directly. Known transition probabilities do not mean knowing the next sampled outcome.')
            if re.search(r'terminal[^.;]{0,30}skipping the update',text,re.I):
                errors.append('Do not invent terminal-update behavior for the Agent interface: it defines action/feedback methods. The supplied TD implementations still update on the final transition; discuss only concrete interface/rollout operations here.')
        return errors
    if topic_id.startswith('simultaneous_games'):
        errors=[]
        for unit in units:
            text=unit['text'].lower()
            strict_claim=any(
                re.search(r'going first is strictly worse|going second is strictly better',sentence)
                and not re.search(r'\b(?:morra|example)\b|not true that|incorrect to (?:say|claim)|false (?:that|to)',sentence)
                for sentence in re.split(r'[.!?]',text))
            if strict_claim:
                errors.append('The general pure-strategy order bound is max_a min_b V(a,b) <= min_b max_a V(a,b), so equality is possible. Strict inequality holds in the supplied Morra example, not universally. Mixed-strategy minimax equality applies to finite zero-sum games.')
            if (re.search(r'mixed strategies are required to achieve',text)
                    and not re.search(r'\b(?:some|certain|example|morra)\b|not required',text)):
                errors.append('Allowing mixed strategies guarantees minimax equality for finite zero-sum games, but randomization is not always necessary: pure saddle-point games attain the value with pure strategies. Do not assert a universal requirement to randomize.')
            if re.search(r'advantage disappears unless players randomize',text):
                errors.append('Do not reverse the order comparison: pure commitment gives max-min <= min-max, possibly equal. Allowing mixed strategies makes these bounds equal in finite zero-sum games; it does not create a second-mover advantage.')
            if ('nash' in text and re.search(r'guarantee\w*\s+existence',text)
                    and not re.search(r'(?:not|never)[^.;]{0,35}guarantee',text)
                    and not ('finite' in text and re.search(r'mixed|randomiz',text))):
                errors.append('Qualify Nash existence: finite games allowing mixed strategies have an equilibrium; pure equilibria need not exist, and uniqueness or social optimality is not guaranteed.')
            if (re.search(r'second player|opponent|best (?:reply|response)',text)
                    and re.search(r'(?:can|may|always)[^.;]{0,35}(?:play|choose|use)[^.;]{0,15}pure',text)
                    and not re.search(r'fixed|given|known|reveal|commit',text)):
                errors.append('A pure best reply is sufficient against a fixed/given opponent mixed strategy because payoff is linear; this does not assert a pure-strategy equilibrium or pure optimal play for both players.')
        return list(dict.fromkeys(errors))
    if topic_id not in ('sarsa','q_learning','monte_carlo'):return []
    by={u['focus']:u['text'] for u in units};errors=[]
    if topic_id=='sarsa':
        if 'on_policy' not in by or not re.search(r'behavior|acting|explor',by['on_policy'],re.I):
            errors.append('Include an on_policy note explaining how the behavior policy selects the continuation action, including exploration.')
        text=by.get('bootstrap','')
        if not (('+' in text or ' plus ' in text.lower()) and re.search(r'\b(?:r|reward)\b',text,re.I) and re.search(r'gamma|discount|γ',text,re.I) and re.search(r'\bQ\b',text)):
            errors.append('Include the SARSA bootstrap target formula r + gamma Q(s_next,a_next), defining reward, discount, Q and the behavior-policy continuation action.')
        comparison=by.get('comparison','')
        if not (re.search(r'monte|\bMC\b',comparison,re.I) and re.search(r'q[-_ ]?learning',comparison,re.I) and re.search(r'greedy|max',comparison,re.I)):
            errors.append('The comparison note must distinguish episodic Monte Carlo complete returns AND Q-learning greedy continuation from SARSA behavior-policy bootstrapping.')
        if _sarsa_complete_return_claim(comparison):
            errors.append('Do not say SARSA uses observed complete returns during the episode: its target combines an observed reward with an estimated continuation.')
    if topic_id=='q_learning':
        text=by.get('target','')
        if not (('+' in text or ' plus ' in text.lower()) and _greedy_target(text) and re.search(r'gamma|discount|γ',text,re.I)):
            errors.append('Include an explicit reward + discounted greedy continuation target, defining symbols; max is over current estimates, not known true optimal values.')
    if topic_id=='monte_carlo':
        text=by.get('averaging','')
        if re.search(r'converg',text,re.I) and not re.search(r'each|every|running|maintain',text,re.I):
            errors.append('With a per-pair 1/n step, Monte Carlo maintains the empirical mean after each update; do not describe only eventual convergence.')
    return errors


def precision_findings(data):
    findings=[]
    for index,unit in enumerate(data['units']['units']):
        if unit.get('locked_core') or unit.get('focus')!='comparison':continue
        text=unit['text']
        if _sarsa_complete_return_claim(text):
            findings.append({'unit':index,'unit_id':unit['id'],'category':'correctness','severity':'high',
                'reason':'SARSA does not use a completed observed return as its update target. Distinguish the observed immediate reward from the bootstrapped continuation and episodic Monte Carlo completed returns.',
                'source_ids':unit['sources'],'origin':'explicit_rl_precision_check'})
    return findings
