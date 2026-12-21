"""Run with the integration environment, not the minimal discovery environment."""
from pathlib import Path
from unittest.mock import patch
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "A/scripts"))
from build_holdout import numbered, locate
from discovery.holdout import frame, identifiers, same, read, FIXED
from verify_collaboration import check_file, cold_stats, compare, drift, EXPECTED


class TestHoldout(unittest.TestCase):
    target = dict(title='An example of structured representations', year=2017,
                  authors=[dict(name='A. Lin'), dict(name='B. Feng')],
                  external_ids={'arxiv': '1703.03130'})
    ref = '[11] Z. Lin, M. Feng. An example of structured representations, 2017.'

    def test_locked_input_and_no_development_overlap(self):
        check_file(FIXED, EXPECTED)
        papers = frame()
        self.assertEqual(len(papers), len({a for a, *_ in papers}))
        old = set().union(*(identifiers(w) for w in read(FIXED)['citing_works']))
        self.assertGreaterEqual(len(papers), 40)
        for aid, work, _, edge in papers:
            self.assertFalse(old & identifiers(work))
            self.assertEqual(edge['chronology_status'], 'later')
            self.assertIs(edge['self_citation'], False)

    def test_different_versions_are_not_independent(self):
        a = dict(title="An early title", external_ids=dict(doi="https://doi.org/10.48550/ARXIV.1703.03130"))
        b = dict(title="New title", external_ids=dict(arxiv="1703.03130v3"))
        self.assertTrue(same(a, b))
        self.assertTrue(same(a, dict(title="An early Title!", external_ids={})))
        self.assertFalse(same(a, dict(title="Completely unrelated", external_ids={})))

    def test_numbered_initials_range_and_no_guessed_offset(self):
        links = numbered(["In [9–12], but not [1] or [110].", self.ref], self.target)
        self.assertEqual([(x['page'], x['marker']) for x in links], [(1, '[9–12]')])
        self.assertFalse(numbered(["See [11]", self.ref], self.target))
        self.assertFalse(numbered(["In [11]", self.ref.replace('Feng', 'Wu')], self.target))
        self.assertFalse(numbered(["In [11]", self.ref.replace('2017', '2016')], self.target))
        self.assertFalse(numbered(["In [11]", self.ref, self.ref], self.target))

    def test_repeated_marker_is_not_a_unique_anchor(self):
        pages = ['Prior work '*21 + '[11] and [11].', self.ref]
        self.assertIsNone(locate(pages, self.target, '1703.03130')[0])

    def test_reject_replayed_cold_run_and_changed_hash(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder/'summary.json').write_text(json.dumps(dict(replay=True, calls={})))
            with self.assertRaises(ValueError):
                cold_stats(folder, {})
            with self.assertRaises(ValueError):
                check_file(folder/'summary.json', EXPECTED)

    def test_replay_cannot_use_network(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder/'execution.json').write_text(json.dumps(dict(mode='hybrid', channels=['web'],run_calls={})))
            with self.assertRaises(ValueError):
                compare(folder, folder)

    def test_identical_total_different_paper(self):
        candidates = {x['candidate_id'] for x in read(FIXED)['candidates']}
        ids = set(read(ROOT / 'A/verification/public_reference.json')['parsed_ids'])
        old = sorted(ids)[0]
        added = sorted(candidates - ids)[0]
        self.assertEqual(drift((ids - {old}) | {added}, candidates), dict(gained=[added], lost=[old]))

    def test_scope_change_is_not_hidden_by_compact_matching(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            original, replay = folder / 'verified', folder / 'replayed'
            original.mkdir()
            replay.mkdir()
            rows = [dict(context_ids=[str(i)], extent="component",
                         stop_reason="link_conflict" if i < 4 else "resolved") for i in range(63)]
            for d in (original, replay):
                for filename in ('claims', 'people', 'supplemental_identities', 'summary'):
                    (d / (filename + '.json')).write_text("[]")
                (d/'evidence_review_final.json').write_text(json.dumps(rows))
            calls = dict(model=0, vector=0, web=0, identity=0, tokens=0)
            (replay/'execution.json').write_text(json.dumps(dict(mode='offline', channels=[], run_calls=calls)))
            with patch('verify_collaboration.results', return_value={}):
                self.assertTrue(compare(folder, replay)['passed'])
                rows[8]['extent'] = 'concept'
                (replay/'evidence_review_final.json').write_text(json.dumps(rows))
                diff = compare(folder, replay)
                self.assertFalse(diff['passed'])
                self.assertEqual(diff['changed_fields'], {'8': ['extent']})


class TestRelatedVersions(unittest.TestCase):
    work = dict(title="A study of test-time comparisons", year=2024, authors=[dict(name="Li Wang")],
                external_ids={"doi": "10.9999/article"})
    other = dict(DOI="10.9999/preprint", title=[work["title"]], author=[dict(family="Wang")],
                 published={"date-parts": [[2023]]}, link=[dict(URL="https://example.invalid/article.pdf")])

    def search(self, items):
        from discovery.versions import discover

        def fetch(url):
            if "crossref.org/works?" in url:
                return {"id": "demo", "status": 200}, json.dumps({"message": {"items": items}}).encode()
            return {"id": "demo", "status": 404}, b""

        links, trace = discover(self.work, fetch)
        return links, next(row for row in trace if row.get("provider") == "related")

    def test_missing_date_on_attachment_does_not_hide_later_preprint(self):
        attachment = dict(self.other, DOI="10.9999/article/mm1", type="component", issued={"date-parts": [[None]]})
        del attachment["published"]
        links, trace = self.search([attachment, self.other])
        self.assertNotIn("error", trace)
        self.assertNotIn("https://doi.org/10.9999/article/mm1", links)
        self.assertIn("https://example.invalid/article.pdf", links)
        self.assertEqual(trace["skipped"], {"component": 1})

    def test_typed_date_fallback_and_record_level_skips(self):
        other = dict(self.other, issued={"date-parts": [[2023, 11]]})
        del other["published"]
        links, trace = self.search([None, {"title": []}, dict(other, issued={"date-parts": [[None]]}),
                                    dict(other, author=[None]), other])
        self.assertNotIn("error", trace)
        self.assertIn("https://doi.org/10.9999/preprint", links)
        self.assertEqual(4, sum(trace["skipped"].values()))

    def test_never_trust_attachment_title_or_unrelated_metadata(self):
        for invalid in ({"type": "component"}, {"relation": {"is-component-of": [{"id": "10.9999/article"}]}},
                        {"author": [{"family": "Zhang"}]}, {"published": {"date-parts": [[2009]]}},
                        {"title": ["An unrelated experiment"]}):
            links, trace = self.search([dict(self.other, **invalid)])
            self.assertNotIn("https://example.invalid/article.pdf", links)
            self.assertNotIn("error", trace)
