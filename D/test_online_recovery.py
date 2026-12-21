import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import investigate
from module_c.scholar import audit
from services import Services, Limit


class OnlineRecoveryTests(unittest.TestCase):
    def test_author_without_database_id_is_still_audited(self):
        actor = {'name': 'Example Scholar', 'author_id': None, 'external_ids': {}}
        work = {'work_id': 'paper', 'year': 2025, 'external_ids': {}, 'authors': [actor]}
        doc = {'document_id': 'document', 'source_url': 'https://example.org/paper.pdf'}
        fetch = Mock(side_effect=AssertionError('No author identifier to query'))
        result = audit(work, doc, '', {}, fetch, count=None)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['name'], actor['name'])
        self.assertIsNone(result[0]['id'])
        self.assertEqual(result[0]['status'], 'unavailable')
        fetch.assert_not_called()

    def test_integrated_fulltext_recovery_returns_bounded_state_transitions(self):
        work = {'work_id': 'work', 'title': 'Example paper', 'authors': [{'name': 'A Author'}],
                'external_ids': {'doi': '10.1234/example'}, 'fulltext_urls': []}
        source = {'url': 'https://repository.example/paper.pdf', 'id': 'test-source',
                  'status': 200, 'sha256': 'document-hash'}
        responses = {
            'https://closed.example/paper': ({'url': 'https://closed.example/paper',
                                              'id': 'denied', 'status': 403}, b'access denied'),
            'https://api.openalex.org/works/https://doi.org/10.1234/example':
                ({'status': 200, 'id': 'metadata'}, json.dumps({
                    'doi': 'https://doi.org/10.1234/example',
                    'locations': [{'landing_page_url': 'https://open.example/article'}]}).encode()),
            'https://open.example/article':
                ({'status': 200, 'id': 'landing', 'sha256': 'landing-hash',
                  'url': 'https://open.example/article'},
                 b'<title>Repository</title><meta name="citation_pdf_url" content="/paper.pdf">'),
            'https://open.example/paper.pdf': (source, b'%PDF-verified'),
        }
        with TemporaryDirectory() as temp:
            app = Mock(works={'work': work}, hints={'work': ['https://closed.example/paper']},
                       root=Path(temp), s=Services(temp, ['web']), pdf_dir=None, docs={}, package=Path(temp))
            candidate = {'candidate_id': 'C1', 'citing_work_id': 'work',
                         'status': 'fulltext_missing', 'document_ids': []}
            with (patch('investigate.records', return_value=[candidate]),
                  patch.object(app.s, 'fetch', side_effect=lambda url: responses[url]) as fetch,
                  patch('module_b.alternates.check_pdf', return_value={'text': 'complete fulltext'}) as parser):
                totals = investigate.Investigation.recover(app)
            output = json.loads((Path(temp) / 'recovery/C1.json').read_text(encoding='utf-8'))
        self.assertEqual(totals, {'parsed': 1})
        self.assertEqual(output['status'], 'parsed')
        self.assertEqual(output['document_requests'], 3)
        self.assertEqual(output['steps'], 4)
        self.assertEqual(fetch.call_count, 4)
        parser.assert_called_once_with(work, b'%PDF-verified')
        self.assertEqual(output['stop_reason'], 'verified_fulltext')
        self.assertEqual(output['trace'][0]['failure'], 'access_denied')
        self.assertEqual(output['trace'][-1]['next_state'], 'complete')

    def test_global_service_budget_stops_the_integrated_recovery(self):
        with TemporaryDirectory() as temp:
            work = {'work_id': 'work', 'title': 'Paper', 'authors': [],
                    'external_ids': {}, 'fulltext_urls': []}
            app = Mock(works={'work': work}, hints={'work': ['https://closed.example/paper']},
                       root=Path(temp), s=Services(temp, ['web']), pdf_dir=None, docs={}, package=Path(temp))
            candidate = {'candidate_id': 'C1', 'citing_work_id': 'work',
                         'status': 'fulltext_missing', 'document_ids': []}
            with (patch('investigate.records', return_value=[candidate]),
                  patch.object(app.s, 'fetch', side_effect=Limit('web')) as fetch):
                investigate.Investigation.recover(app)
            output = json.loads((Path(temp) / 'recovery/C1.json').read_text(encoding='utf-8'))
        fetch.assert_called_once()
        self.assertEqual(output['stop_reason'], 'global_budget')
        self.assertEqual(output['trace'][-1]['next_state'], 'stop')

    def test_recovery_step_limit_is_visible_and_does_not_issue_extra_requests(self):
        from discovery.recovery import RecoveryPolicy, recover
        work = {'work_id': 'work', 'title': 'Paper', 'authors': [], 'external_ids': {}, 'fulltext_urls': []}
        calls = []
        def fetch(url):
            calls.append(url)
            return {'url': url, 'id': str(len(calls)), 'status': 404}, b''
        result = recover(work, fetch, lambda *_: {'links': []},
                         hints=['https://example.org/a', 'https://example.org/b'],
                         policy=RecoveryPolicy(max_steps=2, max_document_requests=8))
        self.assertLessEqual(len(calls), 2)
        self.assertEqual(result['steps'], 2)
        self.assertEqual(result['stop_reason'], 'step_limit')
        self.assertTrue(all(row.get('next_state') for row in result['trace']))

    def test_public_sources_from_another_sample_do_not_stop_recovery(self):
        sources = {
            'current': ['https://example.edu/current.pdf'],
            'previous': ['https://example.edu/previous.pdf'],
        }
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'sources.json'
            source.write_text(json.dumps(sources), encoding='utf-8')
            app = Mock(works={'current': {}})
            args = ['investigate.py', str(root / 'package'), str(root / 'run'),
                    '--stage', 'recover', '--public-sources', str(source)]
            with (patch.object(sys, 'argv', args),
                  patch.object(investigate, 'Investigation', return_value=app),
                  patch('builtins.print')):
                investigate.main()
            app.recover.assert_called_once()
            self.assertEqual(app.hints, {'current': sources['current']})
            stored = json.loads((root / 'run/public_sources.json').read_text(encoding='utf-8'))
            self.assertEqual(stored, sources)

    def test_malformed_public_sources_fail_before_online_discovery(self):
        malformed = [[], {'previous': 'https://example.edu/paper.pdf'},
                     {'previous': ['http://example.edu/paper.pdf']}]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'sources.json'
            for value in malformed:
                with self.subTest(value=value):
                    source.write_text(json.dumps(value), encoding='utf-8')
                    args = ['investigate.py', str(root / 'package'), str(root / 'run'),
                            '--stage', 'recover', '--spec', str(root / 'spec.json'),
                            '--public-sources', str(source)]
                    with (patch.object(sys, 'argv', args), patch('entry.bind') as bind,
                          redirect_stderr(io.StringIO())):
                        with self.assertRaises(SystemExit):
                            investigate.main()
                        bind.assert_not_called()

    def test_truncated_model_outputs_retry_at_ten_thousand_tokens(self):
        truncated = {'choices': [{'finish_reason': 'length', 'message': {'content': '{'}}]}
        complete = {'choices': [{'finish_reason': 'stop', 'message': {'content': '{"ok": true}'}}]}
        for thinking in (False, True):
            with self.subTest(thinking=thinking), TemporaryDirectory() as tmp:
                service = Services(tmp, ['model'])
                response = Mock(side_effect=[(truncated, {'id': 'short'}), (complete, {'id': 'complete'})])
                with patch.object(service, 'inference', response):
                    result, trace = service.ask('Return JSON.', {}, thinking=thinking)
                self.assertEqual((result, trace), ({'ok': True}, 'complete'))
                self.assertEqual(response.call_count, 2)
                saved = json.loads((Path(tmp) / 'prompts/complete.json').read_text(encoding='utf-8'))
                self.assertEqual(saved['max_tokens'], 10000)
                self.assertEqual(saved['thinking']['type'], 'enabled' if thinking else 'disabled')

    def test_truncated_profile_preserves_list_input(self):
        chunks = [{'section':'introduction','text':'Our contributions'}]
        short = {'choices':[{'finish_reason':'length','message':{'content':'{'}}]}
        done = {'choices':[{'finish_reason':'stop','message':{'content':'{}'}}]}
        with TemporaryDirectory() as tmp:
            service = Services(tmp, ['model'])
            with patch.object(service, 'inference', side_effect=[(short, {'id':'a'}), (done, {'id':'b'})]) as call:
                self.assertEqual(service.ask('profile', chunks), ({}, 'b'))
            requests = [c.args[1] for c in call.call_args_list]
            self.assertEqual([r['max_tokens'] for r in requests], [1500, 10000])
            self.assertEqual(requests[0]['messages'], requests[1]['messages'])

    def test_legacy_thinking_retry_is_offline_only(self):
        short = ({'choices': [{'finish_reason': 'length'}]}, {'id': 'short'})
        done = ({'choices': [{'finish_reason': 'stop', 'message': {'content': '{}'}}]}, {'id': 'legacy'})
        for online in ([], ['model']):
            with self.subTest(online=online), TemporaryDirectory() as tmp:
                service = Services(tmp, online)
                with patch.object(service, 'inference', side_effect=[short, LookupError('cache_miss'), done]) as infer:
                    if online:
                        with self.assertRaises(LookupError):
                            service.ask('x', {}, True)
                        self.assertEqual(infer.call_count, 2)
                    else:
                        self.assertEqual(service.ask('x', {}, True)[1], 'legacy')
                        self.assertEqual([c.args[1]['max_tokens'] for c in infer.call_args_list],
                                         [4800, 10000, 9000])
                        self.assertFalse((Path(tmp)/'prompts').exists())

    def test_runaway_schema_gets_one_compact_retry_with_verbatim_context(self):
        truncated = {'choices': [{'finish_reason':'length','message':{'content':'"usage_labels_other":' * 20}}]}
        fields = ['citing_authors','description','target','generic','neutral',['background'],
                  '',None,'',None,'','none','','none','',False,'Grounded','','']
        answer = {chr(65+i):v for i,v in enumerate(fields)}
        complete = {'choices': [{'finish_reason':'stop','message':{'content':json.dumps(answer)}}]}
        data = dict(evidence_policy=True, context='We use [6].', marker='[6]', profile=[{'id':1}],
                    abstract='large prior', introduction_excerpt='more', evidence=['original'])
        with TemporaryDirectory() as tmp:
            service = Services(tmp, [])
            with patch.object(service, 'inference', side_effect=[(truncated,{'id':'a'}),(complete,{'id':'b'})]) as call:
                obj, trace_id=service.ask('Return JSON', data)
                self.assertEqual((obj['usage_labels'],obj['quote'],trace_id), (['background'],'@context','b'))
                self.assertEqual(call.call_count,2)
                prompt = call.call_args_list[-1].args[1]
                shortened = json.loads(prompt['messages'][1]['content'])
                self.assertNotIn('abstract', shortened)
                self.assertIn('abstract', data)
                for key in ('context','marker','profile','evidence'):
                    self.assertEqual(shortened[key], data[key])
                self.assertEqual(prompt['max_tokens'],10000)

    def test_ten_thousand_token_limit_stops_after_one_retry(self):
        truncated = {'choices': [{'finish_reason': 'length', 'message': {'content': '{'}}]}
        with TemporaryDirectory() as tmp:
            service = Services(tmp, [])
            with patch.object(service, 'inference', return_value=(truncated, {'id': 'truncated'})) as response:
                with self.assertRaisesRegex(ValueError, '10000'):
                    service.ask('Return JSON.', {})
            self.assertEqual(response.call_count, 2)

    def test_only_the_exact_provider_format_echo_is_accepted(self):
        with TemporaryDirectory() as tmp:
            service=Services(tmp, [])
            for tail in ['\n{"type":"json_object"}','\n{"label":"conflict"}',
                         '\n{"type":"json_object","other":1}', ' trailing', '{"type":"json_object"}']:
                text='{"answer":1}'+tail
                complete={'choices':[{'finish_reason':'stop','message':{'content':text}}]}
                with patch.object(service,'inference',return_value=(complete,{'id':'raw'})) as given:
                    if tail=='\n{"type":"json_object"}':
                        self.assertEqual(service.ask("Return JSON.",{}),({"answer":1},"raw"))
                    else:
                        with self.assertRaises(json.JSONDecodeError):
                            service.ask("Return JSON.",{})
                    self.assertEqual(given.call_count,1)

    def test_complete_cached_response_needs_no_additional_request(self):
        complete = {'choices': [{'finish_reason': 'stop', 'message': {'content': '{}'}}]}
        with TemporaryDirectory() as tmp:
            service = Services(tmp, [])
            with patch.object(service, 'inference', return_value=(complete, {'id': 'existing'})) as response:
                self.assertEqual(service.ask('Return JSON.', {}), ({}, 'existing'))
            self.assertEqual(response.call_count, 1)


if __name__ == '__main__':
    unittest.main()
