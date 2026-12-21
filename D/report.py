"""Claims are counted once per pair. Quotes keep original coordinates."""
from collections import Counter,defaultdict
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from services import save,load,digest
from paths import local_link
from module_b.core import records
from dashboard_map import evidence_statement, publication, review_steps, identity_detail

LABELS={'background':'背景介绍','result_comparison':'结果对比','method_adoption':'方法采用',
        'method_extension':'方法扩展','resource_reuse':'资源复用','other':'其他'}
MOODS={'positive':'正面','neutral':'中性','negative':'负面','mixed':'混合','unknown':'未知'}


def read_version(document, package):
    """Identify the exact PDF read, without inventing an edition for unversioned sources."""
    from module_c.scholar import first_page
    url = document.get('source_url') or ''
    target = re.fullmatch(r'https://(?:www\.)?arxiv\.org/pdf/(\d{4}\.\d{4,5})(v\d+)?(?:\.pdf)?', url, re.I)
    if target:
        identifier, requested = target.groups()
        versions = set(re.findall(r'\barXiv:\s*' + re.escape(identifier) + r'(v\d+)\b',
                                  first_page(document, package), re.I))
        if len(versions) == 1:
            version = versions.pop().lower()
            if requested and requested.lower() != version:
                raise ValueError('Downloaded version conflicts with arXiv URL')
            return 'arXiv ' + identifier + version, 'https://arxiv.org/pdf/' + identifier + version
        if requested:
            return 'arXiv ' + identifier + requested, url
    kind = {'application/pdf':'PDF','application/xml':'XML','text/html':'HTML'}.get(document.get('media_type'), '正文')
    day = (document.get('retrieved_at') or '')[:10]
    label = ' · '.join(filter(None, (urlsplit(url).hostname, kind, day, document['sha256'][:12])))
    return label, url


def coverage_text(coverage):
    """Keep the candidate states exhaustive even when a parsed citation is ambiguous."""
    count=lambda *names: sum(coverage.get(name,0) for name in names)
    return (f'已定位正文引用 {count("context_ready")} 篇，'
            f'正文待定位 {count("citation_not_found","context_unresolved")} 篇，'
            f'全文待取得 {count("fulltext_missing")} 篇，解析失败 {count("parse_failed")} 篇，'
            f'未尝试 {count("not_attempted")} 篇。')


def result_profile(items):
    """Aggregate per paper pair. The categories overlap and are never summed."""
    counts=Counter()
    for group in items:
        labels=set().union(*(set(x['usage_labels']) for x in group))
        for key in ('method_adoption','method_extension','resource_reuse'):
            if key in labels:
                counts[key]+=1
        if any(x['sentiment'] in ('positive','mixed') for x in group):
            counts['praise']+=1
    return counts


def export(app,rows):
    root=app.root
    people=load(root/'people.json') if (root/'people.json').exists() else []
    extras=load(root/'supplemental_identities.json') if (root/'supplemental_identities.json').exists() else []
    verified=[p for p in people if p['status']=='verified']
    asked=load(root/'requested.json') if (root/'requested.json').exists() else []
    status=records(app.package,'candidate_status')
    contexts={c['context_id']:c for c in records(app.package,'contexts')}
    proofs=defaultdict(list)
    claims=[]
    versions={}
    checked=defaultdict(list)
    for person in people:
        checked[person['work']].append(person)
    for row in rows:
        ctx=contexts[row['context_ids'][0]]
        doc=app.docs[ctx['document_id']]
        body=(app.package/doc['canonical_text_path']).read_text(encoding='utf8')
        if digest((app.package/doc['file_path']).read_bytes())!=doc['sha256']:
            raise ValueError('document hash mismatch')
        for ref in (row.get('target_evidence'),row.get('resource_evidence')):
            if not ref:
                continue
            import pymupdf
            profile=load(root/(app.works[row['target_work_id']]['external_ids']['arxiv']+'.json'))
            from services import key
            raw=(app.s.root/'web'/key(profile['source'])).read_bytes()
            if digest(raw)!=profile['sha256']:
                raise ValueError('target PDF mismatch')
            with pymupdf.open(stream=raw,filetype='pdf') as pdf:
                full=''.join(p.get_text()+'\n' for p in pdf)
                if full[ref['start']:ref['end']]!=ref['quote']:
                    raise ValueError('target quote mismatch')
        if ctx['quote']!=body[ctx['span_start']:ctx['span_end']]:
            raise ValueError('context mismatch '+ctx['context_id'])
        for q in row['source_quotes']:
            if ctx['quote'][q['quote_start_in_context']:q['quote_end_in_context']]!=q['quote']:
                raise ValueError('quote mismatch')
        if row['impact']=='confirmed':
            if not row['source_quotes'] or ctx['citation_link_status']!='verified':
                raise ValueError('missing support')
            proofs[row['target_work_id'],row['citing_work_id']].append(row)
        if ctx['document_id'] not in versions:
            versions[ctx['document_id']]=read_version(doc,app.package)
        version,version_url=versions[ctx['document_id']]
        signatures=checked[row['citing_work_id']]
        claims.append(dict(evidence_id=row['evidence_id'],paper=row['paper'],target=row['target_work_id'],
                           citing=row['citing_work_id'],location=ctx['location'],source=doc['source_url'],
                           candidate_id=row['candidate_id'],context_id=ctx['context_id'],document_id=ctx['document_id'],
                           version=version, version_url=version_url, version_label=doc.get('version_label'),
                           retrieved_at=doc.get('retrieved_at'),rationale=row['rationale'],
                           identity_checks=Counter(p['status'] for p in signatures),
                           verified_byline=[dict(name=p['name'],author_id=p.get('id'),title=p['evidence'].get('title'),
                                award_year=p['evidence'].get('year'),timing=p.get('timing'),source=identity_detail(p)[1],
                                document_id=p['document']) for p in signatures if p['status']=='verified'],
                           sha256=doc['sha256'],labels=row['usage_labels'],sentiment=row['sentiment'],
                           impact=row['impact'],quotes=row['source_quotes'],target_evidence=row.get('target_evidence'),
                           section=row.get('metadata',{}).get('section'),section_kind=row.get('metadata',{}).get('section_kind'),
                           formula_check=row.get('formula_check'),evidence_phrases=row.get('evidence_phrases'),
                           target_contribution=row.get('target_contribution'),
                           extent=row.get('extent'),resource_evidence=row.get('resource_evidence'),
                           stop=row['stop_reason'],limitations=row['limitations'],scope=row['attribution']['scope'],
                           table_rows=row.get('metadata',{}).get('table_rows',[])))
    save(root/'claims.json',claims)
    summary=dict(candidates=len(status),coverage=Counter(x['status'] for x in status),contexts=len(rows),
        intent=sum(bool(x['usage_labels']) for x in rows),sentiment=Counter(x['sentiment'] for x in rows),
        uses=Counter(v for x in rows for v in x['usage_labels']),impact=Counter(x['impact'] for x in rows),
        independent_pairs=len(proofs),supported=sum(x['support_status']=='supported' for x in rows),
        stop=Counter(x['stop_reason'] for x in rows),tool_calls=sum(len(x['actions']) for x in rows),
        people_checked=len(people),original_requests=len(asked),processed=len(set(asked)&{p['id'] for p in people}),
        identity=Counter(x['status'] for x in people),verified_on_confirmed=len({p['work'] for p in verified if any(p['work']==w for t,w in proofs)}),
        supplemental_records=sum(x['status']=='corroborated' for x in extras),
        cumulative_calls=app.s.used,run_calls=getattr(app,'execution_calls',app.s.run_calls),accuracy=None)
    valid=[r for r in rows if r['stop_reason']!='link_conflict']
    duplicates=load(root/'duplicate_occurrences.json') if (root/'duplicate_occurrences.json').exists() else {}
    summary.update(raw_contexts=len(rows)+len(duplicates),duplicate_contexts=len(duplicates))
    summary.update(valid=len(valid),isolated=len(rows)-len(valid),
                   unique_authors=len({p.get('identity_key') or p.get('id') or (p['work'],p['name']) for p in people}),
                   parsed_works=len({d['work_id'] for d in app.docs.values() if d.get('parse_status')=='parsed'}),
                   section_covered=sum(r.get('metadata',{}).get('section_kind','unknown')!='unknown' for r in valid),
                   genre_covered=sum(r.get('metadata',{}).get('genre','unknown')!='unknown' for r in valid),
                   valid_impact=Counter(r['impact'] for r in valid),valid_sentiment=Counter(r['sentiment'] for r in valid))
    from discovery.honor_check import person_key
    cited={r['citing_work_id'] for r in valid if r['source_quotes']}
    identities=[p for p in verified if p['work'] in cited]
    def distinct(entries):
        # Collapse multiple bibliographic IDs for the same verified name and award.
        return len({p.get('identity_key') or person_key(p) for p in entries})
    summary.update(verified_citing_authors=distinct(identities),
                   verified_citing_works=len({p['work'] for p in identities}),
                   awarded_before_publication=distinct(p for p in identities if p.get('timing')=='before_publication'),
                   verified_authors_on_confirmed=distinct(p for p in identities if any(w==p['work'] for t,w in proofs)))
    confirmed_identities=[p for p in identities if any(w==p['work'] for t,w in proofs)]
    summary.update(awarded_before_on_confirmed=distinct(p for p in confirmed_identities if p.get('timing')=='before_publication'),
                   papers_awarded_before_on_confirmed=len({p['work'] for p in confirmed_identities if p.get('timing')=='before_publication'}))
    summary.update(checked_citing_works=len(checked), unidentified_byline_rows=sum(not p.get('id') for p in people))
    summary['by_target']={}
    for target in app.a['representatives']:
        tid=target['work_id']
        group=[x for x in status if x['target_work_id']==tid]
        found=[r for r in valid if r['target_work_id']==tid and r['source_quotes']]
        confirmed={w for t,w in proofs if t==tid}
        people_here=[p for p in identities if p['work'] in {r['citing_work_id'] for r in found}]
        summary['by_target'][tid]=dict(
            candidates=len(group), located=len({r['citing_work_id'] for r in found}),
            missing=sum(x['status']=='fulltext_missing' for x in group),
            confirmed_pairs=len(confirmed),verified_authors=distinct(people_here),
            influence_by_pair=result_profile(items for (t,w),items in proofs.items() if t==tid),
            authors_on_confirmed=distinct(p for p in people_here if p['work'] in confirmed),
            sentiment=Counter(r['sentiment'] for r in found),
            uses=Counter(label for r in found for label in r['usage_labels']))
    save(root/'summary.json',summary)
    print(summary)
    out=['''<!doctype html><html lang="zh"><meta charset="utf-8"><title>学者引用调研</title>
<style>body{font:16px/1.75 system-ui;background:#f5f6f8;color:#1c3147;margin:auto;max-width:980px;padding:4vw}
article,section{background:white;padding:22px 28px;border-radius:14px;margin:18px 0}h1{font-size:36px}h2{margin-top:42px}
blockquote{border-left:3px solid teal;padding-left:16px;font:17px/1.6 Georgia}small,a{color:#146767}summary{cursor:pointer}
@media print{article{break-inside:avoid}}</style><small>CS1602　/　引用语境核查</small>''']
    authors=app.a['authors']
    name=authors[0].get('name','') if isinstance(authors,list) and authors else ''
    selection=load(root/'selection.json') if (root/'selection.json').exists() else {}
    name=selection.get('spec',{}).get('scholar_name') or name
    out.append(f'<h1>{escape(name)} · 学术影响力调研</h1><section>调查了 {len(status)} 条候选引用关系，'
               f'核查 {len(rows)} 段语境，发现 {len(proofs)} 组具有正向影响证据的论文对。'
               '统计单位为代表作与引用论文组成的论文对。</section>')
    cards=[]
    for claim,row in zip(claims,rows):
        if row['stop_reason']=='link_conflict':
            continue
        doc=app.docs[row['document_ids'][0]]
        local=local_link(app.package/doc['file_path'],root)
        page=claim['location'].get('page_start')
        if page:
            local+='#page='+str(page)
        cards.append({
            **{key: claim[key] for key in ("target", "citing", "paper", "labels", "sentiment", "impact")},
            "location": {"page_start": page},
            "quotes": [{"quote": evidence["quote"]} for evidence in claim["quotes"]],
            "local": local,
            "reason": evidence_statement(row["rationale"]),
            "steps": [step["action"] for step in review_steps(row, claim)],
        })
    graph_authors=[dict(id=p.get('identity_key') or p['id'],name=p['name'],work=p['work'],
                        detail=identity_detail(p)[0]) for p in identities]
    for record in extras:
        if record['status']=='corroborated':
            e=record['entry']
            graph_authors.append(dict(id=e['author_id'],name=e['name_local'],work=e['work'],
                                  detail=f"辅助核验 · {e['title']} · {e['year']} 年获评，论文发表于 {record['paper_year']} 年"))
    payload=dict(name=name,rows=cards,authors=graph_authors,labels=LABELS,moods=MOODS,
                 works={t['work_id']:t['title'].split(':')[0][:24] for t in app.a['representatives']},
                 coverage={'候选关系':len(status),'正文已定位':summary['coverage']['context_ready'],
                           '有效引用关系':len({(r['target'],r['citing']) for r in cards}),'正向影响关系':len(proofs)})
    out.append(Path(__file__).with_name('network.html').read_text(encoding='utf8').replace('__DATA__',json.dumps(payload,ensure_ascii=False).replace('<',r'\u003c')))
    out.append(f'<p>原始定位 {summary["raw_contexts"]} 段，合并 {len(duplicates)} 处重复，隔离 {len(rows)-len(valid)} 段归属冲突，以下有效语境 {len(valid)} 段。</p>')
    out.append('<section><b>证据分布 · 每格按语境计</b>')
    for state,label in [('confirmed','正向影响'),('not_observed','本段未体现'),('unknown','证据不足')]:
        n=summary['valid_impact'][state]
        out.append(f'<p>{label} <progress value="{n}" max="{len(valid) or 1}"></progress> {n}</p>')
    out.append(f'<p>核查 {len(people)} 条署名记录，已核实的引用中有 {summary["verified_citing_works"]} 篇由 '
               f'{summary["verified_citing_authors"]} 位获评学者参与。其中 {summary["awarded_before_publication"]} 位在发文前已获评。</p>'
               f'<p>正向影响中有 {summary["verified_on_confirmed"]} 篇由 {summary["verified_authors_on_confirmed"]} 位获评学者参与，'
               f'其中 {summary["awarded_before_on_confirmed"]} 位在论文发表前已获评。'
               '共同署名说明参与研究，评价以论文原文及其对象为准。</p></section>')
    if identities:
        out.append('<details><summary>核实署名与获评年份</summary>')
        for p in identities:
            detail,source=identity_detail(p)
            title=app.works[p['work']]['title']
            url=('<a href="'+escape(source)+'">核对来源</a>') if source else ''
            out.append('<p><b>'+escape(p['name'])+'</b> · '+escape(detail)+' · '+url+'<br>'+escape(title)+'</p>')
        out.append('</details>')
    if selection:
        spec=selection['spec']
        counts=selection['counts']
        origin=selection.get('origin') or {}
        if origin.get('provider'):
            provider={'openalex':'OpenAlex','s2':'Semantic Scholar'}.get(origin['provider'],'公开学术数据库')
            mode={'online':'在线检索','offline_replay':'离线重算','recent_public_metadata':'复用 24 小时内的公开文献数据'}
            out.append(f'<p>{provider} · {mode.get(origin.get("mode"),"文献检索")} · 数据采集于 {escape(origin.get("fetched_at",""))}</p>')
        out.append(f"<p>{escape(spec['scholar_name'])} · 截至 {escape(spec['as_of'])}，从 {counts['publication_pool']} 篇发表记录中选出代表作，"
                   f"扫描 {counts['scanned_citation_edges']} 条引用关系。候选按发表时间筛选，合并重复记录并排除自引。</p>")
    if selection.get('spec',{}).get('candidate_strategy')=='influence':
        lanes = counts.get('strategy',{}).get('strata',{})
        lane_labels={'fellow_name_and_institution':'姓名与机构相符','fellow_name_lead':'同名线索',
                     'high_citation_in_retrieved_pool':'高被引','recent_public_candidate':'近期',
                     'related_public_candidate':'主题与可得性'}
        detail='、'.join(f'{lane_labels[k]} {lanes[k]} 条' for k in lane_labels if lanes.get(k))
        out.append(f'<p>每篇代表作最多扫描 {int(spec["max_citing_scan"])} 条，按学会名单线索优先、兼顾高被引与近期工作的顺序，'
                   f'各取 {int(spec["candidates_per_work"])} 条。{escape(detail)}。下列统计限于所选样本。</p>')
    rules={'highest_cited_in_corroborated_scope':'在主页交叉确认的作品中被引最高',
           'highest_cited_recent_distinct_topic':'近期不同研究主题中被引最高'}
    for t in app.a['representatives']:
        out.append('<h2>'+escape(t['title'])+'</h2>')
        group=[x for x in app.a['candidates'] if x['target_work_id']==t['work_id']]
        for choice in selection.get('decisions',[]):
            if choice['work_id']==t['work_id']:
                out.append('<p>入选理由 · '+escape(rules.get(choice['rule'],choice['rule']))+'</p>')
        stats=summary['by_target'][t['work_id']]
        categories=stats['influence_by_pair']
        source_id=t.get('source_id')
        if source_id and t.get('source')=='openalex':
            pages=selection.get('counts',{}).get('citation_pages',[])
            page=next((p for p in pages if 'cites:'+source_id+'&' in p.get('url','')+'&'),None)
            if page and isinstance(page.get('reported_total'),int) and isinstance(t.get('citation_count'),int):
                out.append(f'<p>OpenAlex 作品记录显示被引 {t["citation_count"]} 次。引用列表返回 {page["reported_total"]} 条可检索记录，'
                           f'本次读取前 {int(page["retrieved_rows"])} 条。两项来自不同接口，均按采集时记录。</p>')
        out.append(f'<section>候选 {len(group)} 条，核到有效原文 {stats["located"]} 篇，正向影响 {stats["confirmed_pairs"]} 组。'
                   f'核实获评署名 {stats["verified_authors"]} 人，其中 {stats["authors_on_confirmed"]} 人参与了有正向证据的研究。'
                   f'<p>其中 {categories["praise"]} 对有明确肯定或褒贬并存，{categories["method_adoption"]} 对涉及方法或组件采用，'
                   f'{categories["method_extension"]} 对涉及方法扩展，{categories["resource_reuse"]} 对涉及资源复用。'
                   '同一论文对可有多类证据。</p></section>')
        for (target,work),items in proofs.items():
            if t['work_id']!=target:
                continue
            out.append('<article><h3>'+escape(items[0]['paper'])+'</h3>')
            for p in verified:
                if p['work']==work:
                    detail,source=identity_detail(p)
                    citation=('<a href="'+escape(source)+'">身份来源</a>') if source else ''
                    out.append('<p>共同作者 · '+escape(p['name'])+' · '+escape(detail)+' '+citation+'</p>')
            for record in extras:
                entry=record['entry']
                if record['status']!='corroborated' or entry['work']!=work:
                    continue
                if not all(entry[k].startswith('https://') for k in ['profile','announcement']):
                    continue
                label='来源补录，公告摘录经外部检索' if record['source_mode']=='reviewed_excerpt' else '来源补录，已在公告正文匹配'
                out.append('<section><b>'+label+'</b><p>'+escape(str(record['paper_year'])+'年论文共同作者'+entry['name_local']+'于'+str(entry['year'])+'年当选'+entry['title']+'。')+'</p>'
                           +'<a href="'+escape(entry['profile'])+'">机构主页</a> · <a href="'+escape(entry['announcement'])+'">学会公告</a></section>')
            for x in items:
                ctx=contexts[x['context_ids'][0]]
                loc=ctx['location']
                version,url=versions[ctx['document_id']]
                if not url.startswith(('https://','http://')):
                    url='#'
                document=app.docs[ctx['document_id']]
                local=local_link(app.package/document['file_path'],root)
                local+=('#page='+str(loc['page_start'])) if loc.get('page_start') else ''
                label='、'.join(LABELS[v] for v in x['usage_labels'])
                scope='并列引用' if x['attribution']['scope']=='shared_group' else '单篇'
                code=escape(x['evidence_id'])
                out.append(f'<b><a href="#{code}">{code}</a> · {label} · {MOODS[x["sentiment"]]} · {scope}</b>'
                           f'<p>{escape(evidence_statement(x["rationale"]))}</p>')
                if x.get('limitations'):
                    out.append('<small>'+escape(x['limitations'])+'</small>')
                out.append('<p>'+escape(version)+'</p>')
                where=f'第 {loc["page_start"]} 页' if loc.get('page_start') else str(loc.get('paragraph_id') or '')
                out.append(f'<a href="{local}"> · 本地原页 ↗</a>')
                out.append('<blockquote>'+escape(x['source_quotes'][0]['quote'])+'</blockquote>')
                if x.get('target_evidence'):
                    ref=x['target_evidence']
                    out.append(f'<details><summary>代表作对照 · 第{ref["page"]}页</summary>{escape(ref["quote"])}</details>')
                out.append(f'<a href="{escape(url)}">论文来源 ↗</a> · '
                           +escape(str(x['metadata'].get('section') or loc.get('section') or loc['paragraph_id']))+' '+escape(where))
            out.append('</article>')
    out.append('<h2>补查案例</h2>')
    for x in rows:
        if not x.get('actions'):
            continue
        out.append('<article><b>'+escape(x['paper'])+'</b> · '+escape(x['evidence_id']))
        questions=list(dict.fromkeys(step['query'] for step in x['actions'] if step.get('query')))
        for question in questions:
            out.append('<p>回查问题 · '+escape(question)+'</p>')
        out.append('<p>'+escape(evidence_statement(x['rationale']))+'</p>')
        for step in review_steps(x, {"stop": x.get("stop_reason")}):
            out.append("<p>" + escape(step["action"]) + "</p>")
        out.append("</article>")
    out.append('<h2>证据索引</h2><input aria-label="筛选证据" placeholder="输入论文名或引用用途" oninput="for(const el of document.querySelectorAll(\'.proof\'))el.hidden=!el.textContent.toLowerCase().includes(this.value.toLowerCase())">')
    for x in rows:
        uses='、'.join(LABELS[v] for v in x['usage_labels']) or '待定'
        loc=contexts[x['context_ids'][0]]['location']
        where=f'第 {loc["page_start"]} 页' if loc.get('page_start') else str(loc.get('paragraph_id') or '')
        code=escape(x['evidence_id'])
        out.append(f'<details class="proof" id="{code}"><summary>{code} · {escape(x["paper"])} · {uses} · '
                   f'{MOODS[x["sentiment"]]} · {escape(where)}</summary><p>'+escape(evidence_statement(x['rationale']))+'</p>')
        version,source=versions[contexts[x['context_ids'][0]]['document_id']]
        if source.startswith(('https://','http://')):
            out.append('<a href="'+escape(source)+'">'+escape(version)+'</a>')
        signers=checked[x['citing_work_id']]
        names=[p['name'] for p in signers if p['status']=='verified']
        note='参与署名 · '+'、'.join(names) if names else ('所查来源未核实头衔' if signers else '未单独核验署名')
        out.append('<p>'+escape(note)+'</p>')
        for q in x['source_quotes']:
            out.append('<blockquote>'+escape(q['quote'])+'</blockquote>')
        for table in x.get('metadata',{}).get('table_rows',[]):
            out.append('<b>'+escape(table['approach'])+'</b><p>'+' · '.join(escape(k+' '+v) for k,v in table['metrics'].items())+'</p>')
        out.append('</details>')
    out.append('<h2>调查覆盖</h2><section>')
    out.append('<p>'+coverage_text(summary['coverage'])+'</p>')
    for item in status:
        if item['status']=='context_ready':
            continue
        filename=root/'recovery'/(item['candidate_id']+'.json')
        result=load(filename) if filename.is_file() else {}
        title=escape(app.works[item['citing_work_id']]['title'])
        state='全文待取得' if item['status']=='fulltext_missing' else '正文引用待定位'
        stops={'sources_exhausted':'已检查全部可用来源','step_limit':'达到检索步数上限',
               'document_limit':'达到文档次数上限','time_limit':'达到单篇时间上限','global_budget':'达到全局上限'}
        stop=stops.get(result.get('stop_reason'),'未取得充分证据')
        out.append(f'<p>{title} · {state} · {stop}，用途未知。</p>')
    for label,n in summary['valid_impact'].items():
        out.append(f'<p>{dict(confirmed="正向影响",not_observed="本段未体现",unknown="证据不足")[label]} · {n} 段</p>')
    out.append('<a href="claims.json">证据数据</a> · <a href="people.json">身份核查</a> · <a href="summary.json">覆盖数据</a></section>')
    references = {}
    for work in app.a.get("representatives", []):
        references[work["work_id"]] = publication(work["work_id"], work["title"], work)
    citing = {work["work_id"]: work for work in app.a.get("citing_works", [])}
    for card in cards:
        work_id = card["citing"]
        if work_id not in references:
            references[work_id] = publication(work_id, card["paper"], citing.get(work_id))
    out.append("<h2>文献来源</h2><ol>")
    for entry in references.values():
        authors = entry["authors"]
        authors = authors[0] + " 等" if len(authors) > 3 else "、".join(authors)
        label = escape(" · ".join(str(part) for part in (authors, entry["year"], entry["title"]) if part))
        link = '<a href="' + escape(entry["url"]) + '">' + label + '</a>' if entry["url"] else label
        out.append("<li>" + link + "</li>")
    out.append("</ol></html>")
    (root/'report.html').write_text('\n'.join(out),encoding='utf8')
