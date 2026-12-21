"""Selection, disambiguation and pagination-independent attribution invariants."""
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from discovery.selection import candidates
from discovery.influence import institution, leads, matches_institution, normalized, provenance, roster
from discovery.honor_check import byline_span, check_catalog, date_bylines, merge_checks, timing, person_key


class IdentityKeyTests(unittest.TestCase):
    def test_provider_aliases_need_same_documented_honor_and_affiliation(self):
        proof = dict(affiliation="Example University", title="ACL Fellow", year=2021)
        item = dict(status="verified", name="Jorge Example", id="oa:1", evidence=proof)
        a = person_key(item)
        self.assertEqual(a, person_key(dict(item, id="oa:2")))
        self.assertNotEqual(a, person_key(dict(item, id="oa:2", evidence=dict(proof, affiliation="Other University"))))
        self.assertNotEqual(a, person_key(dict(item, status="ambiguous")))
        self.assertEqual("oa:1", person_key(dict(item, evidence=dict(proof, year=None))))


def actor(name="Jörg Example", aid="oa:1", org="Example University"):
    return dict(name=name, author_id=aid, affiliations=[org] if org else [])


def election(name="Jorg Example", org="Example University"):
    return dict(name=name, title="ACL Fellow", affiliation=org, year=2021, url="https://example.org")


def paper(n, author, cites=0, year=2022):
    return SimpleNamespace(work_id="paper"+str(n), title="Research "+str(n), citation_count=cites,
                           fulltext_urls=["https://example.org/paper"], authors=[author],
                           year=year, publication_date=date(year, 1, 1).isoformat(), topics=[])


class Influence(unittest.TestCase):
    def setUp(self):
        self.target = paper(0, actor("Own Author", "own"), year=2020)
        self.spec = SimpleNamespace(as_of=date(2026, 1, 1), exclude_self_citations=True, seed=42,
                                    candidates_per_work=6, candidate_strategy="influence")
        self.index = {"jorgexample":[election()], "annatest":[election("Anna Test")]}
        self.doc = dict(document_id="document", sha256="a"*64, source_url="https://example.org/paper")

    def test_catalog_is_installed(self):
        self.assertGreater(provenance()["entries"], 300)
        self.assertTrue(all(e["url"].startswith("https://") for rows in roster().values() for e in rows))

    def test_identity_does_not_use_substrings(self):
        self.assertFalse(matches_institution("University of Washington", ["Washington University"]))
        self.assertFalse(matches_institution("University of California", ["University of California, Davis"]))
        self.assertEqual(institution("The University of London, UK"), institution("University of London"))
        self.assertFalse(leads([actor("Example")], self.spec.as_of, self.index))
        self.assertFalse(leads([actor()], date(2020, 1, 1), self.index))
        self.assertEqual(normalized("Jörg"), normalized("JORg"))

    def test_unique_byline_preserves_offsets(self):
        page = "New work\nJörg Example1\njorg.example@ex.edu\nABSTRACT\nJörg Example"
        matched = byline_span("Jorg Example", page)
        self.assertEqual(page[matched["start"]:matched["end"]], "Jörg Example")
        for text in ("Jorg Examples", "A\nAbstract\nJorg Example", "jorg.example@ex.edu",
                     "Jorg Example and Jorg Example", "Foreword\nReferences\nJorg Example"):
            self.assertIsNone(byline_span("Jorg Example", text))

    def test_identity_checks_byline_and_affiliation_independently(self):
        def check(people, text):
            return check_catalog(dict(work_id="w", authors=people, year=2022), self.doc, text,
                                 "2025-11-11", self.index)[0]
        ok = check([actor()], "Jörg Example")
        self.assertEqual((ok["status"],ok["timing"]), ("verified","before_publication"))
        self.assertEqual(ok["evidence"]["document_sha256"], self.doc["sha256"])
        for people, page in (([actor(org="Other")],"Jorg Example"), ([actor(aid=None)],"Jorg Example"),
                             ([actor(),actor(aid="oa:2")],"Jorg Example"), ([actor()],"A. Example")):
            self.assertEqual(check(people, page)["status"], "ambiguous")
        self.assertEqual(timing(2019,2018), "after_publication")
        self.assertEqual(timing(2019,2019), "same_year")
        self.assertEqual(timing(None,2020), "unknown")
        self.assertEqual(len(merge_checks([ok],[ok])), 1)

    def test_reference_format_is_not_a_second_signature(self):
        text = "A paper\nJörg Example, University\nCCS Concepts\nACM Reference Format:\nJörg Example"
        self.assertEqual(byline_span("Jorg Example", text)["quote"], "Jörg Example")
        self.assertIsNone(byline_span("Jorg Example", text.split("University")[1]))

    def test_reviewed_year_needs_documented_title_name_affiliation_and_cutoff(self):
        record = dict(election(), year="2018", election_url="https://example.org/2018",
                      affiliation_url="https://example.org/prof", title="IEEE Fellow")
        a = check_catalog(dict(work_id="w", authors=[actor()], year=2020), self.doc,
                          "Jörg Example", self.spec.as_of, self.index)[0]
        b = dict(a, evidence=dict(title="IEEE Fellow", page=1, quote="Jörg Example, Fellow, IEEE"),
                 timing="unknown")
        for entry in (dict(b,affiliations=[]), dict(b,id=None), dict(b,status="ambiguous")):
            self.assertEqual(date_bylines([entry], self.spec.as_of, [record])[0]["timing"],"unknown")
        self.assertEqual(date_bylines([b], date(2017,1,1), [record])[0]["timing"],"unknown")
        dated = date_bylines([b], self.spec.as_of, [record])
        result, = merge_checks(dated, [a])
        self.assertEqual(result["timing"], "before_publication")
        self.assertEqual(result["catalog_evidence"]["year"], 2021)
        self.assertEqual(result["evidence"]["year"], 2018)

    def test_distinct_people_and_filter_before_priority(self):
        works = [paper(i,actor("Other"+str(i),"o"+str(i)),100+i) for i in range(1,10)]
        works.extend([paper(10,actor()),paper(11,actor()),paper(12,actor("Anna Test","oa:2")),
                      paper(13,actor("Anna Test","own"),100000),
                      paper(14,actor("Anna Test","oa:2"),100000,year=2020)])
        with patch("discovery.influence.roster",return_value=self.index):
            selected, reasons, audit, _ = candidates(self.target, works, self.spec)
            other, *_ = candidates(self.target, list(reversed(works)), self.spec)
        self.assertEqual(len(selected),6)
        self.assertEqual(selected,other)
        self.assertEqual({w.work_id for w in selected[:2]}, {"paper10","paper12"})
        self.assertEqual(set(reasons["paper12"]), {"fellow_name_and_institution"})
        self.assertEqual({x["citing_work_id"] for x in audit if not x["eligible"]}, {"paper13","paper14"})

    def test_conflicting_affiliation_no_priority(self):
        works = [paper(5,actor(org="Other University")),paper(9,actor("Anna Test","oa:9",None))]
        with patch("discovery.influence.roster",return_value=self.index):
            selected, reasons, *_ = candidates(self.target, works, self.spec)
        self.assertEqual(len(selected),2)
        self.assertEqual(reasons["paper9"], ["fellow_name_lead"])
        self.assertNotIn("fellow", reasons["paper5"][0])
