"""Generate a separate highlighted review page without changing prior annotations."""
import argparse
import json
import re
from html import escape
from pathlib import Path
import pymupdf
from .core import read,records,norm


def marked(quote,marker):
    if not marker or marker not in quote:
        return escape(quote),False
    pos=quote.index(marker)
    start=max(0,quote.rfind('.',0,pos)+1)
    end=quote.find('.',pos+len(marker))
    end=len(quote) if end<0 else end+1
    # Keep exact original text; markup only changes its display.
    sentence=quote[start:end]
    content=escape(sentence).replace(escape(marker),'<mark class="marker">'+escape(marker)+'</mark>')
    return escape(quote[:start])+'<mark class="sentence">'+content+'</mark>'+escape(quote[end:]),True


def options(cid,field,values):
    return '<select data-id="'+escape(cid,quote=True)+'" data-field="'+field+'"><option value="">未核验</option>'+''.join('<option value="'+v+'">'+label+'</option>' for v,label in values)+'</select>'


def focus(quote,marker):
    if not marker or marker not in quote:return escape(quote[:500])
    pos=quote.index(marker);start=max(0,quote.rfind('.',0,pos)+1)
    end=quote.find('.',pos+len(marker));end=len(quote) if end<0 else end+1
    return marked(quote[start:end],marker)[0]


def render(audit,package):
    base=Path(audit);package=Path(package)
    rows=read(base/'review30.json');genres=read(base/'genre_review.json')
    docs={d['document_id']:d for d in records(package,'documents')}
    contexts={c['context_id']:c for c in records(package,'contexts')}
    a=read(package/'assets/a_handoff.json');works={w['work_id']:w for w in a['representatives']+a['citing_works']}
    assets=base/'highlighted_pages';assets.mkdir(exist_ok=True)
    cards=[];counts=[]
    for i,r in enumerate(rows):
        c=contexts[r['context_id']];d=docs[r['document_id']];target=works[c['target_work_id']]
        marker=c['callout'].get('marker') or ''
        quote,found=marked(r['quote'],marker)
        page=r['location']['page_start'];last=r['location']['page_end']
        url=(package/d['file_path']).resolve().as_uri()+('#page='+str(page) if page else '')
        preview=[];hits=0;heading_hits=0;references=[]
        if d['media_type']=='application/pdf':
            with pymupdf.open(package/d['file_path']) as pdf:
                reference_pages=[j+1 for j,p in enumerate(pdf) if norm(target['title']) in norm(p.get_text())]
                source_heading=r.get('raw_heading') or r['location'].get('section') or ''
                hp=re.search(r':p(\d+)',r.get('heading_source') or '')
                heading_page=int(hp[1]) if hp else None
                selected=list(range(page,last+1)) if page and last else []
                if heading_page and heading_page not in selected:selected.append(heading_page)
                selected.extend(p for p in reference_pages if p not in selected)
                for number in selected:
                    p=pdf[number-1];mh=0;hh=0;rh=0
                    if page and page<=number<=last:
                        variants={marker,re.sub(r',\s*',', ',marker),re.sub(r'\s*,\s*',',',marker)}-{''}
                        rects=[]
                        for value in variants:
                            rects=p.search_for(value)
                            if rects:break
                        for rect in rects:
                            annot=p.add_highlight_annot(rect);annot.set_colors(stroke=(1,.45,.1));annot.update();mh+=1
                    for heading in {source_heading}-{''}:
                        for rect in p.search_for(heading):
                            if heading_page and number!=heading_page:continue
                            if not heading_page:
                                lines=[line for b in p.get_text('dict')['blocks'] for line in b.get('lines',[])]
                                if not any(pymupdf.Rect(line['bbox']).intersects(rect) and any(s.get('flags',0)&16 for s in line['spans']) and len(''.join(s['text'] for s in line['spans']))<=len(heading)+20 for line in lines):continue
                            annot=p.add_highlight_annot(rect);annot.set_colors(stroke=(.25,.65,1));annot.update();hh+=1
                    if '3703555' in d['work_id'] and number==6:
                        for label in ('(16)','(17)'):
                            for rect in p.search_for(label):
                                annot=p.add_highlight_annot(rect);annot.set_colors(stroke=(.4,.9,.4));annot.update()
                    if number in reference_pages:
                        for rect in p.search_for(target['title']):
                            annot=p.add_highlight_annot(rect);annot.set_colors(stroke=(.75,.4,1));annot.update();rh+=1
                    file=assets/(str(i+1)+'_p'+str(number)+'.png')
                    p.get_pixmap(matrix=pymupdf.Matrix(1.35,1.35)).save(file)
                    label='正文页' if page and page<=number<=last else '章节标题所在页' if number==heading_page else '目标标题匹配页（请确认书目）'
                    preview.append(f'<details {"open" if mh else ""}><summary>{label} · 物理第{number}页 · 引用命中{mh}处 / 标题命中{hh}处</summary><a href="{escape(file.relative_to(base).as_posix())}" target="_blank">放大查看</a><img loading="lazy" src="{escape(file.relative_to(base).as_posix())}" alt="第{number}页自动搜索高亮"></details>')
                    hits+=mh;heading_hits+=hh
                references=reference_pages
        else:
            body=(package/d['canonical_text_path']).read_text(encoding='utf-8')
            start,end=c['span_start'],c['span_end']
            if body[start:end]!=c['quote']:raise ValueError('canonical quote mismatch')
            file=assets/(str(i+1)+'_structured_fulltext.html')
            fragment=marked(c['quote'],marker)[0]
            file.write_text('<!doctype html><meta charset="utf-8"><style>body{max-width:1000px;margin:30px auto;font:18px/1.8 system-ui}pre{white-space:pre-wrap}.sentence{background:#fff2a6}.marker{background:#ffbb75}</style><h1>结构化全文回查：无PDF物理页码</h1><p>来源为XML/HTML，按规范正文段落定位。此页用于文本核对，不等同PDF视觉核验。</p><a href="#focus">跳到目标段落</a><pre>'+escape(body[:start])+'</pre><div id="focus">'+fragment+'</div><pre>'+escape(body[end:])+'</pre><h2>目标参考文献条目（解析记录）</h2><p>'+escape(c['bibliography_entry'].get('raw_text') or '')+'</p>',encoding='utf-8',newline='\n')
            url=file.resolve().as_uri()+'#focus'
            preview.append('<p>此样本是XML全文，文件存在，<strong>不应按“找不到PDF”判断引用错误</strong>。请按段落标识 '+escape(str(r['location'].get('paragraph_id')))+' 核对。</p><p><a href="'+escape(file.relative_to(base).as_posix())+'#focus" target="_blank">打开本地全文并跳到高亮段落</a></p><details open><summary>待核对段落</summary><div class="focus">'+focus(r['quote'],marker)+'</div></details>')
        section_options=[('intro','引言'),('background','相关工作/背景'),('method','方法'),('experiment','实验/结果'),('discussion','讨论/结论'),('unknown','无法确定')]
        yesno=[('yes','正确'),('no','错误'),('uncertain','不确定')]
        notice='' if hits or d['media_type']!='application/pdf' else '<p class="warning">PDF中未自动找到精确引用标记。不要据此判错；请结合下方原句和原PDF核对。</p>'
        page_label=f'正文物理页：<strong>{page}–{last}</strong>；目标标题出现页：{escape(str(references))}' if page else 'XML/HTML全文：无物理页码，按段落标识 '+escape(str(r['location'].get('paragraph_id')))+' 定位'
        cards.append(f'''<article id="sample{i+1}"><h2>样本 {i+1} / {len(rows)} · {escape(works[c['citing_work_id']]['title'])}</h2>
<div class="task"><b>先找橙色引用 {escape(marker or '（未提供）')}，再核对紫色目标书目：</b><br>{escape(target['title'])}<br><small>{escape(c['bibliography_entry'].get('raw_text') or '')}</small></div>
<p>{page_label}。 <a href="{escape(url)}" target="_blank">打开原文定位</a></p>
<p>章节候选：<mark class="heading">{escape(r.get('raw_heading') or 'unknown')}</mark>；机器建议：{escape(r['section_kind'])}（需要你独立核对）</p>
<details><summary>查看章节来源与分类依据</summary><pre>{escape(json.dumps(dict(heading_source=r.get('heading_source'),reason=r['reason'],heading_evidence=r['heading_evidence']),ensure_ascii=False,indent=2))}</pre></details>
<h3>先核对这一句：黄色为原句，橙色为标记</h3><div class="focus">{focus(r['quote'],marker)}</div><details><summary>展开完整语境（原文不变）</summary><div class="quote">{quote}</div></details>{notice}
<h3>原PDF定位预览（点击展开）</h3>{''.join(preview) or '<p>此文档无PDF预览，请打开原文。</p>'}
<div class="answers"><label>章节金标 {options(c['context_id'],'section_gold',section_options)}</label><label>位置/页码 {options(c['context_id'],'location_correct',yesno)}</label><label>目标文献归属 {options(c['context_id'],'attribution_correct',yesno)}</label><textarea data-id="{escape(c['context_id'])}" data-field="notes" placeholder="问题、实际位置与修正理由"></textarea></div></article>''')
        counts.append(dict(sample=i+1,context_id=c['context_id'],quote_marker_found=found,pdf_marker_hits=hits,heading_hits=heading_hits,reference_title_pages=references))
    genre_cards=[]
    for i,r in enumerate(genres):
        genre_cards.append(f'<article><h3>论文类型 {i+1} · {escape(r["title"])}</h3><p>这部分可暂缓，先做上面的30条。</p><details><summary>查看材料</summary><pre>{escape(json.dumps(r,ensure_ascii=False,indent=2))}</pre></details>'+options(r['work_id'],'survey_gold',[('yes','是综述'),('no','不是综述'),('unknown','无法确定')])+f'<textarea data-id="{escape(r["work_id"])}" data-field="notes" placeholder="判断依据"></textarea></article>')
    css='''body{font:17px/1.65 system-ui;max-width:1080px;margin:24px auto;background:#f5f7fa;color:#172338}article{background:white;border:1px solid #d9e0e9;border-radius:12px;padding:24px;margin:24px 0}.task{background:#fff5e7;border-left:5px solid #ff8a26;padding:14px}.quote{white-space:pre-wrap;line-height:1.95;max-height:420px;overflow:auto;border:1px solid #ddd;padding:18px}.sentence{background:#fff2a6}.marker{background:#ffbb75;font-weight:bold;border-bottom:3px solid #df6900}.heading{background:#c5e6ff}img{max-width:100%}textarea{display:block;width:95%;min-height:75px}label{display:inline-block;margin:12px}select,input,button{font:inherit;padding:8px}pre{white-space:pre-wrap;font-size:14px}.bar{position:sticky;top:0;background:#eef4ff;padding:12px;z-index:2;border:1px solid #b7cef0}.warning{color:#934900}summary{cursor:pointer;padding:10px}a{color:#135bb4}'''
    script='''const key='b02-review-'+location.pathname;function collect(){let records={};document.querySelectorAll('[data-id]').forEach(e=>{if(e.value)(records[e.dataset.id]??={})[e.dataset.field]=e.value});return {reviewer:document.getElementById('reviewer').value,reviewed_at:new Date().toISOString(),records}}function fill(d){if(d.reviewer)document.getElementById('reviewer').value=d.reviewer;document.querySelectorAll('[data-id]').forEach(e=>{const v=d.records?.[e.dataset.id]?.[e.dataset.field];if(v!==undefined)e.value=v})}function save(){try{localStorage.setItem(key,JSON.stringify(collect()))}catch(e){}}document.addEventListener('change',save);document.addEventListener('input',save);try{let d=localStorage.getItem(key);if(d)fill(JSON.parse(d))}catch(e){}function download(){save();let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(collect(),null,2)],{type:'application/json'}));a.download='b02-human-review.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}document.getElementById('import').onchange=async e=>{try{fill(JSON.parse(await e.target.files[0].text()));save()}catch(e){alert('无法读取核验JSON')}};'''
    html=f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>B-02 高亮核验</title><style>{css}.focus{{padding:16px;background:#fffdf0;font-size:19px}}</style><h1>B-02 高亮核验</h1><p>黄色：引用所在原句；橙色：正文引用标记；蓝色：章节标题；PDF紫色：目标论文标题；DimeRec绿色：公式16/17编号。所有高亮都是定位辅助，不代表核验已通过。原始文本和PDF不改动。</p><div class="bar"><label>核验人<input id="reviewer" value=""></label><button onclick="download()">保存核验JSON</button><label>导入之前的核验<input id="import" type="file" accept=".json"></label></div>'+''.join(cards)+'<details><summary>后续：41篇论文类型清单（可暂缓）</summary>'+''.join(genre_cards)+f'</details><script>{script}</script></html>'
    (base/'human_review_highlighted.html').write_text(html,encoding='utf-8',newline='\n')
    (base/'highlight_checks.json').write_text(json.dumps(counts,ensure_ascii=False,indent=2),encoding='utf-8',newline='\n')
    print('Rendered',len(rows),'samples; PDF marker hits in',sum(r['pdf_marker_hits']>0 for r in counts),'samples')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--audit',required=True);p.add_argument('--package',required=True);a=p.parse_args();render(a.audit,a.package)
