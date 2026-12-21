import unittest
from discovery.recovery import RecoveryPolicy,recover


class AdditionalSourceTests(unittest.TestCase):
    def test_additional_sources_obey_the_shared_action_gate(self):
        calls = []
        def fetch(url):
            calls.append(url)
            return dict(status=200,sha256='body'), b'{}'
        def extra(work,request,providers):
            request('https://example.org/meta')
            return {'https://example.org/unique.pdf':'title_author_year'},[]
        from unittest.mock import patch
        with patch('discovery.recovery.discover',return_value=({},[])):
            row=recover(dict(work_id='w',title='t',external_ids={}),fetch,lambda *_:dict(index={}),
                     extra_sources={'test':extra},policy=RecoveryPolicy(max_steps=1))
        self.assertEqual(calls,['https://example.org/meta'])
        self.assertEqual(row['stop_reason'],'step_limit')
        self.assertEqual(row['document_requests'],0)

    def test_exclusion_is_shared_with_new_metadata_provider(self):
        def fetch(url):
            return dict(status=200,sha256='already-seen'), b'dup'
        def extra(work,request,providers):
            return {'https://example.org/duplicate.pdf':'title_author_year'},[]
        from unittest.mock import patch
        with patch('discovery.recovery.discover',return_value=({},[])):
            row=recover(dict(work_id='w',title='t',external_ids={}),fetch,lambda *_:self.fail('duplicate'),
                        extra_sources={'test':extra},excluded={'already-seen'})
        self.assertEqual(row['status'],'duplicate_only')
        self.assertEqual(row['document_requests'],1)
