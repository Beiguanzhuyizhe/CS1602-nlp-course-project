import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import numpy as np
from investigate import Services, Limit
from services import key
from module_c.inquiry import assess,decide,exact
from module_c.scholar import byline
from module_b.page_links import page_links,rebuild
from module_b.core import parse_tei
from module_b.retrieval import Index,chunks
from module_b.alternates import investigate
from discovery.contributions import matches,rank,original


class Tests(unittest.TestCase):
    def setUp(self):
        self.ctx=dict(context_id='c',quote='We use matrix attention [1].',callout={'marker':'[1]'},
                      citation_link_status='verified')
        self.profile=dict(title='Matrix attention',items=[dict(type='innovation',claim='matrix',quote='matrix attention'),
                                                          dict(type='resource',claim='data',quote='we release data')])
        self.obj=dict(quote=self.ctx['quote'],scope='target',sentiment='neutral',usage_labels=['method_adoption'],
                      contribution_id=0,rationale='采用',limitations='',query='')

    def decision(self,**kwargs):
        return decide(self.ctx,dict(self.obj,**kwargs),self.profile)

    def test_neutral_adoption(self):
        self.assertEqual(self.decision()['impact'],'confirmed')
        self.assertEqual(self.decision()['sentiment'],'neutral')

    def test_unknown_resource(self):
        x=self.decision(usage_labels=['resource_reuse'])
        self.assertEqual(x['impact'],'pending')
        self.assertIsNone(x['target_evidence'])

    def test_reuse_not_method(self):
        x=self.decision(usage_labels=['resource_reuse','method_adoption'],contribution_id=1)
        self.assertEqual(x['usage_labels'],['resource_reuse'])
        self.assertEqual(x['impact'],'confirmed')

    def test_no_group_adoption(self):
        self.ctx['citation_group']={'is_group':True}
        self.assertNotEqual(self.decision()['impact'],'confirmed')

    def test_shared_praise(self):
        self.ctx.update(quote='Excellent methods [1,2]',callout={'marker':'[1,2]'})
        x=self.decision(quote='@focus',scope='shared_group',sentiment='positive',
                        evaluation_phrase='Excellent',usage_labels=['background'])
        self.assertEqual(x['impact'],'confirmed')

    def test_extension(self):
        x=self.decision(usage_labels=['method_adoption','method_extension'],criticises_and_extends=True)
        self.assertEqual((x['usage_labels'],x['sentiment'],x['impact']),(['method_extension'],'mixed','confirmed'))

    def test_bad_quote(self):
        self.assertIsNone(exact('multiple multiple','multiple'))
        with self.assertRaises(ValueError):
            self.decision(quote='matrix attention')

    def test_depth(self):
        def ask(*args):
            return dict(self.obj,query='lookup',usage_labels=[],sentiment='unknown'), 'id'
        r=assess(self.ctx,self.profile,{},ask,lambda *args:['abc'])
        self.assertEqual(r['impact'],'unknown')
        self.assertEqual(len(r['trace']),3)

    def test_conflict_prevents_network(self):
        x=assess(dict(self.ctx,link_diagnostics=['equation_number_as_citation']),self.profile,{},None,None)
        self.assertEqual(x['stop_reason'],'link_conflict')

    def test_pdf_crosscheck(self):
        target=dict(title='An original matrix attention model',year=2022,authors=[{'name':'A Hu'},{'name':'B Liu'}])
        pages=['Figure 3: architecture [27]', '27. Hu, A., Liu, B. (2022). An original matrix attention model.']
        links=page_links(pages,target)
        self.assertEqual(links[0]['marker'],'[27]')
        self.assertEqual(parse_tei(rebuild(pages,links,target))['refs'][0]['marker'],'[27]')
        self.assertFalse(page_links(pages+[pages[1]],target))
        self.assertFalse(page_links(pages,dict(target,year=2023)))

    def test_byline(self):
        self.assertTrue(byline('Qing-Ming Huang','X, Qingming Huang, Fellow, IEEE, Y'))
        self.assertIsNone(byline('X','X, Yu, Fellow, IEEE'))

    def test_multiple_occurrences_are_not_grounded(self):
        self.assertFalse(original('my structured attention. my structured attention.', 'my structured attention'))
        self.assertEqual(original('my structured\nattention','my structured attention'),'my structured\nattention')

    def test_bm25_and_vectors(self):
        text='attention weights '*400+' database sql '*380
        data={'text':text,'blocks':[]}
        self.assertTrue(all(text[t['start']:t['end']]==t['text'] for t in chunks(data)))
        self.assertIn('sql',Index(data).search('sql',1)[0]['text'])
        def embed(xs):
            return np.array([[1.,0.] if 'sql' in s else [0.,1.] for s in xs])
        self.assertIn('sql',Index(data,embed).search('sql',1)[0]['text'])

    def test_offline_and_budget(self):
        with TemporaryDirectory() as tmp,patch('requests.get',side_effect=AssertionError('no network')):
            offline=Services(tmp,[])
            with self.assertRaises(LookupError):
                offline.fetch('https://example.com')
            with self.assertRaises(Limit):
                Services(tmp,['web'],{'web':0}).fetch('https://example.com')
            with self.assertRaises(LookupError):
                offline.ask('never',{})

    def test_replay_no_key(self):
        with TemporaryDirectory() as tmp:
            s=Services(tmp,['model'])
            s.call('model',key('x'),lambda:({'status':200},b'value'))
            _,data=Services(tmp,[]).call('model',key('x'),None)
            self.assertEqual(data,b'value')
            (Path(tmp)/'model'/key('x')).write_bytes(b'other')
            with self.assertRaises(ValueError):
                Services(tmp,[]).call('model',key('x'),None)

    def test_singleflight_vector_cache(self):
        from concurrent.futures import ThreadPoolExecutor
        import time
        calls=[]
        def generate():
            calls.append(1)
            time.sleep(.02)
            return {'status':200},b'vector'
        with TemporaryDirectory() as tmp:
            services=Services(tmp,['vector'])
            with ThreadPoolExecutor(6) as pool:
                rows=list(pool.map(lambda _: services.call('vector',key('same'),generate),range(8)))
            self.assertEqual(len(calls),1)
            self.assertEqual(len(rows),8)
            self.assertEqual(services.run_calls['vector'],1)

    def test_already_read(self):
        result=investigate({},lambda url:({'status':200,'sha256':'duplicate','id':'x','url':url},b'body'),
                           lambda work,fetch:({'https://example.com':'test'},[]),None,excluded={'duplicate'})
        self.assertEqual(result['status'],'duplicate_only')

    def test_metadata_and_control(self):
        w=dict(title='A structured sentence encoder',authors=[{'name':'H Lin'}],year=2022)
        self.assertFalse(matches(w,w['title'],['A Doe'],2022))
        self.assertTrue(matches(w,w['title'],['Lin'],2022))
        result=rank([dict(w,work_id=str(i)) for i in range(30)],w,10)
        self.assertEqual(sum(bool(x.get('control')) for x in result),2)
