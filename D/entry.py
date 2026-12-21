"""Run discovery, or bind a recorded B package to exactly the same selected edges."""
from pathlib import Path
from services import save,load
from module_b.core import load_a,run as run_b,records
from discovery.pipeline import run
from discovery.fulltext import enrich
from discovery.contributions import rank


def edges(handoff):
    return {(x['candidate_id'],x['target_work_id'],x['citing_work_id']) for x in handoff['candidates']}


def bind(args):
    if not args.spec:
        return
    base=args.root/'discovery'
    offline=args.mode=='offline' or (args.mode=='hybrid' and 'web' not in args.enable)
    source = args.discovery_cache or args.root/'a_cache'
    recent = None
    if not offline and not args.discovery_cache and not getattr(args,'fresh_discovery',False):
        from discovery.snapshot import recent_metadata
        recent = recent_metadata(args.spec, args.root.parent, args.root)
    if recent:
        source, origin = recent
        print("Re-evaluating recent public OpenAlex metadata from",origin["fetched_at"],flush=True)
    manifest,counts=run(args.spec,base,source,offline=offline or bool(recent))
    if manifest['status']!='completed':
        raise ValueError('A discovery incomplete')
    raw=base/'raw'
    handoff=load(raw/'handoff.json')
    provider=load(base/'replay_cache/replay_context.json')['provider']
    if not recent:
        origin=dict(provider=provider,mode='offline_replay' if offline else 'online',
                    fetched_at=min((x['retrieved_at'] for x in load(raw/'source_manifest.json')
                                    if x.get('source')==provider),default=manifest['finished_at']))
    save(args.root/'selection.json',dict(spec=load(args.spec),counts=counts,origin=origin,
                                        decisions=records(base,'selection_decisions')))
    if args.package.exists():
        packaged=load(args.package/'assets/a_handoff.json')
        if edges(packaged)!=edges(handoff):
            raise ValueError('B snapshot does not match selected A edges')
    else:
        enriched=args.root/'enriched'
        enrich(raw/'handoff.json',enriched,args.root/'locations',offline=offline)
        run_b(enriched/'handoff.json',args.b_config,args.package,offline=offline)


def independent_pool(raw,profiles,limit=30):
    selected=edges(load(raw/'handoff.json'))
    excluded={citing for _,_,citing in selected}
    eligible={(x['target_work_id'],x['citing_work_id']) for x in records(raw.parent,'citation_filter_audit') if x['eligible']}
    pool={}
    for f in raw.glob('scanned_*.jsonl'):
        pool.update({w['work_id']:w for w in records(raw.parent,f.stem)})
    result={}
    for target in load(raw/'handoff.json')['representatives']:
        tid=target['work_id']
        works=[w for wid,w in pool.items() if wid not in excluded and (tid,wid) in eligible]
        ranked=rank(works,dict(target,aliases=profiles[tid]['aliases']),limit)
        baseline=sorted(works,key=lambda w:-(w.get('citation_count') or 0))[:limit]
        result[tid]=dict(eligible=len(works),ranked=ranked,baseline_ids=[x['work_id'] for x in baseline],
                         ranked_urls=sum(bool(pool[x['id']].get('fulltext_urls')) for x in ranked),
                         baseline_urls=sum(bool(x.get('fulltext_urls')) for x in baseline))
    return result
