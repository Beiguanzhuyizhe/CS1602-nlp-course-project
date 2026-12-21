"""Local Playwright fixture: real HTTP handler, fake providers; never runs an investigation."""
import argparse
import json
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import onboarding
import serve_dashboard as app

runtime_ready = False
calls = []


def probe(name, key):
    if key.startswith('test-rejected'):
        raise HTTPError('https://fixture',401,'redacted',None,None)
    if key.startswith('test-quota'):
        raise HTTPError('https://fixture',429,'redacted',None,None)
    if key.startswith('test-timeout'):
        raise URLError('fixture timeout')
    if not key.startswith('test-valid'):
        raise ValueError('fixture keys only')


def runtime():
    return [dict(name='grobid',ok=runtime_ready,hint='请先启动 GROBID 服务。')]


def run_job(command, out, scholar, institution, env=None):
    calls.append(dict(command=command,out=str(out),credentials_passed=all(env.get(n+'_API_KEY') for n in onboarding.PROVIDERS)))
    out.parent.mkdir(exist_ok=True)
    out.mkdir(exist_ok=True)
    (out/'settings.json').write_text('{}',encoding='utf8')
    (out/'cases').mkdir(exist_ok=True)
    (out/'cases/CTX_fixture.json').write_text('{}',encoding='utf8')
    app.update_job(status='running',stage='语境判断',percent=55,current_paper='DimeRec',stages=[],failures=[])


class Handler(app.Handler):
    def do_POST(self):
        if self.path == '/api/test/state':
            global runtime_ready
            payload = self._read_json()
            if payload.get('action') == 'ready': runtime_ready = True
            if payload.get('action') == 'fail':
                app.update_job(status='failed',stage='测试中断',error='测试中断',failures=[dict(paper='DimeRec',reason='测试中断，可继续已有进度',retryable=True)])
            self._send(200,dict(calls=calls,status=app.job_snapshot()))
            return
        super().do_POST()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port',type=int,required=True)
    args = parser.parse_args()
    onboarding.probe = probe
    onboarding.runtime_status = runtime
    app.run_job = run_job
    server = app.ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print('FIXTURE_READY',flush=True)
    server.serve_forever()
