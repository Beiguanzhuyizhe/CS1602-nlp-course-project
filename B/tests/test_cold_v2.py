import tempfile
import unittest
from pathlib import Path
import json
from module_b.cold_recording import recording_services
from module_b.public_search import extra_versions
from module_b.core import digest


class Base:
    calls=0
    def __init__(self,root,online):self.root=Path(root);self.online=online
    def fetch(self,url,service='web',refresh=False):
        Base.calls+=1
        if 'error' in url:raise ValueError('a recorded transport failure')
        raw=b'public response'
        return dict(id=digest(url.encode()),url=url,status=200,sha256=digest(raw)),raw


class ColdV2Tests(unittest.TestCase):
    def test_response_and_exception_replay_never_fetches(self):
        with tempfile.TemporaryDirectory() as tmp:
            cls=recording_services(Base);online=cls(tmp,{'web'})
            online.fetch('https://example.org/paper')
            with self.assertRaises(ValueError):online.fetch('https://example.org/error')
            calls=Base.calls;offline=cls(tmp,set())
            self.assertEqual(offline.fetch('https://example.org/paper')[1],b'public response')
            with self.assertRaisesRegex(ValueError,'recorded transport'):offline.fetch('https://example.org/error')
            with self.assertRaises(LookupError):offline.fetch('https://example.org/missing')
            self.assertEqual(Base.calls,calls)
            for p in (Path(tmp)/'receipts').iterdir():
                if p.suffix!='.json':p.write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'hash_mismatch'):offline.fetch('https://example.org/paper')

    def test_metadata_identity_mismatch_is_not_a_source(self):
        work=dict(title='A Specific Public Research Paper',year=2024,authors=[dict(name='Jane Smith')],external_ids={'doi':'10.1234/test'})
        def fetch(url):
            if 'semanticscholar' in url:
                obj=dict(title='Unrelated Research',year=2024,authors=[dict(name='Jane Smith')],openAccessPdf=dict(url='https://example.org/wrong.pdf'))
            elif 'archives-ouvertes' in url:
                obj=dict(response=dict(docs=[dict(title_s=[work['title']],authFullName_s=['Jane Smith'],producedDateY_i=2024,fileMain_s='https://example.org/correct.pdf')]))
            else:obj=dict(results=[])
            return dict(status=200,url=url,id='test'),json.dumps(obj).encode()
        links,trace=extra_versions(work,fetch)
        self.assertNotIn('https://example.org/wrong.pdf',links)
        self.assertIn('https://example.org/correct.pdf',links)
        self.assertEqual(len(trace),3)
