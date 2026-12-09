import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from discovery.fulltext import location_urls, enrich
from discovery.models import Provenance


class FulltextTests(TestCase):
    def test_location_sources_and_secure_urls(self):
        urls = location_urls({'locations': [
            {'landing_page_url': 'https://arxiv.org/abs/2401.12345'},
            {'landing_page_url': 'https://aclanthology.org/2023.test.1/'},
            {'pdf_url': 'http://unsafe.invalid/p.pdf'},
            {'pdf_url': 'https://publisher.invalid/p.pdf'}]})
        self.assertIn('https://arxiv.org/pdf/2401.12345', urls)
        self.assertIn('https://aclanthology.org/2023.test.1.pdf', urls)
        self.assertNotIn('http://unsafe.invalid/p.pdf', urls)

    def test_identity_match_and_mismatch_preserve_candidate_ids(self):
        source = Path(__file__).resolve().parents[1]/'runs/lin_zhouhan_final/raw/handoff.json'
        original = json.loads(source.read_text(encoding='utf-8'))
        work = next(w for w in original['citing_works'] if w['external_ids'].get('doi'))
        original['citing_works'] = [work]
        original['candidates'] = [c for c in original['candidates'] if c['citing_work_id'] == work['work_id']]
        prov = Provenance(source='test', url='https://example.invalid', retrieved_at='2026-12-10',
                          sha256='0'*64, cache_key='test', retrieval_mode='cache')
        class HTTP:
            used = {}; calls = 0
            def fetch(self, url, **kw):
                return {'doi': work['external_ids']['doi'], 'title': self.title,
                        'locations': [{'pdf_url':'https://example.invalid/new.pdf'}]}, prov
        for matched in (True, False):
            with TemporaryDirectory() as tmp:
                root = Path(tmp); inp = root/'in.json'
                inp.write_text(json.dumps(original), encoding='utf-8')
                http = HTTP(); http.title = work['title'] if matched else 'Different paper'
                with patch('discovery.fulltext.Transport', return_value=http):
                    enrich(inp, root/'out', root/'cache', offline=True)
                result = json.loads((root/'out/handoff.json').read_text(encoding='utf-8'))
                self.assertEqual(original['candidates'], result['candidates'])
                self.assertEqual(original['citing_works'][0]['work_id'], result['citing_works'][0]['work_id'])
                self.assertEqual('https://example.invalid/new.pdf' in result['citing_works'][0]['fulltext_urls'], matched)
