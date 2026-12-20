import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DASH = ROOT / "dashboard"


class DashboardTests(unittest.TestCase):
    def test_demo_is_placeholder_and_public_titles(self):
        data = json.loads((DASH / "demo.json").read_text(encoding="utf-8"))
        self.assertEqual(data["data_kind"], "placeholder")
        self.assertIn("占位", data["notice"])
        titles = [row["title"] for row in data["representatives"]]
        self.assertIn("A Structured Self-attentive Sentence Embedding", titles)
        self.assertIn("RASAT: Integrating Relational Structures into Pretrained Seq2Seq Model for Text-to-SQL", titles)
        dimerec = next(pair for pair in data["pairs"] if "DimeRec" in pair["citing_title"])
        self.assertEqual(len(dimerec["occurrences"]), 2)
        self.assertEqual(data["coverage"]["unique_pairs"], 2)
        self.assertEqual(data["coverage"]["authorized_supplement_pairs"], 0)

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
        self.assertIn("selection.json", js)
        self.assertIn("graph-tip", html)
        self.assertIn("graph-tip", js)


if __name__ == "__main__":
    unittest.main()
