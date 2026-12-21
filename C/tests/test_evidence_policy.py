"""Synthetic boundaries use no author names, real paper identifiers or model calls."""
import unittest

from module_c import inquiry
from module_c.contribution import attention_pair, compare_formulas
from module_c.evidence_policy import check, excerpt, local_draft, unresolved_link
from module_c.operation import review
from module_c.stance import review as review_stance


def context(text, marker='[1]'):
    return dict(context_id='c', quote=text, callout=dict(marker=marker),
                citation_link_status='verified', citation_group=dict(is_group=False))


PROFILE = dict(title='Two streams', authors=[], aliases=[], items=[
    dict(claim='score tokens then pool', type='innovation', quote='We introduce a filter.'),
    dict(claim='release the set', type='resource', quote='We release ABC for the community.')])


def output(**options):
    proposal = dict(quote='@context', actor='citing_authors', operation='implementation', usage_labels=['method_adoption'],
                    sentiment='neutral', scope='target', extent='component', query='', rationale='two streams',
                    use_phrase='apply the filter [1]', limitations='', contribution='filter', contribution_id=0)
    return dict(proposal, **options)


def checked(c, **options):
    d = local_draft(c,output(**options))
    row = inquiry.decide(c,d,PROFILE,True,independent_resource=True)
    return check(c,d,PROFILE,row,None,False)


class EvidencePolicy(unittest.TestCase):
    def test_resource_must_have_two_distinct_anchors(self):
        c = context('We apply the filter [1] and evaluate it on their ABC dataset.')
        opts = dict(usage_labels=['resource_reuse','method_adoption'], resource_id=1,
                    resource_phrase='their ABC dataset')
        both = checked(c, **opts)
        self.assertEqual(both['usage_labels'], ['method_adoption','resource_reuse'])
        single = checked(c, **opts, use_phrase='their ABC dataset')
        self.assertEqual(single['usage_labels'], ['resource_reuse'])
        self.assertEqual(single['impact'],'confirmed')
        ordinary = checked(c, usage_labels=['resource_reuse'], resource_id=0,
                           resource_phrase='their ABC dataset', operation='resource')
        self.assertNotIn('resource_reuse', ordinary['usage_labels'])
        self.assertNotEqual(ordinary['impact'], 'confirmed')

    def test_evaluation_metric_does_not_override_evidence(self):
        c = context('We apply the filter [1], then evaluate with cosine similarity.')
        row = checked(c)
        self.assertEqual((row['usage_labels'],row['sentiment'],row['impact']),
                         (['method_adoption'],'neutral','confirmed'))
        metric = checked(c,operation='evaluation_metric',use_phrase='cosine similarity')
        self.assertNotIn('method_adoption',metric['usage_labels'])

    def test_unrelated_evaluation_and_group_praise(self):
        c = context('Our model is excellent. Existing layers [1] use two filters.')
        row = checked(c, operation='description', usage_labels=['background'], sentiment='positive',
                      positive_phrase='excellent', positive_object='other', negative_object='none')
        self.assertEqual((row['sentiment'],row['impact']), ('neutral','not_observed'))
        c = context('These approaches [1] achieve remarkable accuracy.')
        row = checked(c, operation='description', usage_labels=['background'], positive_phrase='remarkable accuracy',
                      positive_object='group_including_target', negative_object='none')
        self.assertEqual((row['sentiment'],row['impact'],row['attribution']['scope']),
                         ('positive','confirmed','shared_group'))

    def test_criticism_and_actual_extension(self):
        c = context('We apply the filter [1] but replace its slow stage with a sparse map.')
        row = checked(c, usage_labels=['method_extension'],sentiment='mixed',
                      evaluation_phrase='slow stage',negative_phrase='slow stage',criticises_and_extends=True)
        self.assertEqual((row['sentiment'],row['usage_labels'],row['impact']),
                         ('mixed',['method_extension'],'confirmed'))

    def test_nearby_citation_prompts_review_without_deciding(self):
        c = context('We use a filter. Similar operations have been widely studied [1].')
        row = checked(c,use_phrase='We use a filter')
        self.assertTrue(row['operation_dispute'])
        self.assertTrue(row['query'])
        def ask(*args):
            return dict(finding='history',use=1,application=None,reason='该处只列举。',evaluation='unrelated'),'r'
        step = review(c,PROFILE,dict(marker='[1]'),row,ask)
        self.assertTrue(step['applied'])
        self.assertEqual((row['usage_labels'],row['impact']),(['background'],'not_observed'))
        self.assertIsNone(row['target_evidence'])

    def test_absent_local_support_cannot_confirm_use(self):
        c = context('We use a filter. Other networks [1] are efficient.')
        row = checked(c,use_phrase='We use a filter')
        step = review(c,PROFILE,{},row,lambda *a:(dict(finding='component',use=0,application=0,
                                                        target_id=0,reason='wrong marker'),'wrong'))
        self.assertFalse(step.get('applied'))
        unresolved_link(row)
        self.assertEqual((row['impact'],row['target_evidence']), ('unknown',None))

    def test_disputed_assessment_can_retract_without_erasing_an_application(self):
        c = context('Future work may combine strong encoders [2] or detectors [1].')
        unrelated = dict(subject='other encoders',link='unrelated',kind='explicit_praise',phrase='strong')
        none = dict(subject='',link='unrelated',kind='none',phrase='')
        obj = dict(positive=unrelated, negative=none, reason='评价指向其他方法。', exclude_prior=True)
        row = checked(c,usage_labels=['background'],operation='description',sentiment='positive',evaluation_phrase='strong')
        self.assertTrue(review_stance(c,'detector',row,lambda *a:(obj,'r'))['applied'])
        self.assertEqual((row['sentiment'],row['impact']), ('neutral','not_observed'))

    def test_quoted_observation_is_not_criticism_of_its_reporter(self):
        c = context('Recurrent models are slow [1].')
        row = checked(c, operation='description',usage_labels=['background'],
                      sentiment='negative',evaluation_phrase='are slow')
        neg = dict(subject='recurrent models', link='unrelated', kind='weakness', phrase='are slow')
        none = dict(subject='',link='unrelated',kind='none',phrase='')
        obj = dict(negative=neg,positive=none,reason='讨论的是循环模型的代价。')
        review_stance(c,'filter',row,lambda *a:(obj,'r'))
        self.assertEqual((row['sentiment'],row['impact']),('neutral','not_observed'))

    def test_plain_comparison_can_be_neutral_but_uncertainty_does_not_veto(self):
        c = context('Results are similar to filters [1].')
        none = dict(subject='filters',link='target',kind='none',phrase='')
        for link,expected in [('target','neutral'), ('uncertain','positive')]:
            row = checked(c,operation='baseline',usage_labels=['result_comparison'],
                          sentiment='positive',evaluation_phrase='similar to filters [1]')
            obj = dict(positive=dict(none,link=link),negative=none,reason='仅对比分数。')
            review_stance(c,'filter',row,lambda *a:(obj,'r'))
            self.assertEqual(row['sentiment'],expected)
            self.assertEqual(row['usage_labels'],['result_comparison'])

    def test_two_uses_of_same_marker_keep_the_whole_argument(self):
        c = context('We apply the filter [1]. ' + 'Context. ' * 100 + 'We do not use the loss [1].')
        row = checked(c)
        excerpt(c,row)
        self.assertEqual(row['source_quotes'][0]['quote'],c['quote'])

    def test_turn_and_anaphora_keep_both_sides(self):
        c = context('Filters [1] work well. However, they have poor scalability.')
        row = checked(c,operation='description',usage_labels=['background'],sentiment='positive',evaluation_phrase='work well')
        pos = dict(subject='filters',link='group',kind='explicit_praise',phrase='work well')
        neg = dict(subject='filters',link='group',kind='weakness',phrase='poor scalability')
        obj = dict(positive=pos,negative=neg,reason='相同对象的效果与局限。')
        review_stance(c,'filters',row,lambda *a:(obj,'r'))
        self.assertEqual((row['sentiment'],row['impact']),('mixed','confirmed'))
        self.assertEqual(row['attribution']['scope'],'shared_group')

    def test_long_quotes_remain_literal_and_complete(self):
        c = context('A different section. '*48+'We apply the filter [1] to each pair. It works well. '+'Another point. '*46)
        row = checked(c,positive_phrase='works well',positive_object='target',negative_object='none')
        excerpt(c,row)
        q, = row['source_quotes']
        self.assertEqual(c['quote'][q['quote_start_in_context']:q['quote_end_in_context']],q['quote'])
        self.assertIn('works well',q['quote'])
        self.assertIn('[1]',q['quote'])
        self.assertLess(len(q['quote']),250)

    def test_two_notations_and_wrong_weights(self):
        matrix = '[1] F = softmax(V tanh(UH)) (3) features R = Fᵀ H (4)'
        scalar = '[1] ei = u⊤ tanh(Whi + b) (5) and α = softmax(e) vector = Σ i=1 αihi (6)'
        self.assertEqual(attention_pair(matrix)[1],['3','4'])
        self.assertEqual(attention_pair(scalar)[1],['5','6'])
        self.assertIsNone(attention_pair(matrix.replace('Fᵀ','Xᵀ'))[0])
        self.assertIsNone(attention_pair(scalar.replace('softmax(e)','softmax(s)'))[0])
        self.assertIsNone(attention_pair(scalar.replace('αihi','βihi'))[0])
        ctx=context('We employ a pooling layer [2], [1] that computes weights.')
        self.assertFalse(compare_formulas(ctx,PROFILE,lambda:({1:scalar},'other method')))

    def test_offline_misses_are_not_unknown(self):
        def missing(*args):
            raise LookupError('cache_miss')
        c = context('We apply the filter [1].')
        with self.assertRaisesRegex(LookupError,'cache_miss'):
            inquiry.assess(c,PROFILE,dict(evidence_policy=True),missing,missing,focused=True)
        c = context('We use a filter. Similar operations are widely studied [1].')
        with self.assertRaisesRegex(LookupError,'cache_miss'):
            inquiry.assess(c,PROFILE,dict(evidence_policy=True),
                           lambda *a:(output(use_phrase='We use a filter'),'r'),missing,focused=True)
