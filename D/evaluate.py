"""Score comparable dimensions of independently annotated v2 cases only."""
import argparse
import hashlib
import json
from pathlib import Path
from services import save


def metrics(pairs):
    classes=sorted({label for pair in pairs for group in pair for label in group})
    by={}
    for label in classes:
        tp=sum(label in human and label in model for human,model in pairs)
        ref=sum(label in human for human,_ in pairs)
        pred=sum(label in model for _,model in pairs)
        by[label]=dict(n=ref,precision=tp/pred if pred else None,recall=tp/ref if ref else None,
                       f1=2*tp/(ref+pred))
    return dict(count=len(pairs),exact=sum(a==b for a,b in pairs)/len(pairs) if pairs else None,
                per_label=by,macro_f1=sum(row['f1'] for row in by.values())/len(by) if by else None)


def evaluate(run,annotations,reviewer,exclude):
    raw=(run/'evidence_review_final.json').read_bytes()
    fingerprint=hashlib.sha256(raw).hexdigest()
    model={e['context_ids'][0]:e for e in json.loads(raw)}
    last={}
    for row in map(json.loads,annotations.read_bytes().splitlines()):
        if row['dataset_sha256']==fingerprint and row['reviewer']==reviewer and row.get('schema')==2:
            last[row['context_id']]=row
    rows=[(r,model[i]) for i,r in last.items() if i not in exclude and r['initial_blind']]
    return dict(usage=metrics([(set(x['initial_usage']),set(y['usage_labels'] or ['unknown'])) for x,y in rows]),
                sentiment=metrics([({'unknown' if x['initial_label']=='insufficient' else x['initial_label']},{y['sentiment']}) for x,y in rows]),
                impact=metrics([({x['initial_impact']},{y['impact']}) for x,y in rows]))


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('run',type=Path)
    ap.add_argument('annotations',type=Path)
    ap.add_argument('--reviewer',default='我')
    args=ap.parse_args()
    queue=Path(__file__).resolve().parents[1]/'C/review/citation_attribution_queue.jsonl'
    exclude={x['context_id'] for x in map(json.loads,queue.read_bytes().splitlines())}
    result=evaluate(args.run,args.annotations,args.reviewer,exclude)
    print(json.dumps(result,ensure_ascii=False,indent=2))
