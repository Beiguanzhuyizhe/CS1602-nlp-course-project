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
from services import Services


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
                service = Services(tmp, [])
                response = Mock(side_effect=[(truncated, {'id': 'short'}), (complete, {'id': 'complete'})])
                with patch.object(service, 'inference', response):
                    result, trace = service.ask('Return JSON.', {}, thinking=thinking)
                self.assertEqual((result, trace), ({'ok': True}, 'complete'))
                self.assertEqual(response.call_count, 2)
                saved = json.loads((Path(tmp) / 'prompts/complete.json').read_text(encoding='utf-8'))
                self.assertEqual(saved['max_tokens'], 10000)
                self.assertEqual(saved['thinking']['type'], 'enabled' if thinking else 'disabled')

    def test_ten_thousand_token_limit_stops_after_one_retry(self):
        truncated = {'choices': [{'finish_reason': 'length', 'message': {'content': '{'}}]}
        with TemporaryDirectory() as tmp:
            service = Services(tmp, [])
            with patch.object(service, 'inference', return_value=(truncated, {'id': 'truncated'})) as response:
                with self.assertRaisesRegex(ValueError, '10000'):
                    service.ask('Return JSON.', {})
            self.assertEqual(response.call_count, 2)

    def test_complete_cached_response_needs_no_additional_request(self):
        complete = {'choices': [{'finish_reason': 'stop', 'message': {'content': '{}'}}]}
        with TemporaryDirectory() as tmp:
            service = Services(tmp, [])
            with patch.object(service, 'inference', return_value=(complete, {'id': 'existing'})) as response:
                self.assertEqual(service.ask('Return JSON.', {}), ({}, 'existing'))
            self.assertEqual(response.call_count, 1)


if __name__ == '__main__':
    unittest.main()
