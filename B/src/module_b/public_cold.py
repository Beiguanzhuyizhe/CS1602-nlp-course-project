"""Cold-start public collection with repository attachments and per-work diagnostics."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from .core import read,write,now,digest
from .public_search import extra_versions
from .cold_recording import recording_services


def repository_attachments(raw,url,fetch,base_attachments,events):
    yield from base_attachments(raw,url)
    parsed=urlsplit(url)
    match=re.fullmatch(r'/entities/publication/([0-9a-f-]{36})',parsed.path)
    if not match or parsed.hostname!='dr.ntu.edu.sg': return
    endpoint='https://dr.ntu.edu.sg/server/api/core/items/'+match[1]+'/bundles'
    try:
        src,data=fetch(endpoint)
        events.append(dict(url=endpoint,status=src['status'],final_url=src['url'],action='public_repository_bundle_metadata'))
        if src['status']!=200:return
        for bundle in json.loads(data).get('_embedded',{}).get('bundles',[])[:8]:
            if bundle.get('name')!='ORIGINAL':continue
            link=bundle.get('_links',{}).get('bitstreams',{}).get('href')
            if not link or urlsplit(link).hostname!=parsed.hostname:continue
            row,body=fetch(link)
            events.append(dict(url=link,status=row['status'],final_url=row['url'],action='public_repository_bitstream_metadata'))
            if row['status']!=200:continue
            for bitstream in json.loads(body).get('_embedded',{}).get('bitstreams',[])[:4]:
                content=bitstream.get('_links',{}).get('content',{}).get('href')
                if content and urlsplit(content).hostname==parsed.hostname:
                    yield content
    except (ValueError,KeyError,OSError) as exc:
        events.append(dict(url=endpoint,error=type(exc).__name__,stop_reason='repository_metadata_unavailable'))


def category(item):
    status=item.get('status');error=str(item.get('error',''));kind=item.get('kind','')
    if status==429:return 'rate_limited'
    if status in (401,403):return 'access_denied'
    if 'cache_miss' in error:return 'cache_miss'
    if 'redirect' in error or kind=='redirect_page':return 'redirect'
    if kind=='access_page':return 'access_page'
    if status and status>=500:return 'upstream_error'
    if kind=='article_or_abstract' or 'abstract' in error:return 'abstract_or_unsupported_html'
    if 'unconfirmed' in error or 'identity' in error:return 'identity_or_completeness_rejected'
    if error:return 'request_or_parse_error'
    if status and status!=200:return 'other_http_status'
    return 'metadata_or_success'


def run(handoff,out,replay_cache=None,baseline=None):
    repo=Path(__file__).resolve().parents[3]
    sys.path[:0]=[str(repo/'D'),str(repo/'A/src'),str(repo/'C/src')]
    import cold
    original=cold.investigate
    original_services=cold.Services
    cold.Services=recording_services(original_services)
    def investigate(work,fetch,discover,attachments,**kwargs):
        events=[]
        def enriched(raw,url):
            yield from repository_attachments(raw,url,fetch,attachments,events)
        def search(w,f):
            links,trace=discover(w,f)
            more,additional=extra_versions(w,f)
            trace.extend(additional)
            return dict(links,**more),trace
        result=original(work,fetch,search,enriched,**kwargs)
        result['trace'].extend(events)
        return result
    cold.investigate=investigate
    start=now();clock=time.monotonic()
    try:cold.run(Path(handoff),Path(out),Path(replay_cache) if replay_cache else None)
    finally:
        cold.investigate=original
        cold.Services=original_services
    root=Path(out)
    rows=[read(f) for f in sorted((root/'results').glob('*.json'))]
    diagnostics=[]
    for row in rows:
        attempts=[dict(t,failure_category=category(t)) for t in row['trace']]
        diagnostics.append(dict(candidate_id=row['candidate'],work_id=row['work'],status=row['status'],attempts=attempts,
            stop_reason='verified_fulltext_acquired' if row['status']=='parsed' else row['status'],
            failure_categories=dict(Counter(t['failure_category'] for t in attempts if t.get('error') or t.get('status',200)!=200))))
    write(root/'diagnostics.json',diagnostics)
    successful={r['work'] for r in rows if r['status']=='parsed'}
    previous={r['work'] for f in (Path(baseline)/'results').glob('*.json') if (r:=read(f))['status']=='parsed'} if baseline else set()
    write(root/'measurement.json',dict(started_at=start,finished_at=now(),elapsed_seconds=time.monotonic()-clock,
        mode='replay' if replay_cache else 'empty_cache_public_online',input_sha256=digest(Path(handoff).read_bytes()),
        candidate_count=len(rows),independent_acquired_and_parsed=len(successful),new_work_ids=sorted(successful-previous) if baseline else [],
        lost_work_ids=sorted(previous-successful) if baseline else [],target43_met=len(successful)>=43,
        human_identity_review='pending',local_import_count=0,
        empty_output_enforced=not bool(replay_cache),receipt_replay=bool(replay_cache),
        code_sha256=digest(b''.join(p.read_bytes() for p in sorted(Path(__file__).parent.glob('*.py'))))))
    print(read(root/'measurement.json'))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--a-handoff',required=True);p.add_argument('--out',required=True)
    p.add_argument('--replay-cache');p.add_argument('--baseline');a=p.parse_args()
    run(a.a_handoff,a.out,a.replay_cache,a.baseline)
