"""Only proof of a common physical marker can merge two parsed excerpts."""
from pathlib import Path
import tempfile
import unittest

import pymupdf

from module_b.reading import unique_occurrences, _page_anchor, unlabelled_abstract


def context(i, text, heading=None, target='target', page=1, state='verified'):
    return dict(context_id=i, document_id='d', target_work_id=target, quote=text, callout=dict(marker='[5]'),
                location=dict(page_start=page, page_end=page, section=heading), citation_link_status=state)


class AbstractTests(unittest.TestCase):
    def test_byline_and_reference_barriers(self):
        with tempfile.TemporaryDirectory() as tmp:
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                page.insert_text((20, 60), 'Analysis of Language Representation')
                page.insert_text((20, 110), 'EXAMPLE AUTHOR, Example University')
                page.insert_textbox((20, 180, 540, 310),
                    'We present an approach to the allocation of data. ' * 4, fontsize=10)
                page.insert_text((20, 340), 'CCS Concepts: Computing methodologies')
                page.insert_text((20, 410), 'ACM Reference Format:')
                pdf.save(Path(tmp)/'paper.pdf')
            text = unlabelled_abstract(Path(tmp)/'paper.pdf')
            self.assertEqual(text.count('We present'), 4)
            self.assertNotIn('AUTHOR', text)
            self.assertNotIn('CCS', text)


class Occurrences(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.docs = dict(d=dict(media_type='application/pdf', file_path='check.pdf'))
        self.a = 'A component aggregates token features by scoring all interactions using a shared vector [5].'
        self.b = 'By contrast, a classifier with an auxiliary loss has several adjustable features [5].'
        with pymupdf.open() as pdf:
            for _ in range(2):
                page = pdf.new_page()
                page.insert_text((20, 90), self.a+'\n'+self.b, fontsize=8)
            pdf.save(self.base/'check.pdf')

    def test_keep_other_occurrences_versions_targets_and_conflicts(self):
        rows = [context('too-long', 'Index '+self.a+' More text.'),
                context('clean', self.a, 'Methods'), context('other', self.b),
                context('next', self.a, page=2), context('wrong', self.a, state='unverified'),
                context('uncertain', self.a+' '+self.b), context('another', self.a, target='second')]
        keep, aliases = unique_occurrences(self.base, self.docs, rows)
        self.assertEqual(set(aliases), {'too-long'})
        self.assertEqual(aliases['too-long']['retained'], 'clean')
        self.assertEqual(keep, rows[1:])
        self.assertEqual(len(rows), 7)

    def test_short_or_repeated_text_cannot_anchor(self):
        page = ''.join(c for c in self.a.casefold() if c.isalnum())
        self.assertIsNone(_page_anchor('It works [5]', '[5]', page))
        self.assertIsNone(_page_anchor(self.a, '[5]', page+page))
        self.assertIsNone(_page_anchor(self.a+' [5]', '[5]', page))

    def test_missing_pdf_retains_all(self):
        rows = [context('x',self.a), context('y',self.a)]
        self.docs['d']['file_path']='absent.pdf'
        self.assertEqual(unique_occurrences(self.base, self.docs, rows), (rows, {}))
