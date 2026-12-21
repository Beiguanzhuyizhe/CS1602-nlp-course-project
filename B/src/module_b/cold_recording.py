"""Run-local response tape, including failures; no previous-run or offline-paper fallback."""
import json
from pathlib import Path
import threading
import time
from urllib.parse import urlsplit
import requests
from .core import digest,write,read,now


def recording_services(base):
    class Recorded(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            self.receipts=self.root/'receipts';self.receipt_lock=threading.Lock()
            self.host_locks={};self.last_request={};self.cooldown={}

        def fetch(self,url,service='web',refresh=False):
            key=digest(url.encode());meta=self.receipts/(key+'.json')
            if service not in self.online:
                if not meta.exists():raise LookupError('cache_miss_response_tape')
                tape=read(meta)
                if tape.get('error'):
                    cls={'Timeout':requests.Timeout,'ConnectTimeout':requests.ConnectTimeout,'ReadTimeout':requests.ReadTimeout,
                         'ConnectionError':requests.ConnectionError,'ValueError':ValueError,'LookupError':LookupError}.get(tape['error'],RuntimeError)
                    raise cls(tape.get('message','recorded technical failure'))
                raw=(self.receipts/tape['body']).read_bytes()
                if digest(raw)!=tape['sha256']:raise ValueError('response_tape_hash_mismatch')
                return dict(tape['row'],replay=True),raw
            host=urlsplit(url).hostname
            with self.receipt_lock:lock=self.host_locks.setdefault(host,threading.Lock())
            interval=1.1 if host=='api.semanticscholar.org' else .25 if host in ('api.openalex.org','api.archives-ouvertes.fr') else 0
            try:
                if interval:
                    with lock:
                        if self.cooldown.get(host,0)>time.monotonic():raise ValueError('provider_cooldown_after_429')
                        time.sleep(max(0,interval-(time.monotonic()-self.last_request.get(host,0))))
                        row,raw=super().fetch(url,service,refresh)
                        self.last_request[host]=time.monotonic()
                        if row['status']==429:self.cooldown[host]=time.monotonic()+60
                else:row,raw=super().fetch(url,service,refresh)
                sha=digest(raw);self.receipts.mkdir(parents=True,exist_ok=True)
                with self.receipt_lock:
                    (self.receipts/sha).write_bytes(raw)
                    write(meta,dict(request_url=url,row=row,sha256=sha,body=sha,recorded_at=now()))
                return row,raw
            except Exception as exc:
                self.receipts.mkdir(parents=True,exist_ok=True)
                with self.receipt_lock:write(meta,dict(request_url=url,error=type(exc).__name__,message=str(exc)[:300],recorded_at=now()))
                raise
    return Recorded
