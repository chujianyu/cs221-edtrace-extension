"""Complete, CPU-only reference-based evaluation; no generative model calls.

This explicitly limited fallback uses frozen source references. It does not
claim that absent reference support establishes a code error.
"""
import argparse
import json
import re
from pathlib import Path
from ..atomic_backend import LocalModels, NLI_MODEL, snapshot_path
from ..atomic_evaluate import load_run, read_artifact, write_artifact
from .strict_evaluate import report_markdown
from ..atomic_metrics import aggregate, citation_valid
from ..store import fingerprint, read_json, write_json


def split_claims(bullets):
    result=[]
    for index,bullet in enumerate(bullets):
        text=re.sub(r'^(?:Function|Concept|Outcome):\s*','',bullet.strip())
        parts=re.split(r'(?<=[.!?])\s+(?=[A-Z])|;\s+',text)
        result.extend({'source_bullet':index,'text':part.strip()} for part in parts if part.strip())
    return result


def fallback_labels(scores,threshold):
    return ['supported' if score>=threshold else 'unknown' for score in scores]


class ReferenceNLI:
    entail=LocalModels.entail

    def __init__(self,cache):
        import torch
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
        self.torch=torch;torch.set_num_threads(4)
        path=snapshot_path(cache,NLI_MODEL)
        self.nli_tokenizer=AutoTokenizer.from_pretrained(str(path),local_files_only=True)
        self.nli=AutoModelForSequenceClassification.from_pretrained(str(path),local_files_only=True).eval()
        self.entailment_index=1
        self.identity={'model':NLI_MODEL,'revision':path.name,'mapping':['contradiction','entailment','neutral'],
                       'premise_chunk_tokens':320,'overlap':40,'max_hypothesis_tokens':180}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run',type=Path);parser.add_argument('--references',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--cache',type=Path,default=Path('explanations/.cache/huggingface'))
    parser.add_argument('--threshold',type=float,default=.5)
    args=parser.parse_args()
    if not 0<=args.threshold<=1:parser.error('Threshold must be in [0,1]')
    manifest,prepared,_,outputs,request_by_line,_=load_run(args.run,'C')
    refs=read_artifact(args.references/'references.json')
    inventory=read_artifact(args.references/'lecture_inventory.json')
    previous=read_json(args.references/'report.json')
    if refs['status']!='complete' or inventory['status']!='complete' or set(refs['lines'])!=set(outputs):
        raise ValueError('Fallback requires complete frozen source-only references')
    if previous['provenance']['source_hash']!=prepared['source_hash'] or previous['provenance']['transcript_hash']!=prepared['transcript_hash']:
        raise ValueError('Reference source identity mismatch')
    nli=ReferenceNLI(args.cache)
    identity=fingerprint([refs['artifact_hash'],inventory['artifact_hash'],outputs,nli.identity,
                          args.threshold,Path(__file__).read_text()])
    targets=sorted(outputs,key=lambda k:prepared['lines'][k]['line_number'])
    records=[]
    for start in range(0,len(targets),12):
        for key in targets[start:start+12]:
            path=args.out/'lines'/(key.replace(':','_')+'.json')
            if path.exists():
                row=read_artifact(path)
                if row['evaluation_identity']!=identity:raise ValueError('Fallback configuration changed')
                records.append(row);continue
            original=outputs[key];ref=refs['lines'][key]
            code_claims=split_claims(original['what'])
            lecture_claims=split_claims([b['text'] for b in original['lecture']])
            what=' '.join(c['text'] for c in code_claims)
            lecture=' '.join(c['text'] for c in lecture_claims)
            fact_premise=' '.join(ref['code_facts'])
            code_scores=nli.entail([(what,f) for f in ref['code_facts']])
            gs=[inventory['facts'][fid] for fid in ref['lecture_fact_ids']]
            lecture_scores=nli.entail([(lecture,g['text']) for g in gs])
            support=nli.entail([(fact_premise,c['text']) for c in code_claims])
            labels=fallback_labels(support,args.threshold)
            attribution=nli.entail([(original['lecture'][c['source_bullet']]['quote'],c['text']) for c in lecture_claims])
            row={'line_id':key,'status':'complete','evaluation_identity':identity,
                 'support_backend':'source_reference_nli_fallback',
                 'code_fact_origin':ref.get('code_fact_origin','local_model'),
                 'code_facts':[{'text':f,'score':s} for f,s in zip(ref['code_facts'],code_scores)],
                 'lecture_facts':[{**f,'score':s,'available':set(f['caption_ids'])<=set(request_by_line[key]['allowed_caption_ids'])} for f,s in zip(gs,lecture_scores)],
                 'code_claims':[{**c,'label':label,'reference_support_score':score} for c,label,score in zip(code_claims,labels,support)],
                 'lecture_claims':[{**c,'score':s,'citation_valid':citation_valid(original['lecture'][c['source_bullet']],prepared['captions'])} for c,s in zip(lecture_claims,attribution)]}
            write_artifact(path,row);records.append(row)
        print(f'CPU reference-based scoring: {len(records)}/{len(targets)} lines',flush=True)
    report=aggregate(records,previous['token_counts'],targets)
    report.update({'evaluation_scope':'all 559 saved RL lines',
                   'support_backend':'source_reference_nli_fallback',
                   'claim_unit':'deterministic sentence/semicolon units; not guaranteed semantically atomic',
                   'reference_identity':refs['artifact_hash'],'inventory_identity':inventory['artifact_hash'],
                   'provenance':{**previous['provenance'],'fallback_model':nli.identity,'fallback_identity':identity},
                   'reference_fact_inventory_size':len(inventory['facts']),
                   'rejected_inventory_facts':len(inventory['rejected']),
                   'tokenizer':previous['tokenizer'],'token_counts':previous['token_counts'],
                   'code_support_threshold':args.threshold,
                   'quality_status':'uncalibrated_automatic_proxies_not_quality_certification',
                   'limitations':['Code support compares claims with incomplete source-derived facts, not raw-code verification.',
                                  'Unknown means reference support was not established; it is not proof the claim is false.',
                                  'Lecture reference relevance and automatic reference correctness remain unvalidated.',
                                  'Claim boundaries are sentence/semicolon based and can contain multiple propositions.',
                                  'NLI scores are not calibrated probabilities of explanation correctness.'],
                   'partial_source_verifier_report':str((args.references/'report.json').resolve()),
                   'new_generative_model_calls':0})
    all_support=[c['reference_support_score'] for row in records for c in row['code_claims']]
    report['unsupported_threshold_sensitivity']={str(t):sum(s<t for s in all_support)/len(all_support) for t in (.3,.5,.7)}
    write_json(args.out/'report.json',report)
    text=report_markdown(report)
    text=text.replace('# Automatic atomic-fact evaluation','# Complete reference-based fallback evaluation',1)
    text=text.replace('Scores are automatic evaluator estimates.',
                      '**Limited support backend:** code claims are compared with frozen source-reference facts, not raw code. Sentence/semicolon units are not guaranteed atomic.\n\nScores are automatic evaluator estimates.')
    (args.out/'report.md').write_text(text,encoding='utf-8')
    print(text.split('## Provenance')[0],flush=True)


if __name__=='__main__':main()
