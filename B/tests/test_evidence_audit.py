import unittest
from module_b.evidence_audit import classify,hierarchy,pdf_headings
import tempfile
from pathlib import Path
import pymupdf

class EvidenceAuditTests(unittest.TestCase):
    def test_parent_heading_and_unchanged_text(self):
        xml=b'<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div><head>Experiments</head><div><head>Datasets</head><p>Unique exact quotation.</p></div></div></body></text></TEI>'
        hs=hierarchy(xml,'Unique exact quotation.')
        self.assertEqual(classify(hs)['section_kind'],'experiment')
        self.assertEqual(hs[1][1],'Experiments')
    def test_no_header_equation_or_table_as_section(self):
        for h in ['ARTICLE IN PRESS','Table 1 Results','Figure 2 Method','(16)']:
            self.assertEqual(classify([('raw',h)])['section_kind'],'unknown')
    def test_dimerec_guidance_and_unknown_are_separate(self):
        self.assertEqual(classify([('tei','Guidance Extraction Module')])['section_kind'],'method')
        self.assertEqual(classify([('tei','Text-to-SQL')])['section_kind'],'unknown')
    def test_bold_table_header_not_a_pdf_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'test.pdf'
            doc=pymupdf.open();page=doc.new_page()
            page.insert_text((50,80),'Dataset',fontname='hebo')
            page.insert_text((180,80),'Domain',fontname='hebo')
            page.insert_text((280,80),'Size',fontname='hebo')
            page.insert_text((50,120),'2',fontname='hebo')
            page.insert_text((75,120),'Experiments',fontname='hebo')
            quote='A uniquely located paragraph for testing.'
            page.insert_text((50,160),quote)
            doc.save(p);doc.close()
            heads=pdf_headings(p,1,quote)
            self.assertFalse(any('Dataset' in h for source,h in heads))
            self.assertEqual(classify(heads)['section_kind'],'experiment')
