"""Paired experiments over a frozen public B snapshot. Only identical requests share receipts."""
import argparse
import json
import os
import time
from pathlib import Path
from collections import Counter
from investigate import FLAGS, needs_retry, Investigation, Services, select, save, load, digest, pdf_index

PRESETS={f'E{i}':dict(zip(FLAGS,(i>=1,i>=2,i>=3,i>=4,i>=5,i>=6))) for i in range(7)}
DEPTHS=[0,1,3,5,10]


def run(bundle,out,cache,online,preset,limit=0):
    if out.exists():
        raise FileExistsError('Choose an unused experiment directory')
    rows=select(bundle/'b',bundle/'active.json')
    if limit:
        rows=rows[:limit]
    services=Services(cache,{'model','vector'} if online else set(),dict(model=400,vector=550,tokens=4000000))
    # A fresh experiment can reuse a cache shared by earlier experiments.
    # Charge only new requests in this experiment, preserving its full initial ledger.
    for channel in ('model','vector','tokens'):
        services.limits[channel] += services.used[channel]
    inputs=Services(bundle/'cache',set())
    jobs=[(k,v,10 if v['retrieval'] else 0) for k,v in PRESETS.items() if preset in ('all',k)]
    if preset in ('policy','policy-depth'):
        policy=dict(PRESETS['E6'],evidence_policy=True, structure=True, focused_review=True,
                    paper_context='model',policy_version=7)
        jobs=[('D'+str(d),policy,d) for d in DEPTHS] if preset=='policy-depth' else [('policy',policy,10)]
    if preset in ('all','depth'):
        jobs.extend((f'D{d}',PRESETS['E6'],d) for d in DEPTHS if d!=10 or preset=='depth')
    manifest=dict(models=[os.getenv('DEEPSEEK_MODEL','deepseek-v4-flash'),os.getenv('EMBEDDING_MODEL','BAAI/bge-m3')],
                  sample=digest(json.dumps(rows,sort_keys=True).encode()),n=len(rows),jobs={},initial=dict(services.used))
    targets={}
    for name,flags,depth in jobs:
        app=Investigation(bundle/'b',out/name,services,flags['embedding'],depth)
        app.flags=flags
        for t in app.a['representatives']:
            k=t['work_id']
            profile=load(bundle/'verified'/(t['external_ids']['arxiv']+'.json'))
            app.profiles[k]=profile
            if k not in targets:
                _,raw=inputs.fetch(profile['source'])
                if digest(raw)!=profile['sha256']:
                    raise ValueError('target mismatch')
                targets[k]=pdf_index(raw)
            app.target_data[k]=targets[k]
        start=time.monotonic()
        before=dict(services.run_calls)
        results=app.judge(rows)
        calls={k:v-before[k] for k,v in services.run_calls.items()}
        ids={t['id'] for r in results for t in r.get('trace',[]) if t.get('id')}
        job=dict(flags=flags,depth=depth,seconds=round(time.monotonic()-start,3),calls=calls,
                 model_receipts=len(ids),model_tokens=sum(load(cache/'model'/(i+'.json')).get('tokens',0) for i in ids),
                 stop=Counter(x['stop_reason'] for x in results),degraded=app.modes)
        if flags.get('evidence_policy'):
            technical = [r for r in results if needs_retry(r)]
            job['technical_failures']=len(technical)
        manifest['jobs'][name]=job
        save(out/'experiment_manifest.json',manifest)
        if job.get('technical_failures'):
            raise RuntimeError('Incomplete investigation: see stop reasons in experiment_manifest.json')
        print(name,job['stop'],calls,flush=True)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--preset',choices=['all','depth','policy','policy-depth',*PRESETS],default='all')
    p.add_argument('--bundle',type=Path,default=Path('D/runs/review_v2'))
    p.add_argument('--out',type=Path,default=Path('D/runs/ablation'))
    p.add_argument('--cache',type=Path,default=Path('D/runs/p3cache'))
    p.add_argument('--online',action='store_true')
    p.add_argument('--limit',type=int,default=0)
    a=p.parse_args()
    run(a.bundle,a.out,a.cache,a.online,a.preset,a.limit)
    from score import report
    report(a.out)
