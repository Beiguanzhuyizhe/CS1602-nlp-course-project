"""C01–C12 contract, grounding and recovery regressions."""
import contextlib
import io
import json
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from fixtures.build import AT, create, document
from module_c.__main__ import main
from module_c.io import ContextPackage, ContractError, Handoff, file_hash, read_json, read_rows, record, write_json, write_rows
from module_c.judge import Judge, attribution_policy, locate_quotes, rules, validate_judgment


class ModuleC(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        create(self.root)
        self.a = Handoff(self.root / "a.json")
        self.b = ContextPackage(self.root / "b0", self.a)
        self.config = self.root / "config.json"

    def cli(self, command, *args, config=None, offline=True):
        options = [command, "--a-handoff", str(self.a.path), *map(str, args)]
        if command != "validate":
            options.extend(("--config", str(config or self.config)))
            if offline:
                options.append("--offline")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            code = main(options)
        return code, output.getvalue()

    def run_c(self):
        code, output = self.cli("run", "--b-package", self.root / "b0", "--out", self.root / "c0")
        self.assertEqual(code, 0, output)
        return self.root / "c0"

    def evidence(self, package):
        assessments = {x["candidate_id"]: x for x in read_rows(package / "raw/candidate_assessments.jsonl")}
        evidence = {x["evidence_id"]: x for x in read_rows(package / "raw/evidence.jsonl")}
        return assessments, {cid: [evidence[eid] for eid in row["active_evidence_ids"]]
                             for cid, row in assessments.items()}

    def result(self, req, status, *, producer="D", package=None, documents=(), contexts=(), identities=()):
        return record(
            "test_result", request_id=req["request_id"], action=req["action"], status=status,
            producer_module=producer, output_package_path=package, error_code=None, message=None,
            started_at=AT, finished_at=AT, result_refs={"document_ids": list(documents), "context_ids": list(contexts),
                                                       "identity_evidence_ids": list(identities)},
        )

    def resume(self, previous, b_folder, results, out):
        path = self.root / "results.jsonl"
        write_rows(path, results)
        return self.cli("resume", "--b-package", self.root / b_folder,
                        "--previous-package", previous, "--tool-results", path, "--out", out)

    def judgment(self, candidate):
        ctx = self.b.current_contexts(candidate)[0]
        target = self.a.targets["target:1"]
        return ctx, target, {**rules(ctx, target), "target_work_id": target["work_id"]}

    def test_C01_all_candidates_and_current_links(self):
        c0 = self.run_c()
        assessments, evidence = self.evidence(c0)
        self.assertEqual(set(assessments), set(self.a.candidates))
        for cid, rows in evidence.items():
            for row in rows:
                self.assertEqual(row["candidate_id"], cid)
                self.assertEqual(row["document_ids"], [self.b.contexts[row["context_ids"][0]]["document_id"]])
        self.assertEqual(self.cli("validate", "--b-package", self.b.root, "--package", c0)[0], 0)

    def test_C02_axes_are_independent(self):
        assessments, evidence = self.evidence(self.run_c())
        self.assertEqual(assessments["adopt"]["verification_status"], "body_checked")
        self.assertEqual(evidence["adopt"][0]["sentiment"], "neutral")
        self.assertEqual(evidence["adopt"][0]["usage_labels"], ["method_adoption"])
        self.assertEqual(assessments["missing"]["verification_status"], "fulltext_missing")
        self.assertEqual(evidence["missing"], [])
        self.assertEqual(evidence["praise"][0]["sentiment"], "positive")

    def test_C03_labels_do_not_promote_comparison_or_reuse(self):
        _, evidence = self.evidence(self.run_c())
        for candidate, label in (("resource", "resource_reuse"), ("baseline", "result_comparison"),
                                 ("extension", "method_extension"), ("background", "background")):
            self.assertEqual(evidence[candidate][0]["usage_labels"], [label])
        self.assertEqual(evidence["negative"][0]["sentiment"], "negative")
        self.assertEqual(evidence["mixed"][0]["sentiment"], "mixed")
        self.assertIn("long text", evidence["mixed"][0]["source_quotes"][0]["quote"])

    def test_C04_wrong_quote_offset_target_or_link_are_rejected(self):
        ctx, target, result = self.judgment("adopt")
        mutations = [
            {"quotes": [{"quote": "invented [1]", "start": 0}]},
            {"quotes": [{"quote": ctx["quote"], "start": 1}]},
            {"target_work_id": "wrong"},
            {"target_contribution": "a nonexistent encoder"},
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation), self.assertRaises(ContractError):
                validate_judgment({**result, **mutation}, ctx, target)
        with self.assertRaises(ContractError):
            validate_judgment(result, {**ctx, "citation_link_status": "ambiguous"}, target)

    def test_C05_group_and_underspecified_context_request_expansion(self):
        c0 = self.run_c()
        _, evidence = self.evidence(c0)
        for name in ("ambiguous", "group", "expand"):
            self.assertEqual(evidence[name][0]["support_status"], "insufficient")
        requests = {x["candidate_id"]: x for x in read_rows(c0 / "raw/decision_requests.jsonl")}
        self.assertEqual(requests["group"]["action"], "expand_context")
        self.assertEqual(requests["expand"]["action"], "expand_context")
        self.assertEqual(requests["missing"]["action"], "find_alternate_version")

    def test_C06_model_retries_keep_malformed_body_and_redact_key(self):
        ctx, target, result = self.judgment("adopt")
        settings = {"backend": "chat_completions", "max_attempts": 3, "model": "test"}
        with patch.dict(os.environ, {"C_MODEL_API_KEY": "model-key-example"}):
            judge = Judge(self.root, settings, self.config, False)
        error = HTTPError("https://example.invalid", 429, "rate limit", None, io.BytesIO(b"model-key-example"))
        bad = {"choices": [{"message": {"content": "not json"}}]}
        good = {"choices": [{"message": {"content": json.dumps(result)}}]}
        with patch.object(judge, "response", side_effect=[error, bad, good]) as response:
            parsed, ids, failure = judge.classify(ctx, target)
        self.assertEqual(response.call_count, 3)
        self.assertEqual(parsed, result)
        self.assertIsNone(failure)
        traces = [read_json(self.root / f"raw/model_outputs/{mid}.json") for mid in ids]
        self.assertEqual([x["status"] for x in traces], ["http_429", "invalid_json", "succeeded"])
        self.assertEqual(traces[0]["response"], "[REDACTED]")
        self.assertEqual(traces[1]["response"], bad)
        with patch.object(judge, "response", side_effect=TimeoutError) as response:
            parsed, ids, failure = judge.classify(ctx, target)
        self.assertEqual(response.call_count, 3)
        self.assertEqual((parsed["support_status"], failure), ("insufficient", "network_error"))

    def test_C07_identity_is_source_grounded_and_same_names_are_separate(self):
        c0 = self.run_c()
        requests = [x for x in read_rows(c0 / "raw/decision_requests.jsonl")
                    if x["action"] == "verify_author_identity"]
        self.assertEqual(len(requests), 2)
        self.assertEqual(len({req["args"]["citing_author_id"] for req in requests}), 2)
        results = []
        for req in requests:
            cid = req["candidate_id"]
            request = self.root / f"{cid}.json"
            write_json(request, req)
            out = self.root / f"identity_{cid}"
            self.assertEqual(self.cli("tool", "--request", request, "--out", out)[0], 0)
            fact = read_rows(out / "raw/identity_evidence.jsonl")[0]
            if cid == "adopt":
                self.assertEqual((fact["status"], fact["title_start_year"]), ("verified", 2024))
                self.assertIn("共同署名", fact["limitations"])
            else:
                self.assertEqual((fact["status"], fact["title_start_year"]), ("ambiguous", None))
            result = read_json(out / "tool_result.json")
            results.append({**result, "output_package_path": out.name})
        c1 = self.root / "c1"
        code, output = self.resume(c0, "b0", results, c1)
        self.assertEqual(code, 0, output)
        _, evidence = self.evidence(c1)
        self.assertEqual(len(evidence["adopt"][0]["identity_evidence_ids"]), 1)
        self.assertEqual(evidence["adopt"][0]["sentiment"], "neutral")
        self.assertEqual(evidence["resource"][0]["identity_evidence_ids"], [])

    def test_C08_expansion_supersedes_only_active_evidence(self):
        c0 = self.run_c()
        req = next(x for x in read_rows(c0 / "raw/decision_requests.jsonl") if x["candidate_id"] == "expand")
        b1 = ContextPackage(self.root / "b1", self.a)
        ctx = b1.current_contexts("expand")[0]
        tool = self.result(req, "succeeded", producer="B", package="b1", contexts=[ctx["context_id"]])
        c1 = self.root / "c1"
        code, output = self.resume(c0, "b1", [tool], c1)
        self.assertEqual(code, 0, output)
        assessments, evidence = self.evidence(c1)
        _, before = self.evidence(c0)
        self.assertEqual(assessments["expand"]["decision_status"], "final")
        self.assertEqual(evidence["expand"][0]["usage_labels"], ["method_adoption"])
        self.assertEqual(evidence["expand"][0]["supersedes_evidence_ids"], [before["expand"][0]["evidence_id"]])
        old = read_rows(c1 / "raw/evidence.jsonl")
        self.assertIn(before["expand"][0], old)
        self.assertEqual(self.resume(c1, "b1", [tool], self.root / "c2")[0], 0)

    def test_ambiguous_expansion_does_not_supersede_still_active_parent(self):
        c0 = self.run_c()
        req = next(x for x in read_rows(c0 / "raw/decision_requests.jsonl") if x["candidate_id"] == "expand")
        path = self.root / "b1/raw/contexts.jsonl"
        rows = read_rows(path)
        child = next(x for x in rows if x["parent_context_id"])
        child["citation_link_status"] = "ambiguous"
        write_rows(path, rows)
        tool = self.result(req, "succeeded", producer="B", package="b1", contexts=[child["context_id"]])
        c1 = self.root / "c1"
        code, output = self.resume(c0, "b1", [tool], c1)
        self.assertEqual(code, 0, output)
        _, evidence = self.evidence(c1)
        self.assertEqual(len(evidence["expand"]), 2)
        active = {x["evidence_id"] for x in evidence["expand"]}
        self.assertFalse(active.intersection(eid for x in evidence["expand"] for eid in x["supersedes_evidence_ids"]))

    def test_C09_errors_and_budget_exhaustion_finalize(self):
        c0 = self.run_c()
        statuses = {"expand": "failed", "missing": "budget_exhausted", "group": "cache_miss"}
        pending = [self.result(req, statuses[req["candidate_id"]])
                   for req in read_rows(c0 / "raw/decision_requests.jsonl") if req["candidate_id"] in statuses]
        c1 = self.root / "c1"
        code, output = self.resume(c0, "b0", pending, c1)
        self.assertEqual(code, 2, output)
        assessments, evidence = self.evidence(c1)
        for cid, status in statuses.items():
            self.assertEqual(assessments[cid]["decision_status"], "final")
            self.assertIn(status, assessments[cid]["reason"])
            self.assertFalse(any(x["support_status"] == "supported" for x in evidence[cid]))

    def test_C10_offline_replay_and_no_overwrite(self):
        ctx, target, result = self.judgment("adopt")
        response = {"choices": [{"message": {"content": json.dumps(result)}}]}
        opts = {"backend": "chat_completions", "model": "recorded", "replay_dir": "raw/model_outputs"}
        online = Judge(self.root, opts, self.config, False)
        with patch.object(online, "response", return_value=response):
            online.classify(ctx, target)
        offline = Judge(self.root, opts, self.config, True)
        with patch("module_c.judge.urlopen", side_effect=AssertionError("network in offline mode")):
            actual, ids, failure = offline.classify(ctx, target)
            self.assertIsNone(failure)
            self.assertEqual(actual, result)
            self.assertEqual(read_json(self.root / f"raw/model_outputs/{ids[0]}.json")["mode"], "replay")
            _, _, failure = offline.classify(self.b.current_contexts("resource")[0], target)
            self.assertEqual(failure, "cache_miss")
        c0 = self.run_c()
        original = file_hash(c0 / "manifest.json")
        self.assertEqual(self.cli("run", "--b-package", self.b.root, "--out", c0)[0], 1)
        self.assertEqual(file_hash(c0 / "manifest.json"), original)

    def test_C11_fixture_cannot_be_relabelled_as_real(self):
        c0 = self.run_c()
        path = c0 / "manifest.json"
        data = read_json(path)
        self.assertEqual(data["data_kind"], "synthetic_fixture")
        write_json(path, {**data, "data_kind": "real"})
        self.assertEqual(self.cli("validate", "--b-package", self.b.root, "--package", c0)[0], 1)

    def test_C12_prompt_trace_and_cache_miss_have_provenance(self):
        config = self.root / "model.json"
        write_json(config, {"model": {"backend": "chat_completions", "model": "configured-model"}})
        out = self.root / "c_partial"
        code, output = self.cli("run", "--b-package", self.b.root, "--out", out, config=config)
        self.assertEqual(code, 2, output)
        manifest = read_json(out / "manifest.json")
        self.assertEqual(manifest["config_sha256"], file_hash(config))
        self.assertIn("cache_miss", [e["code"] for e in manifest["errors"]])
        traces = list((out / "raw/model_outputs").glob("*.json"))
        self.assertTrue(traces)
        for path in traces:
            trace = read_json(path)
            self.assertEqual(trace["request"]["model"], "configured-model")
            self.assertEqual(len(trace["input_sha256"]), 64)
            self.assertEqual(len(trace["prompt_sha256"]), 64)
            self.assertNotIn("api_key", path.read_text(encoding="utf-8"))

    def test_model_truncation_is_partial_without_spurious_b_expansion(self):
        config = self.root / "model.json"
        write_json(config, {"model": {"backend": "chat_completions", "model": "test"}})
        response = {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}
        out = self.root / "c_truncated"
        with patch.object(Judge, "response", return_value=response):
            code, output = self.cli("run", "--b-package", self.b.root, "--out", out,
                                    config=config, offline=False)
        self.assertEqual(code, 2, output)
        requests = read_rows(out / "raw/decision_requests.jsonl")
        self.assertFalse(any(x["candidate_id"] == "adopt" for x in requests))
        self.assertIn("output_truncated", [x["code"] for x in read_json(out / "manifest.json")["errors"]])
        self.assertEqual(self.cli("validate", "--b-package", self.b.root, "--package", out)[0], 0)

    def test_b_windows_canonical_text_uses_parser_offsets(self):
        ctx = self.b.current_contexts("adopt")[0]
        doc = self.b.docs[ctx["document_id"]]
        path = self.b.root / doc["canonical_text_path"]
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        _, evidence = self.evidence(self.run_c())
        self.assertEqual(evidence["adopt"][0]["usage_labels"], ["method_adoption"])

    def test_b_group_warning_keeps_single_marker_attribution_unknown(self):
        ctx, target, _ = self.judgment("adopt")
        warned = {**ctx, "extraction_warnings": ["Grouped citation: semantic attribution requires review."]}
        result = rules(warned, target)
        self.assertEqual(result["support_status"], "insufficient")
        self.assertTrue(result["needs_context"])

    def test_b_failed_snapshot_is_consumed_and_replay_ignores_finish_time(self):
        c0 = self.run_c()
        req = next(x for x in read_rows(c0 / "raw/decision_requests.jsonl") if x["candidate_id"] == "expand")
        shutil.copytree(self.b.root, self.root / "b_failed")
        tool = self.result(req, "failed", producer="B", package="b_failed")
        tool["error_code"] = "no_additional_context"
        c1 = self.root / "c1"
        code, output = self.resume(c0, "b0", [tool], c1)
        self.assertEqual(code, 2, output)
        assessments, _ = self.evidence(c1)
        self.assertEqual(assessments["expand"]["decision_status"], "final")
        self.assertIn("no_additional_context", assessments["expand"]["reason"])
        repeated = {**tool, "finished_at": "2026-12-08T01:00:00+00:00"}
        self.assertEqual(self.resume(c1, "b0", [repeated], self.root / "c2")[0], 2)

    def test_b_alternate_version_old_context_is_not_new_evidence(self):
        source_contexts = self.b.root / "raw/contexts.jsonl"
        current = self.b.current_contexts("ambiguous")[0]
        original_context_id = current["context_id"]
        # A whole-section ambiguous context triggers a version check immediately.
        write_rows(source_contexts, [{**row, "context_scope": "section"} if row["context_id"] ==
                                     original_context_id else row for row in read_rows(source_contexts)])
        c0 = self.run_c()
        req = next(x for x in read_rows(c0 / "raw/decision_requests.jsonl") if x["candidate_id"] == "ambiguous")
        self.assertEqual(req["action"], "find_alternate_version")
        alternate = self.root / "b_alternate"
        shutil.copytree(self.b.root, alternate)
        added = document(alternate, "b_alternate", current["citing_work_id"], b"<p>Alternate</p>",
                         "Alternate", "https://example.invalid/alternate")
        docs = alternate / "raw/documents.jsonl"
        write_rows(docs, [*read_rows(docs), added])
        statuses = alternate / "raw/candidate_status.jsonl"
        write_rows(statuses, [{**row, "document_ids": [*row["document_ids"], added["document_id"]]}
                              if row["candidate_id"] == "ambiguous" else row for row in read_rows(statuses)])
        tool = self.result(req, "succeeded", producer="B", package=alternate.name,
                           documents=[added["document_id"]], contexts=[original_context_id])
        c1 = self.root / "c1"
        code, output = self.resume(c0, alternate.name, [tool], c1)
        self.assertEqual(code, 0, output)
        assessments, evidence = self.evidence(c1)
        self.assertEqual(assessments["ambiguous"]["decision_status"], "final")
        self.assertIn("未返回新增语境", assessments["ambiguous"]["reason"])
        self.assertEqual(evidence["ambiguous"][0]["support_status"], "insufficient")

    def test_b_document_and_c_quote_tampering_are_detected(self):
        c0 = self.run_c()
        path = c0 / "raw/evidence.jsonl"
        rows = read_rows(path)
        rows[0]["source_quotes"][0]["quote_end_in_context"] -= 1
        write_rows(path, rows)
        self.assertEqual(self.cli("validate", "--b-package", self.b.root, "--package", c0)[0], 1)
        doc = next(iter(self.b.docs.values()))
        (self.b.root / doc["file_path"]).write_text("modified")
        self.assertEqual(self.cli("run", "--b-package", self.b.root, "--out", self.root / "invalid")[0], 1)
        self.assertFalse((self.root / "invalid").exists())


class ModelFlow(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ctx = {
            "context_id": "ctx", "quote": "前文😀。 We use the encoder [1].",
            "context_scope": "paragraph", "callout": {"marker": "[1]"},
            "bibliography_entry": {}, "extraction_warnings": [], "location": {},
            "citation_link_status": "verified",
        }
        self.target = {"work_id": "target", "title": "Encoder"}
        self.result = {
            "target_work_id": "target", "target_contribution": "encoder",
            "usage_labels": ["method_adoption"], "sentiment": "neutral",
            "support_status": "supported", "rationale": "正文明确采用编码器。",
            "limitations": "只证明编码器用途。", "needs_context": False,
            "quotes": [{"quote": "We use the encoder [1]."}],
        }

    def judge(self, **opts):
        return Judge(self.root, {"backend": "chat_completions", "model": "test", **opts},
                     self.root / "config.json", False)

    def response(self, result=None, finish="stop"):
        return {"choices": [{"finish_reason": finish, "message": {
            "content": json.dumps(self.result if result is None else result)}}]}

    def test_program_derives_unicode_offset_and_ignores_legacy_number(self):
        legacy = {**self.result, "quotes": [{**self.result["quotes"][0], "start": 491}]}
        judge = self.judge()
        with patch.object(judge, "response", return_value=self.response(legacy)):
            result, traces, failure = judge.classify(self.ctx, self.target)
        self.assertIsNone(failure)
        self.assertEqual(result["quotes"][0]["start"], 5)
        saved = read_json(self.root / f"raw/model_outputs/{traces[0]}.json")
        self.assertIn('491', saved["response"]["choices"][0]["message"]["content"])
        self.assertEqual(saved["normalized_judgment"], result)
        validate_judgment(result, self.ctx, self.target)

    def test_recorded_real_quotes_get_correct_offsets_without_semantic_rewrite(self):
        fixture = Path(__file__).resolve().parents[1] / "fixtures/real_quote_regressions.json"
        for case in read_json(fixture)["cases"]:
            with self.subTest(paper=case["paper"]):
                original = case["model_judgment"]
                actual = locate_quotes(original, case["context"])
                validate_judgment(actual, case["context"], case["target"])
                self.assertEqual([x["start"] for x in actual["quotes"]], case["expected_start"])
                self.assertEqual({k: v for k, v in actual.items() if k != "quotes"},
                                 {k: v for k, v in original.items() if k != "quotes"})

    def test_string_array_is_rejected_instead_of_silently_changing_schema(self):
        with self.assertRaises(ContractError):
            locate_quotes({**self.result, "quotes": ["We use the encoder [1]."]}, self.ctx)

    def test_shared_background_can_pass_but_group_adoption_cannot_be_guessed(self):
        ctx = {**self.ctx, "quote": "Prior encoders [1,2] are discussed.",
               "callout": {"marker": "[1,2]"}, "citation_group": {"is_group": True}}
        shared = {**self.result, "usage_labels": ["background"],
                  "quotes": [{"quote": ctx["quote"]}],
                  "attribution": {"scope": "shared_group", "target_anchor": "", "uncertainties": []}}
        judge = self.judge(max_attempts=1)
        with patch.object(judge, "response", return_value=self.response(shared)) as call:
            result, ids, failure = judge.classify(ctx, self.target)
        self.assertEqual(call.call_count, 2)  # one initial judgment and one bounded review
        self.assertIsNone(failure)
        validate_judgment(result, ctx, self.target)
        self.assertEqual(result["support_status"], "supported")
        guessed = {**shared, "usage_labels": ["method_adoption"]}
        actual = attribution_policy(guessed, ctx, self.target)
        self.assertEqual(actual["support_status"], "insufficient")
        self.assertTrue(actual["needs_context"])

    def test_extension_of_generic_technology_is_not_extension_of_target_paper(self):
        target = {"title": "A Structured Self-attentive Sentence Embedding", "authors": [{"name":"Zhouhan Lin"}]}
        draft = {**self.result, "usage_labels": ["method_extension"],
                 "attribution": {"scope":"target", "target_anchor":"self-attention mechanism [1]", "uncertainties":[]}}
        self.assertEqual(attribution_policy(draft, self.ctx, target)["support_status"], "insufficient")
        negative = {**draft, "usage_labels":["background"], "sentiment":"negative"}
        self.assertEqual(attribution_policy(negative, self.ctx, target)["support_status"], "insufficient")
        draft["attribution"]["uncertainties"] = ["target_contribution"]
        with self.assertRaises(ContractError):
            validate_judgment({**draft, "quotes":[{"quote":self.ctx["quote"], "start":0}]},self.ctx)

    def test_review_can_correct_positive_claim_and_replay_without_network(self):
        draft = {**self.result, "sentiment":"positive",
                 "attribution":{"scope":"target", "target_anchor":self.result["quotes"][0]["quote"], "uncertainties":[]}}
        corrected = {**self.result, "sentiment":"neutral"}
        judge = self.judge(max_attempts=1, replay_dir="raw/model_outputs")
        with patch.object(judge, "response", side_effect=[self.response(draft),self.response(corrected)]):
            actual, ids, failure = judge.classify(self.ctx,self.target)
        self.assertEqual(actual["sentiment"],"neutral")
        self.assertIsNone(failure)
        self.assertEqual([read_json(self.root/f"raw/model_outputs/{x}.json")["status"] for x in ids],
                         ["review_requested","succeeded"])
        judge.offline=True
        with patch("module_c.judge.urlopen",side_effect=AssertionError("no network")):
            self.assertEqual(judge.classify(self.ctx,self.target)[0],actual)

    def test_review_does_not_force_negative_or_mixed_to_neutral(self):
        for sentiment in ("negative", "mixed"):
            with self.subTest(sentiment=sentiment):
                text = "The encoder [1] is effective but fails on long text."
                ctx = {**self.ctx, "quote":text}
                result = {**self.result, "usage_labels":["other"], "sentiment":sentiment,
                          "quotes":[{"quote":text}],
                          "attribution":{"scope":"target", "target_anchor":text, "uncertainties":[]}}
                judge = self.judge(max_attempts=1)
                with patch.object(judge,"response",return_value=self.response(result)):
                    actual, _, error = judge.classify(ctx,self.target)
                self.assertIsNone(error)
                self.assertEqual(actual["sentiment"],sentiment)

    def test_absent_and_repeated_quotes_are_not_fuzzily_repaired(self):
        for quote, context, code in (
            ("We use encoder [1].", self.ctx["quote"], "quote_not_found"),
            ("We use the encoder [1].", self.ctx["quote"] * 2, "quote_ambiguous"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(ContractError, code):
                locate_quotes({**self.result, "quotes": [{"quote": quote}]},
                              {**self.ctx, "quote": context})

    def test_quote_retry_feedback_is_recorded_and_bounded(self):
        judge = self.judge(max_attempts=2)
        bad = {**self.result, "quotes": [{"quote": "invented [1]"}]}
        with patch.object(judge, "response", side_effect=[self.response(bad), self.response()]):
            result, ids, failure = judge.classify(self.ctx, self.target)
        first, second = [read_json(self.root / f"raw/model_outputs/{x}.json") for x in ids]
        self.assertEqual(first["status"], "quote_not_found")
        self.assertNotEqual(first["input_sha256"], second["input_sha256"])
        self.assertIn("逐字", second["request"]["messages"][-1]["content"])
        self.assertEqual(result["support_status"], "supported")
        self.assertIsNone(failure)
        replay = self.judge(max_attempts=2, replay_dir="raw/model_outputs")
        replay.offline = True
        with patch("module_c.judge.urlopen", side_effect=AssertionError("no network")):
            self.assertEqual(replay.classify(self.ctx, self.target)[0], result)

    def test_truncation_does_not_repeat_identical_expensive_request(self):
        judge = self.judge(max_attempts=3, thinking={"type": "enabled"}, reasoning_effort="low")
        with patch.object(judge, "response", return_value=self.response(finish="length")) as call:
            result, ids, failure = judge.classify(self.ctx, self.target)
        self.assertEqual(call.call_count, 1)
        self.assertEqual(failure, "output_truncated")
        self.assertFalse(result["needs_context"])
        trace = read_json(self.root / f"raw/model_outputs/{ids[0]}.json")
        self.assertEqual(trace["request"]["thinking"], {"type": "enabled"})
        self.assertEqual(trace["request"]["reasoning_effort"], "low")

    def test_semantic_insufficiency_remains_an_expansion_request(self):
        result = {**self.result, "support_status": "insufficient", "needs_context": True,
                  "usage_labels": [], "sentiment": "unknown"}
        judge = self.judge()
        with patch.object(judge, "response", return_value=self.response(result)) as call:
            actual, _, failure = judge.classify(self.ctx, self.target)
        self.assertEqual(call.call_count, 1)
        self.assertIsNone(failure)
        self.assertTrue(actual["needs_context"])

    def test_hybrid_keeps_clear_rules_and_uses_model_for_other_semantics(self):
        judge = self.judge(backend="hybrid")
        with patch.object(judge, "response", side_effect=AssertionError("rules handle explicit use")):
            result, traces, _ = judge.classify(self.ctx, self.target)
        self.assertEqual(result["usage_labels"], ["method_adoption"])
        self.assertEqual(traces, [])
        passive = {**self.ctx, "quote": "The encoder [1] is employed here."}
        response = {**self.result, "quotes": [{"quote": passive["quote"]}]}
        with patch.object(judge, "response", return_value=self.response(response)) as call:
            result, _, failure = judge.classify(passive, self.target)
        self.assertEqual(call.call_count, 1)
        self.assertIsNone(failure)
        self.assertEqual(result["support_status"], "supported")


if __name__ == "__main__":
    unittest.main()
