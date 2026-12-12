import unittest
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
from app import Store


class V2(unittest.TestCase):
    def test_history_and_initial(self):
        d=SimpleNamespace(v2=True,fingerprint='new',items={'i':dict(evidence_id='e',candidate_id='c',
            model_label='neutral',model=dict(usage_labels=['background'],impact='not_observed'))})
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'v2.jsonl'
            s=Store(path,d)
            row=dict(id='i',reviewer='test',label='mixed',usage=['method_extension'],impact='confirmed')
            s.save(row)
            s.save(dict(row,label='neutral',usage=['background'],impact='not_observed'))
            out=Store(path,d).for_reviewer('test')['i']
            self.assertEqual((out['initial_usage'],out['initial_impact'],out['initial_label']),
                             (['method_extension'],'confirmed','mixed'))
            self.assertEqual(out['revision'],2)
            with self.assertRaises(ValueError):
                s.save(dict(row,usage=['unknown','other']))
            with self.assertRaises(ValueError):
                s.save(dict(row,impact='invalid'))
