"""Claims are counted once per pair. Quotes keep original coordinates."""
from collections import Counter,defaultdict
from html import escape
import os
import json
from pathlib import Path
import re
from urllib.parse import quote
from services import save,load,digest
from module_b.core import records
from dashboard_map import evidence_statement, publication, review_steps

LABELS={'background':'背景介绍','result_comparison':'结果对比','method_adoption':'方法采用',
        'method_extension':'方法扩展','resource_reuse':'资源复用','other':'其他'}
MOODS={'positive':'正面','neutral':'中性','negative':'负面','mixed':'混合','unknown':'未知'}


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
        claims.append(dict(evidence_id=row['evidence_id'],paper=row['paper'],target=row['target_work_id'],
                           citing=row['citing_work_id'],location=ctx['location'],source=doc['source_url'],
                           sha256=doc['sha256'],labels=row['usage_labels'],sentiment=row['sentiment'],
                           impact=row['impact'],quotes=row['source_quotes'],target_evidence=row.get('target_evidence'),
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
    summary.update(valid=len(valid),isolated=len(rows)-len(valid),unique_authors=len({p['id'] for p in people}),
                   valid_impact=Counter(r['impact'] for r in valid),valid_sentiment=Counter(r['sentiment'] for r in valid))
    save(root/'summary.json',summary)
    print(summary)
    out=['''<!doctype html><html lang="zh"><meta charset="utf-8"><title>学者引用调研</title>
<style>body{font:16px/1.75 system-ui;background:#f5f6f8;color:#1c3147;margin:auto;max-width:980px;padding:4vw}
article,section{background:white;padding:22px 28px;border-radius:14px;margin:18px 0}h1{font-size:36px}h2{margin-top:42px}
blockquote{border-left:3px solid teal;padding-left:16px;font:17px/1.6 Georgia}small,a{color:#146767}summary{cursor:pointer}
@media print{article{break-inside:avoid}}</style><small>CS1602　/　引用语境核查</small>''']
    authors=app.a['authors']
    name=authors[0].get('name','') if isinstance(authors,list) and authors else ''
    out.append(f'<h1>{escape(name)} · 学术影响力调研</h1><section>调查了 {len(status)} 条候选引用关系，'
               f'核查 {len(rows)} 段语境，发现 {len(proofs)} 组具有正向影响证据的论文对。'
               '统计单位为代表作与引用论文组成的论文对。</section>')
    cards=[]
    for claim,row in zip(claims,rows):
        if row['stop_reason']=='link_conflict':
            continue
        doc=app.docs[row['document_ids'][0]]
        local=quote(os.path.relpath(app.package/doc['file_path'],root).replace(os.sep,'/'))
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
    graph_authors=[dict(id=p['id'],name=p['name'],work=p['work'],
                        detail=p['evidence']['title']+' · 论文 '+str(p.get('paper_year'))+' · '+p['evidence']['quote']) for p in verified]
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
    out.append(f'<p>原始定位 {len(rows)} 段，隔离 {len(rows)-len(valid)} 段归属冲突，以下有效语境 {len(valid)} 段。</p>')
    out.append('<section><b>证据分布 · 每格按语境计</b>')
    for state,label in [('confirmed','正向影响'),('not_observed','本段未体现'),('unknown','证据不足')]:
        n=summary['valid_impact'][state]
        out.append(f'<p>{label} <progress value="{n}" max="{len(valid) or 1}"></progress> {n}</p>')
    out.append(f'<p>核查 {len(people)} 条作者记录，确认 {len(verified)} 条身份。点击论文原页核对头衔与引用。</p></section>')
    selection=load(root/'selection.json') if (root/'selection.json').exists() else {}
    if selection:
        spec=selection['spec']
        counts=selection['counts']
        out.append(f"<p>{escape(spec['scholar_name'])} · 截至 {escape(spec['as_of'])}，从 {counts['publication_pool']} 篇发表记录中选出代表作，"
                   f"扫描 {counts['scanned_citation_edges']} 条引用关系。候选按发表时间筛选，合并重复记录并排除自引。</p>")
    rules={'highest_cited_in_corroborated_scope':'在主页交叉确认的作品中被引最高',
           'highest_cited_recent_distinct_topic':'近期不同研究主题中被引最高'}
    for t in app.a['representatives']:
        out.append('<h2>'+escape(t['title'])+'</h2>')
        group=[x for x in app.a['candidates'] if x['target_work_id']==t['work_id']]
        for choice in selection.get('decisions',[]):
            if choice['work_id']==t['work_id']:
                out.append('<p>入选理由 · '+escape(rules.get(choice['rule'],choice['rule']))+'</p>')
        out.append(f'<small>候选 {len(group)} 条</small>')
        for (target,work),items in proofs.items():
            if t['work_id']!=target:
                continue
            out.append('<article><h3>'+escape(items[0]['paper'])+'</h3>')
            for p in verified:
                if p['work']==work:
                    out.append('<p>共同作者身份依据：'+escape(p['evidence']['quote'])+'（论文首页或权威名录）</p>')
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
                url=app.docs[ctx['document_id']]['source_url']
                if not url.startswith(('https://','http://')):
                    url='#'
                document=app.docs[ctx['document_id']]
                local=quote(os.path.relpath(app.package/document['file_path'],root).replace(os.sep,'/'))
                local+=('#page='+str(loc['page_start'])) if loc.get('page_start') else ''
                label='、'.join(LABELS[v] for v in x['usage_labels'])
                scope='并列引用' if x['attribution']['scope']=='shared_group' else '单篇'
                out.append(f'<b>{label} · {MOODS[x["sentiment"]]} · {scope}</b><p>{escape(evidence_statement(x["rationale"]))}</p>')
                version=re.fullmatch(r'https://arxiv\.org/pdf/\d+\.\d+(v\d+)(?:\.pdf)?',url)
                if version:
                    out.append(f'<p>arXiv {version[1]} · 第 {loc["page_start"]} 页</p>')
                out.append(f'<a href="{local}"> · 本地原页 ↗</a>')
                out.append('<blockquote>'+escape(x['source_quotes'][0]['quote'])+'</blockquote>')
                if x.get('target_evidence'):
                    ref=x['target_evidence']
                    out.append(f'<details><summary>代表作对照 · 第{ref["page"]}页</summary>{escape(ref["quote"])}</details>')
                out.append(f'<a href="{escape(url)}">论文来源 ↗</a> · '
                           +escape(str(loc.get('section') or loc['paragraph_id']))+' '+str(loc.get('page_start') or ''))
            out.append('</article>')
    out.append('<h2>补查案例</h2>')
    for x in rows:
        if not x.get('actions'):
            continue
        out.append('<article><b>'+escape(x['paper'])+'</b><p>'+escape(evidence_statement(x['rationale']))+'</p>')
        for step in review_steps(x, {"stop": x.get("stop_reason")}):
            out.append("<p>" + escape(step["action"]) + "</p>")
        out.append("</article>")
    out.append('<h2>证据索引</h2><input aria-label="筛选证据" placeholder="输入论文名或引用用途" oninput="for(const el of document.querySelectorAll(\'.proof\'))el.hidden=!el.textContent.toLowerCase().includes(this.value.toLowerCase())">')
    for x in rows:
        uses='、'.join(LABELS[v] for v in x['usage_labels']) or '待定'
        out.append(f'<details class="proof"><summary>{escape(x["paper"])} · {uses}</summary><p>'+escape(evidence_statement(x['rationale']))+'</p>')
        for q in x['source_quotes']:
            out.append('<blockquote>'+escape(q['quote'])+'</blockquote>')
        for table in x.get('metadata',{}).get('table_rows',[]):
            out.append('<b>'+escape(table['approach'])+'</b><p>'+' · '.join(escape(k+' '+v) for k,v in table['metrics'].items())+'</p>')
        out.append('</details>')
    out.append('<h2>调查覆盖</h2><section>')
    out.append('<p>已定位正文引用 ' + str(summary['coverage']['context_ready']) +
               ' 篇，正文待定位 ' + str(summary['coverage']['citation_not_found']) +
               ' 篇，全文待取得 ' + str(summary['coverage']['fulltext_missing']) + ' 篇。</p>')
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
