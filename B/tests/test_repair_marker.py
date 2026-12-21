from unittest import TestCase

from module_b.page_links import anchor_context, remove_margin_numbers, margin_transcript


class RepairMarkers(TestCase):
    def setUp(self):
        text="Prior work (Other et al., 2020; Lin et al., 2017) is discussed."
        self.ctx=dict(quote="a "+text+" z",span_start=22,span_end=22+len(text)+4,
            location=dict(page_start=5),bibliography_entry={},citation_group=dict(is_group=True),
            callout=dict(marker="(Other et al., 2020; Lin et al., 2017)"))
        self.link=dict(marker="Lin et al., 2017)",snippet=text,page=5,bib="Entry",bib_page=8)

    def test_parser_expands_to_full_parenthesis(self):
        self.assertTrue(anchor_context(self.ctx,[self.link]))
        self.assertTrue(self.ctx['citation_group']['is_group'])
        self.assertEqual(self.ctx['span_start'],24)
        self.assertEqual(self.ctx['span_end'],24+len(self.link['snippet']))
        self.assertEqual(self.ctx['bibliography_entry']['pdf_page'],8)

    def test_incompatible_location_or_ambiguous_mapping_remains_unresolved(self):
        for links in ([],[dict(self.link,page=7)],[dict(self.link,marker="Some et al., 2000)")],
                      [self.link,self.link],[dict(self.link,snippet="Other")]):
            self.assertFalse(anchor_context(self.ctx,links))
            self.assertEqual(self.ctx['span_start'],22)
        self.ctx["citation_group"]["is_group"]=False
        self.assertFalse(anchor_context(self.ctx,[self.link]))


    def test_only_aligned_margin_numbers_are_excluded(self):
        prose=[(72,y*19,'This is a sentence') for y in range(1,8)]
        numbers=[(36,y*19,str(y+420)) for y in range(1,8)]
        self.assertEqual(remove_margin_numbers(prose+numbers,612),set(range(7,14)))
        second=[(15,y+0.5,str(j+1)) for j,(_,y,_) in enumerate(numbers)]
        self.assertEqual(remove_margin_numbers(prose+numbers+second,612),set(range(7,21)))
        self.assertFalse(remove_margin_numbers(prose+numbers[:4],612))
        self.assertFalse(remove_margin_numbers(prose+[(180,y,s) for _,y,s in numbers],612))
        self.assertFalse(remove_margin_numbers(prose+[(x,y+4,s) for x,y,s in numbers],612))
        self.assertFalse(remove_margin_numbers(prose+[(x,y,str(2*int(s))) for x,y,s in numbers],612))

    def test_margin_numbers_do_not_break_citation(self):
        import pymupdf
        with pymupdf.open() as pdf:
            page=pdf.new_page()
            for i,s in enumerate(["We describe our main results [53].","We use this method (Lin et",
                                  "al., 2017) on the new data.","The next step is to learn",
                                  "our representation in Eq. 5."]):
                page.insert_text((72,72+i*20),s)
                page.insert_text((36,72+i*20),str(430+i))
            text=page.get_text()
            cleaned,audit=margin_transcript(pdf,[text])
            self.assertEqual(audit,{"1":list(range(430,435))})
            self.assertIn("Lin et al., 2017)"," ".join(cleaned[0].split()))
            self.assertIn("[53]",cleaned[0])
            self.assertEqual(text,page.get_text())
