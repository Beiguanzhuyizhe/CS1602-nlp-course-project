"""Explicit local-session connection checks before any online investigation."""
import importlib.util
import json
import math
import os
import sys
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from credentials import read_key, validate_key
from doctor import grobid_check, file_checks

PROVIDERS = ('DEEPSEEK', 'EMBEDDING')
TTL = 15 * 60


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe(name, value):
    vector = name == 'EMBEDDING'
    default = 'https://api.siliconflow.cn/v1' if vector else 'https://api.deepseek.com'
    base = os.getenv(name + '_BASE_URL', default).rstrip('/')
    route = '/embeddings' if vector else '/chat/completions'
    endpoint = base if base.endswith(route) else base + route
    url = urlsplit(endpoint)
    if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError('endpoint')
    model = os.getenv(name + '_MODEL', 'BAAI/bge-m3' if vector else 'deepseek-v4-flash')
    payload = dict(model=model, input=['connection check']) if vector else dict(
        model=model, messages=[dict(role='user', content='Reply OK.')],
        max_tokens=4, thinking={'type':'disabled'})
    request = Request(endpoint, data=json.dumps(payload).encode(), method='POST', headers={
        'Authorization': 'Bearer ' + value, 'Content-Type': 'application/json'})
    with build_opener(NoRedirect()).open(request, timeout=12) as response:
        data = json.loads(response.read(1024 * 1024))
    if 'error' in data:
        raise ValueError('response')
    if vector:
        embedding = data.get('data', [{}])[0].get('embedding', [])
        if not embedding or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in embedding) or not any(embedding):
            raise ValueError('response')
    elif not data.get('choices') or not isinstance(data['choices'][0].get('message'), dict):
        raise ValueError('response')


def runtime_status():
    checks = [dict(name='python', ok=sys.version_info >= (3, 11), hint='使用 Python 3.12。')]
    for name in ('requests', 'numpy', 'lxml', 'fitz', 'pydantic', 'discovery', 'module_b', 'module_c'):
        checks.append(dict(name=name, ok=importlib.util.find_spec(name) is not None,
                           hint='在仓库根目录执行 python -m pip install -e ./A -e ./B -e ./C numpy'))
    checks.extend(x for x in file_checks() if not x.get('optional'))
    checks.append(grobid_check(os.getenv('GROBID_URL', 'http://localhost:8070')))
    return checks


class Connections:
    def __init__(self):
        self.lock = threading.RLock()
        self.keys = {}
        self.states = {}

    def reset(self):
        with self.lock:
            self.keys.clear()
            self.states.clear()

    def snapshot(self):
        with self.lock:
            rows = []
            for name in PROVIDERS:
                row = dict(self.states.get(name, {}))
                if row.get('verified_at', 0) + TTL < time.monotonic():
                    self.keys.pop(name, None)
                    row = {}
                if not row:
                    try:
                        read_key(name)
                        status, message = 'unchecked', '检测到本机凭据，需验证连接。'
                    except (KeyError, OSError, ValueError):
                        status, message = 'missing', '尚未配置可用凭据，请输入或检查本机密钥文件。'
                    row = dict(status=status, message=message)
                rows.append(dict(provider=name, status=row['status'], message=row['message']))
            return rows

    def verify(self, name, value=''):
        if name not in PROVIDERS or not isinstance(value, str):
            raise ValueError('provider')
        with self.lock:
            self.keys.pop(name, None)
            status, message = 'invalid', '密钥格式不正确，请检查是否完整复制。'
            try:
                value = validate_key(value) if value.strip() else read_key(name)
                probe(name, value)
                self.keys[name] = value
                status, message = 'verified', '连接验证通过，可用于当前会话。'
            except HTTPError as exc:
                status, message = {
                    401: ('invalid', '密钥认证失败，请重新输入。'),
                    403: ('invalid', '此密钥没有访问权限，请检查提供方权限。'),
                    402: ('quota', '账户余额不足，请检查提供方账户。'),
                    429: ('quota', '达到速率或额度限制，请稍后重新验证。'),
                }.get(exc.code, ('unavailable', '模型服务暂不可用或模型配置有误，请检查后重试。'))
            except (URLError, TimeoutError, OSError):
                status, message = 'unavailable', '连接超时或网络不可用，请检查网络后重试。'
            except (ValueError, KeyError, TypeError, IndexError):
                pass
            # Provider responses and exception text may contain credentials; never expose them.
            self.states[name] = dict(status=status, message=message, verified_at=time.monotonic())
            return dict(provider=name, status=status, message=message)

    def readiness(self):
        credentials = self.snapshot()
        checks = runtime_status()
        return dict(credentials=credentials, checks=checks,
                    ready=all(x['status'] == 'verified' for x in credentials) and all(x['ok'] for x in checks))

    def environment(self):
        with self.lock:
            if any(x['status'] != 'verified' for x in self.snapshot()):
                raise ValueError('connections need verification')
            env = os.environ.copy()
            for name, value in self.keys.items():
                env[name + '_API_KEY'] = value
            return env


CONNECTIONS = Connections()
