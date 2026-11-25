"""Auditable semantic novelty relative to the actual displayed statement.

This is a content proxy, not a measurement of learning. No generation is changed.
"""
import ast
import json
import re
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

# Inflections and expanded names only: no definitions of RL concepts are inserted.
ALIASES = [(r'\bmodel[- ]based reinforcement learning\b', 'model-based RL'),
           (r'\bmodel[- ]free reinforcement learning\b', 'model-free RL'),
           (r'\breinforcement learning\b', 'RL'),
           (r'\bQ[- ]values?\b', 'action values')]
STOP = set(ENGLISH_STOP_WORDS) - {'not','no','never','without'}

def clean(text):
    text = re.sub(r'^\s*\[(?:Textbook|Lecture|Code|External)\]\s*', '', text, flags=re.I)
    text = re.sub(r'[`*]', '', text)
    for pattern, value in ALIASES:text = re.sub(pattern, value, text, flags=re.I)
    return text.strip()

def content_tokens(text):
    tokens = []
    for word in re.findall(r'[a-z0-9]+', clean(text).lower()):
        if word in STOP:continue
        # Conservative English inflection folding; do not stem identifiers.
        if len(word)>4 and word.endswith('ies'):word=word[:-3]+'y'
        elif len(word)>4 and word.endswith('s') and not word.endswith(('ss','us')):word=word[:-1]
        tokens.append(word)
    return tokens

def containment(display, claim):
    """Directional coverage, not symmetric F1: short labels can cover long copies."""
    a,b=set(content_tokens(display)),content_tokens(claim)
    return sum(token in a for token in b)/len(b) if b else 1.0

def display_premise(display):
    text=clean(display).lstrip('- ').rstrip('.')
    match=re.match(r'^([^:\n]{1,100}):\s*(.*)$',text)
    if not match:return text
    subject,body=match.groups();tags=[]
    trailing=re.search(r'\(([^()]*)\)\s*$',body)
    if trailing:
        values=[v.strip() for v in trailing[1].split(',')]
        if all(v in ('on-policy','off-policy','bootstrapping') for v in values):
            body=body[:trailing.start()].rstrip()
            tags=[subject+(' uses bootstrapping.' if v=='bootstrapping' else ' is '+v+'.') for v in values]
    # Convert the visible shorthand into declarative prose, with no new knowledge.
    body=re.sub(r'^(estimate|learn|compute|update|select|use)\b',lambda m:m[0]+'s',body,flags=re.I)
    body=re.sub(r'\bthen (estimate|learn|compute|update|select|use)\b',lambda m:'then '+m[1]+'s',body,flags=re.I)
    return subject+' '+body+'. '+' '.join(tags)

def literal_displays(source):
    """Whole literal/docstring, not the quote delimiter on its first line."""
    result={}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str):
            for line in range(node.lineno,node.end_lineno+1):result[line]=node.value.value
    return result

def supported_novelty(support, neutral, overlap):
    # Neutral, rather than 1-entailment, avoids rewarding contradictions.
    # Lexical containment prevents one tiny new suffix making an entire copy novel.
    return support*min(neutral,1-overlap)

def register(records, contexts, source, nli):
    literals=literal_displays(source)
    for row in records:
        key=row['line_id'];line=int(key.rsplit(':',1)[1]);display=literals.get(line,contexts[key]['display'])
        premise=display_premise(display);row['added_value_display']=display;row['added_value_premise']=premise
        for note in row['notes']:
            for claim in note['claims']:
                text=clean(claim['text'])
                pairs=nli.direct(premise,text)
                # Old source-entailment caches saved one class only.
                for pair in pairs:
                    if pair in nli.cache and 'neutral' not in nli.cache[pair]:del nli.cache[pair]
                claim['added_value']={'text':text,'pairs':pairs,
                                      'containment':containment(display,text),
                                      'weight':max(1,len(content_tokens(text)))}

def aggregate(records,nli):
    numerator=denominator=repeated=supported=0.0;count=0
    for row in records:
        for note in row['notes']:
            for claim in note['claims']:
                unit=claim['added_value'];pairs=[nli.cache[k] for k in unit['pairs'] if k]
                # Any displayed window that entails/contradicts the assertion bars novelty.
                neutral=min((p['neutral'] for p in pairs),default=1.0)
                entail=max((p['entailment'] for p in pairs),default=0.0)
                unit.update(neutral=neutral,display_entailment=entail,
                            value=min(neutral,1-unit['containment']),
                            supported_value=supported_novelty(claim['support_score'],neutral,unit['containment']))
                w=unit['weight'];numerator+=w*unit['value'];denominator+=w
                repeated+=w*max(entail,unit['containment']);supported+=w*unit['supported_value'];count+=1
    return {'sum':numerator,'denominator':denominator,'value':numerator/denominator,
            'sentence_occurrences':count,'restatement_fraction':repeated/denominator,
            'source_supported_novelty':supported/denominator}
