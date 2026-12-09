"""Exercise public CLI boundaries and a fresh local GROBID parse."""
import json
import subprocess
import sys
import uuid
from pathlib import Path

import requests
from module_b.core import read, records, write, parse_tei, digest

root=Path(__file__).resolve().parents[1]
a=root.parent/'A/runs/lin_zhouhan_final/raw/handoff.json'
out=root/'runs'/('cli_check_'+uuid.uuid4().hex[:8])
report={}

def cli(name, args, expected):
    result=subprocess.run([sys.executable,'-m','module_b',*args],cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace')
    report[name]={'exit_code':result.returncode,'expected':expected,'stderr':result.stderr,'stdout':result.stdout}
    write(root/'verification/cli_checks.json',report)
    if result.returncode!=expected:
        raise RuntimeError(name+' unexpected exit code')

cli('run',['run','--a-handoff',str(a),'--config','configs/default.json','--out',str(out),'--offline'],2)
cli('validate',['validate','--a-handoff',str(a),'--package',str(out)],0)
cs=records(out,'contexts')
request=root/'verification/cli_expand_request.json'
write(request,dict(request_id='cli_expansion',candidate_id=cs[0]['candidate_id'],action='expand_context',args=dict(context_id=cs[0]['context_id'],scope='section')))
expanded=out.with_name(out.name+'_expanded')
cli('tool',['tool','--a-handoff',str(a),'--package',str(out),'--request',str(request),'--out',str(expanded),'--offline'],0)
cli('expanded_validate',['validate','--a-handoff',str(a),'--package',str(expanded)],0)
doc=next(d for d in records(out,'documents') if d['document_id']==cs[0]['document_id'])
with (out/doc['file_path']).open('rb') as pdf:
    response=requests.post('http://localhost:8070/api/processFulltextDocument',files={'input':('paper.pdf',pdf,'application/pdf')},
        data=[('teiCoordinates','ref'),('teiCoordinates','p'),('segmentSentences','1')],timeout=300)
response.raise_for_status()
parsed=parse_tei(response.content)
assert parsed['blocks'] and parsed['refs'] and parsed['bibliography']
tei=out/'verification/fresh.tei.xml'
tei.write_bytes(response.content)
report['fresh_grobid_parse']=dict(status_code=response.status_code,work_id=doc['work_id'],
    body_blocks=len(parsed['blocks']),callouts=len(parsed['refs']),bibliography_entries=len(parsed['bibliography']),
    tei_sha256=digest(response.content),tei_path=str(tei.relative_to(root)))
report['coverage']=read(out/'raw/coverage.json')
report['package']=str(out.relative_to(root))
write(root/'verification/cli_checks.json',report)
print(json.dumps({k:v for k,v in report.items() if k in ('fresh_grobid_parse','coverage','package')},indent=2))
