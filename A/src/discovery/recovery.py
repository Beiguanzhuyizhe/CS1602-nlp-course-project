"""Bounded public-fulltext recovery. B supplies document parsing and identity checks."""
from collections import deque
from dataclasses import asdict, dataclass
import re
import time
from urllib.parse import urlsplit, urlunsplit

from .transport import BudgetExceeded
from .versions import discover, publisher_urls


@dataclass(frozen=True)
class RecoveryPolicy:
    max_steps: int = 24
    max_document_requests: int = 12
    max_retries: int = 1
    max_seconds: int = 300

    def __post_init__(self):
        for name, maximum in (('max_steps', 100), ('max_document_requests', 50),
                              ('max_retries', 2), ('max_seconds', 1800)):
            value = getattr(self, name)
            minimum = 0 if name == 'max_retries' else 1
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError('Invalid recovery policy: ' + name)


def _url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        return None
    return urlunsplit(('https', parsed.netloc.lower(), parsed.path or '/', parsed.query, ''))


def _failure(error):
    message = str(error).casefold()
    if 'cache_miss' in message or 'offline cache miss' in message:
        return 'cache_miss'
    if message in ('challenge', 'access_page'):
        return 'access_denied'
    if 'identity' in message or 'unconfirmed title' in message:
        return 'identity_mismatch'
    if any(word in message for word in ('timeout', 'timed out', 'connection', 'temporar')):
        return 'transient_error'
    return 'parse_error'


class _Recovery:
    def __init__(self, work, fetch, inspect, policy, hints, excluded, initial_failure, extra_sources):
        self.work, self.fetch, self.inspect, self.policy = work, fetch, inspect, policy
        self.started = time.monotonic()
        self.steps = self.document_requests = 0
        self.trace, self.queue, self.seen, self.queued = [], deque(), {}, set()
        self.excluded = set(excluded)
        self.stop_reason = None
        self.failure = initial_failure
        self.cache_miss = self.duplicate = False
        self.extra_sources = dict(extra_sources or {})
        self.metadata = deque(('openalex', 's2', 'crossref', 'title', 'related', 'arxiv', 'openaire'))
        self.metadata.extend(self.extra_sources)
        ids = work.get('external_ids') or {}
        arxiv = ids.get('arxiv') or (ids.get('doi') or '').removeprefix('10.48550/arxiv.')
        self.history = bool(re.fullmatch(r'\d{4}\.\d{4,5}(?:v\d+)?', arxiv))
        for url in hints:
            self.enqueue(url, 'reviewed_public_source')
        # Existing PDFs without a usable citation need a different version first.
        if initial_failure not in ('citation_not_found', 'context_unresolved'):
            for url in publisher_urls(work):
                self.enqueue(url, 'publisher:doi')
            for url in work.get('fulltext_urls', []):
                self.enqueue(url, 'handoff')

    def enqueue(self, value, reason, priority=False):
        url = _url(value)
        if url and url not in self.queued and url not in self.seen:
            self.queued.add(url)
            item = (url, reason)
            self.queue.appendleft(item) if priority else self.queue.append(item)

    def request(self, url, state, reason):
        if self.steps >= self.policy.max_steps:
            self.stop_reason = 'step_limit'
            raise BudgetExceeded(self.stop_reason)
        if time.monotonic() - self.started >= self.policy.max_seconds:
            self.stop_reason = 'time_limit'
            raise BudgetExceeded(self.stop_reason)
        self.steps += 1
        entry = dict(step=self.steps, state=state, url=url, reason=reason)
        self.trace.append(entry)
        try:
            source, body = self.fetch(url)
            entry.update(status=source['status'], source=source.get('id'), final_url=source.get('url', url))
            return source, body, entry
        except Exception as error:
            if isinstance(error, BudgetExceeded) or type(error).__name__ == 'Limit':
                self.stop_reason = self.stop_reason or 'global_budget'
                entry.update(error=type(error).__name__, failure=self.stop_reason, next_state='stop')
                raise BudgetExceeded(self.stop_reason) from error
            entry.update(error=type(error).__name__, failure=_failure(error), next_state='next_source')
            self.cache_miss |= entry['failure'] == 'cache_miss'
            raise

    def discover(self):
        if self.history:
            self.history = False
            providers, state = (), 'discover_history'
        elif self.metadata:
            providers, state = (self.metadata.popleft(),), 'discover_versions'
        else:
            return False

        def metadata_fetch(url):
            source, body, entry = self.request(url, state, providers[0] if providers else 'arxiv_history')
            entry['next_state'] = 'inspect_metadata'
            return source, body

        if providers and providers[0] in self.extra_sources:
            links, metadata = self.extra_sources[providers[0]](self.work, metadata_fetch, providers=providers)
        else:
            links, metadata = discover(self.work, metadata_fetch, providers=providers, include_history=not providers)
        self.trace.extend(dict(item, action='metadata_result', state='inspect_metadata',
                               next_state='fetch_document' if links else 'discover_versions') for item in metadata)
        for url, reason in links.items():
            if not providers and reason != 'history':
                continue
            self.enqueue(url, reason)
        return True

    def finish(self, status, **fields):
        return dict(status=status, stop_reason=self.stop_reason, steps=self.steps,
                    document_requests=self.document_requests, policy=asdict(self.policy),
                    elapsed_seconds=round(time.monotonic() - self.started, 3),
                    initial_failure=self.failure, trace=self.trace, **fields)

    def run(self):
        while True:
            if self.steps >= self.policy.max_steps:
                self.stop_reason = 'step_limit'
                break
            if time.monotonic() - self.started >= self.policy.max_seconds:
                self.stop_reason = 'time_limit'
                break
            if self.document_requests >= self.policy.max_document_requests:
                self.stop_reason = 'document_limit'
                break
            if not self.queue:
                try:
                    if self.discover():
                        continue
                except BudgetExceeded:
                    break
                self.stop_reason = 'sources_exhausted'
                break
            url, reason = self.queue.popleft()
            self.queued.discard(url)
            attempt = self.seen.get(url, 0)
            self.seen[url] = attempt + 1
            self.document_requests += 1
            entry = None
            try:
                source, body, entry = self.request(url, 'retry_document' if attempt else 'fetch_document', reason)
                status = source['status']
                if status != 200 or not body:
                    failure = ('transient_error' if status in (202,408,425,429,500,502,503,504) else
                               'access_denied' if status in (401,403) else 'empty_response' if not body else 'http_error')
                    entry.update(failure=failure, next_state='next_source')
                elif source['sha256'] in self.excluded:
                    self.duplicate = True
                    entry.update(failure='duplicate_document', next_state='next_source')
                    continue
                else:
                    result = self.inspect(body, source)
                    if result.get('index') is not None:
                        entry['next_state'] = 'complete'
                        self.stop_reason = 'verified_fulltext'
                        return self.finish('parsed', index=result['index'], source=source)
                    failure = _failure(result.get('error', 'unsupported_document'))
                    entry.update(kind=result.get('kind'), error=result.get('error'), failure=failure)
                    before = len(self.queue)
                    if failure != 'identity_mismatch':
                        for link in reversed(result.get('links', [])[:4]):
                            self.enqueue(link, 'repository_attachment', priority=True)
                    entry['next_state'] = ('follow_attachment' if len(self.queue)>before else
                                           'next_source' if self.queue else 'discover_versions')
                    continue
            except BudgetExceeded:
                break
            except Exception as error:
                failure = _failure(error)
                entry = self.trace[-1]
                entry.update(error=type(error).__name__, failure=failure, next_state='next_source')
                self.cache_miss |= failure == 'cache_miss'
            if failure == 'transient_error' and attempt < self.policy.max_retries:
                self.queue.append((url, reason))
                self.queued.add(url)
                entry['next_state'] = 'retry_document'
        status = ('cache_miss' if self.cache_miss else 'budget' if self.stop_reason in
                  ('step_limit','document_limit','global_budget','time_limit') else
                  'duplicate_only' if self.duplicate else 'no_verified_fulltext')
        return self.finish(status)


def recover(work, fetch, inspect, *, hints=(), excluded=(), initial_failure='fulltext_missing', policy=None, extra_sources=None):
    """Return the existing B result shape plus state transitions and shared action counters."""
    return _Recovery(work, fetch, inspect, policy or RecoveryPolicy(), hints, excluded, initial_failure, extra_sources).run()
