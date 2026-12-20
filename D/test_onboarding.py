import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from credentials import read_key
from errors import credential_status
from onboarding import Connections
import serve_dashboard as server

KEY = 'test-key-for-unit-test-0000000000'
READY = [dict(name='runtime', ok=True)]


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.connection = Connections()
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_empty_or_malformed_key_does_not_contact_provider(self):
        with patch('onboarding.probe') as probe:
            self.assertEqual(self.connection.verify('DEEPSEEK', 'short')['status'], 'invalid')
            self.assertEqual(self.connection.verify('DEEPSEEK')['status'], 'invalid')
            probe.assert_not_called()

    def test_readable_file_is_not_enough_and_values_never_in_status(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'key.txt'
            path.write_text('empty or malformed', encoding='utf8')
            os.environ['DEEPSEEK_API_KEY_FILE'] = str(path)
            self.assertFalse(credential_status('DEEPSEEK')['readable'])
            path.write_text(KEY, encoding='utf8')
            self.assertTrue(credential_status('DEEPSEEK')['readable'])
            self.assertEqual(self.connection.snapshot()[0]['status'], 'unchecked')
            self.assertNotIn(KEY, json.dumps(self.connection.snapshot()))

    def test_direct_environment_key_is_supported(self):
        os.environ['DEEPSEEK_API_KEY'] = KEY
        self.assertEqual(read_key('DEEPSEEK'), KEY)
        self.assertTrue(credential_status('DEEPSEEK')['readable'])

    def test_provider_errors_are_distinct_and_redacted(self):
        for error, expected in [(HTTPError('https://provider',401,KEY,None,None),'invalid'),
                                (HTTPError('https://provider',429,KEY,None,None),'quota'),
                                (URLError(KEY),'unavailable'), (TimeoutError(KEY),'unavailable')]:
            with self.subTest(expected=expected), patch('onboarding.probe', side_effect=error):
                result = self.connection.verify('DEEPSEEK', KEY)
                self.assertEqual(result['status'], expected)
                self.assertNotIn(KEY, json.dumps(result))
                self.assertNotIn('DEEPSEEK', self.connection.keys)

    def test_partial_and_runtime_failure_do_not_unlock(self):
        with patch('onboarding.probe'), patch('onboarding.runtime_status', return_value=READY):
            self.connection.verify('DEEPSEEK', KEY)
            self.assertFalse(self.connection.readiness()['ready'])
            self.connection.verify('EMBEDDING', KEY)
            self.assertTrue(self.connection.readiness()['ready'])
        with patch('onboarding.runtime_status', return_value=[dict(name='grobid',ok=False)]):
            self.assertFalse(self.connection.readiness()['ready'])

    def test_bad_replacement_revokes_success_and_expiry_removes_key(self):
        with patch('onboarding.probe'):
            self.connection.verify('DEEPSEEK', KEY)
            self.connection.verify('EMBEDDING', KEY)
            self.assertEqual(self.connection.environment()['DEEPSEEK_API_KEY'], KEY)
            self.connection.verify('DEEPSEEK', 'bad')
            with self.assertRaises(ValueError): self.connection.environment()
            self.connection.verify('DEEPSEEK', KEY)
        with patch('onboarding.time.monotonic', return_value=10**12):
            with self.assertRaises(ValueError): self.connection.environment()
            self.assertFalse(self.connection.keys)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = server.ThreadingHTTPServer(('127.0.0.1',0), server.Handler)
        cls.worker = threading.Thread(target=cls.http.serve_forever, daemon=True)
        cls.worker.start()
        cls.base = 'http://127.0.0.1:' + str(cls.http.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown(); cls.http.server_close(); cls.worker.join()

    def setUp(self):
        server.CONNECTIONS.reset()
        server.update_job(status='idle',error='')
        server.Handler.last_request = None
        server.Handler.last_out = None
        self.runtime = patch('onboarding.runtime_status', return_value=READY)
        self.provider = patch('onboarding.probe')
        self.job = patch('serve_dashboard.run_job')
        for context in (self.runtime, self.provider, self.job):
            context.start(); self.addCleanup(context.stop)
        self.payload = dict(scholar='林洲汉',institution='Shanghai Jiao Tong University')

    def post(self, path, payload, origin=None):
        headers = {'Content-Type':'application/json'}
        if origin: headers['Origin'] = origin
        request = Request(self.base+path, data=json.dumps(payload).encode(), headers=headers)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.loads(response.read())

    def connect(self):
        for name in ('DEEPSEEK','EMBEDDING'):
            self.assertEqual(self.post('/api/connection',dict(provider=name,key=KEY))[0],200)

    def test_direct_api_without_keys_is_blocked_before_job(self):
        with patch('serve_dashboard.run_job') as job:
            code, data = self.post('/api/investigate',self.payload)
            self.assertEqual(code,428)
            self.assertEqual(data['action'],'configure')
            job.assert_not_called()
            self.assertIsNone(server.Handler.last_request)

    def test_unchecked_key_is_not_accepted_and_runtime_is_required(self):
        with patch.dict(os.environ, {'DEEPSEEK_API_KEY':KEY,'EMBEDDING_API_KEY':KEY}):
            self.assertEqual(self.post('/api/investigate',self.payload)[0],428)
        self.connect()
        with patch('onboarding.runtime_status',return_value=[dict(name='grobid',ok=False)]):
            self.assertEqual(self.post('/api/investigate',self.payload)[0],428)

    def test_only_validated_connections_can_create_job_and_concurrent_start_rejected(self):
        self.connect()
        with patch('serve_dashboard.run_job') as job:
            code, result = self.post('/api/investigate',dict(self.payload,key=KEY))
            self.assertEqual(code,202)
            job.assert_called_once()
            self.assertEqual(job.call_args.args[-1]['DEEPSEEK_API_KEY'],KEY)
            self.assertNotIn(KEY,json.dumps(result))
            self.assertNotIn(KEY,json.dumps(server.Handler.last_request))
            self.assertEqual(self.post('/api/investigate',self.payload)[0],409)

    def test_retry_reuses_output_and_resume_command(self):
        self.connect()
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out/'settings.json').write_text('{}')
            server.Handler.last_out = out
            server.Handler.last_package = out/'b'
            server.Handler.last_request = self.payload
            server.update_job(status='failed')
            with patch('serve_dashboard.run_job') as job:
                self.assertEqual(self.post('/api/retry',{})[0],202)
                self.assertEqual(job.call_args.args[1],out)
                self.assertIn('resume',job.call_args.args[0])
                self.assertIn(str(out/'cache'),job.call_args.args[0])

    def test_retry_before_settings_starts_a_fresh_attempt(self):
        self.connect()
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            partial = out / "discovery"
            partial.mkdir()
            server.Handler.last_out = out
            server.Handler.last_package = out / "b"
            server.Handler.last_request = self.payload
            server.update_job(status="failed")
            with patch("serve_dashboard.run_job") as job:
                self.assertEqual(self.post("/api/retry", {})[0], 202)
                job.assert_called_once()
                self.assertIn("name", job.call_args.args[0])
                self.assertNotEqual(job.call_args.args[1], out)
                self.assertTrue(partial.is_dir())

    def test_validation_and_cross_origin_write(self):
        self.assertEqual(self.post('/api/investigate',{})[0],400)
        self.assertEqual(self.post('/api/investigate',dict(scholar='Unknown',institution='Example'))[0],400)
        self.assertEqual(self.post('/api/connection',dict(provider='INVALID',key=KEY))[0],400)
        self.assertEqual(self.post('/api/connection',dict(provider='DEEPSEEK',key=KEY),origin='https://unrelated.example')[0],403)
        self.assertEqual(self.post('/api/investigate',[])[0],400)


if __name__ == '__main__': unittest.main()
