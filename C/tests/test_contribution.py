import unittest

from module_c.inquiry import assess


class ContributionTests(unittest.TestCase):
    def run_case(self, text, *, group=False, item=None, search=None, answer=None, **changes):
        self.calls, self.lookups = [], []
        self.ctx = dict(quote=text, context_id='ctx', citation_link_status='verified',
                        callout={'marker': '[1,2]' if group else '[1]'},
                        citation_group={'is_group': group, 'target_entry_id': 'a',
                                        'members': [{'entry_id': 'a'}, {'entry_id': 'b'}]})
        item = item or dict(type='innovation', claim='specific filter', quote='We propose a structured filter.')
        profile = dict(title='Example', items=[item, dict(type='resource', claim='code',
                                                          quote='We release our code.')])
        draft = dict(usage_labels=['method_adoption'], sentiment='neutral', quote=text,
                     scope='shared_group' if group else 'target', rationale='r', limitations='',
                     contribution_id=0, extent='component', use_phrase='we use', query='')
        draft.update(changes)

        def ask(system, payload, thinking=False):
            self.calls.append(thinking)
            if answer:
                return answer(dict(draft), len(self.calls), thinking), 'test'
            return dict(draft), 'test'

        def retrieve(query, level):
            self.lookups.append(query)
            return search(level) if search else []

        return assess(self.ctx, profile, {}, ask, retrieve, focused=True)

    def test_neutral_component_and_criticism(self):
        text = 'To reduce noise, we use the structured filter [1].'
        row = self.run_case(text)
        self.assertEqual((row['impact'], row['sentiment']), ('confirmed', 'neutral'))
        self.assertEqual(self.calls, [False])
        row = self.run_case('The filter [1] fails on noise so we use an improved variant.',
                            usage_labels=['method_adoption', 'method_extension'],
                            evaluation_phrase='fails on noise', criticises_and_extends=True)
        self.assertEqual((row['usage_labels'], row['sentiment']), (['method_extension'], 'mixed'))

    def test_resource_evidence_is_independent(self):
        args = dict(usage_labels=['resource_reuse', 'method_adoption'], resource_id=1,
                    resource_phrase='we use their code', use_phrase='we use their code')
        row = self.run_case('From [1] we use their code.', **args)
        self.assertEqual(row['usage_labels'], ['resource_reuse'])
        self.assertEqual(row['impact'], 'confirmed')
        args['use_phrase'] = 'apply their filter'
        row = self.run_case('From [1] we use their code and apply their filter.', **args)
        self.assertEqual(set(row['usage_labels']), set(args['usage_labels']))
        row = self.run_case('From [1] we use their code.', item=dict(
            type='prior', claim='earlier', quote='We evaluated on a public dataset.'),
            usage_labels=['resource_reuse'], resource_id=0, resource_phrase='their code')
        self.assertNotEqual(row['impact'], 'confirmed')

    def test_generic_is_not_adoption(self):
        for text in ('For the metric we use cosine similarity [1].',
                     'Here we use self-attention [1].', 'Here we use the concept from [1].'):
            with self.subTest(text=text):
                row = self.run_case(text)
                self.assertNotIn('method_adoption', row['usage_labels'])
                self.assertNotEqual(row['impact'], 'confirmed')
                self.assertFalse(row.get('target_evidence'))

    def test_evaluation_metric_does_not_erase_algorithm(self):
        for suffix in (' We evaluate with cosine similarity.', ', and compare by embedding similarity.'):
            text = 'In our method we use the structured filter [1]' + suffix
            row = self.run_case(text, use_phrase='we use the structured filter')
            self.assertEqual(row['usage_labels'], ['method_adoption'])
            self.assertEqual(row['impact'], 'confirmed')

    def test_prior_author_is_not_the_citing_team(self):
        row = self.run_case('Ng et al. [1] use masked filters.', use_phrase='use masked filters')
        self.assertEqual((row['usage_labels'], row['impact']), (['background'], 'not_observed'))

    def test_design_influence_is_preserved_without_method_use(self):
        row = self.run_case('We adopt the concept from [1] of separating filters into groups and apply this idea to audio.',
                            extent='concept', use_phrase='adopt the concept', contribution='separate filter groups')
        self.assertEqual((row['usage_labels'], row['impact']), (['other'], 'confirmed'))
        self.assertTrue(row['target_evidence'])

    def test_group_and_list(self):
        text = 'These methods improve accuracy.The listed references [1,2] support this observation.'
        row = self.run_case(text, group=True, usage_labels=['background'],
                            quote='The listed references [1,2] support this observation.')
        self.assertEqual((row['sentiment'], row['attribution']['scope']), ('positive', 'shared_group'))
        self.assertIn('improve accuracy', row['source_quotes'][0]['quote'])
        row = self.run_case('Related models include [1,2].', group=True, usage_labels=['background'])
        self.assertEqual(row['sentiment'], 'neutral')
        row = self.run_case('System A + B [1,2] improve accuracy.', group=True,
                            usage_labels=['result_comparison'], sentiment='positive',
                            evaluation_phrase='improve accuracy', scope='target')
        self.assertNotEqual(row['attribution']['scope'], 'target')

    def test_search_before_single_review_and_duplicate_stop(self):
        row = self.run_case('Following [1,2] we use a filter.', group=True)
        self.assertEqual(row['stop_reason'], 'repeated_query')
        self.assertEqual(len(self.lookups), 1)
        self.assertEqual(self.calls, [False, False, True])
        self.assertEqual(row['dimension_status']['contribution'], 'pending')
        self.assertEqual(row['dimension_status']['sentiment'], 'known')
        self.assertNotEqual(row['impact'], 'confirmed')

    def test_stops_and_failure_distinct_from_unknown(self):
        def change(draft, n, review):
            return dict(draft, query=f'Which filter {n}?')
        for search, count, reason in ((None, 2, 'no_new_material'),
                                      (lambda n: [{'text': str(n)}], 10, 'depth_limit')):
            row = self.run_case('Following [1,2] we use a filter.', group=True,
                                answer=change, search=search)
            self.assertEqual((len(self.lookups), row['stop_reason']), (count, reason))
            self.assertEqual(self.calls.count(True), 1)
        def fail(draft, n, review):
            if review:
                raise LookupError('cache_miss')
            return draft
        row = self.run_case('Following [1,2] we use a filter.', group=True, answer=fail)
        self.assertEqual(row['dimension_status']['contribution'], 'technical_failure')
        self.assertEqual(row['sentiment'], 'neutral')
        self.assertEqual(row['impact'], 'unknown')

    def test_formula_pair_requires_both_sources_and_current_callout(self):
        from module_c.contribution import compare_formulas
        callout = '[1,2] we apply the self-attentive mechanism'
        self.run_case('Following '+callout, group=True)
        citing = callout + ' with two-layer MLP. A = Softmax (MLP(2, Tanh)(H + P)) (8) weighted sum y = AT H (9)'
        formula = 'A = softmax(W tanh(VH))'
        target = formula + ' (2) weighted sums M = AH (3)'
        item = dict(type='formula', start=0, end=len(formula), quote=formula)
        def compare(page, source):
            return compare_formulas(self.ctx, dict(items=[item]), lambda: ({4: page}, source))
        proof = compare(citing, target)
        self.assertEqual(proof['citing_equations'], ['8', '9'])
        self.assertEqual(proof['target_equations'], ['2', '3'])
        self.assertEqual(proof['citing']['quote'], citing)
        self.assertEqual(proof['target']['quote'], target)
        self.assertFalse(compare(citing.replace('[1,2]', '[2,3]'), target))
        self.assertFalse(compare(citing, target.replace('AH', 'X')))
        self.assertFalse(compare(citing, 'x'+target))

    def test_only_direct_group_praise(self):
        for prefix in ('Our methods improve accuracy.', 'These methods do not improve accuracy.'):
            q = 'The listed references [1,2] support this observation.'
            row = self.run_case(prefix + q, group=True, usage_labels=['background'], quote=q)
            self.assertEqual(row['sentiment'], 'neutral')

    def test_malformed_review_cannot_replace_located_evidence(self):
        def wrong(draft, n, thinking):
            return dict(draft, quote='invented [1,2]') if thinking else draft
        row = self.run_case('Following [1,2] we use a filter.', group=True, answer=wrong)
        self.assertEqual(row['trace'][-1]['action'], 'review_rejected')
        self.assertEqual(row['source_quotes'][0]['quote'], self.ctx['quote'])
        self.assertNotEqual(row['impact'], 'confirmed')
