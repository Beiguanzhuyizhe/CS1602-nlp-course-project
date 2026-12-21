"""Checks for public investigations, their failure boundaries and offline reproduction."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import investigate as inv
from dashboard_map import authors_from_run
from oneclick import build_parser, resume_command
from replay_run import check_input, compare, replay, verify_identity_cache, report_counts
from report import read_version
from serve_dashboard import infer_progress
from services import Services, digest, load, save


class ReleaseTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.package = self.root / "page_verified"

    def inputs(self):
        for key in ("manifest.json", "assets/a_handoff.json", "verification/page_links.json",
                    "raw/contexts.jsonl", "raw/candidate_status.jsonl", "raw/documents.jsonl"):
            save(self.package / key, {})
        inv.save_checkpoint(self.package, self.root, [{"context_id":"A"}], True)
        save(self.root / "settings.json", {"depth":5,"flags":{"evidence_policy":True,"policy_version":5}})
        save(self.root / "summary.json", {})
        (self.root / "cache").mkdir()
        (self.root / "cache/requests.jsonl").touch()

    def test_incomplete_b_does_not_create_pointer(self):
        self.assertFalse(inv.restore_page_checkpoint(self.package,self.root))
        self.assertFalse((self.root/"b_final_verified_path.json").exists())

    def test_reject_invalid_completion_and_modified_input(self):
        self.inputs()
        with patch("module_b.validation.validate",return_value=["changed"]):
            with self.assertRaisesRegex(ValueError,"invalid page package"):
                inv.restore_page_checkpoint(self.package,self.root)
        save(self.root/"resume_active.json",[{"context_ids":["B"]}])
        with self.assertRaisesRegex(ValueError,"Verified package"):
            check_input(self.root)

    def test_bad_identity_cache_is_not_a_negative_label(self):
        cache = self.root/"cache"
        token = digest(b"source")
        path = cache/"identity"/token
        record = dict(service="identity",status=200,id=token,sha256=digest(b"body"))
        save(path.with_suffix(".json"),record)
        (cache/"requests.jsonl").write_text(json.dumps(record),encoding="utf8")
        with self.assertRaisesRegex(ValueError,"identity cache"):
            verify_identity_cache(cache)
        path.write_bytes(b"body")
        verify_identity_cache(cache)
        path.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"identity cache"):
            verify_identity_cache(cache)

    def test_licensed_public_replay_and_reusing_output_rejected(self):
        self.inputs()
        with patch("replay_run.records",return_value=[{"provenance":[{"service":"licensed"}]}]):
            with self.assertRaisesRegex(ValueError,"Local-only"):
                check_input(self.root)
        with self.assertRaisesRegex(ValueError,"outside"):
            replay(self.root,self.root/"another",self.fail)

    def test_offline_replay_checks_selection_and_external_calls(self):
        source, out = self.root/"a",self.root/"b"
        for root in (source,out):
            save(root/"summary.json",dict(coverage={},contexts=0,valid=0,isolated=0,candidates=0,
                raw_contexts=0,by_target={},independent_pairs=0,verified_citing_authors=0,verified_citing_works=0))
            save(root/"discovery/raw/handoff.json",dict(candidates=[]))
            for name in ["people","claims","verified_input"]:
                save(root/(name+".json"),[])
        save(out/"discovery/manifest.json",dict(requests=0))
        save(out/"execution.json",dict(run_calls=dict(web=0,identity=0,model=1,vector=0)))
        with patch("replay_run.results",return_value={}):
            with self.assertRaisesRegex(ValueError,"no_external_calls"):
                compare(source,out)
            save(out/"execution.json",dict(run_calls=dict(web=0,identity=0,model=0,vector=0)))
            save(out/"discovery/raw/handoff.json",dict(candidates=[
                dict(candidate_id="c",target_work_id="a",citing_work_id="b")]))
            with self.assertRaisesRegex(ValueError,"candidates"):
                compare(source,out)

    def test_replay_derives_legacy_pair_counts_and_rejects_changed_counts(self):
        legacy={"by_target":{"target":{"located":1}}}
        row=dict(impact="confirmed",stop="resolved",target="target",citing="work",
                 sentiment="neutral",labels=["method_adoption"])
        save(self.root/"claims.json",[row,row])
        result=report_counts(self.root,legacy)
        self.assertEqual(result["by_target"]["target"]["influence_by_pair"],{"method_adoption":1})
        self.assertNotIn("influence_by_pair",legacy["by_target"]["target"])
        result["by_target"]["target"]["influence_by_pair"]["method_adoption"]=2
        with self.assertRaisesRegex(ValueError,"inconsistent"):
            report_counts(self.root,result)

    def test_policy_and_depth_resume_without_silent_revision(self):
        self.inputs()
        args = build_parser().parse_args(["resume","--package",str(self.package),"--out",str(self.root),
                                         "--cache",str(self.root/"cache")])
        command, mode = resume_command(args)
        self.assertEqual(mode,"offline")
        for key, expected in (("--policy-version","5"),("--depth","5")):
            self.assertEqual(command[command.index(key)+1],expected)
        self.assertIn("--evidence-policy",command)
        self.assertIn("--repair-pages",command)

    def test_progress_uses_actual_denominator(self):
        save(self.root/"resume_active.json", [{}, {}, {}])
        save(self.root/"cases/c1.json", {})
        self.assertIn("1 / 3",infer_progress(self.root)["current_paper"])
        save(self.root/"claims.json",[])
        self.assertLess(infer_progress(self.root)["percent"],100)

    def test_only_finished_cases_are_reusable(self):
        ok = dict(context_ids=["a"],stop_reason="repeated_query", dimension_status={"impact":"unknown"})
        self.assertFalse(inv.needs_retry(ok))
        self.assertTrue(inv.needs_retry(dict(ok,stop_reason="tool_error")))
        self.assertTrue(inv.needs_retry(dict(ok,trace=[dict(action="review_error")])))
        failed = dict(ok,dimension_status={"impact":"technical_failure"})
        with self.assertRaisesRegex(RuntimeError,"Incomplete"):
            inv.require_completed_cases(self.root,[ok,failed])
        self.assertEqual(len(load(self.root/"incomplete_cases.json")),1)
        inv.require_completed_cases(self.root,[ok])
        self.assertFalse((self.root/"incomplete_cases.json").exists())

    def test_no_unannounced_vector_downgrade(self):
        app = inv.Investigation.__new__(inv.Investigation)
        app.vector,app.flags,app.modes=True,dict(policy_version=5,evidence_policy=True),{}
        with patch.object(app,"index") as getter:
            getter.return_value.search.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                app.search_index("target","query")

    def test_negative_http_cache_refresh_is_bounded(self):
        cache = self.root/"cache"
        service=Services(cache,{"web"})
        fetch=Mock(return_value=(dict(status=403),b"deny"))
        service.call("web","test",fetch)
        service.call("web","test",fetch)
        service.call("web","test",fetch)
        self.assertEqual(fetch.call_count,2)
        cached=Services(cache,set())
        self.assertEqual(cached.call("web","test",self.fail)[0]["status"],403)
        (cache/"web/test").write_bytes(b"altered")
        with self.assertRaisesRegex(ValueError,"integrity"):
            cached.call("web","test",self.fail)

    def test_pdf_version_is_fixed_and_conflicts_rejected(self):
        doc=dict(source_url="https://arxiv.org/pdf/2401.12345",sha256="1"*64)
        with patch("module_c.scholar.first_page",return_value="arXiv:2401.12345v3 [cs.CL]"):
            self.assertTrue(read_version(doc,self.package)[1].endswith("v3"))
            with self.assertRaisesRegex(ValueError,"conflicts"):
                read_version(dict(doc,source_url=doc["source_url"]+"v2"),self.package)
        kind, link=read_version(dict(doc,source_url="https://example.org/article",media_type="text/html"),self.package)
        self.assertIn("HTML",kind)
        self.assertNotIn("arXiv",kind)

    def test_timing_survives_dashboard_mapping(self):
        person = dict(id="a",name="A",work="w",timing="before_publication",
                      status="verified",evidence=dict(title="Fellow",year=2020))
        self.assertEqual(authors_from_run([person],[])[0]["timing"],"before_publication")
        self.assertEqual(authors_from_run([dict(person,status="ambiguous")],[]),[])

    def test_report_counts_repeated_uses_only_once_per_pair(self):
        from report import result_profile
        records = [[dict(usage_labels=['method_adoption'],sentiment='neutral'),
                    dict(usage_labels=['method_adoption','resource_reuse'],sentiment='positive')],
                   [dict(usage_labels=['method_extension'],sentiment='mixed')]]
        self.assertEqual(result_profile(records),dict(method_adoption=1,resource_reuse=1,
                                                      method_extension=1,praise=2))

    def test_coverage_includes_unresolved_and_parse_failures(self):
        from report import coverage_text
        result=coverage_text(dict(context_ready=4,citation_not_found=2,context_unresolved=1,
                                  parse_failed=1,not_attempted=1))
        self.assertIn("正文待定位 3 篇",result)
        self.assertIn("全文待取得 0 篇",result)
        self.assertIn("解析失败 1 篇",result)
