"""Discover main's lectures and freeze exact source/transcript/mapping identities."""
import ast
import math
from pathlib import Path
from .store import read_json,source_hash,fingerprint
from alignment.align import load_transcript

CONCEPTS={
 'search':'state space successors path cost breadth first depth first uniform cost search',
 'ucs_astar':'uniform cost A star heuristic admissibility consistency optimality frontier priority queue',
 'games':'minimax expectimax adversarial search alpha beta pruning',
 'simultaneous_games':'game theory mixed strategies Nash equilibrium zero sum payoff',
 'linear_regression':'prediction loss least squares gradient descent features regularization',
 'linear_classification':'classification margin hinge loss logistic loss gradient descent',
 'backpropagation':'chain rule computation graph automatic differentiation gradient',
 'deep_learning':'neural network hidden layers representation nonlinearity optimization',
 'tensors':'tensor shape broadcasting matrix multiplication differentiation',
 'bayes':'Bayesian networks conditional independence joint factorization inference evidence',
 'bayes_learning':'Bayesian networks maximum likelihood sufficient statistics smoothing parameter learning',
 'gibbs_sampling':'factor graphs conditional distributions Gibbs sampling Markov blanket stationary distribution',
 'mdp':'Markov decision process Bellman equation value iteration policy discount',
 'td_learning':'temporal difference prediction bootstrapping Monte Carlo SARSA Q learning',
 'function_approximation':'features linear value function approximation generalization stochastic gradient',
 'policy_gradient':'policy gradient likelihood ratio REINFORCE expected return',
 'improved_policy_gradient':'policy gradient baseline advantage variance reduction actor critic',
 'propositional_logic':'propositional logic models satisfiability entailment inference resolution',
 'history':'history artificial intelligence learning search reasoning representation',
 'welcome':'artificial intelligence agents models inference learning course overview'}

def discover_lectures(root):
    root=Path(root);result=[]
    for path in sorted((root/'alignment/data').glob('*/trace.json')):
        name=path.parent.name
        if not (path.parent/'transcript.txt').exists() or not (root/'extension/data/panopto'/f'{name}.json').exists():continue
        if name+'.py' in read_json(path).get('files',{}):result.append(name)
    return result

def prepare_lecture(root,lecture,source_version='main'):
    root=Path(root);directory=root/'alignment/data'/lecture
    if source_version not in ('main','live'):raise ValueError('Unknown source version')
    origin={'kind':'main'}
    if source_version=='live':
        cache=root/'explanations/.cache/live-traces'/f'{lecture}.json'
        trace=read_json(cache);frozen=cache.parent/'objects'/(fingerprint(trace)+'.json')
        frozen.parent.mkdir(parents=True,exist_ok=True)
        if not frozen.exists():frozen.write_bytes(cache.read_bytes())
        origin={'kind':'live_trace','url':f'https://stanford-cs221.github.io/lectures/var/traces/{lecture}.json',
                'cache_file':str(frozen.relative_to(root))}
    else:trace=read_json(directory/'trace.json')
    filename=lecture+'.py';source=trace['files'][filename];tree=ast.parse(source)
    mapping=read_json(root/'extension/data/panopto'/f'{lecture}.json')
    recording=mapping['recordings'][0]
    moments={}
    for row in recording['lines']:moments.setdefault(row['code'].strip(),row['t'])
    captions=load_transcript(str(directory/'transcript.txt'))
    if lecture in ('backpropagation','linear_regression'):
        captions=load_transcript(str(root/'alignment/data/backprop_linreg/transcript.txt'))
        split=load_transcript(str(root/'alignment/data/backpropagation/transcript.txt'))+load_transcript(str(root/'alignment/data/linear_regression/transcript.txt'))
        if captions!=split:raise ValueError('Combined recording differs from split captions')
    captions={f'c{i:04d}':{'start':c['start'],'text':c['text']} for i,c in enumerate(captions)}
    hidden=set(trace.get('hidden_line_numbers',{}).get(filename,[]));records={}
    statements=[n for n in ast.walk(tree) if isinstance(n,ast.stmt)]
    for number,text in enumerate(source.splitlines(),1):
        if not text.strip():continue
        spans=[n for n in statements if n.lineno<=number<=n.end_lineno]
        statement=min(spans,key=lambda n:n.end_lineno-n.lineno) if spans else None
        records[f'{filename}:{number}']={'path':filename,'line_number':number,'code':text,'hidden':number in hidden,
            'step_indices':[],'visits':[],'anchor':moments.get(text.strip()),'block':'module','kind':'module',
            'statement_start':statement.lineno if statement else number,'statement_end':statement.end_lineno if statement else number}
    for index,step in enumerate(trace['steps']):
        frame=step['stack'][-1];key=f"{frame['path']}:{frame['line_number']}"
        if key not in records:continue
        if records[key]['code'].strip()!=frame['code'].strip():raise ValueError('Trace/source mismatch: '+key)
        records[key]['step_indices'].append(index)
    for row in records.values():
        if not row['step_indices']:row['anchor']=None
    result={'schema_version':1,'lecture':lecture,'file':filename,'source':source,'source_hash':source_hash(source),
        'recording_id':recording['panopto']['session'],'recording':dict(recording['panopto']),'transcript_hash':fingerprint(captions),'captions':captions,
        'lines':records,'groups':[],'config':{'target_group_count':8},'trace_hash':fingerprint(trace),
        'alignment_basis':'Exact code links from main mapping; no recomputed timestamps.',
        'mapping_hash':fingerprint(mapping),'trace_origin':origin,'preparation_hash':source_hash(Path(__file__).read_text())}
    result['artifact_id']=fingerprint(result);return result

def assign_topics(prepared,contexts):
    keys=sorted(contexts,key=lambda k:prepared['lines'][k]['line_number'])
    count=min(6,max(1,math.ceil(len(keys)/150)));size=math.ceil(len(keys)/count);topics={}
    for start in range(0,len(keys),size):
        subset=keys[start:start+size];tid=prepared['lecture']+f'_t{len(topics):02d}'
        owners=list(dict.fromkeys(s for key in subset for s in contexts[key].get('scope',[])))
        heads=[contexts[k]['display'][:160] for k in subset if contexts[k].get('kind') in ('presentation_text','section_introduction')][:3]
        name=prepared['lecture'].replace('_',' ')
        topics[tid]={'title':name+': '+', '.join(owners[:4])+'; '+' '.join(heads),
            'owners':owners,'code':owners,'generic':True,'concepts':CONCEPTS.get(prepared['lecture'],name),
            'questions':{
                'meaning':f'Define the important {name} concepts in these notes; explain their meaning beyond the visible label.',
                'mechanism':'Explain the actual recurrence, objective, invariant or inference mechanism; define the symbols used.',
                'motivation':'What problem or failure motivates this design, according to the nearby lecture?',
                'comparison':'Connect to the preceding/following methods; state the actual distinction without claiming universal superiority.',
                'implementation':'Explain a concrete code operation or data structure and why it implements the idea; do not describe rendering.',
                'tradeoff':'Give an evidence-supported assumption or limitation, with its consequence; do not invent performance claims.',
                'example':'Explain a supplied numerical or algorithmic example, without inventing outcomes.'}}
        if prepared['lecture']=='simultaneous_games':
            topics[tid]['questions']['tradeoff']+=' For pure-strategy commitment order, the general bound is max_a min_b V(a,b) <= min_b max_a V(a,b): going second is no worse for the maximizing player, and equality is possible. Strict inequality holds in the supplied Morra example, not in every game. For finite zero-sum games, allowing mixed strategies gives minimax equality.'
            topics[tid]['questions']['meaning']+=' If asserting Nash existence, state the finite-game and mixed-strategy scope; distinguish stability from uniqueness or social optimality.'
            topics[tid]['questions']['mechanism']+=' A pure best reply suffices against a fixed opponent mixed strategy by linearity. State whose payoff each min/max optimizes. Mixed strategies include pure distributions; allowing randomization does not force every optimum to randomize. Do not infer a pure equilibrium or claim both players can always play pure.'
        for key in subset:contexts[key]['teaching_topic']=tid
    return topics


def refresh_live_traces(root,lectures):
    import json
    from urllib.request import urlopen
    from concurrent.futures import ThreadPoolExecutor
    root=Path(root);cache=root/'explanations/.cache/live-traces';cache.mkdir(parents=True,exist_ok=True)
    def fetch(lecture):
        url=f'https://stanford-cs221.github.io/lectures/var/traces/{lecture}.json'
        with urlopen(url,timeout=30) as response:text=response.read().decode('utf-8')
        trace=json.loads(text)
        if lecture+'.py' not in trace.get('files',{}):raise ValueError('Viewer trace has no matching source: '+lecture)
        ast.parse(trace['files'][lecture+'.py'])
        (cache/(lecture+'.json')).write_text(text)
        return lecture,{'trace_hash':fingerprint(trace),'source_hash':source_hash(trace['files'][lecture+'.py']),'url':url}
    with ThreadPoolExecutor(max_workers=4) as pool:result=dict(pool.map(fetch,lectures))
    from .store import write_json
    write_json(cache/'fetch-report.json',result);return result
