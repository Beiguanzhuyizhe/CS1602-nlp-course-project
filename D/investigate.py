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
from paths import portable_path
from services import Services,save,load,key,digest,Limit
from discovery.contributions import profile,rank
from discovery.versions import attachments
from discovery.recovery import recover as recover_fulltext
from module_b.alternates import inspect_version
from module_b.tables import table_rows
from module_b.core import load_a,records
from module_b.retrieval import Index,pdf_index,genre,section_kind,page_evidence
from module_c.inquiry import assess,abstain
from module_c.scholar import audit,directories,byline,first_page


FINAL_STOPS = frozenset(('resolved', 'link_conflict', 'depth_limit', 'repeated_query', 'no_new_material'))


def needs_retry(row):
    return (row['stop_reason'] not in FINAL_STOPS
            or 'technical_failure' in (row.get('dimension_status') or {}).values()
            or any(step.get('action') == 'review_error' for step in row.get('trace', [])))


def require_completed_cases(root, rows):
    issues = [{'context_ids':row['context_ids'], 'stop':row['stop_reason'],
               'technical': [s.get('reason') for s in row.get('trace', []) if s.get('action','').endswith('_error')]}
              for row in rows if needs_retry(row)]
    path = root / 'incomplete_cases.json'
    if issues:
        save(path, issues)
        raise RuntimeError('Incomplete model or retrieval step. Resume from the case checkpoint.')
    if path.is_file():
        path.unlink()


FLAGS=('use_llm','validation','contribution_matching','retrieval','embedding','review')


def boolean(value):
    if value.lower() not in ('true','false'):
        raise argparse.ArgumentTypeError('expected true or false')
    return value.lower()=='true'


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
        self.packets={}
        self.flags={f:True for f in FLAGS}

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
                    if (getattr(self,'flags',{}).get('policy_version',0)>=5 or str(exc)=='cache integrity failure'
                            or (getattr(self,'flags',{}).get('evidence_policy') and isinstance(exc,LookupError))):
                        raise
                    self.modes[k]='bm25:'+type(exc).__name__
                    idx=Index(data)
                self.indexes[k]=idx
            return self.indexes[k]

    def search_index(self,k,question):
        idx=self.index(k)
        try:
            return idx.search(question,3),self.modes.get(k,'hybrid' if self.vector else 'bm25')
        except Exception as exc:
            if (getattr(self,'flags',{}).get('policy_version',0)>=5 or str(exc)=='cache integrity failure'
                    or (getattr(self,'flags',{}).get('evidence_policy') and isinstance(exc,LookupError))):
                raise
            # A missing query vector does not invalidate the document index for later queries.
            data=self.target_data[k] if k in self.target_data else load(self.package/self.docs[k]['index_path'])
            return Index(data).search(question,3),'bm25:'+type(exc).__name__

    def single(self,ctx):
        cid=ctx['candidate_id']
        title=self.works[ctx['citing_work_id']]['title']
        doc=self.docs[ctx['document_id']]
        target=ctx['target_work_id']
        profile=self.profiles[target]
        path=self.root/'cases'/(ctx['context_id']+'.json')
        if getattr(self,'resume',False) and path.exists():
            prior=load(path)
            if self.flags.get('evidence_policy') and (
                    prior.get('context_ids')!=[ctx['context_id']] or prior.get('candidate_id')!=cid
                    or prior.get('document_ids')!=[ctx['document_id']]
                    or prior.get('input_sha256')!=key(ctx)):
                raise ValueError('Incompatible case checkpoint')
            if (prior['stop_reason'] in FINAL_STOPS or prior['stop_reason']=='rules') and (
                    not self.flags.get('evidence_policy') or not needs_retry(prior)):
                return prior
        meta=dict(section=ctx['location']['section'],section_kind=section_kind(ctx['location']['section']),
                  genre=genre(title),citing_title=title)
        if self.flags.get('structure'):
            meta.update(self.reading_hints.get(ctx['context_id'],{}))
        if self.flags.get('evidence_policy'):
            meta['evidence_policy']=True
        if 'formula is' in ctx['quote'].lower() and doc['media_type']=='application/pdf':
            meta['pdf']=page_evidence(self.package/doc['file_path'],ctx['location']['page_start'],'The formula is')
        if doc['media_type']=='application/pdf':
            try:
                rows=table_rows(self.package/doc['file_path'],ctx,self.works[target])
                if rows:
                    meta['table_rows']=rows
            except (ValueError, RuntimeError, IndexError, AttributeError) as error:
                meta['table_error']=type(error).__name__
        packet=self.packets.get(ctx['context_id']) if self.flags.get('paper_context') else None
        if packet and self.flags.get('paper_context')=='model':
            meta['related_occurrences']=packet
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
                found,mode=self.search_index(k,question)
                log.append(dict(level=level,id=sig,work=k,query=question,starts=[x['start'] for x in found],
                                mode=mode))
                for x in found:
                    ident=(ctx['context_id'],k,x['start'])
                    content=key([k,' '.join(x['text'].casefold().split())])
                    if ident not in self.seen[unit] and content not in self.seen[unit]:
                        self.seen[unit].update((ident,content))
                        hits.append(dict(x,source='target' if k==target else 'citing'))
            return sorted(hits,key=lambda x:x['rank'])[:5]
        def sources():
            import pymupdf
            if doc['media_type']!='application/pdf':
                return {}, ''
            loc=ctx['location']
            with pymupdf.open(self.package/doc['file_path']) as pdf:
                pages={n:pdf[n-1].get_text() for n in range(loc['page_start'],loc['page_end']+1)
                       if 1<=n<=len(pdf)}
            return pages,self.target_data[target]['text']
        def table_support(phrase):
            from module_b.table_support import lookup
            if doc['media_type']=='application/pdf':
                return lookup(self.package/doc['file_path'],ctx,profile['title'],phrase)
        focused=self.flags.get('focused_review',False)
        try:
            result=assess(ctx,profile,meta,self.s.ask,search,self.depth if self.flags['retrieval'] else 0,
                          use_llm=self.flags['use_llm'],validation=self.flags['validation'],
                          matching=self.flags['contribution_matching'],review=self.flags['review'],
                          focused=focused,sources=sources,shared_review=self.flags.get('policy_version',0)>=6,
                          check_subject=self.flags.get('policy_version',0)>=7,
                          table_support=table_support if self.flags.get('policy_version',0)>=5 else None)
        except Limit as e:
            result=dict(abstain('调查工具未完成'),stop_reason='budget')
        except LookupError:
            raise
        except ValueError as e:
            if str(e)=='cache integrity failure':
                raise
            result=dict(abstain('调查工具未完成'),stop_reason=type(e).__name__)
        except Exception as e:
            result=dict(abstain('调查工具未完成'),stop_reason=type(e).__name__)
        if focused and 'dimension_status' not in result and result.get('stop_reason'):
            result['dimension_status']=dict.fromkeys(('intent','sentiment','contribution','impact'),'technical_failure')
        result.update(candidate_id=cid,context_ids=[ctx['context_id']],paper=title,document_ids=[ctx['document_id']],
                      target_work_id=target,citing_work_id=ctx['citing_work_id'],evidence_id='E_'+key(ctx['context_id'])[:16],
                      metadata=meta,actions=log)
        if self.flags.get('evidence_policy'):
            result['input_sha256']=key(ctx)
        if packet:
            from module_c.occurrences import annotate
            annotate(result,packet,profile.get('aliases',[]))
        save(path,result)
        print(ctx['context_id'],result['stop_reason'],result['usage_labels'],result['sentiment'],flush=True)
        return result

    def judge(self,contexts):
        from module_c.occurrences import packets, pair_report
        if self.flags.get('structure'):
            from module_b.reading import hints
            self.reading_hints=hints(self.package,self.docs,self.works,contexts)
        experiment=self.flags.get('paper_context')
        self.packets=packets(contexts,lambda k: load(self.package/self.docs[k]['index_path'])) if experiment else {}
        jobs=defaultdict(list)
        for c in contexts:
            jobs[c['candidate_id']].append(c)
        def group(items):
            return [self.single(x) for x in items]
        with ThreadPoolExecutor(4) as executor:
            results=sum(executor.map(group,jobs.values()),[])
        if experiment:
            save(self.root/'paper_experiment.json',dict(mode=experiment,run_calls=self.s.run_calls,
                 model=os.getenv('DEEPSEEK_MODEL','deepseek-v4-flash'),pairs=pair_report(results)))
        save(self.root/'evidence_review_final.json',results)
        save(self.root/'b_final_verified_path.json',dict(path=portable_path(self.package,REPO)))
        return results

    def recover(self):
        from module_b.public_search import extra_versions
        extra = dict.fromkeys(('s2_doi','hal_doi','openalex_search'), extra_versions)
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
                        try:
                            index=check_pdf(self.works[x['citing_work_id']],raw)
                        except (ValueError,RuntimeError) as error:
                            save(out,dict(status='rejected',trace=[dict(error=str(error)[:90])]))
                            return 'rejected'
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
            work=self.works[x['citing_work_id']]
            t=recover_fulltext(work,self.s.fetch,
                lambda raw,source:inspect_version(work,raw,source,attachments),
                excluded=excluded,hints=hints,initial_failure=x['status'],extra_sources=extra)
            save(out,t)
            return t['status']
        with ThreadPoolExecutor(1 if self.pdf_dir else 4) as pool:
            return Counter(pool.map(retry,[x for x in records(self.package,'candidate_status')
                                           if x['status'] in ('fulltext_missing','citation_not_found','context_unresolved','parse_failed')]))

    def identities(self,results,required):
        lists=directories(self.s.fetch)
        save(self.root/'lists.json',lists)
        spec_path=self.root/'selection.json'
        spec=load(spec_path)['spec'] if spec_path.exists() else {}
        priority={e['citing_work_id'] for e in results if e['impact']=='confirmed'}
        def check(doc):
            w=self.works[doc['work_id']]
            page=first_page(doc,self.package)
            live=[]
            full_audit = spec.get('candidate_strategy') == 'influence'
            if full_audit or w['work_id'] in priority or any(a.get('author_id') in required or byline(a['name'],page) for a in w['authors']):
                live=audit(w,doc,page,lists,self.s.fetch,required,
                           count=None if full_audit or w['work_id'] in priority else 3)
            if full_audit:
                from discovery.honor_check import check_catalog, date_bylines, merge_checks
                local=check_catalog(w,doc,page,spec['as_of'])
                return merge_checks(date_bylines(live,spec['as_of']),local)
            return live
        with ThreadPoolExecutor(3) as pool:
            people=sum(pool.map(check,self.docs.values()),[])
        people=list({(p['work'],p['id'] or p['name']):p for p in sorted(people,key=lambda p:p['status']=='verified')}.values())
        if spec.get('candidate_strategy')=='influence':
            from discovery.honor_check import person_key
            for person in people:
                person['identity_key']=person_key(person)
        save(self.root/'people.json',people)
        return people


def snapshot(package, root):
    # Resume from the same B outputs only, including the same set of active occurrences.
    inputs={'package':package/'manifest.json', 'handoff':package/'assets/a_handoff.json',
            'active':root/'resume_active.json', 'documents':package/'raw/documents.jsonl',
            'contexts':package/'raw/contexts.jsonl', 'status':package/'raw/candidate_status.jsonl'}
    return {k:digest(path.read_bytes()) for k,path in inputs.items()}


def save_checkpoint(package, root, contexts, evidence_policy):
    save(root/'resume_active.json',[dict(context_ids=[c['context_id']]) for c in contexts])
    if evidence_policy:
        save(root/'verified_input.json',snapshot(package,root))
    # Write the pointer last. Its existence signals a complete checkpoint.
    save(root/'b_final_verified_path.json',dict(path=portable_path(package,REPO)))


def repair_destination(root):
    # Incomplete page packages remain available for diagnosis; never write over them.
    for i in range(1,101):
        dst = root/("page_verified" if i == 1 else f"page_verified-{i}")
        if not dst.exists():
            return dst
    raise ValueError('Too many interrupted page repairs')


def restore_page_checkpoint(package, root):
    # An older run may have finished B but stopped before its first model response.
    from module_b.validation import validate
    from module_b.reading import unique_occurrences
    fixed = root/'page_verified'
    if not (fixed/'manifest.json').is_file() or not (fixed/'verification/page_links.json').is_file():
        augmented = root/'augmented_b'
        if not (augmented/'manifest.json').is_file():
            return False
        # Repair of an already validated supplement must not re-download its documents.
        errors = validate(package/'assets/a_handoff.json',augmented)
        if errors:
            raise ValueError('Cannot resume invalid supplemented documents: '+errors[0])
        from module_b.page_links import repair
        fixed = repair_destination(root)
        repair(augmented,fixed)
    errors = validate(package/'assets/a_handoff.json', fixed)
    if errors:
        raise ValueError('Cannot resume from an invalid page package: ' + errors[0])
    docs = {d['document_id']:d for d in records(fixed,'documents')}
    contexts, duplicates = unique_occurrences(fixed, docs, select(fixed))
    aliases = root/'duplicate_occurrences.json'
    if aliases.exists() and load(aliases) != duplicates:
        raise ValueError('Duplicate occurrence records changed')
    save(aliases, duplicates)
    save_checkpoint(fixed, root, contexts, True)
    return True


def app_key(args):
    return [os.getenv('DEEPSEEK_MODEL','deepseek-v4-flash'),os.getenv('EMBEDDING_MODEL','BAAI/bge-m3'),
            load(args.public_sources) if args.public_sources else {},bool(args.pdf_dir)]


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('package',type=Path)
    ap.add_argument('root',type=Path)
    ap.add_argument('--cache',type=Path)
    ap.add_argument('--spec',type=Path)
    ap.add_argument('--scholar')
    ap.add_argument('--institution')
    ap.add_argument('--resume',action='store_true')
    ap.add_argument('--discovery-cache',type=Path)
    ap.add_argument('--fresh-discovery',action='store_true',help='Skip recent public metadata from other investigations')
    ap.add_argument('--b-config',type=Path,default=REPO/'B/configs/recovery.json')
    ap.add_argument('--corroboration',type=Path,help='Supplemental reviewed identity sources, saved separately')
    ap.add_argument('--public-sources',type=Path,help='Reviewed public URLs, keyed by the citing work ID')
    ap.add_argument('--pdf-dir',type=Path,help='Authorized PDF files named by candidate ID, local use only')
    ap.add_argument('--paper-context',choices=['local','model'],help='Experiment on related occurrences, judge only')
    ap.add_argument('--evidence-policy',action='store_true',
                    help='Apply B structure and C attribution, including other citations and a single disputed review.')
    ap.add_argument('--policy-version',type=int,choices=(4,5,6,7),
                    help='4 replays older evidence reviews. 5 checks table citations. 6 checks shared sources. 7 checks evaluation subjects and adoption together.')
    ap.add_argument('--requested',type=Path,help='JSON array of author identifiers')
    ap.add_argument('--active',type=Path)
    ap.add_argument('--mode',choices=['online','hybrid','offline'],default='offline')
    ap.add_argument('--enable',nargs='*',choices=['web','model','vector','identity'],default=[])
    ap.add_argument('--repair-pages',action='store_true')
    ap.add_argument('--stage',choices=['all','judge','recover','identity','report'],default='all')
    ap.add_argument('--bm25',action='store_true')
    ap.add_argument('--focused-review',action='store_true',help='Check attribution and review only unresolved claims')
    ap.add_argument('--depth',type=int,choices=range(11),default=10)
    ap.add_argument('--limits',type=Path)
    for flag in FLAGS:
        ap.add_argument('--'+flag.replace('_','-'),type=boolean,default=True)
    args=ap.parse_args()
    public_sources=load(args.public_sources) if args.public_sources else {}
    if (not isinstance(public_sources,dict) or
            any(not isinstance(urls,list) or
                not all(isinstance(url,str) and url.startswith('https://') for url in urls)
                for urls in public_sources.values())):
        ap.error('Invalid public source list')
    flags={f:getattr(args,f) for f in FLAGS}
    if args.evidence_policy:
        if args.policy_version is None and args.resume and (args.root/'settings.json').is_file():
            args.policy_version=load(args.root/'settings.json')['flags'].get('policy_version')
        if args.paper_context or not all(flags[k] for k in ('use_llm','validation','contribution_matching','review')):
            ap.error('--evidence-policy requires model, validation, profiles, review and no experimental context mode')
        flags.update(evidence_policy=True,structure=True,paper_context='model',policy_version=args.policy_version or 7)
        args.focused_review=True
    if args.focused_review:
        if not all(flags[k] for k in ('use_llm','validation','contribution_matching')):
            ap.error('--focused-review requires model, validation and profiles')
        flags['focused_review']=True
    if args.bm25 or not flags['retrieval']:
        flags['embedding']=False
    args.bm25=not flags['embedding']
    channels={'online':['web','model','vector','identity'],'offline':[],'hybrid':args.enable}[args.mode]
    if args.paper_context:
        if args.stage!='judge' or not flags['use_llm'] or not flags['validation']:
            ap.error('--paper-context requires --stage judge, model and validation')
        flags['paper_context']=args.paper_context
    root=args.root
    if args.pdf_dir and (channels or args.cache or root.resolve().is_relative_to(REPO)):
        ap.error('Use a separate offline root outside the repository without a shared cache')
    if args.pdf_dir:
        from library import local_review,checklist
        local_review(args.package,args.pdf_dir,root)
        checklist(args.package,root)
        return
    if args.requested:
        save(root/'requested.json',load(args.requested))
    if args.scholar or args.institution:
        args.spec=args.spec or REPO/'A/runs/lin_zhouhan_final/input.json'
        spec=load(args.spec)
        if args.scholar not in (spec['scholar_name'],spec['english_name']) or args.institution!=spec['institution']:
            ap.error('Provide a matching scholar spec including homepage and anchor titles')
    if args.spec and args.stage in ('recover','all','judge'):
        from entry import bind
        if args.resume and (root/'selection.json').exists():
            if load(root/'selection.json')['spec']!=load(args.spec):
                ap.error('Cannot change discovery input on resume')
        else:
            bind(args)
    if args.stage in ('identity','report') and (root/'b_final_verified_path.json').exists():
        args.package=REPO/load(root/'b_final_verified_path.json')['path']
    if args.stage in ('judge','all'):
        signature=key([digest((args.package/'manifest.json').read_bytes()),flags,args.depth,
                       load(args.active) if args.active else None,args.repair_pages,app_key(args)])
        if (root/'settings.json').exists() and (not args.resume or load(root/'settings.json')['id']!=signature):
            ap.error('Choose a fresh root or resume the same experiment')
        save(root/'settings.json',dict(id=signature,flags=flags,depth=args.depth))
    limits=dict(model=320,vector=450,identity=240,tokens=4000000) if args.evidence_policy else {}
    if args.limits:
        limits.update(load(args.limits))
    s=Services(args.cache or root/'cache',channels,limits)
    app=Investigation(args.package,root,s,not args.bm25,args.depth)
    if args.public_sources:
        app.hints={wid:urls for wid,urls in public_sources.items() if wid in app.works}
        save(root/'public_sources.json',public_sources)
    if (args.resume and args.stage=='all' and args.evidence_policy and args.repair_pages
            and args.active is None and not (root/'b_final_verified_path.json').exists()):
        restore_page_checkpoint(args.package, root)
    if args.resume and args.stage=='all' and (root/'b_final_verified_path.json').exists():
        args.package=REPO/load(root/'b_final_verified_path.json')['path']
        verified=root/'verified_input.json'
        if flags.get('evidence_policy') and verified.exists() and load(verified)!=snapshot(args.package,root):
            ap.error('Verified input changed since the previous run')
        app=Investigation(args.package,root,s,not args.bm25,args.depth)
        args.active=root/'resume_active.json'
    if args.stage in ('recover','all') and not (args.resume and (root/'b_final_verified_path.json').exists()):
        print(app.recover())
        if args.stage=='recover':
            return
    if args.stage in ('judge','all'):
        contexts=select(args.package,args.active)
        if args.stage=='all' and not (args.resume and (root/'b_final_verified_path.json').exists()):
            from module_b.supplement import promote
            package,extra=promote(args.package,root,s.root)
            contexts.extend(extra)
            if args.repair_pages:
                from module_b.page_links import repair
                fixed=repair_destination(root)
                changes=repair(package,fixed)
                obsolete={i for change in changes for i in change['old']}
                new={i for change in changes for i in change['new']}
                contexts=[c for c in contexts if c['context_id'] not in obsolete]
                contexts.extend(c for c in records(fixed,'contexts') if c['context_id'] in new)
                package=fixed
            if package!=args.package:
                app=Investigation(package,root,s,not args.bm25,args.depth)
        if args.evidence_policy:
            from module_b.reading import unique_occurrences
            contexts,duplicates=unique_occurrences(app.package,app.docs,contexts)
            if duplicates or not (root/'duplicate_occurrences.json').exists():
                save(root/'duplicate_occurrences.json',duplicates)
        app.flags=flags
        app.resume=args.resume
        if args.paper_context or not all(flags[k] for k in ('validation','use_llm','contribution_matching','review')):
            save(root/'experimental.json',flags)
        # A completed page repair is a durable boundary even if profile extraction fails.
        save_checkpoint(app.package, root, contexts, args.evidence_policy)
        if flags['use_llm'] and flags['contribution_matching']:
            app.init()
        else:
            app.profiles={w['work_id']:dict(w,items=[]) for w in app.a['representatives']}
            if flags['retrieval'] and flags['use_llm']:
                for t in app.a['representatives']:
                    _,raw=s.fetch('https://arxiv.org/pdf/'+t['external_ids']['arxiv'])
                    app.target_data[t['work_id']]=pdf_index(raw)
        if args.spec and flags['use_llm'] and flags['contribution_matching']:
            from entry import independent_pool
            save(root/'independent_pool.json',independent_pool(root/'discovery/raw',app.profiles))
        rows=app.judge(contexts)
        if flags.get('evidence_policy'):
            require_completed_cases(root,rows)
        if args.stage=='judge':
            return
    else:
        rows=load(root/'evidence_review_final.json')
        settings=load(root/'settings.json') if (root/'settings.json').is_file() else {}
        if settings.get('flags',{}).get('evidence_policy'):
            require_completed_cases(root,rows)
            if args.stage=='identity' and (settings['flags']!=flags or settings['depth']!=args.depth):
                ap.error('Identity stage requires the same review options and depth as the judgment stage')
    if not all(flags[k] for k in ('validation','use_llm','contribution_matching','review')) and args.stage=='all':
        save(root/'experimental.json',flags)
        return
    if (root/'experimental.json').exists():
        ap.error('Experimental findings cannot be published')
    if args.stage in ('identity','all'):
        app.identities(rows,load(root/'requested.json') if (root/'requested.json').exists() else [])
    if args.corroboration:
        from module_c.corroborate import corroborate
        additions=corroborate(load(args.corroboration),load(root/'people.json'),app)
        save(root/'supplemental_identities.json',additions)
    if args.stage!='report':
        save(root/'execution.json',dict(flags=flags,run_calls=s.run_calls,mode=args.mode,channels=channels,limits=s.limits,depth=args.depth,
             vector=not args.bm25,cache=portable_path(s.root,root),package_hash=digest((app.package/'manifest.json').read_bytes())))
    if args.stage=='report' and (root/'execution.json').exists():
        app.execution_calls=load(root/'execution.json').get('run_calls',s.run_calls)
    from report import export
    export(app,rows)


if __name__=='__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        from errors import abort
        abort(exc, stage='investigate')
