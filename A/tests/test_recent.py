import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from discovery.fulltext import supplement_bylines
from discovery.honor_check import check_catalog
from discovery.influence import normalized
from discovery.models import Spec
from discovery.snapshot import recent_metadata


class RecentDiscovery(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.parent=Path(folder.name)
        self.original=self.parent/"first"
        self.current=self.parent/"second"
        self.base=self.original/"discovery"
        self.spec_path=Path(__file__).resolve().parents[1]/"configs/lin_zhouhan.json"
        self.spec=Spec.model_validate_json(self.spec_path.read_text("utf8"))
        cache=self.base/"replay_cache"
        cache.mkdir(parents=True)
        self.cache=cache
        (self.base/"raw").mkdir()
        self.time=datetime(2026,1,1,tzinfo=timezone.utc)
        self.meta=dict(status="completed",started_mode="online",finished_at=self.time.isoformat())
        self.write(self.base/"manifest.json",self.meta)
        self.write(self.original/"selection.json",{})
        self.write(self.base/"input.json",self.spec.model_dump(mode="json"))
        self.write(cache/"replay_context.json",dict(provider="openalex"))
        url="https://api.openalex.org/authors?search=x"
        key=hashlib.sha256(url.encode()).hexdigest()
        self.body=cache/(key+".body")
        self.body.write_bytes(b"{}")
        row=dict(source="openalex",url=url,cache_key=key,retrieved_at=self.time.isoformat(),
                 sha256=hashlib.sha256(b"{}").hexdigest())
        self.write(cache/(key+".json"),dict(row,status=200))
        self.write(self.base/"raw/source_manifest.json",[row])

    @staticmethod
    def write(p,obj):
        p.write_text(json.dumps(obj),encoding="utf8")

    def recent(self,hours=1):
        return recent_metadata(self.spec_path,self.parent,self.current,
                               now=self.time+timedelta(hours=hours))

    def test_age_from_original_receipt_not_directory_date(self):
        path,reason=self.recent(23)
        self.assertEqual(path,self.cache)
        self.assertEqual(reason["mode"],"recent_public_metadata")
        self.assertIsNone(self.recent(24))
        self.assertIsNone(self.recent(-1))

    def test_only_same_scholar_selection_and_intact_receipts(self):
        spec=self.spec.model_dump(mode="json")
        self.write(self.base/"input.json",dict(spec,seed=999))
        self.assertIsNone(self.recent())
        self.write(self.base/"input.json",spec)
        self.body.write_bytes(b"tampered")
        self.assertIsNone(self.recent())

    def test_partial_or_replayed_metadata_does_not_renew_a_snapshot(self):
        self.write(self.base/"manifest.json",dict(self.meta,status="partial"))
        self.assertIsNone(self.recent())
        self.write(self.base/"manifest.json",dict(self.meta,started_mode="offline"))
        self.assertIsNone(self.recent())
        self.write(self.base/"manifest.json",self.meta)
        self.write(self.cache/"replay_context.json",dict(provider="s2"))
        self.assertIsNone(self.recent())


class InstitutionChecks(TestCase):
    def setUp(self):
        self.work=SimpleNamespace(source="s2",authors=[
            dict(name="Test-Er Author",author_id="s2:11"),dict(name="Other Person",author_id="s2:22")],
            year=2023,title="Building better technical systems for reference checking",
            external_ids=dict(doi="10.48550/arxiv.0000.77777",arxiv="0000.77777"))
        self.raw=dict(title=self.work.title,doi="10.1/published",publication_year=2024,
            locations=[dict(landing_page_url="https://arxiv.org/abs/0000.77777")],
            authorships=[dict(author=dict(id="A1",display_name="Tester Author"),
                              institutions=[dict(display_name="Acme University")]),
                         dict(author=dict(id="A2",display_name="Other Person"),institutions=[])])
        self.proof=SimpleNamespace(url="https://example.org/work",sha256="0"*64)

    def test_authority_name_and_institution_with_confirmed_version(self):
        self.assertEqual(supplement_bylines(self.work,self.raw,self.proof),1)
        self.assertEqual(self.work.authors[0]["author_id"],"s2:11")
        index={normalized("Tester Author"):[dict(name="Tester Author",title="AAAI Fellow",
                year=2020,url="https://example.org/award",affiliation="Acme University")]}
        def check(page):
            return check_catalog(dict(work_id="w",year=2023,authors=self.work.authors),
                dict(document_id="d",sha256="4"*64,source_url="https://example.org/doc"),page,
                "2026-01-01",index)[0]
        self.assertEqual(check("Tester Author, Other Person\nAbstract")["status"],"verified")
        self.assertEqual(check("Other Person\nAbstract\nTester Author")["status"],"ambiguous")

    def test_reject_mismatching_work_and_coauthor(self):
        for changes in (dict(title="Other paper"),dict(publication_year=2017),dict(locations=[]),
                        dict(authorships=self.raw["authorships"][:1])):
            self.assertEqual(supplement_bylines(self.work,dict(self.raw,**changes),self.proof),0)
        self.assertNotIn("affiliations",self.work.authors[0])

    def test_corroboration_never_overwrites_existing_affiliations(self):
        self.work.authors[0]["affiliations"]=["Another University"]
        self.assertEqual(supplement_bylines(self.work,self.raw,self.proof),0)
        self.assertEqual(self.work.authors[0]["affiliations"],["Another University"])
