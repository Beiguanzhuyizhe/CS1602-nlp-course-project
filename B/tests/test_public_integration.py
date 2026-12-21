import json
import unittest
from module_b.page_links import page_links
from module_b.public_search import extra_versions


class PublicIntegration(unittest.TestCase):
    target = dict(title='A reliable and general approach to syntax',
                  authors=[{'name':'Anna Example'},{'name':'Ben Auteur'}],year=2020)

    def test_unambiguous_member_of_damaged_group(self):
        pages = ['We found that earlier solutions were reliable [20, 23, 46? ].',
                 '[20] Anna Example, Ben Auteur. 2020. A reliable and general approach to syntax.']
        hit,=page_links(pages,self.target)
        self.assertEqual((hit['page'],hit['marker'],hit['bib_page']),(1,'[20, 23, 46? ]',2))
        self.assertIn(hit['marker'],pages[0])
        pages[1]=pages[1].replace('[20]','[46]')
        self.assertEqual(page_links(pages,self.target),[])

    def test_number_must_belong_to_identified_bibliography_entry(self):
        pages=['Many studies [2, 3].','[2] Not The Same Paper. Anna Example, Ben Auteur. 2020. A reliable and general approach to syntax.']
        self.assertEqual(page_links(pages,self.target),[])

    def test_filter_additional_providers(self):
        urls=[]
        def fetch(url):
            urls.append(url)
            return dict(status=200,url=url,id='id'),json.dumps({'response':{'docs':[
                dict(title_s=[self.target['title']],authFullName_s=['Anna Example'],producedDateY_i=2020,
                     fileMain_s='https://example.org/paper.pdf'),
                dict(title_s=['Something Else'],authFullName_s=['Anna Example'],producedDateY_i=2020,
                     fileMain_s='https://example.org/error.pdf')]}}).encode()
        links,trace=extra_versions(dict(self.target,external_ids=dict(doi='10.1234/demo')),fetch,providers=['hal_doi'])
        self.assertEqual(len(urls),1)
        self.assertEqual(trace[0]['provider'],'hal_doi')
        self.assertEqual(list(links),['https://example.org/paper.pdf'])

    def test_global_budget_is_not_an_empty_result(self):
        class Limit(Exception):
            pass
        def fetch(url):
            raise Limit()
        with self.assertRaises(Limit):
            extra_versions(self.target,fetch)
