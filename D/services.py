"""Bounded, resumable service adapters. Credentials never enter request records."""
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import ipaddress
import threading
import time
from urllib.parse import urljoin, urlsplit
from datetime import datetime, timezone
import requests
from credentials import read_key


def digest(data):
    return hashlib.sha256(data).hexdigest()


def key(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f'.{os.getpid()}.{threading.get_ident()}.part')
    part.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf8')
    part.replace(path)


def load(path):
    return json.loads(path.read_bytes())


def secret(name):
    return read_key(name)


def parse_response(content, response_format):
    """Accept one JSON value. Some providers echo the requested format on its own line."""
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        if exc.msg != "Extra data" or response_format != {"type":"json_object"}:
            raise
        data=content.lstrip()
        result,end=json.JSONDecoder().raw_decode(data)
        tail=data[end:]
        if (not isinstance(result,dict) or result==response_format or
                not re.match(r"^[ \t]*[\r\n]",tail) or
                not re.fullmatch(r'\s*\{\s*"type"\s*:\s*"json_object"\s*\}\s*',tail)):
            raise
        return result


class Limit(Exception):
    pass


class Services:
    def __init__(self, root, online, limits=None):
        self.root, self.online = Path(root), set(online)
        self.lock = threading.Lock()
        self.limits = dict(web=650, identity=150, vector=350, model=180, seconds=7200,
                           tokens=2500000)
        self.limits.update(limits or {})
        self.started = time.monotonic()
        self.used = {name: 0 for name in self.limits}
        self.root.mkdir(exist_ok=True, parents=True)
        self.inflight = {}
        self.rechecked=set()
        self.log = self.root / 'requests.jsonl'
        self.reserved = 0
        self.run_calls = {k:0 for k in self.used}
        if self.log.exists():
            for line in self.log.read_bytes().splitlines():
                row = json.loads(line)
                self.used[row['service']] += 1
                self.used['tokens'] += row.get('tokens', 0)

    def call(self, service, fingerprint, action, reserve=0, refresh=False):
        with self.lock:
            lock = self.inflight.setdefault((service,fingerprint),threading.Lock())
        with lock:
            return self._call(service,fingerprint,action,reserve,refresh)

    def _call(self,service,fingerprint,action,reserve,refresh):
        path = self.root / service / fingerprint
        meta = path.with_suffix('.json')
        row=load(meta) if meta.exists() else None
        # Only successful bodies and redirects can suppress a later online retry.
        # Failed accesses remain visible during offline playback.
        if (row and service in self.online and service in ('web','identity')
                and row['status']>=400 and fingerprint not in self.rechecked):
            refresh=True
            self.rechecked.add(fingerprint)
        if row and not (refresh and service in self.online):
            data = path.read_bytes()
            if digest(data) != row['sha256']:
                # Separate batch jobs may have interleaved two responses to the
                # same request. Never use unverified content or silently fix the hash.
                raise ValueError('cache integrity failure')
            return dict(row, replay=True), data
        if service not in self.online:
            raise LookupError('cache_miss')
        with self.lock:
            if (self.used[service] >= self.limits[service] or
                time.monotonic()-self.started > self.limits['seconds'] or
                self.used['tokens'] + self.reserved + reserve > self.limits['tokens']):
                raise Limit(service)
            self.used[service] += 1
            self.run_calls[service] += 1
            self.reserved += reserve
        row = dict(service=service, id=fingerprint, at=datetime.now(timezone.utc).isoformat())
        try:
            details, data = action()
            row.update(details, sha256=digest(data))
            if row['status'] not in (429, 408, 202) and row['status'] < 500:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(f'.{os.getpid()}.{threading.get_ident()}.part')
                tmp.write_bytes(data)
                tmp.replace(path)
                save(meta, row)
            return row, data
        except Exception as exc:
            row['error'] = type(exc).__name__
            raise
        finally:
            with self.lock:
                self.reserved -= reserve
                self.used['tokens'] += row.get('tokens', 0)
                self.run_calls['tokens'] += row.get('tokens', 0)
                with self.log.open('a', encoding='utf8') as stream:
                    stream.write(json.dumps(row)+'\n')

    def fetch(self, url, service='web', refresh=False):
        seen = set()
        for _ in range(6):
            if url in seen:
                raise ValueError('redirect loop')
            seen.add(url)
            def get():
                u = urlsplit(url)
                if u.scheme != 'https' or u.username or u.port not in (None,443) or not u.hostname:
                    raise ValueError('public https required')
                if not all(ipaddress.ip_address(i[4][0]).is_global for i in socket.getaddrinfo(u.hostname,443)):
                    raise ValueError('private address')
                with requests.get(url, timeout=(6,14), stream=True, allow_redirects=False) as resp:
                    content = bytearray()
                    for piece in resp.iter_content(65536):
                        content.extend(piece)
                        if len(content) > 50000000:
                            raise ValueError('document too large')
                    return dict(url=url, status=resp.status_code, location=resp.headers.get('Location')), bytes(content)
            for retry in range(3):
                try:
                    row, data = self.call(service,key(url),get,refresh=refresh)
                    if row['status'] not in (202,408,429) and row['status'] < 500:
                        break
                except (requests.Timeout,requests.ConnectionError):
                    if retry==2:
                        raise
                if retry < 2:
                    time.sleep(2**retry)
            if not (300 <= row['status'] < 400 and row['location']):
                return row,data
            url = urljoin(url,row['location'])
        raise ValueError('too many redirects')

    def inference(self, vector, payload):
        name = 'EMBEDDING' if vector else 'DEEPSEEK'
        base = os.getenv(name+'_BASE_URL','https://api.siliconflow.cn/v1' if vector else 'https://api.deepseek.com')
        route = '/embeddings' if vector else '/chat/completions'
        url = base.rstrip('/')
        if not url.endswith(route):
            url += route
        if not url.startswith('https://'):
            raise ValueError('HTTPS required')
        service = 'vector' if vector else 'model'
        fingerprint = key([url,payload])

        def post():
            response = requests.post(url, json=payload, allow_redirects=False,
                headers={'Authorization':'Bearer '+secret(name)},timeout=(10,60 if vector else 120))
            response.raise_for_status()
            obj = response.json()
            if 'error' in obj or response.status_code != 200:
                raise ValueError('invalid service response')
            return dict(model=payload['model'], status=200, tokens=obj.get('usage',{}).get('total_tokens',0)), response.content

        for i in range(3):
            try:
                row, data = self.call(service,fingerprint,post,len(json.dumps(payload,ensure_ascii=False).encode())+payload.get('max_tokens',0))
                return json.loads(data),row
            except requests.HTTPError as exc:
                if exc.response.status_code not in (429,500,502,503,504) or i==2:
                    raise
            except (requests.Timeout,requests.ConnectionError):
                if i==2:
                    raise
            time.sleep(2**i)

    def embed(self, texts):
        import numpy as np
        result = []
        for i in range(0,len(texts),16):
            batch=texts[i:i+16]
            obj,_=self.inference(True,dict(model=os.getenv('EMBEDDING_MODEL','BAAI/bge-m3'),input=batch))
            rows=sorted(obj['data'],key=lambda x:x['index'])
            if [x['index'] for x in rows]!=list(range(len(batch))):
                raise ValueError('missing vector')
            result.extend(x['embedding'] for x in rows)
        matrix=np.asarray(result,dtype=np.float32)
        norms=np.linalg.norm(matrix,axis=1,keepdims=True)
        if not np.isfinite(matrix).all() or (norms==0).any():
            raise ValueError('invalid embedding')
        return matrix/norms

    def ask(self, prompt, inputs, thinking=False):
        req=dict(model=os.getenv('DEEPSEEK_MODEL','deepseek-v4-flash'),
                 messages=[dict(role='system',content=prompt),dict(role='user',content=json.dumps(inputs,ensure_ascii=False))],
                 response_format={'type':'json_object'},thinking={'type':'enabled' if thinking else 'disabled'},
                 max_tokens=4800 if thinking else 1500,temperature=0)
        obj,row=self.inference(False,req)
        if 'model' in self.online:
            save(self.root/'prompts'/(row['id']+'.json'),req)
        choice=obj['choices'][0]
        compact_retry=False
        if choice['finish_reason']=='length':
            # A runaway object does not benefit from repeating a longer identical prompt.
            # Keep the current passage and source profile intact; drop only document priors.
            partial = (choice.get('message') or {}).get('content') or ''
            if (isinstance(inputs, dict) and inputs.get('evidence_policy') and isinstance(partial, str)
                    and (partial.count('usage_labels') > 8 or re.search(r'(\w{3,24}_)\1{7}', partial))):
                compact = {k:v for k,v in inputs.items() if k not in
                           ('abstract','introduction_excerpt','related_occurrences','focus','table_rows','pdf')}
                from module_c.evidence_policy import RETRY_INSTRUCTIONS
                compact_retry=True
                req = dict(req, thinking={'type':'enabled'}, messages=[dict(role='system',content=RETRY_INSTRUCTIONS),
                                          dict(role='user',content=json.dumps(compact,ensure_ascii=False))])
            req = dict(req, max_tokens=10000)
            try:
                obj,row=self.inference(False,req)
            except LookupError as exc:
                # The original phase3 thinking retry used 9,000. This is a read-only
                # compatibility lookup: never perform another online model request.
                if 'model' in self.online or not thinking or str(exc) != 'cache_miss':
                    raise
                req = dict(req, max_tokens=9000)
                obj,row=self.inference(False,req)
            if 'model' in self.online:
                save(self.root/'prompts'/(row['id']+'.json'),req)
            choice=obj['choices'][0]
            if choice['finish_reason']=='length':
                raise ValueError('model response exceeded 10000 output tokens')
        if choice['finish_reason']!='stop':
            raise ValueError('incomplete response')
        result=parse_response(choice['message']['content'],req['response_format'])
        if compact_retry:
            from module_c.evidence_policy import decode_retry
            result=decode_retry(result)
        return result,row['id']
