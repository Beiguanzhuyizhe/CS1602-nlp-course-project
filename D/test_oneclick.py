import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from errors import credential_status, explain
from investigate import Investigation, Limit
from module_c.inquiry import abstain
from oneclick import build_parser, resume_command
from paths import REPO
from scholar_spec import find_spec, resolve_spec


ROOT = Path(__file__).resolve().parent
PYTHON = sys.executable


class OneclickTests(unittest.TestCase):
    def test_baseline_entry(self):
        completed = subprocess.run([PYTHON, str(ROOT / "oneclick.py"), "baseline"],
                                   cwd=REPO, capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("Targets 2 candidates 60", completed.stdout)

    def test_doctor_without_keys_or_pack(self):
        env = os.environ.copy()
        env.pop("DEEPSEEK_API_KEY_FILE", None)
        env.pop("EMBEDDING_API_KEY_FILE", None)
        completed = subprocess.run([PYTHON, str(ROOT / "doctor.py")],
                                   cwd=REPO, capture_output=True, text=True, env=env)
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("PUBLIC_FLOW_SCHOOL_ACCOUNT not_required", completed.stdout)
        self.assertIn("MISSING DEEPSEEK_API_KEY_FILE", completed.stdout)
        self.assertIn("phase3_pack", completed.stdout)
        self.assertNotIn("sk-", completed.stdout)

    def test_doctor_does_not_print_secret(self):
        with TemporaryDirectory() as tmp:
            secret = Path(tmp) / "deepseek.key"
            sentinel = "sk-" + "fixture-should-stay-private-" + "0" * 12
            secret.write_text(sentinel, encoding="utf-8")
            env = os.environ.copy()
            env["DEEPSEEK_API_KEY_FILE"] = str(secret)
            completed = subprocess.run([PYTHON, str(ROOT / "doctor.py")],
                                       cwd=REPO, capture_output=True, text=True, env=env)
            self.assertNotIn(sentinel, completed.stdout + completed.stderr)
            self.assertIn("OK DEEPSEEK_API_KEY_FILE", completed.stdout)

    def test_replay_without_pack_fails_clearly(self):
        completed = subprocess.run([PYTHON, str(ROOT / "oneclick.py"), "replay",
                                    "--bundle", "D/runs/missing_phase3", "--out", "D/runs/missing_replay"],
                                   cwd=REPO, capture_output=True, text=True)
        self.assertNotEqual(completed.returncode, 0)
        err = completed.stdout + completed.stderr
        self.assertIn("ERROR stage=offline-pack", err)
        self.assertIn("phase3", err.replace("\\", "/"))

    def test_name_without_keys_fails_before_network(self):
        env = os.environ.copy()
        env.pop("DEEPSEEK_API_KEY_FILE", None)
        env.pop("EMBEDDING_API_KEY_FILE", None)
        completed = subprocess.run([PYTHON, str(ROOT / "oneclick.py"), "name",
                                    "--package", "D/runs/should_not_create_b",
                                    "--out", "D/runs/should_not_create_report"],
                                   cwd=REPO, capture_output=True, text=True, env=env)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("ERROR stage=credentials", completed.stderr)
        self.assertFalse((REPO / "D/runs/should_not_create_report").exists())

    def test_cache_miss_is_not_unknown(self):
        app = Investigation.__new__(Investigation)
        app.resume = False
        app.docs = {"d": {"media_type": "text/html"}}
        app.works = {"c": {"title": "Citing"}, "t": {"title": "Target"}}
        app.profiles = {"t": {"aliases": []}}
        app.package = Path(".")
        app.root = Path(".")
        app.s = type("S", (), {"ask": None})()
        app.vector = False
        app.depth = 0
        app.flags = {k: True for k in ("use_llm", "validation", "contribution_matching", "retrieval", "embedding", "review")}
        ctx = dict(context_id="CTX_x", candidate_id="C1", citing_work_id="c", target_work_id="t",
                   document_id="d", quote="We use matrix attention [1].", location={"section": "Intro"})
        with patch("investigate.assess", side_effect=LookupError("cache_miss")):
            with self.assertRaises(LookupError):
                app.single(ctx)
        with patch("investigate.assess", side_effect=Limit("model")):
            with patch("investigate.save"):
                row = app.single(ctx)
        self.assertEqual(row["stop_reason"], "budget")
        self.assertEqual(row["sentiment"], "unknown")

    def test_error_explain_hides_nothing_needed(self):
        text = explain(LookupError("cache_miss"), "judge")
        self.assertIn("stage=judge", text)
        self.assertIn("不要把缺失记成未知结论", text)
        status = credential_status("DEEPSEEK")
        self.assertIn("configured", status)

    def test_env_example_has_no_key(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("DEEPSEEK_API_KEY_FILE=", text)
        self.assertNotRegex(text, r"sk-[A-Za-z0-9]{8,}")
        self.assertTrue((ROOT / "run.sh").is_file())
        self.assertTrue((ROOT / "run.ps1").is_file())

    def test_name_resolves_known_scholar_without_explicit_spec(self):
        path = find_spec("林洲汉", "Shanghai Jiao Tong University")
        self.assertIsNotNone(path)
        self.assertTrue(path.is_file())
        resolved = resolve_spec("Zhouhan Lin", "Shanghai Jiao Tong University")
        self.assertEqual(resolved.resolve(), path.resolve())

    def test_unknown_scholar_needs_homepage(self):
        with self.assertRaises(ValueError):
            resolve_spec("另一位学者", "Example University")
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "spec.json"
            path = resolve_spec("另一位学者", "Example University", homepage="https://example.org/person",
                                english_name="Other Scholar", dest=dest)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["homepage"], "https://example.org/person")
            self.assertEqual(data["institution"], "Example University")

    def test_name_without_keys_still_fails_before_grobid(self):
        env = os.environ.copy()
        env.pop("DEEPSEEK_API_KEY_FILE", None)
        env.pop("EMBEDDING_API_KEY_FILE", None)
        completed = subprocess.run([PYTHON, str(ROOT / "oneclick.py"), "name",
                                    "--scholar", "另一位学者", "--institution", "Example University",
                                    "--package", "D/runs/should_not_create_b2",
                                    "--out", "D/runs/should_not_create_report2"],
                                   cwd=REPO, capture_output=True, text=True, env=env)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("ERROR stage=credentials", completed.stderr)

    def test_resume_restores_depth_repair_and_sources(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            root.mkdir()
            (root / "settings.json").write_text(json.dumps({"depth": 3, "flags": {"use_llm": True, "review": False}}), encoding="utf-8")
            (root / "execution.json").write_text(json.dumps({"mode": "offline", "depth": 3, "channels": []}), encoding="utf-8")
            (root / "selection.json").write_text(json.dumps({"spec": {"scholar_name": "林洲汉", "english_name": "Zhouhan Lin", "institution": "Shanghai Jiao Tong University"}}), encoding="utf-8")
            (root / "public_sources.json").write_text("{}", encoding="utf-8")
            (root / "page_verified").mkdir()
            parser = build_parser()
            args = parser.parse_args(["resume", "--package", "D/runs/phase3/b", "--out", str(root), "--cache", str(root / "cache")])
            command, mode = resume_command(args)
            joined = " ".join(command)
            self.assertEqual(mode, "offline")
            self.assertIn("--depth 3", joined)
            self.assertIn("--repair-pages", joined)
            self.assertIn("public_sources.json", joined)
            self.assertIn("resume_spec.json", joined)
            self.assertIn("--review false", joined)


if __name__ == "__main__":
    unittest.main()
