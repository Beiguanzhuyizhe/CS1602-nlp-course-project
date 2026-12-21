import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from module_b.core import parse_tei, extract, run, reextract, read, write, records, digest, stable
from module_b.tools import execute_tool
from module_b.validation import validate

TEI = b'''<TEI xmlns="http://www.tei-c.org/ns/1.0"><text><body><div><head>Methods</head>
<p>We use the method <ref type="bibr" target="#b1 #b2" coords="1,10,20,30,10;2,10,20,30,10">[3,7]</ref>.</p>
<p>Further details across columns.</p></div></body><back><listBibl>
<biblStruct xml:id="b1"><analytic><title level="a">Target Method Paper</title><author><persName><surname>Lin</surname></persName></author></analytic><idno type="DOI">10.1234/test</idno></biblStruct>
<biblStruct xml:id="b2"><analytic><title level="a">Other Method Paper</title></analytic></biblStruct>
</listBibl></back></text></TEI>'''


class ModuleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.a = self.root/'a.json'
        self.cfg = self.root/'config.json'
        self.url = 'https://example.invalid/paper.pdf'
        self.target = dict(work_id='target', title='Target Method Paper', external_ids={'doi':'10.1234/test'}, authors=[{'name':'Zhouhan Lin'}])
        self.candidate = dict(candidate_id='candidate', target_work_id='target', citing_work_id='citing')
        write(self.a, dict(run_id='a', representatives=[self.target], citing_works=[dict(work_id='citing', title='Citing', fulltext_urls=[self.url])], candidates=[self.candidate]))
        cache = self.root/'cache'
        cache.mkdir()
        pdf = pymupdf.open()
        pdf.new_page(); pdf.new_page()
        data = pdf.tobytes(); pdf.close()
        key = cache/stable(self.url)
        key.with_suffix('.pdf').write_bytes(data)
        write(key.with_suffix('.json'), dict(final_url=self.url, retrieved_at='2026-12-08T00:00:00+00:00', sha256=digest(data)))
        tei = cache/(digest(data)+'.tei.xml')
        tei.write_bytes(TEI)
        write(tei.with_suffix('.hash.json'), dict(sha256=digest(TEI)))
        write(self.cfg, dict(cache_dir='cache', grobid_url='http://localhost:8070', data_kind='synthetic_fixture'))

    def tearDown(self):
        self.temp.cleanup()

    def package(self):
        out = self.root/'b'
        with patch('requests.get', side_effect=AssertionError('network forbidden')), patch('requests.post', side_effect=AssertionError('network forbidden')):
            self.assertEqual(run(self.a,self.cfg,out,True),0)
        self.assertEqual(validate(self.a,out),[])
        return out

    def test_offline_portable_and_quote(self):
        out = self.package()
        moved = self.root/'moved'
        shutil.copytree(out,moved)
        self.assertEqual(validate(self.a,moved),[])
        c = records(out,'contexts')[0]
        self.assertEqual(c['location']['page_end'],2)
        self.assertEqual(c['callout']['marker'],'[3,7]')

    def test_reextract_portable_package_without_cache_or_network(self):
        package = self.package()
        shutil.rmtree(self.root/'cache')
        out = self.root/'reextracted'
        with patch('requests.get',side_effect=AssertionError('no network')),patch('requests.post',side_effect=AssertionError('no network')):
            self.assertEqual(reextract(self.a,package,out),0)
        self.assertEqual(validate(self.a,out),[])
        self.assertEqual(records(out,'contexts')[0]['callout']['marker'],'[3,7]')
        self.assertTrue(records(out,'contexts')[0]['citation_group']['is_group'])
        self.assertEqual(validate(self.a,package),[])

    def test_wrong_bibliography_and_author_year(self):
        parsed = parse_tei(TEI.replace(b'[3,7]',b'(Lin et al., 2017)'))
        doc = dict(document_id='d',page_count=2)
        cs, status = extract(parsed,self.candidate,self.target,doc)
        self.assertEqual(status,'context_ready')
        self.assertIn('Lin et al.',cs[0]['callout']['marker'])
        parsed['refs'][0]['targets']=['#b2']
        self.assertEqual(extract(parsed,self.candidate,self.target,doc)[0],[])
        parsed['bibliography'][0]['ids']=[]
        parsed['bibliography'][0]['surnames']=[]
        self.assertEqual(extract(parsed,self.candidate,self.target,doc)[0],[])

    def test_expand_and_idempotency(self):
        out = self.package()
        c = records(out,'contexts')[0]
        request=self.root/'request.json'
        write(request,dict(request_id='r',candidate_id='candidate',action='expand_context',args=dict(context_id=c['context_id'],scope='section')))
        expanded=self.root/'expanded'
        self.assertEqual(execute_tool(request,self.a,out,expanded,True),0)
        self.assertEqual(validate(self.a,expanded),[])
        self.assertEqual(len(records(expanded,'contexts')),2)
        repeated=self.root/'repeated'
        self.assertEqual(execute_tool(request,self.a,expanded,repeated,True),0)
        self.assertEqual(len(records(repeated,'contexts')),2)
        self.assertEqual(records(out,'contexts')[0],c)
        req=read(request);req['request_id']='different_request_same_range';write(request,req)
        equivalent=self.root/'equivalent'
        self.assertEqual(execute_tool(request,self.a,expanded,equivalent,True),0)
        self.assertEqual(len(records(equivalent,'contexts')),2)
        self.assertEqual(validate(self.a,equivalent),[])
        section=records(equivalent,'contexts')[-1]
        req['request_id']='shrink';req['args']=dict(context_id=section['context_id'],scope='paragraph');write(request,req)
        shrink=self.root/'shrink'
        self.assertEqual(execute_tool(request,self.a,equivalent,shrink,True),2)
        self.assertEqual(len(records(shrink,'contexts')),2)
        self.assertEqual(validate(self.a,shrink),[])


    def test_alternate_excludes_old_and_preserves_ready(self):
        out=self.package()
        request=self.root/'request.json'
        write(request,dict(request_id='alt',candidate_id='candidate',action='find_alternate_version',args=dict(candidate_id='candidate',work_id='citing',exclude_document_ids=[])))
        target=self.root/'alt'
        self.assertEqual(execute_tool(request,self.a,out,target,True),2)
        self.assertEqual(len(records(target,'documents')),1)
        self.assertEqual(validate(self.a,target),[])

    def test_tamper_rejected(self):
        out=self.package()
        d=records(out,'documents')[0]
        (out/d['file_path']).write_bytes(b'bad')
        self.assertTrue(validate(self.a,out))

    def test_bad_context_rejected(self):
        for field,value in [('document_id','missing'),('span_end',999999),('quote','wrong'),('location',dict(page_start=0,page_end=1))]:
            out=self.root/('bad_'+field)
            base=self.root/'b'
            if not base.exists(): self.package()
            shutil.copytree(base,out)
            cs=records(out,'contexts'); cs[0][field]=value
            (out/'raw/contexts.jsonl').write_text(json.dumps(cs[0])+'\n',encoding='utf-8')
            self.assertTrue(validate(self.a,out))

    def test_missing_cache_and_no_overwrite(self):
        cfg=read(self.cfg); cfg['cache_dir']='empty'; write(self.cfg,cfg)
        out=self.root/'missing'
        with patch('requests.get',side_effect=AssertionError('network forbidden')):
            self.assertEqual(run(self.a,self.cfg,out,True),2)
        self.assertEqual(records(out,'candidate_status')[0]['status'],'fulltext_missing')
        self.assertIn('cache_miss',records(out,'acquisition_attempts')[0]['error_code'])
        with self.assertRaises(FileExistsError): run(self.a,self.cfg,out,True)

    def test_real_input_60(self):
        from module_b.core import load_a
        a,_=load_a(Path(__file__).resolve().parents[2]/'A/runs/lin_zhouhan_final/raw/handoff.json')
        self.assertEqual(len(a['candidates']),60)

    def test_parse_failure_retains_real_document(self):
        for p in (self.root/'cache').glob('*.tei.xml'):
            p.unlink()
        out=self.root/'parse_failure'
        self.assertEqual(run(self.a,self.cfg,out,True),2)
        self.assertEqual(records(out,'candidate_status')[0]['status'],'parse_failed')
        self.assertEqual(len(records(out,'documents')),1)
        self.assertEqual(records(out,'contexts'),[])
        self.assertEqual(validate(self.a,out),[])

    def test_http_failure_and_html_rejected(self):
        from module_b.core import acquire
        import requests
        work=dict(work_id='w',fulltext_urls=['https://example.invalid/new'])
        cfg=read(self.cfg); cfg['cache_dir']=str(self.root/'cache')
        target=self.root/'http'; (target/'assets').mkdir(parents=True)
        with patch('requests.get',side_effect=requests.HTTPError('404')):
            docs, attempts=acquire(work,['candidate'],cfg,target,False)
        self.assertEqual(docs,[])
        self.assertIn('404',attempts[0]['error_code'])
        from unittest.mock import MagicMock
        response=MagicMock(); response.url=work['fulltext_urls'][0]
        response.iter_content.return_value=[b'<html>Login</html>']
        response.__enter__.return_value=response
        with patch('requests.get',return_value=response):
            docs, attempts=acquire(work,['candidate'],cfg,target,False)
        self.assertEqual(docs,[])
        self.assertIn('not_pdf',attempts[0]['error_code'])


if __name__=='__main__': unittest.main()
