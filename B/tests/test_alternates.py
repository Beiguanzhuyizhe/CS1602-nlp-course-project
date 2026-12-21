import unittest

from module_b.alternates import inspect_version


WORK = {'title': 'An Attention Method', 'external_ids': {'doi': '10.1234/example'}}
SOURCE = {'url': 'https://repository.example/article'}


class AlternateInspectionTests(unittest.TestCase):
    def inspect(self, metadata):
        raw = ('<html><title>Repository</title>' + metadata +
               '<meta name="citation_pdf_url" content="/paper.pdf"></html>').encode()
        return inspect_version(WORK, raw, SOURCE, lambda *_: [])

    def test_landing_page_without_metadata_keeps_the_declared_pdf(self):
        result = self.inspect('')
        self.assertEqual(result['links'], ['https://repository.example/paper.pdf'])
        self.assertNotIn('identity_mismatch', result['error'])

    def test_doi_without_title_does_not_break_attachment_recovery(self):
        result = self.inspect('<meta name="citation_doi" content="10.1234/example">')
        self.assertEqual(result['links'], ['https://repository.example/paper.pdf'])
        self.assertNotIn('identity_mismatch', result['error'])

    def test_title_punctuation_does_not_reject_matching_attachments(self):
        result = self.inspect('<meta name="citation_title" content="An Attention Method.">')
        self.assertEqual(result['links'], ['https://repository.example/paper.pdf'])

    def test_explicit_title_or_doi_conflict_rejects_attachments(self):
        for metadata in ('<meta name="citation_title" content="Another Study">',
                         '<meta name="citation_doi" content="10.1234/another">'):
            with self.subTest(metadata=metadata):
                result = self.inspect(metadata)
                self.assertEqual(result['error'], 'html_identity_mismatch')
                self.assertEqual(result['links'], [])

    def test_challenge_page_does_not_supply_download_links(self):
        result = inspect_version(WORK, b'<title>Access Denied</title>', SOURCE,
                                 lambda *_: ['https://repository.example/paper.pdf'])
        self.assertEqual(result['kind'], 'challenge')
        self.assertEqual(result['links'], [])
