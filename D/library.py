"""Produce a local access checklist. No authentication information is collected."""
import argparse
from html import escape
from investigate import Path, load_a, records, load, save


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
        entries.append(dict(id=cid,title=w['title'],doi=w['external_ids'].get('doi',''),
                            status=log.get('status','pending'),errors=errors))
    save(root/'missing.json',entries)
    html=['<!doctype html><meta charset=utf-8><title>交大 · 论文访问清单</title>',
          '<style>body{font:16px/1.7 system-ui;max-width:920px;margin:4em auto;color:#142942;background:#eff4fa}article{padding:18px;background:white;margin:14px;border-radius:14px}a{color:#036685}small{display:block;color:#6a7083}</style>',
          '<h1>全文补查 · 上海交通大学</h1><a target="_blank" rel="noopener" href="https://www.lib.sjtu.edu.cn/">进入图书馆并登录</a>',
          '<p>在有权限的平台访问下列论文。如需本地解析，请按卡片文件名保存至 NLP_project/tmp/authorized。凭据只在学校或出版商页面输入。</p>']
    for i,r in enumerate(entries,1):
        html.append(f'<article>{i:02} · <a target="_blank" rel="noopener" href="https://doi.org/{escape(r["doi"])}">{escape(r["title"])}</a>'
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
