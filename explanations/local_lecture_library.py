"""Generate expert notes once per RL topic, then bind them to complete source lines."""
import math
import re
from pathlib import Path
from .store import fingerprint,read_json,write_json
from .local_teaching import (LABELS,MAX_REFERENCES,decode_sources,validate_facts,validate_notes,compile_cards,
                            checked_completion,review_markdown,usage_summary)

TOPICS={
 'interface':{
  'title':'MDPs, reinforcement learning, agent/environment interface and exploration',
  'owners':['review_mdp','introduce_rl','Agent','StaticAgent','generate_rollouts_rl','generate_rollout_rl','sample_transition','walk_tram_policy','update_leaderboard','main','module'],
  'code':['Agent','StaticAgent','generate_rollouts_rl','generate_rollout_rl','sample_transition','walk_tram_policy','update_leaderboard'],
  'questions':{
   'known_vs_unknown':'Planning in a known MDP uses supplied transition probabilities, not known sampled outcomes. RL learns from interaction: only model-based RL explicitly estimates dynamics; model-free Monte Carlo and TD can learn values directly. Explain unknown dynamics versus stochastic outcomes, without claiming all RL learns a model.',
   'interface':'Explain why the action selection and feedback interfaces separate agent learning from environment dynamics.',
   'feedback':'Which state, action, reward, successor and terminal information flows through the rollout?',
   'policy':'Explain a policy as a state-to-action rule and how exploration differs from greedy exploitation.',
   'delayed_rewards':'Why can immediate reward be misleading, and why gather experience?',
   'sampling':'Relate transition probabilities to sampled outcomes and evaluation to expected returns.',
   'roadmap':'Relate model-based, Monte Carlo and TD methods without claiming universal superiority.',
   'implementation':'Explain a concrete Agent, StaticAgent or rollout interface design beyond syntax. Do not invent SARSA/QLearning terminal-update logic from this interface-only code; the feedback interface does not specify an update rule.'}},
 'model_based':{
  'title':'Model-based reinforcement learning and the estimated MDP',
  'owners':['introduce_model_based','ModelBasedRL','EstimatedMDP'],
  'code':['ModelBasedRL','EstimatedMDP'],
  'questions':{
   'model':'What is estimated from experience and how does value iteration use it?',
   'phases':'Explain exploration, estimation, planning and exploitation and their dependency.',
   'transition_probabilities':'Explain empirical transition normalization and behavior before observations exist.',
   'reward_estimation':'Distinguish the actual reward overwrite from averaging; qualify noisy-reward implications.',
   'motivation':'Why does predicting consequences make model estimation difficult? Use the lecture context.',
   'comparison':'Explain how model-free methods avoid estimating transitions without claiming they always perform better.',
   'tradeoff':'Explain supported benefits/limitations of a reusable dynamics model.',
   'example':'Use a concrete lecture example only if supplied; do not invent outcomes.'}},
 'monte_carlo':{
  'title':'Model-free Monte Carlo action-value estimation',
  'owners':['introduce_model_free_monte_carlo','example_utility_calculation','ModelFreeMonteCarlo','try_out_model_free_monte_carlo'],
  'code':['ModelFreeMonteCarlo','Agent','generate_rollout_rl','example_utility_calculation','try_out_model_free_monte_carlo'],
  'questions':{
   'returns':'Define the discounted observed return and terminal boundary; explain why it is not Q-value bootstrapping.',
   'averaging':'Explain the 1/n update as an exact running mean after each update, not just convergence.',
   'on_policy':'Which policy generates the observed returns and what qualifications matter as the policy changes?',
   'motivation':'Why estimate values from experience rather than first estimating a dynamics model?',
   'comparison':'Why does waiting for an episode motivate SARSA? Explain the changed continuation target.',
   'tradeoff':'Explain a supported consequence of needing complete observed returns; avoid unqualified variance rankings.',
   'visits':'Explain the actual backward loop and repeated visits in one episode.',
   'example':'Explain an actual numerical averaging/return example only from supplied lecture or fixed example code; identify code examples as such.'}},
 'sarsa':{
  'title':'SARSA: on-policy bootstrapping and its relationship to Monte Carlo and Q-learning',
  'owners':['introduce_sarsa','SARSA','try_out_sarsa'],
  'code':['SARSA','QLearning','ModelFreeMonteCarlo','Agent','generate_rollout_rl'],
  'questions':{
   'bootstrap':'Define bootstrapping with r + gamma Q(s_next,a_next), defining symbols and separating observed reward from estimated continuation.',
   'on_policy':'Define on-policy through the behavior-policy continuation action, including exploration.',
   'comparison':'Contrast UPDATE TARGETS: episodic Monte Carlo uses a completed observed return G_t. SARSA instead uses observed immediate reward plus an ESTIMATED behavior-policy continuation r + gamma Q(s_next,a_next); it does not update from completed observed returns. Q-learning substitutes the greedy max continuation. Explain why the TD updates can happen before termination; both TD methods bootstrap.',
   'benefit':'What does updating before termination solve? Explain a causal benefit, not a slogan.',
   'tradeoff':'Earlier feedback depends on imperfect estimates; do not claim SARSA universally beats Monte Carlo.',
   'terminal':'Distinguish the textbook terminal-zero convention from this code: is_end only decays epsilon after the update; the continuation lookup defaults to zero but is not explicitly zeroed by is_end.',
   'implementation':'Distinguish this code’s auxiliary sampled continuation action from the action subsequently executed.',
   'step_size':'Explain the actual update weight and counting logic when supported by the code.',
   'example':'Use a textbook or lecture example only when supplied, explicitly distinguishing their provenance.'}},
 'q_learning':{
  'title':'Q-learning: greedy continuation targets with exploratory behavior',
  'owners':['introduce_q_learning','QLearning','try_out_q_learning'],
  'code':['QLearning','SARSA','Agent','generate_rollout_rl'],
  'questions':{
   'target':'Write the explicit target r + gamma * max_a Q(s_next,a), defining reward r, discount gamma and current Q estimates. In THIS QLearning code next_action=self.pi(next_state) selects the GREEDY maximizer, NOT the epsilon-greedy behavior sample from get_action. The behavior action may explore, but that action is NOT the bootstrap continuation. Max uses current estimates, not known true optimal values.',
   'off_policy':'Define behavior versus target policies; their actions can coincide and need not always differ.',
   'comparison':'Contrast SARSA’s sampled behavior continuation with Q-learning’s greedy continuation.',
   'benefit':'Why can behavior explore while the target evaluates greedy continuation?',
   'tradeoff':'Explain supported limitations; distinguish targeting optimal values from a guarantee of convergence.',
   'implementation':'Explain the actual pi/get_action distinction and inherited behavior in this code.',
   'step_size':'Explain inherited update weights/counts without claiming an unstated convergence guarantee.',
   'terminal':'Explain the implementation’s terminal boundary and initialization where supported.',
   'example':'Use a real supplied example only; never invent a trajectory or measured outcome.'}}
}


def topic_for(context):
    if context.get('teaching_topic'):return context['teaching_topic']
    text=' '.join([context['display'],context['code']]+context.get('scope',[])).lower()
    if any(v in text for v in ('q_learning','q-learning','qlearning')):return 'q_learning'
    if 'sarsa' in text:return 'sarsa'
    if any(v in text for v in ('monte_carlo','monte carlo','montecarlo','utility_calculation')):return 'monte_carlo'
    if any(v in text for v in ('model_based','model-based','modelbasedrl','estimatedmdp')):return 'model_based'
    return 'interface'


def passage_pool(prepared,caption_ids):
    order=list(prepared['captions']);allowed=set(caption_ids);result=[]
    for start in range(0,len(order),2):
        ids=order[start:start+4]
        if ids and set(ids)<=allowed and all(prepared['captions'][b]['start']-prepared['captions'][a]['start']<=30 for a,b in zip(ids,ids[1:])):
            result.append({'id':'P:'+','.join(ids),'kind':'lecture','caption_ids':ids,
                't':prepared['captions'][ids[0]]['start'],
                'text':' '.join(prepared['captions'][cid]['text'] for cid in ids)})
    # Preserve isolated selected/nearby captions too, instead of silently losing them.
    covered={cid for p in result for cid in p['caption_ids']}
    for cid in order:
        if cid in allowed and cid not in covered:
            c=prepared['captions'][cid]
            result.append({'id':'L:'+cid,'kind':'lecture','caption_ids':[cid],'t':c['start'],'text':c['text']})
    return result


def retrieve_passages(prepared,caption_ids,topic,count=8,anchor=None):
    from sklearn.feature_extraction.text import TfidfVectorizer
    passages=passage_pool(prepared,caption_ids)
    if not passages:return []
    alias=' salsa' if topic is TOPICS['sarsa'] else ' valuation' if topic is TOPICS['model_based'] else ''
    queries=[topic['title']+alias+' '+topic.get('concepts','')+' '+q for q in topic['questions'].values()]
    matrix=TfidfVectorizer(ngram_range=(1,2),stop_words='english',sublinear_tf=True).fit_transform(
        [p['text'] for p in passages]+queries)
    scores=(matrix[len(passages):]@matrix[:len(passages)].T).toarray()
    if anchor is not None:
        scores+=.05*__import__('numpy').array([1/(1+abs(p['t']-anchor)/300) for p in passages])
    from .selected_evidence import diverse_indices
    chosen=diverse_indices(passages,scores,count)
    return [passages[i] for i in chosen]


def _payload(topic,originals,facts):
    ids={s:'S'+str(i) for i,s in enumerate(originals)}
    fields={'kind','text','t','section','name','source_type','scope'}
    return {'topic':topic['title'],'questions':topic['questions'],
        'source_facts':[{'text':f['text'],'sources':[ids[s] for s in f['sources']]} for f in facts],
        'original_evidence':[{'index':ids[s],**{k:v for k,v in r.items() if k in fields}} for s,r in originals.items()]}


def decode_library(answer,originals,topic):
    rows=answer.get('units')
    if not isinstance(rows,list) or not 1<=len(rows)<=12:raise ValueError('Return a concise expert-note library')
    result=[];seen=set()
    for row in rows:
        if not isinstance(row,dict):raise ValueError('Invalid note object')
        sources=row.get('sources')
        if not isinstance(sources,list):raise ValueError('Missing source IDs')
        item={**row,'sources':[int(s[1:]) if isinstance(s,str) and re.fullmatch(r'S\d+',s) else s for s in sources]}
        item=decode_sources({'units':[item]},originals,'units')['units'][0]
        validate_facts({'facts':[item]},originals)
        text=item['text'];normalized=text.lower().replace('‑','-')
        if re.match(r'^Textbook example\b',text,re.I) and not any(originals[x]['kind']=='external' for x in item['sources']):
            text=re.sub(r'^Textbook example(?:\s*:\s*|\s+)', '', text, flags=re.I)
            item['text']=text[:1].upper()+text[1:];normalized=item['text'].lower().replace('‑','-')
        if (topic is TOPICS['interface'] and not re.search(r'model[ -]based',normalized)
                and re.search(r'(?:requir\w*|must|needs? to)[^.]{0,65}\blearn\w* (?:the )?dynamics',normalized)):
            raise ValueError('RL does not always estimate dynamics. Explain learning from experience without claiming every RL agent fits a model; model-free methods learn values/policies directly. Distinguish agent knowledge from the simulator\'s sampling probabilities.')
        if (not re.search(r'\b(?:monte[ _-]*carlo|mc)\b',normalized) and
                re.search(r'model[ -]free (?:methods|approaches|algorithms)[^.!?]{0,120}\b(?:requir\w*|must|wait\w*)\b[^.!?]{0,45}\b(?:complete|full) (?:episode|rollout|return)',normalized) and
                not re.search(r'(?:do not|does not|need not|without) requir',normalized)):
            raise ValueError('Waiting for completed episodes is specific to this Monte Carlo target, not all model-free methods. Explicitly name Monte Carlo when stating that requirement; SARSA is model-free and updates during the rollout.')
        focus=str(item.get('focus','')).lower().replace('-','_')
        focus={'trade_off':'tradeoff','bootstrapping':'bootstrap','onpolicy':'on_policy',
               'offpolicy':'off_policy','connection':'comparison','contrast':'comparison'}.get(focus,focus)
        if topic.get('generic') and focus in ('concept','definition') and 'meaning' in topic['questions']:
            item['generator_focus']=item['focus'];focus='meaning'
        if focus not in topic['questions']:raise ValueError('Use a supplied focus key: '+', '.join(topic['questions']))
        item['label']={'Function':'Mechanism','Implementation':'Mechanism',
                       'Benefit':'Mechanism','Key idea':'Concept'}.get(item.get('label'),item.get('label'))
        if item.get('label') not in LABELS and topic.get('generic'):
            item['generator_heading']=str(item.get('label',''))
            item['label']={'meaning':'Concept','mechanism':'Mechanism','motivation':'Connection',
                           'comparison':'Contrast','implementation':'Mechanism',
                           'tradeoff':'Trade-off','example':'Example'}[focus]
        if item.get('label') not in LABELS:
            raise ValueError('Use a supplied label: Concept, Mechanism, Connection, Contrast, Trade-off or Example')
        if len(item['text'].split())>55:
            raise ValueError('Each note must contain at most 55 words')
        if len(item['sources'])>MAX_REFERENCES:
            raise ValueError('Each note must cite at most eight exact supplied source IDs')
        if re.search(r'\b(?:renders?|displays?) (?:a |the |one )?(?:text|bullet|summary|line)',item['text'],re.I):
            raise ValueError('Rendering/paraphrase is not an expert insight')
        uid='u'+fingerprint([item['text'],sorted(item['sources'])])[:16]
        if uid not in seen:result.append({**item,'focus':focus,'id':uid});seen.add(uid)
    minimum=4 if sum(len(r['text'].split()) for r in originals.values())>=400 else 1
    distinct_text={' '.join(re.findall(r'\w+',r['text'].lower())) for r in result}
    if len(distinct_text)<minimum:
        raise ValueError(f'Need at least {minimum} distinct source-supported notes; changing labels or citations does not make a new insight')
    from .teaching_precision import precision_errors
    topic_id=next((key for key,value in TOPICS.items() if value is topic),'generic')
    errors=precision_errors(topic_id,result) if minimum>=4 else []
    if errors:raise ValueError(' '.join(errors))
    return result


def evidence_for_topic(method,prepared,groups,contexts,catalog,cores,full_facts,selections,topic_id):
    topic=TOPICS[topic_id]
    keys=[k for k in contexts if topic_for(contexts[k])==topic_id]
    if not keys:return [],{},[],set()
    nearby={cid for k in keys for cid in contexts[k]['nearby_caption_ids']}
    if method=='full':allowed=set(prepared['captions'])
    else:
        selected=selections[topic_id]
        allowed=set(selected['caption_ids'])
    anchors=sorted(contexts[k]['anchor'] for k in keys if contexts[k].get('anchor') is not None and contexts[k].get('scope',[None])[0]!='main')
    anchor=anchors[len(anchors)//2] if anchors else None
    # Selection already bounded this arm. Never discard mandatory nearby or
    # chosen supplemental captions with a second relevance ranking.
    passages=(retrieve_passages(prepared,allowed,topic,anchor=anchor) if method=='full'
              else passage_pool(prepared,allowed))
    originals={s:r for s,r in catalog.items() if r['kind']=='code' and r.get('name') in topic['code']}
    if topic_id=='interface':
        originals.update({s:r for s,r in catalog.items() if ':module' in s})
    if topic.get('generic'):
        # Exact bounded source window for this section: do not duplicate a huge
        # class body in every packet or infer claims from an outline alone.
        lo=max(1,min(prepared['lines'][k]['line_number'] for k in keys)-3)
        hi=min(len(prepared['source'].splitlines()),max(prepared['lines'][k]['line_number'] for k in keys)+3)
        sid=f'C:{lo}-{hi}'
        originals={sid:{'kind':'code','name':topic['title'],'line_start':lo,'line_end':hi,
                       'text':'\n'.join(f'{i}: {prepared["source"].splitlines()[i-1]}' for i in range(lo,hi+1))}}
        catalog.update(originals)
    # Supply numerical executable demonstrations too; display-only introductions
    # are represented by their speech rather than hundreds of rendering calls.
    owners={contexts[k].get('scope',[None])[0] for k in keys if contexts[k].get('scope')}
    originals.update({s:r for s,r in catalog.items() if not topic.get('generic') and r['kind']=='code' and r.get('name') in owners
                      and not str(r.get('name','')).startswith(('introduce_','review_')) and r.get('name')!='main'})
    for f in cores.values():
        if f['code_source_id'] in originals:originals[f['id']]=catalog[f['id']]
    from .expert_evidence import select_external
    external_package={'passages':[dict(r,id=s.removeprefix('E:')) for s,r in catalog.items() if r['kind']=='external']}
    external_context={'display':topic['title']+' '+topic.get('concepts',''),
                      'code':' '.join(contexts[k]['display'] for k in keys[:6]),
                      'scope':topic['code'],'neighbors':[]}
    for passage in select_external(external_package,external_context,max_words=180):
        sid='E:'+passage['id'];originals[sid]=catalog[sid]
    # Bounded source outline shows what students already see, without repeating
    # entire graph/rendering functions or omitting executable numerical examples.
    outline=[];per_owner={}
    for k in keys:
        c=contexts[k];owner=tuple(c.get('scope',[]));limit=6 if owner==('main',) else 2
        if per_owner.get(owner,0)>=limit:continue
        text=c['code']
        if len(text)>350:text=text[:350]  # source-view excerpt only; no generated claim is truncated
        outline.append(k+': '+text);per_owner[owner]=per_owner.get(owner,0)+1
    sid='O:'+topic_id
    catalog[sid]={'kind':'code','name':'Already displayed source outline','text':'\n'.join(outline)}
    originals[sid]=catalog[sid]
    for p in passages:catalog[p['id']]=p;originals[p['id']]=p
    facts=[]
    if method=='full':
        from sklearn.feature_extraction.text import TfidfVectorizer
        if full_facts:
            query=topic['title']+' '+' '.join(topic['questions'].values())
            matrix=TfidfVectorizer(ngram_range=(1,2),stop_words='english',sublinear_tf=True).fit_transform([f['text'] for f in full_facts]+[query])
            scores=(matrix[-1]@matrix[:-1].T).toarray()[0]
            ranked=sorted(range(len(full_facts)),key=lambda i:(-scores[i],i))
            facts=[full_facts[i] for i in ranked[:8]]
        for f in facts:
            for s in f['sources']:originals[s]=catalog[s]
    return keys,originals,facts,allowed


def bind_library(topic_id,units,keys,contexts,originals,cores):
    by={u['id']:u for u in units};result={'units':list(units),'lines':{}}
    def words(text):
        text=re.sub(r'([A-Z]+)([A-Z][a-z])',r'\1 \2',text)
        text=re.sub(r'([a-z])([A-Z])',r'\1 \2',text).replace('_',' ')
        return {w[:5] if len(w)>5 else w for w in re.findall(r'[a-z]+',text.lower())}
    core_focus={'estimated_model':{'transition_probabilities','reward_estimation'},'mc_returns':{'returns'},
                'mc_mean':{'averaging','visits'},'td_policies':{'target','implementation'}}
    for key in keys:
        ctx=contexts[key];q=words(ctx['display']+' '+' '.join(ctx.get('scope',[])))
        candidates=list(units)
        core=cores.get(key)
        if core:candidates=[u for u in candidates if u['focus'] not in core_focus.get(core['probe'],set())]
        code=ctx.get('code',ctx['display']).lower()+' '+' '.join(ctx.get('scope',[])).lower()
        hints=set()
        if 'num_updates' in code or 'learning_rate' in code:hints.add('averaging' if topic_id=='monte_carlo' else 'step_size')
        if 'utilities' in code or 'is_end' in code:hints.add('returns' if topic_id=='monte_carlo' else 'terminal')
        if 'transitions' in code or 'total_count' in code:hints.add('transition_probabilities')
        if 'rewards[' in code:hints.add('reward_estimation')
        if 'epsilon' in code or 'exploration_policy' in code:hints.update({'policy','on_policy','off_policy'})
        if 'example_' in code:hints.add('example')
        if 'sample_transition' in code:hints.add('sampling')
        def score(u):return len(q&words(u['text']))/math.sqrt(max(1,len(words(u['text']))))+.4*(u['focus'] in hints)
        ranked=sorted(candidates,key=lambda u:(-score(u),u['id']))
        recap=ctx.get('teaching_role')=='recap' and ctx['display'].lstrip().startswith('- ')
        maximum=4 if recap else 3
        selected=[]
        # Definitions, mechanisms, relationships and caveats remain distinct for recaps.
        if recap:
            preferred={'sarsa':['on_policy','bootstrap','comparison','tradeoff'],
                       'monte_carlo':['returns','averaging','comparison','tradeoff'],
                       'q_learning':['off_policy','target','comparison','tradeoff'],
                       'model_based':['model','phases','comparison','tradeoff'],
                       'interface':['known_vs_unknown','interface','policy','roadmap']}.get(topic_id,list(TOPICS[topic_id]['questions'])[:4])
            for focus in preferred:
                note=next((u for u in ranked if u['focus']==focus),None)
                if note:selected.append(note['id'])
            for labels in ({'Concept'},{'Mechanism'},{'Connection','Contrast'},{'Trade-off'}):
                note=next((u for u in ranked if u['label'] in labels and u['id'] not in selected),None)
                if note and len(selected)<maximum:selected.append(note['id'])
        else:
            for u in ranked:
                if len(selected)>=maximum-(1 if core else 0):break
                if u['label']=='Function' and ctx['kind'] not in ('structure','computation'):continue
                if u['focus'] not in {by[uid]['focus'] for uid in selected}:selected.append(u['id'])
        for u in ranked:
            if len(selected)>=maximum-(1 if core else 0):break
            if u['id'] not in selected and u['focus'] not in {by[uid]['focus'] for uid in selected}:selected.append(u['id'])
        low_overlap=bool(ranked) and score(ranked[0])==0
        if low_overlap and not core:
            overview={'interface':'interface','model_based':'model','monte_carlo':'returns','sarsa':'bootstrap','q_learning':'target'}.get(topic_id,'meaning')
            note=next((u for u in ranked if u['focus']==overview),ranked[0])
            selected=[note['id']]
        if core:
            uid='core:'+fingerprint(core)[:16]
            if uid not in by:
                unit={'id':uid,'label':'Mechanism','text':core['text'],'sources':[core['id']],'locked_core':True}
                by[uid]=unit;result['units'].append(unit)
            selected.insert(0,uid)
        # Preserve complete notes and protected code facts; never truncate prose.
        while sum(len(by[uid]['text'].split()) for uid in selected)>190 and len(selected)>ctx.get('minimum_notes',1):
            removable=[uid for uid in reversed(selected) if not by[uid].get('locked_core')]
            if not removable:raise ValueError('Protected notes exceed display budget')
            selected.remove(removable[0])
        ctx['maximum_notes']=maximum
        result['lines'][key]={'unit_ids':selected,'binding_origin':'scope_fallback' if low_overlap else 'topic_retrieval',
                             'teaching_topic':topic_id,'low_lexical_relevance':low_overlap}
    used={uid for r in result['lines'].values() for uid in r['unit_ids']}
    result['units']=[u for u in result['units'] if u['id'] in used]
    validate_notes(result,{k:contexts[k] for k in keys},originals)
    return result


def write_lecture(method,prepared,groups,contexts,catalog,cores,full_facts,selections,runner,out):
    from .local_pipeline import check_scope
    root=out/method/'draft';runner.output=root;runner.calls=[]
    template=(Path(__file__).parent/'prompts/local_notes.template.txt').read_text()
    all_notes={'units':[],'lines':{}};all_contexts={};all_evidence={}
    for topic_id,topic in TOPICS.items():
        keys,originals,facts,allowed=evidence_for_topic(method,prepared,groups,contexts,catalog,cores,full_facts,selections,topic_id)
        if not keys:continue
        # Local summaries/nearby windows are source pools; the writer gets selected exact spans.
        if topic.get('generic'):template=(Path(__file__).parent/'prompts/local_general_notes.template.txt').read_text()
        payload=_payload(topic,originals,facts)
        while not runner.fits(template,payload,1600) and facts:
            facts=facts[:-1];payload=_payload(topic,originals,facts)
        if not runner.fits(template,payload,1600):raise ValueError('Topic source packet exceeds context: '+topic_id)
        identity=fingerprint([template,payload,getattr(runner,'identity',{})])
        path=root/'libraries'/f'{topic_id}.json'
        if path.exists():
            saved=read_json(path)
            if saved['input_hash']!=identity or saved['units_hash']!=fingerprint(saved['units']):raise ValueError('Library cache changed')
            units=saved['units']
        else:
            print(f'Write {method} topic {topic_id}: bind {len(keys)} lines',flush=True)
            write_json(path.parent/(topic_id+'-input.json'),payload)
            units=checked_completion(runner,template,payload,1600,lambda v:decode_library(v,originals,topic))
            for u in units:u['id']=topic_id+':'+u['id']
            write_json(path,{'input_hash':identity,'units_hash':fingerprint(units),'units':units})
        topic_contexts={k:{**contexts[k],'teaching_topic':topic_id,'minimum_notes':1,
                 'mandatory_source_ids':[s for s,r in originals.items() if r['kind'] in ('code','external')],
                 'allowed_source_ids':list(originals),'writer_source_ids':list(originals)} for k in keys}
        # Protected code facts are legal even if no ordinary note cited them.
        for k in keys:
            if k in cores:
                f=cores[k];originals[f['id']]=catalog[f['id']]
                topic_contexts[k]['allowed_source_ids']=list(originals)
                topic_contexts[k]['writer_source_ids']=list(originals)
        notes=bind_library(topic_id,units,keys,topic_contexts,originals,cores)
        check_scope(notes,topic_contexts)
        all_notes['units'].extend(notes['units']);all_notes['lines'].update(notes['lines'])
        all_contexts.update(topic_contexts);all_evidence.update(originals)
    if set(all_notes['lines'])!=set(contexts):raise ValueError('Incomplete lecture topic assignment')
    low=[k for k,r in all_notes['lines'].items() if r.get('low_lexical_relevance')]
    write_json(root/'binding-report.json',{'targets':len(contexts),'low_lexical_relevance_count':len(low),
              'low_lexical_relevance_targets':low,'scope':'topic_library_v1; source permissions are topic-wide, not earlier per-line selector boundaries'})
    if len(low)>len(contexts)*.25:raise ValueError('Degenerate topic bindings: more than25%havezero lexical relevance')
    cards=compile_cards(all_notes,all_contexts,all_evidence)
    write_json(root/'inputs.json',{'method':method,'contexts':all_contexts,'evidence':all_evidence,
               'source_scope':'topic_library_v1',
               'prepared_hash':fingerprint(prepared),'book_hash':fingerprint(read_json(out/'inputs/book_section.json'))})
    write_json(root/'units.json',all_notes)
    write_json(root/'explanations.json',{'method':method,'profile':'complete_lecture','lines':cards,'status':'awaiting_user_review'})
    (root/'review.md').write_text(review_markdown(cards,all_contexts,method+' — complete lecture'))
    return usage_summary(runner.calls)
