from unittest import TestCase
from module_c.occurrences import packets, annotate, pair_report


def context(cid, text, marker='[1]', start=0, page=1, citing='w', target='t'):
    return dict(context_id=cid, quote=text, callout=dict(marker=marker), span_start=start,
                span_end=start+len(text), location=dict(page_start=page, page_end=page, section='Intro'),
                citation_link_status='verified', document_id='doc', target_work_id=target,
                citing_work_id=citing)


def decision(c, usage='background', mood='neutral'):
    return dict(context_ids=[c['context_id']], citing_work_id=c['citing_work_id'],
                target_work_id=c['target_work_id'], source_quotes=[dict(quote=c['quote'])],
                usage_labels=[usage], sentiment=mood, impact='not_observed',
                attribution=dict(scope='target'), stop_reason='resolved', limitations='', metadata={})


class Occurrences(TestCase):
    def test_no_hints_for_singletons_or_conflicts(self):
        one = context('a', 'Example [1].')
        other = context('b', 'Method [1].', start=40, target='another')
        outside = context('c', 'Method [1].', start=40, citing='another')
        bad = dict(one, context_id='bad', link_diagnostics=['conflict'])
        self.assertEqual(packets([one, other, outside, bad]), {})

    def test_multiple_calls_in_same_window_and_duplicate_expansion(self):
        text = 'First [1,2] is a baseline.Second [1,3] is used.'
        a = context('a', text, '[1,2]', 6)
        b = context('b', text, '[1,3]', 6)
        expanded = context('wider', 'Intro.'+text, '[1,2]')
        out = packets([expanded, b, a])
        self.assertEqual(set(out), {'a', 'b', 'wider'})
        self.assertEqual(out['a']['count'], 2)
        self.assertEqual(out['a']['others'], out['wider']['others'])
        self.assertEqual(out['a']['others'][0]['sentence'], 'Second [1,3] is used.')
        self.assertEqual(len(out['b']['others']), 1)
        self.assertEqual(out['b']['others'][0]['context_ids'], ['a', 'wider'])
        self.assertEqual(packets([a, expanded]), {})

    def test_page_refinement_and_no_label_transfer(self):
        a = context('a', 'Choose X or Y [1].', page=5)
        b = context('b', 'Following [1,2], we apply Y.', '[1,2]', 50, 5)
        b['location']['page_end'] = 6
        def index(doc):
            return dict(text=' '*50+b['quote'], blocks=[dict(start=50, end=80, pages=[6], section='Model')])
        hints = packets([a, b], index)
        self.assertEqual(hints['a']['others'][0]['pages'], [6])
        self.assertEqual(hints['b']['others'][0]['pages'], [5])
        self.assertEqual(hints['a']['others'][0]['section'], 'Model')
        row = decision(a)
        annotate(row, hints['a'], [])
        self.assertEqual(row['inspect_related'], ['b'])
        self.assertEqual(row['usage_labels'], ['background'])
        self.assertEqual(row['sentiment'], 'neutral')
        self.assertEqual(row['source_quotes'][0]['quote'], a['quote'])

    def test_no_scope_leak_from_combination_or_other_table_row(self):
        a = context('a', 'We use FOO [1].')
        b = context('b', 'FOO + BAR [1] 79.4', start=50)
        hints = packets([a, b])
        row = decision(b, 'result_comparison')
        annotate(row, hints['b'], ['FOO'])
        self.assertEqual(row['attribution']['scope'], 'shared_group')
        self.assertEqual(row['sentiment'], 'neutral')
        row = decision(context('b', 'BAZ + BAR [8] 79.4 FOO [1] 81.0'), 'result_comparison')
        annotate(row, hints['b'], ['FOO'])
        self.assertEqual(row['attribution']['scope'], 'target')

    def test_independent_labels_and_contradictions(self):
        a, b, c = [context(i, 'A [1].', start=k*50) for k, i in enumerate('abc')]
        rows = [decision(a, 'method_adoption', 'positive'), decision(b, 'method_adoption', 'negative'),
                decision(c, 'result_comparison')]
        result, = pair_report(rows)
        self.assertEqual(result['occurrences'], ['a', 'b', 'c'])
        self.assertTrue(result['opposing_evaluations'])
        self.assertEqual(result['uses']['method_adoption'], ['a', 'b'])
        self.assertEqual(result['uses']['result_comparison'], ['c'])
        self.assertNotIn('impact', result)
        self.assertEqual([r['sentiment'] for r in rows], ['positive', 'negative', 'neutral'])

    def test_specific_ref_overrides_page_range(self):
        a = context('a', 'See [1].', page=3)
        b = context('b', 'Consider [1].', start=10)
        block = dict(start=0, end=10, pages=[3, 4])
        def index(doc):
            return dict(text='See [1].  Consider [1].', blocks=[block],
                        refs=[dict(marker_start=4, block=block, marker='[1]', pages=[4, 4])])
        self.assertEqual(packets([a, b], index)['a']['current_pages'], [4])

    def test_review_index_preserves_uncertain_component_and_abstention(self):
        alternative = decision(context('a', 'Other mechanisms include [1].'))
        component = decision(context('b', 'Following [1,2], we apply attention.'), 'other')
        component.update(impact='unknown', stop_reason='repeated_query', attribution=dict(scope='shared_group'))
        unknown = decision(context('c', 'Future work may include [1].'))
        unknown.update(usage_labels=[], impact='unknown', sentiment='unknown', stop_reason='repeated_query')
        pair, = pair_report([alternative, component, unknown])
        self.assertEqual(pair['review_needed'], {'b': 'component_attribution', 'c': 'repeated_query'})
        self.assertEqual(pair['uses'], {'background': ['a'], 'other': ['b']})
        self.assertEqual(component['impact'], 'unknown')
        self.assertEqual(unknown['usage_labels'], [])

    def test_model_packet_and_exact_quote_are_separate(self):
        from module_c.inquiry import assess
        a = context('a', 'Related works include [1].')
        b = context('b', 'We follow [1] to encode inputs.', start=50)
        hints = packets([a, b])
        def judge(system, payload):
            self.assertEqual(payload['context'], a['quote'])
            self.assertEqual(payload['related_occurrences']['others'][0]['sentence'], b['quote'])
            return dict(quote=b['quote'], usage_labels=['method_adoption'], sentiment='neutral',
                        scope='target', rationale='r', limitations=''), 'id'
        row = assess(a, dict(title='title', items=[]), dict(related_occurrences=hints['a']),
                     judge, None)
        self.assertEqual(row['stop_reason'], 'invalid_quote')
        self.assertFalse(row['source_quotes'])
