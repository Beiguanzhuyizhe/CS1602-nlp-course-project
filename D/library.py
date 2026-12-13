"""Produce a local access checklist. No authentication information is collected."""
import argparse
from html import escape
from investigate import Path, load_a, records, load, save


from discovery.versions import publisher_urls


def checklist(package,root):
    _,works=load_a(package/'assets/a_handoff.json')
    entries=[]
    for row in records(package,'candidate_status'):
        if row['status']!='fulltext_missing':
            continue
        cid=row['candidate_id']
        w=works[row['citing_work_id']]
        path=root/'recovery'/(cid+'.json')
        log=load(path) if path.exists() else {}
        errors=sorted({str(t.get('error') or t.get('status')) for t in log.get('trace',[])
                       if t.get('error') or t.get('status')!=200})
        entries.append(dict(pdfs=list(publisher_urls(w)),id=cid,title=w['title'],doi=w['external_ids'].get('doi',''),
                            status=log.get('status','pending'),errors=errors))
    save(root/'missing.json',entries)
    html=['<!doctype html><meta charset=utf-8><title>交大 · 论文访问清单</title>',
          '<style>body{font:16px/1.7 system-ui;max-width:920px;margin:4em auto;color:#142942;background:#eff4fa}article{padding:18px;background:white;margin:14px;border-radius:14px}a{color:#036685}small{display:block;color:#6a7083}</style>',
          '<h1>全文补查 · 上海交通大学</h1><a target="_blank" rel="noopener" href="https://www.lib.sjtu.edu.cn/">进入图书馆并登录</a>',
          '<p>在有权限的平台访问下列论文。如需本地解析，请按卡片文件名保存至 NLP_project/tmp/authorized。凭据只在学校或出版商页面输入。</p>']
    for i,r in enumerate(entries,1):
        pdfs=''.join(f' · <a href="{escape(u)}" target="_blank" rel="noopener">出版商PDF</a>' for u in r['pdfs'])
        html.append(f'<article>{i:02} · <a target="_blank" rel="noopener" href="https://doi.org/{escape(r["doi"])}">{escape(r["title"])}</a>{pdfs}'
                    f'<br><code>{r["id"]}.pdf</code><small>{escape(r["status"])} · {escape(", ".join(r["errors"]))}</small></article>')
    (root/'library.html').write_text(''.join(html),encoding='utf8')


def local_review(package,folder,root):
    from investigate import REPO,Investigation,Services
    from module_b.supplement import promote
    from module_c.judge import rules
    if root.resolve().is_relative_to(REPO) or folder.resolve().is_relative_to(REPO):
        raise ValueError('Keep licensed materials outside the repository')
    app=Investigation(package,root,Services(root/'cache',set()),False,0)
    app.pdf_dir=folder
    app.recover()
    final,rows=promote(package,root,app.s.root)
    local=[dict(context=c,decision=rules(c,app.works[c['target_work_id']])) for c in rows]
    save(root/'local_only.json',local)
    render_local(app,root,final,local)


def render_local(app,root,final,local):
    from urllib.parse import quote
    docs={d['document_id']:d for d in records(final,'documents')}
    statuses=records(final,'candidate_status')
    summary=dict(total=len(statuses),missing=[r['candidate_id'] for r in statuses if r['status']=='fulltext_missing'],
                 located=sum(r['status']=='context_ready' for r in statuses),new_contexts=len(local))
    save(root/'local_summary.json',summary)
    parts=['<!doctype html><meta charset=utf-8><title>授权材料 · 仅本机核查</title>',
           '<style>body{max-width:900px;margin:auto;padding:5%;background:#f2f6f8;color:#1b3347;font:16px/1.7 system-ui}article{background:white;padding:20px;margin:16px 0;border-radius:14px}a{color:teal}</style>',
           '<h1>授权材料 · 仅本机核查</h1>',
           f"<p>合并后定位 {summary['located']}/{summary['total']} 条，新增 {len(local)} 段。仅使用本地规则，未交给外部模型。未知需人工确认。</p>"]
    for item in local:
        c=item['context']
        doc=docs[c['document_id']]
        page=c['location']['page_start']
        href=quote((final/doc['file_path']).relative_to(root).as_posix())
        title=app.works[c['citing_work_id']]['title']
        parts.append(f'<article><b>{escape(title)}</b><p>{escape(c["quote"])}</p><a href="{href}#page={page}">原文第 {page} 页</a> · {escape(item["decision"]["sentiment"])}</article>')
    parts.append('<h2>仍缺全文</h2>')
    for r in statuses:
        if r['candidate_id'] in summary['missing']:
            w=app.works[r['citing_work_id']]
            parts.append(f'<p><a href="https://doi.org/{escape(w["external_ids"].get("doi",""))}">{escape(w["title"])}</a></p>')
    (root/'local_review.html').write_text(''.join(parts),encoding='utf8')
    print(len(local),'local contexts',final)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('package',type=Path)
    p.add_argument('root',type=Path)
    p.add_argument('--pdf-dir',type=Path)
    args=p.parse_args()
    if args.pdf_dir:
        local_review(args.package,args.pdf_dir,args.root)
    checklist(args.package,args.root)
