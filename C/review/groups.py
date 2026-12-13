from pathlib import Path
import sys,secrets,webbrowser,urllib.request
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'C/review'))
import app
run=root/'D/runs/phase3'
ds=app.Dataset(root,run/'verified')
cases=app.read_json(run/'experiment/case_comparison.json')
old_path=root/'C/runs/manual_review/annotations.jsonl'
old={r['context_id']:r for r in app.read_rows(old_path)} if old_path.exists() else {}
dev=cases.keys()&old.keys()
diff={k for k in dev if cases[k]['results']['E6']['sentiment']!=old[k]['human_label']}
changed={k for k,c in cases.items() if (c['results']['E1']['impact']=='confirmed')!=(c['results']['E6']['impact']=='confirmed')}
groups={'joint':('优先复核',diff|changed),'sent':('旧标注情感分歧',diff),'impact':('消融影响变化',changed),'dev':('旧样本重标',dev),'all':('全部有效语境',set(cases))}
for k in cases:
    ds.items[k]['groups']=[g for g,(_,ids) in groups.items() if k in ids]
ds.order=[k for k in ds.order if k in cases]
ds.queues={g:f'{label} · {len(keys)}' for g,(label,keys) in groups.items() if keys}
store=app.Store(root/'C/runs/manual_review/annotations-phase3-recheck.jsonl',ds)
url='http://127.0.0.1:8771/'
try:
    server=app.ThreadingHTTPServer(('127.0.0.1',8771),app.handler(ds,store,secrets.token_urlsafe(32)))
except OSError:
    import json
    with urllib.request.urlopen(url+'api/data',timeout=3) as response:
        data=json.load(response)
    if data.get('fingerprint')!=ds.fingerprint or not data.get('items',[{}])[0].get('groups'):
        raise
    webbrowser.open(url)
else:
    print(url,flush=True)
    if '--no-open' not in sys.argv:
        webbrowser.open(url)
    server.serve_forever()
