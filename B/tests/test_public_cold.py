import json
import unittest
from module_b.public_cold import category,repository_attachments

class PublicColdTests(unittest.TestCase):
    def test_failure_categories(self):
        self.assertEqual(category(dict(status=429)),'rate_limited')
        self.assertEqual(category(dict(status=403)),'access_denied')
        self.assertEqual(category(dict(kind='access_page')),'access_page')
        self.assertEqual(category(dict(status=200,kind='article_or_abstract')),'abstract_or_unsupported_html')
    def test_public_repository_only_follows_original_same_host(self):
        url='https://dr.ntu.edu.sg/entities/publication/d1823d03-ca6c-40ad-9662-6ab7ce36cfae'
        bundles={'_embedded':{'bundles':[{'name':'ORIGINAL','_links':{'bitstreams':{'href':'https://dr.ntu.edu.sg/server/bits'}}}]}}
        files={'_embedded':{'bitstreams':[{'_links':{'content':{'href':'https://dr.ntu.edu.sg/server/file'}}},{'_links':{'content':{'href':'https://other.invalid/file'}}}]}}
        def fetch(link):return dict(status=200,url=link),json.dumps(files if link.endswith('/bits') else bundles).encode()
        events=[]
        self.assertEqual(list(repository_attachments(b'',url,fetch,lambda raw,url:iter(()),events)),['https://dr.ntu.edu.sg/server/file'])
        self.assertEqual(len(events),2)
    def test_repository_denial_stops(self):
        events=[]
        url='https://dr.ntu.edu.sg/entities/publication/d1823d03-ca6c-40ad-9662-6ab7ce36cfae'
        self.assertEqual(list(repository_attachments(b'',url,lambda u:(dict(status=403,url=u),b''),lambda r,u:iter(()),events)),[])
