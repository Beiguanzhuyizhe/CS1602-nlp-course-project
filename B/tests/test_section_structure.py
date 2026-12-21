import unittest
import tempfile
from pathlib import Path
import pymupdf
from module_b.section_structure import kind,resolve_path,pdf_structure,infer
from module_b.genre_evidence import identify

def heading(title,level=1,prefix=None):return dict(caption=title,raw_heading=(prefix+' ' if prefix else '')+title,level=level,prefix=prefix)

class StructureTests(unittest.TestCase):
    def test_related_work_controls_method_subsection(self):
        label,path,h=resolve_path([heading('Related Work',prefix='2'),heading('Attention Models',2,'2.1')])
        self.assertEqual(label,'background')
    def test_method_chapter_is_not_citation_usage(self):
        self.assertEqual(resolve_path([heading('Methodology',prefix='3'),heading('Transformer',2,'3.2')])[0],'method')
    def test_figure_number_does_not_reset_chapter(self):
        self.assertEqual(resolve_path([heading('Experiments',prefix='5'),heading('Embedding vector concatenation',prefix='2')])[0],'experiment')
    def test_spaced_small_caps(self):
        self.assertEqual(kind('R ELATED W ORK'),'background')
    def test_review_architecture_vs_original_method(self):
        self.assertEqual(kind('Transformers and Their Architecture',True),'background')
        self.assertEqual(kind('Transformers and Their Architecture',False),'method')
    def test_experiment_and_architecture_labels_follow_ancestry(self):
        self.assertEqual(kind('3 Setup and pilot studies'), 'experiment')
        self.assertEqual(kind('4.2 Projection Fusion'), 'method')
        self.assertEqual(kind('4.2 Interaction Layer', True), 'background')
        self.assertEqual(kind('4 Applications', True), 'background')
        self.assertEqual(kind('4 Applications'), 'unknown')
        self.assertEqual(resolve_path([heading('Related work',prefix='2'),
                                       heading('Chart row',prefix='𝟏𝟏'),
                                       heading('GRU',2,'2.2')])[0], 'background')

    def test_roman_regular_font_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'paper.pdf';d=pymupdf.open();page=d.new_page()
            page.insert_text((50,80),'III. METHOD')
            quote='We apply the prior model [18] in a distinctive experiment.'
            page.insert_text((50,140),quote);d.save(p);d.close()
            result=infer(p,quote,'[18]',1,1)
            self.assertEqual(result['section_kind'],'method')
            self.assertEqual(result['anchor']['page'],1)

class GenreTests(unittest.TestCase):
    def test_customer_reviews_are_not_survey_evidence(self):
        r=identify('Attention for Customer Reviews','We present a comparative study with experiments on public datasets.', ['Methodology','Experiments'])
        self.assertEqual(r['genre_hint'],'research')
    def test_untitled_review_needs_scope_and_organization(self):
        abstract='We also present the main architectures. We then examine recent trends in medical datasets. We classify them according to source. We discuss technical and ethical issues.'
        r=identify('Recent Advances in Healthcare',abstract,['Architectures','Transformers','Challenges'])
        self.assertEqual(r['genre_hint'],'survey')
        self.assertGreaterEqual(len(r['evidence']),3)
    def test_survey_subtitle_requires_scholarly_scope(self):
        self.assertEqual(identify('Tools: survey, trends and outlook',
                                  'A survey of recent work on tasks.', [])['genre_hint'], 'survey')
        self.assertNotEqual(identify('Tools: survey, trends and outlook',
                                     'We conduct a survey of 300 library visitors.', [])['genre_hint'], 'survey')

    def test_questionnaire_and_survey_of_technical_papers(self):
        result=identify("A survey of software developers", "We conduct a survey among 1,234 developers.", [])
        self.assertEqual(result["genre_hint"],"research")
        result=identify("A survey of methods for users", "We present a survey of 120 papers.", [])
        self.assertEqual(result["genre_hint"],"survey")

    def test_no_claim_means_unknown(self):
        self.assertEqual(identify('A generic paper','An ambiguous abstract.',[])['genre_hint'],'unknown')

    def test_secondary_survey_does_not_make_original_analysis_a_review(self):
        abstract='We introduce a methodology for dataset analysis and perform an in-depth analysis of several datasets.\n\nIn the introduction we present a structured survey of existing datasets.'
        result=identify('Analysis of Research Datasets',abstract,['Introduction','Systems','Dataset Analysis','Results'])
        self.assertEqual(result['genre_hint'],'research')
        self.assertTrue(result['secondary_survey_component'])
        self.assertIn('primary_original',result['decision_basis'])
