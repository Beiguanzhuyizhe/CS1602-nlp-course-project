import json
import os
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from discovery.models import Provenance, Spec
from discovery.pipeline import run
from discovery.providers import OpenAlex
from discovery.transport import DiscoveryError, Transport


PROVENANCE = Provenance(source='test', url='https://example.org/',
                        retrieved_at='2026-12-21T00:00:00Z', sha256='0' * 64,
                        cache_key='fixture', retrieval_mode='cache')


class PagingFallbackTests(unittest.TestCase):
    def test_cursor_denial_restarts_bounded_page_paging_without_duplicate_rows(self):
        for offline, key in ((False, ''), (True, ''), (True, 'configured-later')):
            with self.subTest(offline=offline, key=bool(key)), patch.dict(os.environ, {'OPENALEX_API_KEY': key}):
                class HTTP:
                    calls = []

                    def fetch(this, url, params, **kwargs):
                        this.calls.append(dict(params))
                        if params.get('cursor') == 'next':
                            message = 'Offline cache miss: cursor' if offline else 'HTTP 401 cursor'
                            raise DiscoveryError(message)
                        start = (params.get('page', 1) - 1) * params['per-page']
                        rows = [{'id': str(i)} for i in range(start, start + params['per-page'])]
                        return {'results': rows, 'meta': {'count': 500, 'next_cursor': 'next'}}, PROVENANCE

                http = HTTP()
                http.offline = offline
                provider = OpenAlex(http)
                rows = provider.citations('W1', 350)
                self.assertEqual([x[0]['id'] for x in rows], [str(i) for i in range(350)])
                self.assertEqual([x['page'] for x in http.calls if 'page' in x], [1, 2])
                self.assertEqual(provider.pages[0]['pagination'], 'page')
                self.assertFalse(provider.pages[0]['complete'])
                self.assertEqual(len(http.calls), 4)

    def test_paging_fallback_preserves_authentication_errors_and_depth_limit(self):
        for key, limit, message in [('configured-key', 300, 'HTTP 401 cursor'),
                                    ('', 10001, 'HTTP 401 cursor'),
                                    ('', 300, 'HTTP 403 denied')]:
            with self.subTest(key=bool(key), limit=limit, message=message):
                class HTTP:
                    calls = 0

                    def fetch(this, *args, **kwargs):
                        this.calls += 1
                        raise DiscoveryError(message)

                http = HTTP()
                with patch.dict(os.environ, {'OPENALEX_API_KEY': key}):
                    with self.assertRaises(DiscoveryError):
                        OpenAlex(http).citations('W1', limit)
                self.assertEqual(http.calls, 1)

    def test_successful_provider_switch_marks_previous_failure_resolved(self):
        homepage = 'https://example.org/'
        paper = {'id': 'https://openalex.org/W1', 'display_name': 'A Paper',
                 'publication_year': 2020, 'cited_by_count': 5,
                 'authorships': [{'author': {'id': 'https://openalex.org/A1', 'display_name': 'Test Scholar'}}]}
        citing = dict(paper, id='https://openalex.org/W2', display_name='Later Paper', publication_year=2024,
                      authorships=[{'author': {'id': 'https://openalex.org/A2', 'display_name': 'Another Scholar'}}])

        def fetch(http, url, **kwargs):
            if url == homepage:
                return ('Test Scholar Shanghai Jiao Tong University A Paper '
                        '<a href="https://www.semanticscholar.org/author/Test/123">S2</a>'), PROVENANCE
            if '/author/123' in url:
                raise DiscoveryError('HTTP 429 Semantic Scholar')
            if 'api.openalex.org/authors' in url:
                return {'results': [{'id': 'https://openalex.org/A1', 'display_name': 'Test Scholar',
                                     'homepage': homepage}]}, PROVENANCE
            if 'api.openalex.org/works' in url:
                rows = [citing] if 'cites:' in url else [paper]
                return {'results': rows, 'meta': {'count': 1}}, PROVENANCE
            raise AssertionError(url)

        with TemporaryDirectory() as tmp, patch.dict(os.environ, {'OPENALEX_API_KEY': ''}):
            root = Path(tmp)
            spec = Spec(slug='test', scholar_name='test', english_name='Test Scholar', homepage=homepage,
                        anchor_titles=['A Paper'], as_of=date(2026, 12, 21), provider='auto',
                        representatives=1, candidates_per_work=1)
            path = root / 'spec.json'
            path.write_text(spec.model_dump_json(), encoding='utf-8')
            with patch.object(Transport, 'fetch', fetch):
                manifest, coverage = run(path, root / 'out', root / 'cache')
            self.assertEqual(manifest['status'], 'completed')
            self.assertEqual(coverage['errors'][0]['resolved_by'], 'openalex')
            self.assertEqual(coverage['selected_citation_edges'], 1)
            self.assertEqual(json.loads((root / 'out/replay_cache/replay_context.json').read_text())['provider'], 'openalex')

    def test_citation_rate_limit_switches_provider_for_the_same_doi(self):
        homepage = 'https://example.org/'

        def fetch(http, url, **kwargs):
            if url == homepage:
                return ('Test Scholar Shanghai Jiao Tong University A Paper '
                        '<a href="https://www.semanticscholar.org/author/Test/123">S2</a>'), PROVENANCE
            if url.endswith('/author/123'):
                return {'authorId': '123', 'name': 'Test Scholar', 'homepage': homepage}, PROVENANCE
            if '/author/123/papers' in url:
                return {'data': [{'paperId': 'p1', 'title': 'A Paper', 'year': 2020,
                                  'externalIds': {'DOI': '10.1234/target'},
                                  'authors': [{'authorId': '123', 'name': 'Test Scholar'}]}]}, PROVENANCE
            if '/paper/p1/citations' in url:
                raise DiscoveryError('HTTP 429 citations')
            if url.endswith('/works/https://doi.org/10.1234/target'):
                return {'id': 'https://openalex.org/W1', 'doi': 'https://doi.org/10.1234/target',
                        'display_name': 'A Paper', 'authorships': [{'author': {
                            'id': 'https://openalex.org/A1', 'display_name': 'Test Scholar'}}]}, PROVENANCE
            if 'api.openalex.org/works' in url and 'cites:W1' in url:
                return {'results': [{'id': 'https://openalex.org/W2', 'display_name': 'Later Paper',
                                     'publication_year': 2024, 'authorships': [{'author': {
                                         'id': 'https://openalex.org/A2', 'display_name': 'Other Scholar'}}]},
                                    {'id': 'https://openalex.org/W3', 'display_name': 'Self Citation',
                                     'publication_year': 2024, 'authorships': [{'author': {
                                         'id': 'https://openalex.org/A1', 'display_name': 'Test Scholar'}}]}],
                        'meta': {'count': 2}}, PROVENANCE
            raise AssertionError(url)

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = Spec(slug='test', scholar_name='test', english_name='Test Scholar', homepage=homepage,
                        anchor_titles=['A Paper'], as_of=date(2026, 12, 21), provider='auto',
                        representatives=1, candidates_per_work=1)
            path = root / 'spec.json'
            path.write_text(spec.model_dump_json(), encoding='utf-8')
            with patch.object(Transport, 'fetch', fetch), patch.dict(os.environ, {'OPENALEX_API_KEY': ''}):
                manifest, coverage = run(path, root / 'out', root / 'cache')
            self.assertEqual(manifest['status'], 'completed')
            edge = json.loads((root / 'out/raw/candidates.jsonl').read_text())
            self.assertEqual(edge['target_work_id'], 'doi:10.1234/target')
            self.assertEqual(edge['source_edge']['provider'], 'openalex')
            self.assertEqual(edge['source_edge']['target_provider_id'], 'W1')
            self.assertEqual(coverage['errors'][0]['resolved_by'], 'openalex')
            self.assertEqual(edge['citing_work_id'], 'openalex:W2')


if __name__ == '__main__':
    unittest.main()
