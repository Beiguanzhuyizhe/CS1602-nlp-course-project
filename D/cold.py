"""Public full-text cold start from frozen A metadata, no prior PDFs or reviewed hints."""
import argparse
import re
from urllib.parse import urlencode
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from investigate import Path, Services, save, load_a
from discovery.versions import attachments, discover
from module_b.alternates import investigate
from module_b.core import urls, parse_tei
from module_b.recovery import jats_to_tei


from discovery.versions import publisher_urls


def sources(work):
    yield from publisher_urls(work)
    yield from urls(work)


def run(handoff,root,replay=None):
    root.mkdir(parents=True,exist_ok=False)
    a,works=load_a(handoff)
    service=Services(replay or root/'cache',set() if replay else {'web'},dict(web=1200))
    def one(c):
        work=works[c['citing_work_id']]
        links=list(dict.fromkeys(sources(work)))
        def lookup(w,fetch):
            found,trace=discover(w,fetch)
            return {u:r for u,r in found.items() if u not in links},trace
        result=investigate(work,service.fetch,lookup,attachments,hints=links,limit=18)
        if result['status']!='parsed':
            for pmc in sorted(set(re.findall(r'PMC\d+',' '.join(links)))):
                url='https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/?'+urlencode(dict(verb='GetRecord',metadataPrefix='pmc',identifier='oai:pubmedcentral.nih.gov:'+pmc[3:]))
                try:
                    src,raw=service.fetch(url)
                    index=parse_tei(jats_to_tei(raw,work))
                    if len(index['text'])>2000 and src['status']==200:
                        result.update(status='parsed',index=index,source=src)
                        break
                except Exception as exc:
                    result['trace'].append(dict(url=url,error=type(exc).__name__))
        result.pop('index',None)
        result.update(candidate=c['candidate_id'],work=work['work_id'])
        save(root/'results'/(c['candidate_id']+'.json'),result)
        print(c['candidate_id'],result['status'],flush=True)
        return result
    with ThreadPoolExecutor(6) as pool:
        rows=list(pool.map(one,a['candidates']))
    save(root/'summary.json',dict(replay=bool(replay),counts=Counter(x['status'] for x in rows),calls=service.run_calls,
                                  hashes=sorted({x['source']['sha256'] for x in rows if 'source' in x})))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('handoff',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--replay-cache',type=Path)
    args=p.parse_args()
    run(args.handoff,args.out,args.replay_cache)
