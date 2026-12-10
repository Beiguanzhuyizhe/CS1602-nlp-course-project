import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, MagicMock
from urllib.parse import urlencode

from module_b.core import digest, stable, write, parse_tei, extract
from module_b.recovery import classify_html, jats_to_tei, html_to_tei, recover

JATS=b'''<article><front><article-meta><article-id pub-id-type="doi">10.1234/citing</article-id>
<title-group><article-title>A citing paper</article-title></title-group></article-meta></front>
<body><sec><title>Methods</title><p>We use a method <xref ref-type="bibr" rid="R1">[1]</xref> in our system.</p></sec></body>
<back><ref-list><ref id="R1"><element-citation><person-group><name><surname>Lin</surname></name></person-group>
<article-title>Target method</article-title><pub-id pub-id-type="doi">10.1234/target</pub-id></element-citation></ref></ref-list></back></article>'''
WORK=dict(work_id='citing',title='A citing paper',external_ids={'doi':'10.1234/citing'},fulltext_urls=['https://pmc.ncbi.nlm.nih.gov/articles/PMC7/pdf/main.pdf'])


class RecoveryTests(TestCase):
    def test_structured_text_maps_reference_without_fabricating_pdf_pages(self):
        parsed=parse_tei(jats_to_tei(JATS,WORK))
        contexts,status=extract(parsed,dict(candidate_id='c',target_work_id='t',citing_work_id='citing'),
            dict(external_ids={'doi':'10.1234/target'},authors=[],title='Target method'),
            dict(document_id='d',media_type='application/xml',page_count=None))
        self.assertEqual(status,'context_ready')
        self.assertEqual(contexts[0]['location']['kind'],'html')
        self.assertIsNone(contexts[0]['location']['page_start'])
        self.assertEqual(contexts[0]['quote'],parsed['text'][contexts[0]['span_start']:contexts[0]['span_end']])

    def test_wrong_identity_and_abstract_only_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'identity_mismatch'):
            jats_to_tei(JATS,dict(WORK,external_ids={'doi':'10.other/wrong'}))
        with self.assertRaisesRegex(ValueError,'no_article_body'):
            jats_to_tei(JATS.replace(b'<body>',b'<abstract>').replace(b'</body>',b'</abstract>'),WORK)
        page,diagnosis=classify_html(b'<html><title>Paper</title><meta name="citation_doi" content="10.1234/citing"><meta name="citation_title" content="A citing paper"><section data-title="Abstract"><p>Only abstract</p></section></html>','https://example.invalid')
        with self.assertRaisesRegex(ValueError,'abstract_or_unsupported'):
            html_to_tei(page,WORK,diagnosis)

    def test_jats_preserves_section_for_expansion(self):
        data=JATS.replace(b'</p></sec>',b'</p><p>More details in the same section.</p></sec>')
        parsed=parse_tei(jats_to_tei(data,WORK))
        self.assertEqual(len(parsed['blocks']),2)
        self.assertEqual(parsed['blocks'][0]['section_id'],parsed['blocks'][1]['section_id'])

    def test_page_diagnosis_and_declared_redirects(self):
        _,d=classify_html(b'<title>Redirecting</title><meta http-equiv="refresh" content="0; url=https://www.sciencedirect.com/science/article/pii/1">','https://example.invalid')
        self.assertEqual(d['page_kind'],'redirect_page')
        self.assertEqual(len(d['redirects']),1)
        _,d=classify_html(b'<title>Paper</title><p>Access this article Buy Now</p>','https://example.invalid')
        self.assertEqual(d['page_kind'],'access_page')
        with self.assertRaisesRegex(ValueError,'empty_response'):
            classify_html(b'','https://example.invalid')

    def test_complete_structured_html_preserves_bibliography_hyperlinks(self):
        source=b'''<html><title>A citing paper</title><meta name="citation_doi" content="10.1234/citing">
        <meta name="citation_title" content="A citing paper"><article>
        <section data-title="Introduction"><p>Earlier work <a href="#ref-CR1">[1]</a> motivates this study.</p></section>
        <section data-title="Methods"><p>We use a method <a href="#ref-CR1">[1]</a> in our system.</p></section>
        <ol><li id="ref-CR1">Lin. Target method. <a href="https://doi.org/10.1234/target">DOI</a></li></ol>
        </article></html>'''
        page,d=classify_html(source,'https://example.invalid/article')
        parsed=parse_tei(html_to_tei(page,WORK,d))
        contexts,status=extract(parsed,dict(candidate_id='c',target_work_id='t',citing_work_id='citing'),
            dict(external_ids={'doi':'10.1234/target'},authors=[],title='Target method'),
            dict(document_id='d',media_type='text/html',page_count=None))
        self.assertEqual(status,'context_ready')
        self.assertEqual(len(contexts),2)

    def test_offline_jats_recovery_never_calls_network(self):
        with TemporaryDirectory() as td:
            root=Path(td);cache=root/'cache';cache.mkdir();out=root/'out';(out/'assets').mkdir(parents=True)
            url='https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/?'+urlencode({'verb':'GetRecord','metadataPrefix':'pmc','identifier':'oai:pubmedcentral.nih.gov:7'})
            key=cache/(stable(url)+'-recovery');key.with_suffix('.body').write_bytes(JATS)
            write(key.with_suffix('.json'),dict(final_url=url,status_code=200,content_type='application/xml',retrieved_at='2026-12-10',sha256=digest(JATS)))
            with patch('requests.get',side_effect=AssertionError('network forbidden')):
                docs,attempts=recover(WORK,['c'],dict(cache_dir=str(cache),recovery={'max_requests_per_work':2}),out,True,())
            self.assertEqual(len(docs),1)
            self.assertEqual(docs[0]['media_type'],'application/xml')
            self.assertEqual(attempts[-1]['next_action'],'extract_xml_citations')

    def test_transient_retry_is_bounded_and_access_error_does_not_loop(self):
        with TemporaryDirectory() as td:
            root=Path(td);cache=root/'cache';cache.mkdir();out=root/'out';(out/'assets').mkdir(parents=True)
            def response(status):
                r=MagicMock();r.__enter__.return_value=r;r.status_code=status;r.url='https://example.invalid/p';r.headers={'Content-Type':'text/html'};r.iter_content.return_value=[b'<title>Denied</title>'];return r
            with patch('requests.get',side_effect=[response(429),response(403)]) as get,patch('module_b.recovery.time.sleep'):
                docs,attempts=recover(dict(WORK,external_ids={},fulltext_urls=['https://example.invalid/p']),['c'],dict(cache_dir=str(cache),recovery={'max_requests_per_work':1}),out,False,())
            self.assertEqual(get.call_count,2)
            self.assertEqual(docs,[])
            self.assertEqual(attempts[0]['status_code'],403)
            self.assertEqual(attempts[-1]['next_action'],'stop_with_unknown')
