import hashlib
import json
import unittest
from unittest.mock import Mock, patch

from discovery.recovery import RecoveryPolicy, recover
from discovery.transport import BudgetExceeded


WORK = dict(work_id='paper', title='An Original Attention Method', year=2022,
            authors=[{'name': 'Ada Lin'}], external_ids={'doi': '10.1234/paper'}, fulltext_urls=[])


def response(url, body=b'full text', status=200):
    return dict(url=url, id=hashlib.sha256(url.encode()).hexdigest(),
                sha256=hashlib.sha256(body).hexdigest(), status=status), body


def inspect(body, source):
    return dict(index={'text': body.decode()}, kind='pdf', links=[])


class RecoveryTests(unittest.TestCase):
    def test_success_stops_before_metadata_queries(self):
        fetch = Mock(side_effect=response)
        result = recover(WORK, fetch, inspect, hints=['https://example.edu/paper.pdf'])
        self.assertEqual(result['status'], 'parsed')
        self.assertEqual(result['stop_reason'], 'verified_fulltext')
        self.assertEqual(result['steps'], 1)
        fetch.assert_called_once_with('https://example.edu/paper.pdf')

    def test_access_denial_switches_to_discovery_and_download(self):
        def fetch(url):
            if url == 'https://closed.example/paper':
                return response(url, b'denied', 403)
            if url == 'https://api.openalex.org/works/https://doi.org/10.1234/paper':
                body = json.dumps(dict(doi='https://doi.org/10.1234/paper',
                                       locations=[{'pdf_url': 'https://open.example/paper.pdf'}])).encode()
                return response(url, body)
            if url == 'https://open.example/paper.pdf':
                return response(url)
            return response(url, b'', 404)

        result = recover(WORK, fetch, inspect, hints=['https://closed.example/paper'])
        self.assertEqual(result['source']['url'], 'https://open.example/paper.pdf')
        self.assertTrue(any(t.get('failure') == 'access_denied' for t in result['trace']))
        self.assertTrue(any(t.get('state') == 'discover_versions' for t in result['trace']))

    def test_transient_failure_retries_once_and_counts_both_steps(self):
        url = 'https://example.edu/paper.pdf'
        fetch = Mock(side_effect=[response(url, b'busy', 429), response(url)])
        result = recover(WORK, fetch, inspect, hints=[url])
        self.assertEqual(result['status'], 'parsed')
        self.assertEqual(result['steps'], 2)
        self.assertEqual(fetch.call_count, 2)

    def test_attachment_loop_is_deduplicated_and_step_limit_stops_all_providers(self):
        fetch = Mock(side_effect=response)
        def landing(body, source):
            return dict(kind='abstract', error='html_abstract_or_unsupported_layout',
                        links=[source['url']+'#again', 'https://example.edu/b', 'https://example.edu/a'])
        result = recover(WORK, fetch, landing, hints=['https://example.edu/a'],
                         policy=RecoveryPolicy(max_steps=3))
        self.assertLessEqual(fetch.call_count, 3)
        self.assertEqual(result['steps'], fetch.call_count)
        self.assertEqual(result['stop_reason'], 'step_limit')
        self.assertEqual(sum(c.args[0] == 'https://example.edu/a' for c in fetch.call_args_list), 1)

    def test_identity_rejection_does_not_follow_attachments(self):
        url = 'https://example.edu/wrong'
        def reject(body, source):
            return dict(kind='html', error='html_identity_mismatch', links=['https://example.edu/wrong.pdf'])
        fetch = Mock(side_effect=response)
        result = recover(WORK, fetch, reject, hints=[url], policy=RecoveryPolicy(max_steps=2))
        self.assertEqual(result['stop_reason'], 'step_limit')
        self.assertNotIn('https://example.edu/wrong.pdf', [c.args[0] for c in fetch.call_args_list])

    def test_global_budget_exhaustion_stops_immediately(self):
        fetch = Mock(side_effect=BudgetExceeded('web'))
        result = recover(WORK, fetch, inspect, hints=['https://example.edu/a'])
        self.assertEqual(result['stop_reason'], 'global_budget')
        self.assertEqual(fetch.call_count, 1)

    def test_budget_stop_records_the_terminal_transition(self):
        result = recover(WORK, Mock(side_effect=BudgetExceeded('web')), inspect,
                         hints=['https://example.edu/a'])
        self.assertEqual(result['trace'][-1]['next_state'], 'stop')
        self.assertEqual(result['trace'][-1]['failure'], 'global_budget')

    def test_parser_key_error_is_not_reported_as_an_offline_cache_miss(self):
        def broken_parser(body, source):
            raise KeyError('missing parser field')
        result = recover(WORK, Mock(side_effect=response), broken_parser,
                         hints=['https://example.edu/a'], policy=RecoveryPolicy(max_steps=1))
        self.assertEqual(result['status'], 'budget')
        self.assertEqual(result['trace'][0]['failure'], 'parse_error')

    def test_blocked_html_is_classified_as_access_denial(self):
        result = recover(WORK, Mock(side_effect=response),
                         lambda *_: {'kind': 'challenge', 'error': 'challenge', 'links': []},
                         hints=['https://example.edu/a'], policy=RecoveryPolicy(max_steps=1))
        self.assertEqual(result['trace'][0]['failure'], 'access_denied')

    def test_cache_miss_remains_distinct_from_no_public_fulltext(self):
        fetch = Mock(side_effect=LookupError('cache_miss'))
        result = recover(WORK, fetch, inspect, policy=RecoveryPolicy(max_steps=2))
        self.assertEqual(result['status'], 'cache_miss')
        self.assertEqual(result['stop_reason'], 'step_limit')
        self.assertLessEqual(fetch.call_count, 2)

    def test_document_limit_stops_before_requesting_more_metadata(self):
        def reject(body, source):
            raise ValueError('unconfirmed title, authors or incomplete PDF')
        fetch = Mock(side_effect=response)
        result = recover(WORK, fetch, reject, hints=['https://example.edu/a', 'https://example.edu/b'],
                         policy=RecoveryPolicy(max_document_requests=1))
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(result['stop_reason'], 'document_limit')

    def test_elapsed_time_and_policy_validation(self):
        with patch('discovery.recovery.time.monotonic', side_effect=[0, 301, 301]):
            fetch = Mock()
            result = recover(WORK, fetch, inspect, hints=['https://example.edu/a'])
        self.assertEqual(result['stop_reason'], 'time_limit')
        fetch.assert_not_called()
        for value in (0, -1, True, 101):
            with self.subTest(value=value), self.assertRaises(ValueError):
                RecoveryPolicy(max_steps=value)

    def test_missing_citation_prioritises_history_before_same_pdf(self):
        work = dict(WORK, external_ids={'arxiv': '2201.12345'},
                    fulltext_urls=['https://arxiv.org/pdf/2201.12345'])
        calls = []
        def fetch(url):
            calls.append(url)
            if '/abs/' in url:
                return response(url, b'[v1] [v2]')
            return response(url)
        result = recover(work, fetch, inspect, initial_failure='citation_not_found')
        self.assertEqual(result['status'], 'parsed')
        self.assertEqual(calls, ['https://arxiv.org/abs/2201.12345', 'https://arxiv.org/pdf/2201.12345v1'])


if __name__ == '__main__':
    unittest.main()
