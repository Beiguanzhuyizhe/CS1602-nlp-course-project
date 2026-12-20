"""Local human review form. Output and annotations stay outside Git."""
import json
import argparse
from pathlib import Path
from html import escape
parser=argparse.ArgumentParser();parser.add_argument('--audit',required=True);parser.add_argument('--package',required=True)
args=parser.parse_args()
base=Path(args.audit)
bundle=Path(args.package)
docs={r['document_id']:r for r in map(json.loads,(bundle/'raw/documents.jsonl').read_text(encoding='utf-8').splitlines())}
sections=json.loads((base/'review30.json').read_bytes())
genres=json.loads((base/'genre_review.json').read_bytes())
cards=[]
for i,r in enumerate(sections):
    d=docs[r['document_id']];page=r['location']['page_start']
    url=(bundle/d['file_path']).resolve().as_uri()+('#page='+str(page) if page else '')
    cards.append(f'<article><h3>章节样本 {i+1} · {escape(r["context_id"])}</h3><a href="{escape(url)}" target="_blank">打开原文（物理页 {page}）</a><p>原章节：{escape(str(r["location"].get("section")))}；建议类别：{r["section_kind"]}</p><details><summary>分类证据</summary><pre>{escape(json.dumps(r,ensure_ascii=False,indent=2))}</pre></details><p>{escape(r["quote"])}</p><label>章节金标 <select data-id="{r["context_id"]}" data-field="section_gold"><option value="">未核验</option>'+''.join(f'<option>{x}</option>' for x in ['intro','background','method','experiment','discussion','unknown'])+'</select></label>'+''.join(f'<label>{label} <select data-id="{r["context_id"]}" data-field="{field}"><option value="">未核验</option><option value="yes">正确</option><option value="no">错误</option><option value="uncertain">不确定</option></select></label>' for field,label in [('location_correct','位置/页码'),('attribution_correct','目标文献归属')])+f'<textarea data-id="{r["context_id"]}" data-field="notes" placeholder="问题与修正理由"></textarea></article>')
for i,r in enumerate(genres):
    d=next(d for d in docs.values() if d['work_id']==r['work_id'])
    url=(bundle/d['file_path']).resolve().as_uri()
    cards.append(f'<article><h3>论文类型 {i+1} · {escape(r["title"])}</h3><a href="{escape(url)}" target="_blank">打开原文</a><p>机器提示：{r["genre_hint"]}</p><details><summary>正文开头与标题（仅辅助，不等同完整摘要）</summary><pre>{escape(json.dumps(r,ensure_ascii=False,indent=2))}</pre></details><label>是否综述 <select data-id="{r["work_id"]}" data-field="survey_gold"><option value="">未核验</option><option value="yes">是</option><option value="no">否</option><option value="unknown">不确定</option></select></label><textarea data-id="{r["work_id"]}" data-field="notes" placeholder="依据：标题、摘要、正文组织及页码"></textarea></article>')
html='''<!doctype html><meta charset="utf-8"><title>B-02 真人核验</title><style>body{font:16px system-ui;max-width:1000px;margin:30px auto;background:#f6f7fa}article{padding:22px;background:white;margin:20px 0;border:1px solid #ddd}label{display:inline-block;margin:8px}pre{white-space:pre-wrap}textarea{display:block;width:95%;min-height:65px}button{padding:12px;position:sticky;top:0}</style><h1>B-02 固定真人核验</h1><p>核对30条章节、位置与归属，再逐篇核对41篇是否综述。unknown是合法结果。机器建议不等同金标。此网页不修改原文或原始语境。</p><p>分类：intro引言；background相关工作/背景；method方法；experiment实验/结果；discussion讨论/结论。</p><label>核验人<input id="reviewer" value="刘怡博"></label><button onclick="download()">保存核验JSON（可分批保存）</button>'''+''.join(cards)+'''<script>function download(){let records={};document.querySelectorAll('[data-id]').forEach(e=>{if(e.value){(records[e.dataset.id]??={})[e.dataset.field]=e.value}});let data={reviewer:document.getElementById('reviewer').value,reviewed_at:new Date().toISOString(),records};let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.download='b02-human-review.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}</script>'''
(base/'human_review.html').write_text(html,encoding='utf-8')
print((base/'human_review.html').resolve())
