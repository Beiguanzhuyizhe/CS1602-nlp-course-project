import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import compare_occurrences as audit


class Audit(unittest.TestCase):
    def setUp(self):
        self.ctx = dict(context_id='c', document_id='d', span_start=50,
                        quote='See [145] then [45].', callout={'marker': '45'})

    def test_reject_wrong_marker_inside_other_number_in_both_arms(self):
        q = dict(context_id='c', quote='See [145]', quote_start_in_context=0,
                 quote_end_in_context=9)
        with self.assertRaisesRegex(ValueError, 'nonlocal'):
            audit.check_quote(self.ctx, q)
        audit.check_quote(self.ctx, dict(q, quote='then [45].', quote_start_in_context=10,
                                         quote_end_in_context=20))

    def test_peer_must_identify_correct_document_and_absolute_offset(self):
        peer = dict(document_id='d', marker='45', offset=66, sentence='then [45].')
        audit.check_peer(self.ctx, peer)
        for key, changed in [('document_id', 'sibling'), ('offset', 56), ('marker', '145'),
                             ('sentence', 'See [145]')]:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'unanchored'):
                audit.check_peer(self.ctx, dict(peer, **{key: changed}))

    def test_canonical_name_cannot_hide_backend_change(self):
        with TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache/'model').mkdir()
            rows = []
            for i, backend in enumerate(['a', 'b']):
                receipt = dict(model='flash', requested_id='flash-pinned', returned_id=backend, tokens=25)
                (cache/'model'/f'{i}.json').write_text(json.dumps(receipt))
                rows.append(dict(trace=[dict(action='judge', level=0, id=str(i))]))
            with self.assertRaisesRegex(ValueError, 'model'):
                audit.paired_costs(rows, cache, 'flash')

    def test_fallback_counts_positions_once_and_excludes_no_search(self):
        group = [dict(actions=[dict(mode='bm25:LookupError')]*2),
                 dict(actions=[dict(mode='hybrid')]*2), dict(actions=[])]
        self.assertEqual(audit.retrieval(group), dict(searched=2, fallback=1, documents=4))

    def test_arms_may_only_differ_in_the_hint(self):
        hint = dict(count=2)
        def prompt(**data):
            return dict(temperature=0, messages=[dict(content='system'), dict(content=json.dumps(data))])
        audit.check_prompts(prompt(context='x'), prompt(context='x', related_occurrences=hint), hint)
        with self.assertRaisesRegex(ValueError, 'prompt'):
            audit.check_prompts(prompt(context='x'), prompt(context='y', related_occurrences=hint), hint)
        with self.assertRaisesRegex(ValueError, 'prompt'):
            audit.check_prompts(prompt(context='x'), prompt(context='x'), hint)
