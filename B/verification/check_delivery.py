"""Offline release checks against real cached inputs; writes reproducible logs."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from module_b.core import run, records, read, write, digest
from module_b.validation import validate
from module_b.tools import execute_tool

root = Path(__file__).resolve().parents[1]
a = root.parent/'A/runs/lin_zhouhan_final/raw/handoff.json'
package = root/'runs/b_offline'
report = {}
tests = subprocess.run([sys.executable,'-m','unittest','discover','-s',str(root/'tests'),'-v'],capture_output=True,text=True)
(root/'verification/regression.log').write_text(tests.stdout+tests.stderr,encoding='utf-8')
report['unittest_exit_code']=tests.returncode
report['offline_validation_errors']=validate(a,package)
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    copied=tmp/'relocated'
    shutil.copytree(package,copied)
    report['relocation_errors']=validate(a,copied)
    with patch('requests.get',side_effect=AssertionError('offline GET')), patch('requests.post',side_effect=AssertionError('offline POST')):
        report['offline_run_exit_code']=run(a,root/'configs/default.json',tmp/'replay',True)
        report['offline_replay_errors']=validate(a,tmp/'replay')
        first=records(package,'contexts')[0]
        request=tmp/'request.json'
        write(request,dict(request_id='release_expand',candidate_id=first['candidate_id'],action='expand_context',args=dict(context_id=first['context_id'],scope='section')))
        report['expand_exit_code']=execute_tool(request,a,package,tmp/'expanded',True)
        report['expand_validation_errors']=validate(a,tmp/'expanded')
        report['repeat_exit_code']=execute_tool(request,a,tmp/'expanded',tmp/'repeated',True)
        report['repeat_context_count_unchanged']=len(records(tmp/'expanded','contexts'))==len(records(tmp/'repeated','contexts'))
    report['offline_coverage_matches']=read(package/'raw/coverage.json')==read(tmp/'replay/raw/coverage.json')
    report['context_ids_match']= {c['context_id'] for c in records(package,'contexts')}=={c['context_id'] for c in records(tmp/'replay','contexts')}
report['a_sha256']=digest(a.read_bytes())
write(root/'verification/delivery_checks.json',report)
print(json.dumps(report,indent=2))
assert tests.returncode==0 and not any(report[k] for k in ('offline_validation_errors','relocation_errors','offline_replay_errors','expand_validation_errors'))
assert report['offline_run_exit_code']==2
assert report['expand_exit_code']==report['repeat_exit_code']==0
assert all(report[k] for k in ('repeat_context_count_unchanged','offline_coverage_matches','context_ids_match'))
