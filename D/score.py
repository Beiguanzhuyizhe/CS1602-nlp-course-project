"""Report paired changes separately from independently measured correctness."""
import argparse
import csv
import json
from collections import Counter
from html import escape
from pathlib import Path
from statistics import mean, median
from services import load,save
from evaluate import metrics


def write_table(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def score(rows,gold):
    matched=[(gold[k],v) for k,v in rows.items() if k in gold]
    results={}
    for field in ('sentiment','impact','usage_labels'):
        pairs=[]
        counts=Counter()
        for a,b in matched:
            if field not in a:
                continue
            first,last=a[field],b[field]
            if field=='usage_labels':
                pairs.append((set(first),set(last)))
            else:
                pairs.append(({first},{last}))
                counts[first+' → '+last]+=1
        results[field]=dict(metrics(pairs),confusion=counts)
    return results


def report(out,gold_file=None,old=Path('C/runs/manual_review/annotations.jsonl')):
    manifest=load(out/'experiment_manifest.json')
    gold={}
    if gold_file:
        adjudicated=load(gold_file)
        if adjudicated['sample']!=manifest['sample']:
            raise ValueError('Mismatched evaluation sample')
        gold=adjudicated['labels']
    dev={}
    if old.exists():
        for line in old.read_bytes().splitlines():
            r=json.loads(line)
            if r['initial_blind']:
                v=r['human_label']
                dev[r['context_id']]={'sentiment':'unknown' if v=='insufficient' else v}
    cases={}
    table=[]
    stats={}
    details=[]
    previous=None
    for k,job in manifest['jobs'].items():
        rows=load(out/k/'evidence_review_final.json')
        valid={x['context_ids'][0]:x for x in rows if x['stop_reason']!='link_conflict'}
        if cases and set(cases)!=set(valid):
            raise ValueError('Unpaired experiments')
        n=len(valid)
        dep=[]
        changed=[]
        for i,r in valid.items():
            rounds=sum(t['action']=='search' for t in r.get('trace',[]))
            dep.append(rounds)
            obs={a:r[a] for a in ('sentiment','usage_labels','impact','stop_reason')}
            case=cases.setdefault(i,dict(paper=r['paper'],results={}))
            case['results'][k]=dict(obs,rounds=rounds)
            if previous and k.startswith('E'):
                oldrow=case['results'][previous]
                diff=[f'{a} {oldrow[a]} → {obs[a]}' for a in ('sentiment','usage_labels','impact') if oldrow[a]!=obs[a]]
                if diff:
                    changed.append('<li>'+escape(r['paper']+' · '+' / '.join(diff))+'</li>')
        if k.startswith('E'):
            if changed:
                details.append(f'<details><summary>{previous} → {k}　{len(changed)} 段变化</summary><ul>'+''.join(changed)+'</ul></details>')
            previous=k
        stats[k]=dict(development=score(valid,dev),independent=score(valid,gold))
        aux=stats[k]['development']['sentiment']
        items=list(valid.values())
        mood=Counter(x['sentiment'] for x in items)
        impact=Counter(x['impact'] for x in items)
        table.append(dict(group=k,depth=job['depth'],raw=len(rows),valid=n,isolated=len(rows)-n,
                          intent=sum(bool(x['usage_labels']) for x in items),
                          positive=mood['positive'],negative=mood['negative'],neutral=mood['neutral'],mixed=mood['mixed'],
                          unknown=mood['unknown'],confirmed=impact['confirmed'],uncertain=impact['unknown'],
                          anchored=sum(bool(x['source_quotes']) and x['sentiment']!='unknown' for x in items),
                          rounds=sum(dep),mean=round(mean(dep),3),trigger_mean=round(sum(dep)/max(1,sum(bool(v) for v in dep)),3),
                          median=median(dep),maximum=max(dep),actions=sum(len(x['actions']) for x in items),
                          calls=job['calls']['model'],vectors=job['calls']['vector'],tokens=job['calls']['tokens'],
                          unique_model_tokens=job['model_tokens'],seconds=job['seconds'],
                          dev_match=round((aux['exact'] or 0)*aux['count']),dev_n=aux['count'],
                          usages=json.dumps(Counter(v for x in items for v in x['usage_labels']))))
    save(out/'case_comparison.json',cases)
    save(out/'metrics.json',stats)
    write_table(out/'ablation_results.csv',table)
    depths=sorted([r for r in table if r['group'].startswith('D') or r['group']=='E6'],key=lambda r:r['depth'])
    if depths:
        write_table(out/'retrieval_depth.csv',depths)
    html=['''<!doctype html><html lang="zh"><meta charset=utf-8><title>消融实验 · 引用调查</title>
<style>body{font:15px/1.7 system-ui;background:#f4f6fa;color:#182d41;max-width:1150px;margin:auto;padding:5vw}
h1{font-size:40px;letter-spacing:-1px}header{color:#087368;letter-spacing:3px}section,details{background:white;border:1px solid #dfe6ed;border-radius:18px;padding:20px;margin:14px 0;overflow:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}td,th{text-align:right;padding:11px;border-bottom:1px solid #e8edf3}th{color:#53718a}progress{accent-color:#079687;width:85px}summary{cursor:pointer;font-weight:600}a{color:teal}tr:hover{background:#edf8f6}</style>
<header>CS1602　 /　 PAIRED EXPERIMENTS</header><h1>引用判断 · 消融实验</h1>''']
    html.append(f"<p>固定 {len(rows)} 段，隔离 {len(rows)-n} 处引用冲突。下表使用同一批 {n} 段。模型判断数量与原文定位成功率均不能代表语义准确率。</p>")
    if any(j['flags'].get('evidence_policy') for j in manifest['jobs'].values()):
        html.append('<section>本轮使用正文结构、同篇引用、双向混合检索及按需复核。旧标注仅作开发集对照。模型回执和新增调用分别列出。</section>')
    else:
        html.append('<section>配置从 E1 起逐项增加能力。E0 规则 · E1 单段模型 · E2 机械校验 · E3 贡献匹配 · E4 BM25 · E5 混合检索 · E6 二次复核。<br>旧标注仅作开发集，按未变的语境 ID 比较情感。未做双人裁决的指标留空。原文定位列统计已判情感且有可定位引文的段数。</section>')
    for title,data,cols in [
        ('判断变化',table[:7],dict(group='组别',intent='用途',positive='正面',neutral='中性',negative='负面',mixed='混合',unknown='未知',confirmed='正向影响',uncertain='影响未知',anchored='原文定位',dev_match='开发集一致',dev_n='样本')),
        ('回查深度',depths,dict(depth='上限',rounds='总轮数',mean='全体均值',trigger_mean='触发均值',median='中位',maximum='最大',actions='检索动作',confirmed='正向影响',uncertain='影响未知',unique_model_tokens='模型 Token')),
        ('增量成本与运行时间',table,dict(group='组别',calls='新增模型请求',vectors='新增向量请求',tokens='新增 Token',unique_model_tokens='模型回执 Token',seconds='耗时 / 秒'))]:
        if not data:
            continue
        html.append('<h2>'+title+'</h2><section><table><tr>'+''.join('<th>'+v+'</th>' for v in cols.values())+'</tr>')
        for r in data:
            html.append('<tr>'+''.join(f'<td>{r[c]}'+(f' <progress max="{n}" value="{r[c]}"></progress>' if c=='intent' else '')+'</td>' for c in cols)+'</tr>')
        html.append('</table></section>')
    if len(depths)==5:
        same=lambda a,b:all(all(x['results'][a][f]==x['results'][b][f] for f in ('usage_labels','sentiment','impact')) for x in cases.values())
        stable=next(r['depth'] for i,r in enumerate(depths) if all(same(r['group'],z['group']) for z in depths[i:]))
        html.append(f'<section>最小稳定深度为 {stable} 轮，此后用途、情感、影响逐条相同。当前固定集建议 {min(10,max(3,stable))} 轮，保留 10 轮上限用于新样本。缺少独立标签时不估算新增正确数。</section>')
    initial=manifest.get('initial',{})
    html.append(f"<p>本次重放启动前，服务账本已有模型请求 {initial.get('model',0)} 次、向量请求 {initial.get('vector',0)} 次，合计 {initial.get('tokens',0)} Token。包含连通测试、试跑与前序实验，不能将它们重复分摊到每一组。</p>")
    html.append('<p>缓存命中不产生新增请求，时间含读缓存。模型回执 Token 按每组唯一响应计，含复用，不等于费用。预热、失败重试与身份服务另计。逐例表保留所有分组标签，差异需人工核实。</p>')
    html.extend(details)
    html.append('<a href="metrics.json">评测明细</a> · <a href="ablation_results.csv">下载数据</a> · <a href="case_comparison.json">逐例比较</a></html>')
    (out/'ablation_report.html').write_text(''.join(html),encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--gold',type=Path)
    a=p.parse_args()
    report(a.out,a.gold)
