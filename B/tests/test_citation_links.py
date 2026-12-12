import unittest
from pathlib import Path
from module_b.core import read, parse_tei, extract
from module_b.citation_links import annotate_refs


class CitationLinks(unittest.TestCase):
    def test_real_parser_mistakes_are_ambiguous_and_group_is_preserved(self):
        fixture = Path(__file__).resolve().parents[1] / 'fixtures/citation_link_regressions.json'
        for case in read(fixture)['cases']:
            with self.subTest(context=case['context_id']):
                parsed = parse_tei(case['tei'].encode())
                contexts, state = extract(parsed, case['candidate'], case['target'], case['document'])
                self.assertTrue(contexts)
                if case['expected_issue']:
                    self.assertTrue(any(case['expected_issue'] in c['link_diagnostics'] for c in contexts))
                    self.assertTrue(all(c['citation_link_status']=='ambiguous' for c in contexts))
                    self.assertEqual(state, 'context_unresolved')
                else:
                    self.assertEqual(contexts[0]['callout']['marker'], '[18,2]')
                    self.assertTrue(contexts[0]['citation_group']['is_group'])
                    self.assertEqual(state, 'context_ready')

    def test_bare_group_and_repeated_markers_use_sequential_positions(self):
        value = 'Earlier 10,11 . Later 11 .'
        refs = [{'marker':'10,', 'targets':['#a']}, {'marker':'11', 'targets':['#b']},
                {'marker':'11', 'targets':['#b']}]
        annotate_refs(value, refs)
        self.assertEqual(refs[1]['group_marker'], '10,11')
        self.assertEqual(refs[1]['group_targets'], ['#a','#b'])
        self.assertFalse(refs[2]['is_group'])
        self.assertGreater(refs[2]['marker_start'], refs[1]['marker_start'])
