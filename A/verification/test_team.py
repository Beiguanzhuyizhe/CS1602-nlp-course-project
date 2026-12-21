"""Purely synthetic tests. Never use demonstration exports in a human session."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
import team
from check_identities import align, attribution, timing


def label(**changes):
    return dict(dict(usage_labels=["background"], sentiment="neutral", impact="not_observed",
                     scope=[], note="Synthetic reason"), **changes)


def answer(job):
    row = {k: job[k] for k in ("schema", "role", "stage", "kind", "sample", "task")}
    labels = {x["id"]: label() for x in job["rows"]}
    return dict(row, first=labels, labels=deepcopy(labels), complete=True, attested=True)


def fixture(kind="blind"):
    items = {str(i): dict(id=str(i), work="paper" + str(i), target=str(i % 2),
                          quote="Plain </script> text", title="Synthetic")
             for i in range(40 if kind == "blind" else 2)}
    return dict(items=items, sample=team.digest(items), pairs=team.tasks(items, kind), kind=kind)


class TestTeam(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.out = self.root / "session"
        self.plan = fixture()
        self.jobs = list(team.initial_jobs(self.plan))

    def test_balanced_and_hidden(self):
        groups = {}
        self.plan["locks"] = {"secret": "TEST_PREDICTION_NEVER_EMBED"}
        team.prepare(self.plan, self.out)
        for job in self.jobs:
            items = job["rows"]
            groups[job["role"]] = {v["work"] for v in items}
            self.assertEqual(20, len(items))
            self.assertEqual(10, sum(v["target"] == "1" for v in items))
            html = (self.out / "forms" / (team.stem(job) + ".html")).read_text(encoding="utf8")
            self.assertNotIn("TEST_PREDICTION_NEVER_EMBED", html)
            self.assertNotIn("Plain </script>", html)
        self.assertEqual(groups["A"], groups["B"])
        self.assertEqual(groups["C"], groups["D"])
        self.assertFalse(groups["A"] & groups["C"])
        self.assertNotEqual(self.jobs[0]["rows"], self.jobs[1]["rows"])

    def test_licensed_document_rejected_before_loading_for_public_forms(self):
        ctx = dict(citing_work_id="w", target_work_id="t", location={"page_start": 1})
        doc = dict(file_path="absent", work_id="w", provenance=[{"service": "licensed"}])
        works = {"w": {"work_id": "w"}, "t": {}}
        with self.assertRaisesRegex(ValueError, "Cannot mix"):
            team.page_item(ctx, doc, works, self.root)
        doc["provenance"] = [{"service": "web"}]
        with self.assertRaisesRegex(ValueError, "Cannot mix"):
            team.page_item(ctx, doc, works, self.root, private=True)

    def test_unanchored_text_fails_even_if_pdf_digest_matches(self):
        ctx = dict(citing_work_id="w", target_work_id="t", location={"page_start": 1},
                   quote="wrong", span_start=0, span_end=5, callout={"marker": "x"})
        work = {"w": {"work_id": "w"}, "t": {}}
        file = self.root / "demo"
        file.write_bytes(b"abcde")
        doc = dict(file_path="demo", canonical_text_path="demo", sha256=team.file_sha(file),
                   work_id="w", provenance=[{"service": "web"}])
        with self.assertRaisesRegex(ValueError, "Unanchored"):
            team.page_item(ctx, doc, work, self.root)

    def test_no_duplicate_paper(self):
        items = self.plan["items"]
        items["0"]["work"] = items["1"]["work"]
        with self.assertRaises(ValueError):
            team.tasks(items, "blind")

    def test_reject_wrong_participant_missing_attestation_and_partial(self):
        job = self.jobs[0]
        for patch in (dict(attested=False), dict(complete=False), dict(first={}), dict(labels={}),
                      dict(role="B"), dict(task="changed"), dict(sample="test"), dict(kind="local")):
            with self.assertRaises(ValueError):
                team.validate(job, dict(answer(job), **patch))
        with self.assertRaises(ValueError):
            team.unique([("a", 1), ("a", 2)])

    def test_multi_label_and_reason(self):
        team.validate_label(label(usage_labels=["method_adoption", "resource_reuse"]), True)
        for v in (label(usage_labels=[]), label(usage_labels=["unknown", "other"]), label(scope=["invented"]),
                  label(sentiment="bad"), label(impact=""), label(note="  ")):
            with self.assertRaises(ValueError):
                team.validate_label(v, True)

    def test_disputes_and_receipts(self):
        team.prepare(self.plan, self.out)
        ballots = {j["role"]: answer(j) for j in self.jobs}
        for role in ("A", "D"):
            i = next(iter(ballots[role]["labels"]))
            ballots[role]["labels"][i] = label(sentiment="positive")
        self.assertFalse(team.collect(self.out)["adjudicated"])
        for j in self.jobs:
            team.save(self.out / "inbox" / (team.stem(j) + ".json"), ballots[j["role"]])
        p = team.collect(self.out)
        self.assertEqual(2, p["disagreements"])
        self.assertEqual(40, p["initial_agreement"]["joint"]["matched"])
        self.assertEqual(38, p["submitted_agreement"]["joint"]["matched"])
        self.assertFalse((self.out / "organizer/gold.json").exists())
        for j in team.decide(self.plan, ballots)[1]:
            for row in j["rows"]:
                self.assertNotIn(j["role"], self.plan["pairs"][row["id"]])
                self.assertNotIn("note", row["votes"][0])
            team.save(self.out / "inbox" / (team.stem(j) + ".json"), answer(j))
        self.assertTrue(team.collect(self.out)["adjudicated"])
        self.assertEqual(40, len(team.read(self.out / "organizer/gold.json")["labels"]))
        original = self.out / "inbox/blind-initial-A.json"
        original.write_text(json.dumps(answer(self.jobs[0])))
        with self.assertRaisesRegex(ValueError, "archived"):
            team.collect(self.out)

    def test_licensed_and_development_never_become_gold(self):
        for kind in ("local", "claims"):
            plan = fixture(kind)
            out = self.root / kind
            team.prepare(plan, out)
            for j in team.initial_jobs(plan):
                team.save(out / "inbox" / (team.stem(j) + ".json"), answer(j))
            self.assertTrue(team.collect(out)["adjudicated"])
            self.assertFalse((out / "organizer/gold.json").exists())
            with self.assertRaisesRegex(ValueError, "Never score"):
                team.collect(out, self.root)

    def test_offline_metrics_and_unknowns(self):
        labels = {"a": label(impact="confirmed"), "b": label(), "c": label(usage_labels=["unknown"])}
        run = {"a": label(impact="confirmed"), "b": label(impact="confirmed"), "c": label(usage_labels=[], sentiment="unknown")}
        r = team.measures(labels, {"E": run})["E"]
        self.assertEqual(.5, r["impact_precision"])
        self.assertEqual(1, r["impact_recall"])
        self.assertEqual(2 / 3, r["sentiment_accuracy"])
        self.assertEqual(1 / 3, r["unknown_rate"]["usage_labels"])
        self.assertEqual(1, r["usage_macro_f1"])
        self.assertEqual(1, r["all_metrics"]["sentiment"]["confusion"]["neutral → unknown"])
        self.assertIsNone(team.measures(labels, {"E": {"a": label(), "b": label(), "c": label()}})["E"]["impact_precision"])

    def test_byline_order_is_not_identity(self):
        names = [["Yuan Zhang"], ["Jinjing Chen"], ["Sheng Zhang"]]
        authors = [dict(name="J. Chen"), dict(name="Yuan Zhang"), dict(name="Shenmin Zhang")]
        self.assertEqual(align(names, authors), [1, 0, 2])
        self.assertEqual(attribution("Sheng Zhang", "Shenmin Zhang"), "conflict")
        self.assertEqual(attribution("Jun Wang", "J. Wang"), "initials_only")
        self.assertEqual(attribution("Qingming Huang", "Qing-Ming Huang"), "spelling_matches")
        with self.assertRaises(ValueError):
            align([["Jun Wang"], ["Jia Wang"]], [dict(name="J. Wang"), dict(name="J. Wang")])

    def test_award_year_is_distinct_from_publication_year(self):
        self.assertEqual(timing(dict(class_year=2025, announcement_year=2025), 2023), "after_publication")
        self.assertEqual(timing(dict(class_year=2018, announcement_year=2017), 2024), "before_publication")
        self.assertEqual(timing(dict(class_year=2018, announcement_year=2017), 2018), "needs_exact_date")

    def test_prediction_digest_and_pairing(self):
        jobs = {j: {} for j in team.PRESETS}
        team.save(self.root / "experiment_manifest.json", dict(sample="x", n=1, jobs=jobs))
        items = {"1": {"work": "w"}}
        for j in jobs:
            team.save(self.root / j / "evidence_review_final.json", [dict(label(), context_ids=["1"], citing_work_id="w")])
        locks, _ = team.predictions(self.root, "x", items)
        f = self.root / "E6/evidence_review_final.json"
        f.write_bytes(f.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            team.predictions(self.root, "x", items, locks)
        with self.assertRaisesRegex(ValueError, "mismatched"):
            team.predictions(self.root, "x", {"1": {"work": "wrong"}})
