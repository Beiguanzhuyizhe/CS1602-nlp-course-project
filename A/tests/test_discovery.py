import json, os, tempfile, unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from discovery.models import Spec, WorkRecord, Handoff, CitationCandidate, Provenance
from discovery.normalize import normalize_work, deduplicate, chronology, self_citation
from discovery.identity import Page, s2_homepage_ids, match_author
from discovery.selection import representatives, candidates
from discovery.providers import OpenAlex, S2
from discovery.transport import Transport, DiscoveryError, public_url
from discovery.pipeline import run

P=Provenance(source="test",url="https://example.org",retrieved_at="2026-12-06T00:00:00Z",
             sha256="0"*64,cache_key="fixture",retrieval_mode="cache")

def work(pid="p1",title="A Paper",year=2020,authors=None,doi=None,arxiv=None,count=10,dt=None):
    return normalize_work(dict(paperId=pid,title=title,year=year,publicationDate=dt,citationCount=count,
        externalIds={k:v for k,v in {"DOI":doi,"ArXiv":arxiv}.items() if v},
        authors=authors if authors is not None else [{"authorId":"a1","name":"Author One"}],
        openAccessPdf=None,url="https://example.org/"+pid),"s2",P,"test")

def spec(**kw):
    return Spec(slug="test",scholar_name="测试",english_name="Test Scholar",homepage="https://example.org/",
                anchor_titles=["A Paper","New Paper"],as_of=date(2026,12,6),**kw)

class Response:
    def __init__(self,value,status=200):
        self.content=json.dumps(value).encode()
        self.status_code=status
        self.ok=status<400
        self.headers={"Content-Type":"application/json"}

class NormalizationTests(unittest.TestCase):
    def test_versions_do_not_inflate_independent_support(self):
        a=work("p1",doi="https://doi.org/10.1/ABC",arxiv="2001.12345v1",count=10)
        b=work("p2",doi="10.1/abc",arxiv="2001.12345v2",count=20)
        result,review=deduplicate([a,b])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].citation_count,20)
        self.assertEqual(result[0].work_id,"doi:10.1/abc")

    def test_same_title_different_doi_not_auto_merged(self):
        rows, review=deduplicate([work("p1",doi="10.1/a"),work("p2",doi="10.1/b")])
        self.assertEqual(len(rows),2)
        self.assertTrue(review)

    def test_transitive_identifier_bridge_is_one_work(self):
        a=work("p1",doi="10.1/a")
        b=work("p2",arxiv="2001.12345")
        bridge=work("p3",doi="10.1/a",arxiv="2001.12345")
        merged,_=deduplicate([a,b,bridge])
        self.assertEqual(len(merged),1)

    def test_conflicting_strong_ids_remain_separate(self):
        rows,review=deduplicate([work("p1",doi="10.1/a",arxiv="2001.00001"),
                                work("p2",doi="10.1/b",arxiv="2001.00001")])
        self.assertEqual(len(rows),2)
        self.assertTrue(any(x["reason"]=="strong_id_conflict" for x in review))

    def test_chronology_does_not_assume_same_year_is_later(self):
        self.assertEqual(chronology(work(year=2020),work("p2",year=2020),date(2026,12,6)),"same_year_unresolved")
        self.assertEqual(chronology(work(year=2020),work("p2",year=2027),date(2026,12,6)),"after_cutoff")
        self.assertEqual(chronology(work(year=2020,dt="2020-01-01"),work("p2",year=2020,dt="2020-02-01"),date(2026,12,6)),"later")

    def test_namesake_not_auto_excluded_as_self_citation(self):
        other=work("p2",authors=[{"authorId":"a2","name":"Author One"}])
        self.assertIsNone(self_citation(work(),other)[0])
        self.assertTrue(self_citation(work(),work("p3"))[0])

class IdentityTests(unittest.TestCase):
    def test_shared_institution_host_different_homepage_is_not_identity(self):
        page=Page("Test Scholar Shanghai Jiao Tong University")
        s=Spec(slug="test",scholar_name="测试",english_name="Test Scholar",institution="Shanghai Jiao Tong University",
               homepage="https://example.org/person1",anchor_titles=[],as_of=date(2026,12,6))
        a=match_author({"authorId":"123","name":"Test Scholar","homepage":"https://example.org/person2"},"s2",s,page,P,P,"test")
        self.assertEqual(a.match_status,"needs_review")
    def test_only_real_homepage_author_links(self):
        page=Page('<p>Test Scholar Shanghai Jiao Tong University</p><script>WRONG</script>'
                  '<a href="https://www.semanticscholar.org/author/Test-Scholar/123">S2</a>'
                  '<a href="https://evil.example/author/Test-Scholar/999">fake</a>')
        self.assertEqual(s2_homepage_ids(page),["123"])
        self.assertNotIn("WRONG",page.text)
        a=match_author({"authorId":"123","name":"Other Person"},"s2",spec(),page,P,P,"test")
        self.assertEqual(a.match_status,"rejected")

    def test_exact_name_alone_not_verified(self):
        page=Page("Test Scholar Shanghai Jiao Tong University")
        a=match_author({"authorId":"123","name":"Test Scholar"},"s2",spec(),page,P,P,"test")
        self.assertEqual(a.match_status,"needs_review")

class SelectionTests(unittest.TestCase):
    def test_unlisted_high_count_not_selected(self):
        a=work("a",count=9999)
        b=work("b",title="New Paper",year=2024,count=5)
        b.homepage_listed=True
        selected,audit,_=representatives([a,b],spec())
        self.assertEqual([w.source_id for w in selected],["b"])
        self.assertTrue(any("not_corroborated_on_homepage" in x["reasons"] for x in audit))

    def test_sampling_reproducible_and_filtered(self):
        target=work()
        pool=[work(str(i),year=2021+i%5,authors=[{"authorId":"x"+str(i),"name":"X"+str(i)}],count=i) for i in range(30)]
        pool += [work("self",year=2024),work("old",year=2019)]
        s=spec(candidates_per_work=12)
        a,labels,audit,_=candidates(target,pool,s)
        b,_,_,_=candidates(target,list(reversed(pool)),s)
        self.assertEqual([w.work_id for w in a],[w.work_id for w in b])
        self.assertEqual(len(a),12)
        self.assertEqual(len(set(w.work_id for w in a)),12)
        self.assertEqual(sum(not x["eligible"] for x in audit),2)

class TransportTests(unittest.TestCase):
    def test_secret_redaction_cache_integrity_and_offline(self):
        class Session:
            def get(self,*a,**kw):return Response({"hello":"world"})
        with tempfile.TemporaryDirectory() as tmp:
            t=Transport(tmp,session=Session(),interval=0)
            data,p=t.fetch("https://api.openalex.org/works?api_key=secret_fixture&x=1",source="openalex")
            self.assertEqual(data,{"hello":"world"})
            self.assertNotIn("secret_fixture",str(p))
            offline=Transport(tmp,offline=True)
            self.assertEqual(offline.fetch("https://api.openalex.org/works?x=1")[0],data)
            self.assertEqual(offline.calls,0)
            for file in Path(tmp).glob("*.json"):
                self.assertNotIn("secret_fixture",file.read_text())
            next(Path(tmp).glob("*.body")).write_bytes(b"corrupt")
            with self.assertRaises(DiscoveryError):offline.fetch("https://api.openalex.org/works?x=1")

    def test_offline_cache_miss_never_calls_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=Transport(tmp,offline=True)
            with self.assertRaises(DiscoveryError):t.fetch("https://example.org")
            self.assertEqual(t.calls,0)

    def test_budget_bounds_retry_loop(self):
        class Session:
            def get(self,*a,**kw):return Response({},503)
        with tempfile.TemporaryDirectory() as tmp:
            t=Transport(tmp,session=Session(),interval=0,max_requests=1)
            with self.assertRaises(DiscoveryError):t.fetch("https://example.org")
            self.assertEqual(t.calls,1)

class AdapterTests(unittest.TestCase):
    def test_openalex_forward_direction_not_target_references(self):
        class HTTP:
            def fetch(self,url,**kw):
                self.url=url
                return {"results":[],"meta":{"count":0}},P
        h=HTTP()
        OpenAlex(h).citations("W123",50)
        self.assertIn("cites:W123",h.url)
        self.assertNotIn("referenced_works",h.url)

    def test_s2_pagination_not_just_first_page(self):
        class HTTP:
            def fetch(self,url,params,**kw):
                offset=params["offset"]
                return ({"data":[{"paperId":"a"}],"next":1} if offset==0 else {"data":[{"paperId":"b"}]}),P
        p=S2(HTTP())
        self.assertEqual(len(p.works("a",5)),2)
        self.assertTrue(p.pages[0]["complete"])

class IntegrationTests(unittest.TestCase):
    def test_full_pipeline_contract_without_external_services(self):
        def fetch(this,url,**kw):
            if url=="https://example.org/":
                return '<p>Test Scholar Shanghai Jiao Tong University A Paper</p><a href="https://www.semanticscholar.org/author/Test/123">S2</a>',P
            if url.endswith("/author/123"):
                return {"authorId":"123","name":"Test Scholar","homepage":"https://example.org/","affiliations":[]},P
            if "/author/123/papers" in url:
                return {"data":[{"paperId":"a","title":"A Paper","year":2020,"citationCount":5,
                                 "authors":[{"authorId":"123","name":"Test Scholar"}]}]},P
            if "/paper/a/citations" in url:
                return {"data":[{"citingPaper":{"paperId":"b","title":"Later Paper","year":2024,
                       "authors":[{"authorId":"other","name":"Other"}],"citationCount":7}}]},P
            raise AssertionError(url)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);s=spec(representatives=1,candidates_per_work=1,provider="s2")
            cfg=root/"spec.json";cfg.write_text(s.model_dump_json(),encoding="utf-8")
            with patch.object(Transport,"fetch",fetch):
                manifest,cov=run(cfg,root/"out",root/"cache")
            self.assertEqual(manifest["status"],"completed")
            self.assertEqual(cov["bodies_verified"],0)
            h=Handoff.model_validate_json((root/"out/raw/handoff.json").read_text())
            self.assertEqual(len(h.candidates),1)
            self.assertEqual(h.candidates[0].verification_status,"graph_edge_only_body_unchecked")
            self.assertTrue((root/"out/raw/discovery_report.html").exists())
            with self.assertRaises(DiscoveryError):run(cfg,root/"out",root/"cache")

if __name__=="__main__":unittest.main()
