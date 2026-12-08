"""Bounded HTTP, secret-free content cache, provenance and exact offline replay."""
from __future__ import annotations
import hashlib, json, os, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import requests
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter
from .models import Provenance

def now():
    return datetime.now(timezone.utc).isoformat()

SECRET_KEYS = {"api_key", "apikey", "key", "token", "access_token"}

def public_url(url):
    s = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(s.query, keep_blank_values=True) if k.lower() not in SECRET_KEYS]
    return urlunsplit((s.scheme, s.netloc, s.path, urlencode(sorted(q)), ""))

class DiscoveryError(RuntimeError):
    pass

class TemporaryHTTP(DiscoveryError):
    pass

class BudgetExceeded(DiscoveryError):
    pass

class Transport:
    def __init__(self, cache_dir, *, offline=False, max_requests=80, max_seconds=600,
                 event=None, session=None, interval=1.2):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self.max_requests, self.max_seconds = max_requests, max_seconds
        self.event = event or (lambda *a, **kw: None)
        self.session = session or requests.Session()
        self.interval = interval
        self.start = time.monotonic()
        self.calls, self.hits = 0, 0
        self.last_request = {}
        self.used = {}

    def fetch(self, url, *, params=None, source="web", json_response=True):
        # Prepared URL contains no key; cache and logs never store credentials.
        u = requests.Request("GET", url, params=params).prepare().url
        u = public_url(u)
        key = hashlib.sha256(u.encode()).hexdigest()
        body_path = self.cache_dir / (key + ".body")
        meta_path = self.cache_dir / (key + ".json")
        if body_path.exists() and meta_path.exists():
            body = body_path.read_bytes()
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if hashlib.sha256(body).hexdigest() != meta["sha256"]:
                raise DiscoveryError("Cache integrity failure: " + key)
            self.hits += 1
            mode = "cache"
        else:
            if self.offline:
                raise DiscoveryError("Offline cache miss: " + u)
            headers = {"User-Agent": "ScholarDiscoveryA/0.1 academic-course-project"}
            query = {}
            host = urlsplit(u).hostname
            if host == "api.openalex.org" and os.getenv("OPENALEX_API_KEY"):
                query["api_key"] = os.environ["OPENALEX_API_KEY"]
            if host == "api.semanticscholar.org" and os.getenv("S2_API_KEY"):
                headers["x-api-key"] = os.environ["S2_API_KEY"]
            if os.getenv("CONTACT_EMAIL"):
                headers["User-Agent"] += " contact:" + os.environ["CONTACT_EMAIL"]
            for attempt in Retrying(stop=stop_after_attempt(3),
                                    wait=wait_exponential_jitter(initial=1, max=8),
                                    retry=retry_if_exception_type(TemporaryHTTP), reraise=True):
                with attempt:
                    if self.calls >= self.max_requests or time.monotonic() - self.start >= self.max_seconds:
                        raise BudgetExceeded("HTTP request/time budget exhausted")
                    delay = self.interval - (time.monotonic() - self.last_request.get(host, 0))
                    if delay > 0:
                        time.sleep(delay)
                    self.calls += 1
                    self.last_request[host] = time.monotonic()
                    self.event("http_request", {"url": u, "attempt": attempt.retry_state.attempt_number},
                               "Fetch public source within budget", {})
                    try:
                        remaining = max(0.1, self.max_seconds - (time.monotonic() - self.start))
                        r = self.session.get(u, params=query, headers=headers, timeout=min(25, remaining))
                    except requests.RequestException as e:
                        # Exception text can contain authenticated URLs, so expose only its type.
                        raise TemporaryHTTP(type(e).__name__ + " fetching " + u) from None
                    if r.status_code == 429 or r.status_code >= 500:
                        raw = r.headers.get("Retry-After", "0")
                        try:
                            delay = float(raw)
                        except ValueError:
                            delay = 0
                        self.event("http_retry", {"url": u, "status": r.status_code},
                                   "Rate limit or upstream failure", {"retry_after": raw})
                        if delay > 30:
                            raise DiscoveryError("Long Retry-After; stop this provider: " + u)
                        if delay > 0:
                            time.sleep(delay)
                        raise TemporaryHTTP("HTTP " + str(r.status_code) + " " + u)
                    if not r.ok:
                        raise DiscoveryError("HTTP " + str(r.status_code) + " " + u)
                    body = r.content
                    if json_response:
                        try:
                            json.loads(body)
                        except (ValueError, UnicodeError):
                            raise DiscoveryError("Invalid JSON from " + u) from None
                    meta = dict(url=u, retrieved_at=now(), sha256=hashlib.sha256(body).hexdigest(),
                                status=r.status_code, content_type=r.headers.get("Content-Type"))
                    body_path.write_bytes(body)
                    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            mode = "online"
        provenance = Provenance(source=source, url=u, retrieved_at=meta["retrieved_at"],
                                sha256=meta["sha256"], cache_key=key, retrieval_mode=mode)
        self.used[key] = provenance.model_dump()
        return (json.loads(body) if json_response else body.decode("utf-8", errors="replace")), provenance
