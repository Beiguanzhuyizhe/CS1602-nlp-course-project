import unittest
from unittest.mock import patch

from cold import publisher_urls
from module_b.alternates import check_pdf
from recheck import exact


class RetrievalChecks(unittest.TestCase):
    def test_author_affiliation(self):
        work=dict(title="Linear attention",authors=[dict(name="Sahar Dastani")])
        for suffix in ("1,2", "12", ""):
            with patch("module_b.alternates.pdf_index",return_value={"text":"Linear attention Sahar Dastani"+suffix+" abstract"*300}):
                self.assertTrue(check_pdf(work,b""))
        for suffix in ("son", "1son","123"):
            with patch("module_b.alternates.pdf_index",return_value={"text":"Linear attention Sahar Dastani"+suffix+" abstract"*300}):
                with self.assertRaises(ValueError):
                    check_pdf(work,b"")

    def test_publisher_routes(self):
        def links(doi):
            return list(publisher_urls(dict(external_ids=dict(doi=doi),fulltext_urls=["https://www.mdpi.com/1234-5678/3/2/42/pdf?version=123"])))
        self.assertIn("journal-03-00042.pdf?version=123",links("10.3390/journal3020042")[0])
        self.assertEqual([],links("10.3333/other"))
        self.assertTrue(links("10.30534/ijatcse/2025/011422025")[0].endswith("ijatcse011422025.pdf"))
        self.assertTrue(links("10.1145/123")[0].startswith("https://dl.acm.org/"))
        self.assertTrue(links("10.1007/123")[0].endswith("123.pdf"))

    def test_unique_page_quote(self):
        self.assertTrue(exact("abc def ghi","abc def"))
        self.assertFalse(exact("abc def abc def","abc def"))
        self.assertFalse(exact("abc def","invented text"))
