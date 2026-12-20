import unittest
import tempfile
from pathlib import Path
import pymupdf
from module_b.layout_evidence import sentence,inspect_page

class LayoutTests(unittest.TestCase):
    def test_sentence_offsets_remain_original(self):
        value='Earlier work. Lin et al. [18] is compared here. Later work.'
        start=value.index('[18]');row=sentence(value,start,start+4,0,len(value))
        self.assertEqual(row['quote'],value[row['span_start']:row['span_end']])
        self.assertIn('Lin et al. [18]',row['quote'])
        self.assertNotIn('Later work',row['quote'])
    def test_table_headers_and_formula_are_literal_not_attribution(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'layout.pdf';doc=pymupdf.open();page=doc.new_page()
            for x in [50,200,350]:page.draw_line((x,100),(x,180))
            for y in [100,140,180]:page.draw_line((50,y),(350,y))
            page.insert_text((65,125),'Method');page.insert_text((215,125),'Score')
            page.insert_text((65,165),'Baseline');page.insert_text((215,165),'90.5')
            page.insert_text((65,230),'A = B + C    (16)')
            doc.save(path);doc.close()
            row=inspect_page(str(path),1)
            self.assertTrue(row['tables'])
            grid=row['tables'][0]['grid']
            self.assertEqual([c for c in grid[0] if c],['Method','Score'])
            self.assertEqual(grid[1][grid[0].index('Method')],'Baseline')
            self.assertEqual(grid[1][grid[0].index('Score')],'90.5')
            self.assertEqual(row['equation_number_candidates'][0]['number'],16)
            self.assertIn('unverified',row['tables'][0]['attribution'])
