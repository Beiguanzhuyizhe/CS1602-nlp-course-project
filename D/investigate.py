"""Run the evidence investigation on an A handoff packaged by B."""
import argparse
import re
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sys
import threading
import shutil

REPO=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(REPO/x/'src') for x in 'ABC']
from services import Services,save,load,key,digest,Limit
from discovery.contributions import profile,rank
from discovery.versions import discover,attachments
from module_b.alternates import investigate
from module_b.tables import table_rows
from module_b.core import load_a,records
from module_b.retrieval import Index,pdf_index,genre,section_kind,page_evidence
from module_c.inquiry import assess,abstain
from module_c.scholar import audit,directories,byline,first_page


def select(package,active=None):
    all_rows=records(package,'contexts')
    if active:
        wanted=[x['context_ids'][0] for x in load(active)]
        byid={x['context_id']:x for x in all_rows}
        return [byid[i] for i in wanted]
    parents={r.get('parent_context_id') for r in all_rows if r['citation_link_status']=='verified'}
    return [r for r in all_rows if r['context_id'] not in parents]


def prepare(work,s,root):
    arxiv=work['external_ids']['arxiv']
    url='https://arxiv.org/pdf/'+arxiv
    src,data=s.fetch(url)
    if src['status']!=200:
        raise ValueError('target unavailable '+arxiv)
    index=pdf_index(data)
    p=profile(work,index,s.ask)
    p.update(source=url,sha256=src['sha256'],authors=work['authors'])
    save(root/(arxiv+'.json'),p)
    return p,index


class Investigation:
    def __init__(self,package,root,s,vector=True,depth=10):
        self.package,self.root,self.s=package,root,s
        self.a,self.works=load_a(package/'assets/a_handoff.json')
        self.docs={d['document_id']:d for d in records(package,'documents')}
        if s.online and any(p.get('service')=='licensed' for doc in self.docs.values() for p in doc.get('provenance',[])):
            raise ValueError('Local-only package cannot use external services')
        self.vector=vector
        self.depth=depth
        self.indexes={}
        self.profiles={}
        self.locks=defaultdict(threading.Lock)
        self.actions=Counter()
        self.seen=defaultdict(set)
        self.target_data={}
        self.modes={}
        self.pdf_dir=None
        self.hints={}

    def init(self):
        for t in self.a['representatives']:
            k=t['work_id']
            p,idx=prepare(t,self.s,self.root)
            self.profiles[k]=p
            self.target_data[k]=idx
            pool=[self.works[x['citing_work_id']] for x in self.a['candidates'] if x['target_work_id']==k]
            save(self.root/'ranking'/(key(k)+'.json'),rank(pool,dict(t,aliases=p['aliases']),len(pool)))

    def index(self,k):
        with self.locks[k]:
            if k not in self.indexes:
                data=self.target_data[k] if k in self.target_data else load(self.package/self.docs[k]['index_path'])
                try:
                    idx=Index(data,self.s.embed if self.vector else None)
                except Exception as exc:
                    if str(exc)=='cache integrity failure':
                        raise
                    self.modes[k]='bm25:'+type(exc).__name__
                    idx=Index(data)
                self.indexes[k]=idx
            return self.indexes[k]

    def single(self,ctx):
        cid=ctx['candidate_id']
        title=self.works[ctx['citing_work_id']]['title']
        doc=self.docs[ctx['document_id']]
        target=ctx['target_work_id']
        profile=self.profiles[target]
        path=self.root/'cases'/(ctx['context_id']+'.json')
        meta=dict(section=ctx['location']['section'],section_kind=section_kind(ctx['location']['section']),
                  genre=genre(title),citing_title=title)
        if 'formula is' in ctx['quote'].lower() and doc['media_type']=='application/pdf':
            meta['pdf']=page_evidence(self.package/doc['file_path'],ctx['location']['page_start'],'The formula is')
        if doc['media_type']=='application/pdf':
            try:
                rows=table_rows(self.package/doc['file_path'],ctx,self.works[target])
                if rows:
                    meta['table_rows']=rows
            except (ValueError, RuntimeError, IndexError, AttributeError) as error:
                meta['table_error']=type(error).__name__
        log=[]
        def search(question,level):
            hits=[]
            for k in (ctx['document_id'],target):
                unit=ctx['context_id']
                sig=key([k,self.vector,' '.join(re.findall(r'\w+',question.casefold()))])
                if self.actions[unit]>=20 or sig in self.seen[unit]:
                    continue
                self.seen[unit].add(sig)
                self.actions[unit]+=1
                idx=self.index(k)
                try:
                    found=idx.search(question,3)
                except Exception as exc:
                    if str(exc)=='cache integrity failure':
                        raise
                    self.modes[k]='bm25:'+type(exc).__name__
                    found=Index(self.target_data[k] if k==target else load(self.package/doc['index_path'])).search(question,3)
                log.append(dict(level=level,id=sig,work=k,query=question,starts=[x['start'] for x in found],
                                mode=self.modes.get(k,'hybrid' if self.vector else 'bm25')))
                for x in found:
                    ident=(ctx['context_id'],k,x['start'])
                    content=key([k,' '.join(x['text'].casefold().split())])
                    if ident not in self.seen[unit] and content not in self.seen[unit]:
                        self.seen[unit].update((ident,content))
                        hits.append(dict(x,source='target' if k==target else 'citing'))
            return sorted(hits,key=lambda x:x['rank'])[:5]
        try:
            result=assess(ctx,profile,meta,self.s.ask,search,self.depth)
        except Exception as e:
            result=dict(abstain('调查工具未完成'),stop_reason='budget' if isinstance(e,Limit) else type(e).__name__)
        result.update(candidate_id=cid,context_ids=[ctx['context_id']],paper=title,document_ids=[ctx['document_id']],
                      target_work_id=target,citing_work_id=ctx['citing_work_id'],evidence_id='E_'+key(ctx['context_id'])[:16],
                      metadata=meta,actions=log)
        save(path,result)
        print(ctx['context_id'],result['stop_reason'],result['usage_labels'],result['sentiment'],flush=True)
        return result

    def judge(self,contexts):
        jobs=defaultdict(list)
        for c in contexts:
            jobs[c['candidate_id']].append(c)
        def group(items):
            return [self.single(x) for x in items]
        with ThreadPoolExecutor(4) as executor:
            results=sum(executor.map(group,jobs.values()),[])
        save(self.root/'evidence_review_final.json',results)
        save(self.root/'b_final_verified_path.json',dict(path=os.path.relpath(self.package,REPO).replace('\\','/')))
        return results

    def recover(self):
        def retry(x):
            out=self.root/'recovery'/(x['candidate_id']+'.json')
            if self.pdf_dir:
                local=self.pdf_dir/(x['candidate_id']+'.pdf')
                if local.is_file():
                    from module_b.alternates import check_pdf
                    raw=local.read_bytes()
                    sha=digest(raw)
                    if sha not in {self.docs[d]['sha256'] for d in x['document_ids']}:
                        from datetime import datetime,timezone
                        index=check_pdf(self.works[x['citing_work_id']],raw)
                        dst=self.s.root/'licensed'/sha
                        dst.parent.mkdir(exist_ok=True,parents=True)
                        dst.write_bytes(raw)
                        src=dict(at=datetime.now(timezone.utc).isoformat(),service='licensed',id=sha,sha256=sha,
                                 url=self.works[x['citing_work_id']].get('url') or 'local-authorized')
                        save(out,dict(status='parsed',source=src,index=index,trace=[dict(source='local-authorized')]))
                        return 'parsed'
            hints=self.hints.get(x['citing_work_id'],[])
            if not hints and out.exists() and 'web' not in self.s.online:
                return load(out)['status']
            excluded={self.docs[d]['sha256'] for d in x['document_ids']}
            t=investigate(self.works[x['citing_work_id']],self.s.fetch,discover,attachments,excluded=excluded,hints=hints)
            save(out,t)
            return t['status']
        with ThreadPoolExecutor(4) as pool:
            return Counter(pool.map(retry,[x for x in records(self.package,'candidate_status')
                                           if x['status'] in ('fulltext_missing','citation_not_found','context_unresolved','parse_failed')]))

    def identities(self,results,required):
        lists=directories(self.s.fetch)
        save(self.root/'lists.json',lists)
        priority={e['citing_work_id'] for e in results if e['impact']=='confirmed'}
        def check(doc):
            w=self.works[doc['work_id']]
            page=first_page(doc,self.package)
            if w['work_id'] in priority or any(a.get('author_id') in required or byline(a['name'],page) for a in w['authors']):
                return audit(w,doc,page,lists,self.s.fetch,required,count=None if w['work_id'] in priority else 3)
            return []
        with ThreadPoolExecutor(3) as pool:
            people=sum(pool.map(check,self.docs.values()),[])
        people=list({(p['work'],p['id'] or p['name']):p for p in sorted(people,key=lambda p:p['status']=='verified')}.values())
        save(self.root/'people.json',people)
        return people


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('package',type=Path)
    ap.add_argument('root',type=Path)
    ap.add_argument('--cache',type=Path)
    ap.add_argument('--spec',type=Path)
    ap.add_argument('--discovery-cache',type=Path)
    ap.add_argument('--b-config',type=Path,default=REPO/'B/configs/recovery.json')
    ap.add_argument('--corroboration',type=Path,help='Supplemental reviewed identity sources, saved separately')
    ap.add_argument('--public-sources',type=Path,help='Reviewed public URLs, keyed by the citing work ID')
    ap.add_argument('--pdf-dir',type=Path,help='Authorized PDF files named by candidate ID, local use only')
    ap.add_argument('--requested',type=Path,help='JSON array of author identifiers')
    ap.add_argument('--active',type=Path)
    ap.add_argument('--mode',choices=['online','hybrid','offline'],default='offline')
    ap.add_argument('--enable',nargs='*',choices=['web','model','vector','identity'],default=[])
    ap.add_argument('--repair-pages',action='store_true')
    ap.add_argument('--stage',choices=['all','judge','recover','identity','report'],default='all')
    ap.add_argument('--bm25',action='store_true')
    ap.add_argument('--depth',type=int,choices=range(11),default=10)
    ap.add_argument('--limits',type=Path)
    args=ap.parse_args()
    channels={'online':['web','model','vector','identity'],'offline':[],'hybrid':args.enable}[args.mode]
    root=args.root
    if args.pdf_dir and (channels or args.cache or root.resolve().is_relative_to(REPO)):
        ap.error('Use a separate offline root outside the repository without a shared cache')
    if args.requested:
        save(root/'requested.json',load(args.requested))
    if args.spec:
        from entry import bind
        bind(args)
    if args.stage in ('identity','report') and (root/'b_final_verified_path.json').exists():
        args.package=REPO/load(root/'b_final_verified_path.json')['path']
    s=Services(args.cache or root/'cache',channels,load(args.limits) if args.limits else None)
    app=Investigation(args.package,root,s,not args.bm25,args.depth)
    app.pdf_dir=args.pdf_dir
    if args.public_sources:
        app.hints=load(args.public_sources)
        for wid,urls in app.hints.items():
            if wid not in app.works or not isinstance(urls,list) or not all(isinstance(u,str) and u.startswith('https://') for u in urls):
                ap.error('Invalid public source list')
        save(root/'public_sources.json',app.hints)
    if args.stage in ('recover','all'):
        print(app.recover())
        if args.stage=='recover':
            return
    if args.stage in ('judge','all'):
        contexts=select(args.package,args.active)
        if args.stage=='all':
            from module_b.supplement import promote
            package,extra=promote(args.package,root,s.root)
            contexts.extend(extra)
            if args.repair_pages:
                from module_b.page_links import repair
                fixed=root/'page_verified'
                changes=repair(package,fixed)
                obsolete={i for change in changes for i in change['old']}
                new={i for change in changes for i in change['new']}
                contexts=[c for c in contexts if c['context_id'] not in obsolete]
                contexts.extend(c for c in records(fixed,'contexts') if c['context_id'] in new)
                package=fixed
            if package!=args.package:
                app=Investigation(package,root,s,not args.bm25,args.depth)
        app.init()
        if args.spec:
            from entry import independent_pool
            save(root/'independent_pool.json',independent_pool(root/'discovery/raw',app.profiles))
        rows=app.judge(contexts)
        if args.stage=='judge':
            return
    else:
        rows=load(root/'evidence_review_final.json')
    if args.stage in ('identity','all'):
        app.identities(rows,load(root/'requested.json') if (root/'requested.json').exists() else [])
    if args.corroboration:
        from module_c.corroborate import corroborate
        additions=corroborate(load(args.corroboration),load(root/'people.json'),app)
        save(root/'supplemental_identities.json',additions)
    if args.stage!='report':
        save(root/'execution.json',dict(mode=args.mode,channels=channels,limits=s.limits,depth=args.depth,
             vector=not args.bm25,cache=os.path.relpath(s.root,root),package_hash=digest((app.package/'manifest.json').read_bytes())))
    from report import export
    export(app,rows)


if __name__=='__main__':
    main()
