"""The same shared marker can describe context, an implementation or a group result."""
import unittest
from module_c.operation import review
from test_evidence_policy import PROFILE, context, checked


class SharedSources(unittest.TestCase):
    def case(self, text, obj):
        ctx=context(text,'[1, 2]')
        ctx['citation_group']={'is_group':True}
        row=checked(ctx, use_phrase=text, scope='shared_group')
        packet={'marker':'[1, 2]', 'profile':PROFILE['items']}
        calls=[]
        def ask(prompt,payload,thinking):
            calls.append(payload)
            return dict(reason='检查评价对象和具体操作',**obj), 'audit'
        record=review(ctx,PROFILE,packet,row,ask,shared=True)
        self.assertEqual(len(calls),1)
        return row,record

    def test_design_motivation_with_group_praise(self):
        text='The work was inspired by the success of the filters [1, 2].'
        row,event=self.case(text,dict(use=[0], evidence_class='motivation',evaluation='group',
                                      positive='success of the filters'))
        self.assertTrue(event['applied'])
        self.assertEqual((row['usage_labels'],row['sentiment'],row['impact']),(['background'],'positive','confirmed'))
        self.assertIsNone(row['target_evidence'])
        self.assertEqual(row['attribution']['scope'],'shared_group')

    def test_citing_experiment_is_not_praise_of_the_sources(self):
        row,event=self.case('Our model improves markedly, consistent with findings [1, 2].',
                            dict(use=0,evidence_class='history',evaluation='unrelated'))
        self.assertTrue(event['applied'])
        self.assertEqual((row['sentiment'],row['impact']),('neutral','not_observed'))

    def test_filter_uses_two_adjacent_operations_without_evaluating_them(self):
        row,event=self.case('We apply the widely used filters [1, 2]. We score tokens then pool the results.',
                            dict(use=0,application=1,target_id=0,evidence_class='component',evaluation='none'))
        self.assertTrue(event['applied'])
        self.assertEqual((row['usage_labels'],row['sentiment'],row['impact']),(['method_adoption'],'neutral','confirmed'))
        self.assertIn('score tokens',row['evidence_phrases']['application'])
        self.assertEqual(row['target_contribution'],PROFILE['items'][0]['claim'])

    def test_cannot_promote_from_unrelated_text_or_unresolved_source(self):
        text='We use filters [1, 2]. The sample is small. A new claim follows. Another tool is excellent.'
        for bad in (dict(use=0,evaluation='group',positive='is excellent',evidence_class='history'),
                    dict(use=2,evaluation='none',evidence_class='history'),
                    dict(use=[0,2],evaluation='none',evidence_class='history'),
                    dict(use=0,evaluation='group',positive='no such statement',evidence_class='history'),
                    dict(use=0,application=True,target_id=0,evaluation='none',evidence_class='component'),
                    dict(use=0,application=0,target_id=1,evaluation='none',evidence_class='component')):
            with self.subTest(bad):
                _,event=self.case(text,bad)
                self.assertFalse(event.get('applied'))