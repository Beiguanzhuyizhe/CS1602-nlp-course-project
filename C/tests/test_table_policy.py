from unittest import TestCase
from unittest.mock import Mock
from module_c.stance import table_context
from module_c.operation import review


class TableReview(TestCase):
    def setUp(self):
        self.phrase="demonstrated an improvement (Table 3)"
        self.ctx=dict(quote="Our setup resembles existing designs [2,8] and "+self.phrase+".",
                      callout=dict(marker="[2,8]"))
        self.row=dict(review_link=True,sentiment="positive",impact="confirmed",
                      evidence_phrases=dict(positive=self.phrase))
        self.table=dict(target_number=8,matched=False,row_references=[2,3,9],number=3)
        self.response=dict(finding="history",use=0,reason="设计一致。")

    def apply(self):
        def ask(_,payload,think):
            self.assertEqual(payload["table_support"],self.table)
            return self.response,"a"
        return review(self.ctx,dict(items=[]),{},self.row,ask,table=self.table)

    def test_missing_row_cannot_override_explicit_group_praise(self):
        self.response["evaluation"]="retained"
        self.apply()
        self.assertEqual(self.row["sentiment"],"positive")
        self.assertEqual(self.row["impact"],"confirmed")

    def test_unrelated_table_result_does_not_establish_group_praise(self):
        self.response["evaluation"]="unrelated"
        record=self.apply()
        self.assertTrue(record["excluded_evaluation"])
        self.assertEqual(self.row["sentiment"],"neutral")
        self.assertEqual(self.row["impact"],"not_observed")
        self.assertEqual(self.row["evidence_phrases"]["positive"],"")

    def test_missing_evaluation_is_unresolved(self):
        self.apply()
        self.assertEqual((self.row["sentiment"],self.row["impact"]),("unknown","unknown"))

    def test_table_lookup_only_if_phrase_refers_to_a_table(self):
        answer=Mock(return_value=self.table)
        self.assertEqual(table_context(self.row,answer),self.table)
        answer.assert_called_once_with(self.phrase)
        self.row["evidence_phrases"]["positive"]="showed an improvement"
        self.assertIsNone(table_context(self.row,self.fail))

    def test_adoption_does_not_protect_an_unrelated_evaluation(self):
        from test_evidence_policy import PROFILE, context, output
        from module_c.inquiry import assess
        ctx=context(self.ctx['quote'],'[2,8]')
        ctx['citation_group']={'is_group':True}
        proposal=output(sentiment="positive",positive_phrase=self.phrase,
                        use_phrase="Our setup resembles existing designs [2,8]",
                        scope="shared_group",extent="design")
        self.response.update(evaluation="unrelated")
        def ask(prompt, payload, thinking=False):
            if 'table_support' in payload:
                return self.response,'review'
            return proposal, 'first'
        row=assess(ctx,PROFILE,dict(evidence_policy=True),ask,lambda *a:[],
                   focused=True,shared_review=True,check_subject=True,table_support=lambda _:self.table)
        self.assertEqual((row['usage_labels'],row['sentiment'],row['impact']),
                         (['background'],'neutral','not_observed'))
        self.assertEqual(sum(e['action']=='focused_review' for e in row['trace']),1)
        self.assertIsNone(row['target_evidence'])
