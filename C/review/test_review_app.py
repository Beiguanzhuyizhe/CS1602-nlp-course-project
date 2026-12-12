import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from app import Store, model_label


class ReviewAppTests(unittest.TestCase):
    def dataset(self, sha="version-a"):
        return SimpleNamespace(fingerprint=sha, items={"ctx": {
            "evidence_id":"evidence", "candidate_id":"candidate", "model_label":"neutral"}})

    def test_uncertain_neutral_is_not_counted_as_supported_neutral(self):
        self.assertEqual(model_label({"support_status":"insufficient", "sentiment":"neutral"}), "insufficient")
        self.assertEqual(model_label({"support_status":"supported", "sentiment":"mixed"}), "mixed")
        self.assertEqual(model_label({"support_status":"supported", "sentiment":"negative"}), "negative")

    def test_correction_keeps_blind_initial_label_and_append_history_after_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)/"annotations.jsonl"
            store = Store(path,self.dataset())
            store.save({"id":"ctx","label":"negative","reviewer":"我","note":"先独立判断"})
            updated = store.save({"id":"ctx","label":"neutral","reviewer":"我","peeked":True,"note":"对照后修改"})
            self.assertEqual(updated["initial_label"],"negative")
            self.assertTrue(updated["initial_blind"])
            self.assertEqual(updated["revision"],2)
            self.assertEqual(len(path.read_text(encoding="utf8").splitlines()),2)
            restored = Store(path,self.dataset()).for_reviewer("我")["ctx"]
            self.assertEqual(restored,updated)

    def test_reviewers_and_dataset_versions_do_not_overwrite_each_other(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"annotations.jsonl"
            first=Store(path,self.dataset())
            first.save({"id":"ctx","label":"positive","reviewer":"甲","peeked":True})
            first.save({"id":"ctx","label":"insufficient","reviewer":"乙"})
            self.assertFalse(first.for_reviewer("甲")["ctx"]["initial_blind"])
            self.assertEqual(first.for_reviewer("乙")["ctx"]["human_label"],"insufficient")
            self.assertEqual(Store(path,self.dataset("version-b")).for_reviewer("甲"),{})

    def test_invalid_label_or_context_does_not_create_fake_gold(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/"annotations.jsonl"
            store=Store(path,self.dataset())
            for body in ({"id":"unknown","label":"neutral","reviewer":"我"},
                         {"id":"ctx","label":"mixed","reviewer":"我"}):
                with self.assertRaises(ValueError):store.save(body)
            self.assertFalse(path.exists())


if __name__=="__main__":unittest.main()
