import json
import os
import unittest
from pathlib import Path

from dashboard_map import map_run, pair_impact, table_view

ROOT = Path(__file__).resolve().parent
DASH = ROOT / "dashboard"
REPLAY = Path(os.environ["DASHBOARD_TEST_RUN"]) if "DASHBOARD_TEST_RUN" in os.environ else ROOT / "runs" / "replay"


class DashboardTests(unittest.TestCase):
    def test_public_sample_has_grounded_citations(self):
        data = json.loads((DASH / "demo.json").read_text(encoding="utf-8"))
        self.assertEqual(data["data_kind"], "sample")
        self.assertIn("公开引用案例", data["notice"])
        titles = [row["title"] for row in data["representatives"]]
        self.assertIn("A Structured Self-attentive Sentence Embedding", titles)
        self.assertIn("RASAT: Integrating Relational Structures into Pretrained Seq2Seq Model for Text-to-SQL", titles)
        dimerec = next(pair for pair in data["pairs"] if "DimeRec" in pair["citing_title"])
        self.assertEqual(len(dimerec["occurrences"]), 2)
        self.assertEqual(data["coverage"]["unique_pairs"], 1)
        self.assertEqual(data["coverage"]["authorized_supplement_pairs"], 0)
        self.assertEqual(data["coverage"]["isolated_occurrences"], 0)
        self.assertEqual(dimerec["citing_paper"]["authors"][0], "Wuchao Li")
        self.assertTrue(all(row["source"].endswith("2408.12153v1") for row in dimerec["occurrences"]))

    def test_pages_and_offline_assets(self):
        html = (DASH / "index.html").read_text(encoding="utf-8")
        css = (DASH / "styles.css").read_text(encoding="utf-8")
        js = (DASH / "app.js").read_text(encoding="utf-8")
        for token in ("page-home", "page-progress", "page-results", "page-evidence", "drawer"):
            self.assertIn(token, html)
        self.assertNotIn("cdn.", html + css + js)
        self.assertNotIn("https://", html)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("@media print", css)
        self.assertIn("data-theme", css)
        self.assertIn("uniquePairs", js)
        self.assertIn("method_adoption", js)
        self.assertNotIn("本地报告学者", js)
        self.assertIn("报告未记录学者", js)
        self.assertIn("报告未记录机构", js)
        self.assertIn("dashboard.json", js)
        self.assertIn("/api/investigate", js)
        self.assertIn("DASHBOARD_DATA", js)
        self.assertIn("graph-tip", html)
        self.assertIn("graph-tip", js)
        self.assertIn("filter-isolated", html)
        self.assertIn("homepage", html)

    def test_table_view_reads_real_metrics(self):
        table = table_view([{
            "approach": "RASAT + PICARD (Qi et al. 2022)",
            "metrics": {"Dev Set EM": "75.3", "Test Set EX": "75.5"},
            "page": 6,
        }])
        self.assertEqual(table["rows"][0][0], "方法或设置")
        self.assertIn("RASAT + PICARD", table["rows"][1][0])
        self.assertIn("Dev Set EM 75.3", table["rows"][1][1])

    def test_pair_impact_uses_any_valid_occurrence(self):
        impact = pair_impact([
            {"impact": "not_observed", "isolated": False},
            {"impact": "confirmed", "isolated": False},
        ])
        self.assertEqual(impact, "confirmed")
        isolated_only = pair_impact([
            {"impact": "unknown", "isolated": True},
        ])
        self.assertEqual(isolated_only, "unknown")

    @unittest.skipUnless((REPLAY / "claims.json").is_file(), "local replay pack is absent")
    def test_real_replay_mapping(self):
        data = map_run(REPLAY)
        self.assertEqual(data["data_kind"], "run")
        self.assertIn("林洲汉", data["scholar"]["name"])
        self.assertEqual(data["scholar"]["institution"], "Shanghai Jiao Tong University")
        self.assertEqual(data["coverage"]["candidate_papers"], 60)
        self.assertEqual(data["coverage"]["citation_occurrences"], 63)
        self.assertEqual(data["coverage"]["valid_occurrences"], 59)
        self.assertEqual(data["coverage"]["isolated_occurrences"], 4)
        self.assertEqual(data["coverage"]["located_papers"], 41)
        confirmed = [pair for pair in data["pairs"] if pair["impact"] == "confirmed"]
        self.assertEqual(len(confirmed), 7)
        dimerec = next(pair for pair in data["pairs"] if "DimeRec" in pair["citing_title"])
        self.assertEqual(len(dimerec["occurrences"]), 2)
        self.assertTrue(all(occ["rationale"] for occ in dimerec["occurrences"]))
        self.assertTrue(any(occ["review"] for occ in dimerec["occurrences"]))
        table_occ = next(occ for pair in data["pairs"] for occ in pair["occurrences"] if occ.get("table"))
        self.assertTrue(table_occ["table"]["rows"])
        self.assertGreaterEqual(len(data["authors"]), 2)
        isolated = [occ for pair in data["pairs"] for occ in pair["occurrences"] if occ["isolated"]]
        self.assertEqual(len(isolated), 4)
        self.assertTrue(all(occ["source"] for pair in data["pairs"] for occ in pair["occurrences"]))


if __name__ == "__main__":
    unittest.main()
