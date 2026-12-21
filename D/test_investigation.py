import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import numpy as np
from investigate import Services, Limit, Investigation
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

    def test_reuse_only(self):
        self.ctx['quote']='We use their data [1].'
        x=self.decision(quote='@focus',usage_labels=['resource_reuse','method_adoption'],contribution_id=1,resource_phrase='their data')
        self.assertEqual(x['usage_labels'],['resource_reuse'])
        self.assertEqual(x['impact'],'confirmed')

    def test_independent_resource_and_method(self):
        self.ctx['quote']='We use matrix attention and their data [1].'
        x=self.decision(quote='@focus',usage_labels=['resource_reuse','method_adoption'],contribution_id=0,
                        resource_id=1,resource_phrase='their data',use_phrase='use matrix attention')
        self.assertEqual(x['usage_labels'],['method_adoption','resource_reuse'])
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

    def test_ten_levels(self):
        for n,expected in [(10,'depth_limit'),(2,'no_new_material')]:
            ids=iter(range(15))
            def ask(*args):
                return dict(self.obj,query='lookup '+str(next(ids)),usage_labels=[],sentiment='unknown'),'id'
            result=assess(self.ctx,self.profile,{},ask,lambda *args:['text'] if n==10 else [])
            self.assertEqual(result['stop_reason'],expected)
            self.assertEqual(sum(t['action']=='search' for t in result['trace']),n)
        with self.assertRaises(ValueError):
            assess(self.ctx,self.profile,{},None,None,11)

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

    def test_query_fallback_does_not_change_later_search_mode(self):
        app=Investigation.__new__(Investigation)
        app.modes={}
        app.vector=True
        app.target_data={'work':dict(text='example',blocks=[])}
        with patch.object(app,'index') as index:
            index.return_value.search.side_effect=[LookupError(),[{'start':0}],ValueError('cache integrity failure')]
            hits,mode=app.search_index('work','example')
            self.assertEqual(mode,'bm25:LookupError')
            self.assertTrue(hits)
            self.assertEqual(app.search_index('work','cached'),([{'start':0}],'hybrid'))
            with self.assertRaisesRegex(ValueError,'cache integrity failure'):
                app.search_index('work','corrupt')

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

    def test_hyphen_alignment(self):
        text='In self- attention [2] we trust.'
        row=exact(text,'self-attention [2]')
        self.assertEqual(text[row['quote_start_in_context']:row['quote_end_in_context']],'self- attention [2]')
        self.assertIsNone(exact(text+' self-attention [2]','self-attention [2]'))
        self.assertIsNone(exact(text,'self attention [2]'))

    def test_table_alignment(self):
        from module_b.tables import aligned_rows
        header=['Model','Dev\nEM EX','Test\nEM EX']
        rows=list(aligned_rows([header,['Base\nX + Y','1 2\n3 4','5 6\n7 8']],'X'))
        self.assertEqual(rows,[dict(approach='X + Y',metrics={'Dev EM':'3','Dev EX':'4','Test EM':'7','Test EX':'8'})])
        self.assertFalse(list(aligned_rows([header,['X','1 2','3']],'X')))

    def test_supplement_year(self):
        from module_c.corroborate import validate_record,mailbox_in_paper
        entry=dict(name_local='王一',institution='示例大学',institution_en='Example',
                   mailbox='wangyi@example.edu',profile='https://lab.example.edu',year=2025,title='Fellow')
        paper='Yi Wang Example {a, wangyi}@example.edu'
        self.assertFalse(mailbox_in_paper(paper,'wang@example.edu'))
        def check(year):
            return validate_record(entry,dict(name='Yi Wang',affiliations=['Example']),paper,
                                   dict(year=year),'王一 wangyi@example.edu','2025 Fellow 王一 示例大学')
        self.assertEqual(check(2023),'after_publication')
        self.assertEqual(check(2025),'same_year')
        self.assertEqual(check(2026),'before_publication')

    def test_retry_once_after_cached_denial(self):
        with TemporaryDirectory() as temp:
            srv=Services(Path(temp),{'web'})
            def denied():
                return {'status':403},b'no'
            srv.call('web','doc',denied)
            offline=Services(Path(temp),set())
            self.assertEqual(offline.call('web','doc',self.fail)[0]['status'],403)
            online=Services(Path(temp),{'web'})
            online.call('web','doc',denied)
            online.call('web','doc',self.fail)
            self.assertEqual(online.run_calls['web'],1)

    def test_history_reference(self):
        target=dict(title='A long title for a structured sentence embedding',year=2017,
                    authors=[dict(name='A Lin'),dict(name='M Feng')])
        pages=['Lin et al., 2017 introduced this.', 'A Lin, M Feng. '+target['title']+'. In Proceedings of the International Conference on Learning Representations (ICLR), 2017.']
        self.assertEqual(page_links(pages,target)[0]['page'],1)
        self.assertFalse(page_links([pages[0],pages[1].replace('2017','2016')],target))

    def test_ligature_and_newlines(self):
        text='The beneﬁt of infor- mation about self- attention [1].'
        row=exact(text,'The benefit of information about self-attention [1].')
        self.assertEqual(row['quote'],text)

    def test_group_range(self):
        from module_b.page_links import group_contains
        self.assertTrue(group_contains('[38–41]',39))
        self.assertTrue(group_contains('[16, 17]',17))
        self.assertFalse(group_contains('[18, 20]',19))

    def test_unavailable_directory(self):
        from module_c.scholar import directories
        r=directories(lambda *args:({'status':403,'sha256':'x'},b''),{'ACL':'https://example.org'})
        self.assertEqual(r['ACL']['health'],'unavailable')
        self.assertEqual(r['ACL']['attempts'][0]['status'],403)

    def test_presets(self):
        from ablation import PRESETS
        from investigate import boolean
        self.assertFalse(boolean('false'))
        self.assertTrue(boolean('True'))
        for i in range(1,7):
            self.assertEqual(sum(PRESETS['E'+str(i)].values()),i)
        self.assertFalse(PRESETS['E4']['embedding'])
        self.assertFalse(PRESETS['E5']['review'])

    def test_no_new_hypotheses(self):
        def ask(*args):
            return dict(self.obj,query='LOOKUP!',usage_labels=[],sentiment='unknown'),'id'
        row=assess(self.ctx,self.profile,{},ask,lambda *args:[])
        self.assertEqual(row['stop_reason'],'repeated_query')

    def test_concept(self):
        result=self.decision(extent='concept')
        self.assertNotIn('method_adoption',result['usage_labels'])
        self.assertEqual(result['impact'],'confirmed')

    def test_method_and_resource_need_separate_evidence(self):
        row=self.decision(usage_labels=['resource_reuse','method_adoption'],resource_id=1,
                          use_phrase='use matrix attention',resource_phrase='use matrix attention')
        self.assertEqual(row['usage_labels'],['method_adoption'])

    def test_metadata_and_control(self):
        w=dict(title='A structured sentence encoder',authors=[{'name':'H Lin'}],year=2022)
        self.assertFalse(matches(w,w['title'],['A Doe'],2022))
        self.assertTrue(matches(w,w['title'],['Lin'],2022))
        result=rank([dict(w,work_id=str(i)) for i in range(30)],w,10)
        self.assertEqual(sum(bool(x.get('control')) for x in result),2)
