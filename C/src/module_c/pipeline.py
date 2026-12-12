"""Immutable C runs, decision requests and bounded resume."""
from collections import Counter, defaultdict
from pathlib import Path
import shutil

from .io import (ACTIONS, B_STATUS, KEY_FIELDS, KINDS, RESULTS, SEMANTIC_ACTIONS, VERSION,
                 artifact, combined_kind, file_hash, indexed, key, manifest, now, provenance,
                 read_json, read_rows, record, require, upstream, write_json, write_rows)
from .judge import FLOW_VERSION, Judge, RULE_VERSION

TABLES = {
    "evidence": "evidence_id", "candidate_assessments": "candidate_id",
    "identity_evidence": "identity_evidence_id", "decision_requests": "request_id",
    "trace": "trace_id",
}
ARTIFACTS = {name: f"raw/{name}.jsonl" for name in TABLES} | {
    "state": "raw/state.json", "coverage": "raw/coverage.json", "model_outputs": "raw/model_outputs",
}


def context_signature(row):
    return key({field: value for field, value in row.items() if field != "run_id"})


def identity_sort(author):
    return (not bool(author.get("external_ids")), not bool(author.get("affiliations")),
            -(author.get("citation_count") or 0))


def stable_payload(row):
    return {k: v for k, v in row.items() if k not in {"run_id", "schema_version"}}


class Analysis:
    def __init__(self, root, handoff, contexts, config_path, config, offline, run_id):
        self.root = root
        self.a = handoff
        self.b = contexts
        self.config_path = config_path
        self.run_id = run_id
        self.config_sha = file_hash(config_path)
        self.judge = Judge(root, config.get("model", {}), config_path, offline)
        self.tables = {table: {} for table in TABLES}
        self.evidence = self.tables["evidence"]
        self.assessments = self.tables["candidate_assessments"]
        self.identities = self.tables["identity_evidence"]
        self.requests = self.tables["decision_requests"]
        self.trace = self.tables["trace"]
        self.results = {}
        self.memo = {}
        self.errors = {}
        self.data_kinds = {contexts.kind}
        self.previous_state = {}
        self.previous_manifest = None
        self.previous_path = None
        self.actions = config.get("actions", {})
        for field, limit in (("max_extra_context_actions", 2), ("max_identity_per_candidate", 2)):
            number = self.actions.get(field, limit)
            require(type(number) is int and number >= 0, f"Invalid action limit: {field}")
        (root / ARTIFACTS["model_outputs"]).mkdir()

    def log(self, event, **details):
        fields = {"event": event, "created_at": now(), **details}
        trace_id = "TRACE_" + key([self.run_id, len(self.trace), fields])[:24]
        self.trace[trace_id] = record(self.run_id, trace_id=trace_id, **fields)

    def restore(self, previous):
        prev_path = previous / "manifest.json"
        prev = read_json(prev_path)
        state = read_json(artifact(previous, ARTIFACTS["state"]))
        require(prev["module"] == "C" and prev["schema_version"] == VERSION
                and state["a_sha256"] == self.a.sha and prev["status"] in {"completed", "partial"}
                and prev["run_id"] == state["run_id"],
                "Previous C package uses a different A handoff or invalid state")
        for name, rows in (("contexts", self.b.contexts), ("documents", self.b.docs)):
            require(all(ident in rows and context_signature(rows[ident]) == old_signature
                        for ident, old_signature in state[f"b_{name}"].items()),
                    f"B package is not a cumulative snapshot of prior {name}")
        for table, field in TABLES.items():
            self.tables[table].update(indexed(read_rows(artifact(previous, ARTIFACTS[table])), field))
        require(self.assessments.keys() == self.a.candidates.keys(), "Previous C lacks full candidate coverage")
        for identity in self.identities.values():
            self.copy_identity_sources(previous, identity)
        shutil.copytree(artifact(previous, ARTIFACTS["model_outputs"]),
                        self.root / ARTIFACTS["model_outputs"], dirs_exist_ok=True)
        self.results.update(state["processed_results"])
        self.errors.update(state["candidate_errors"])
        self.memo.update(state["judgments"])
        self.data_kinds.update(state.get("input_kinds", [prev["data_kind"]]))
        self.previous_state, self.previous_manifest, self.previous_path = state, prev, prev_path

    def copy_identity_sources(self, origin, identity):
        for source in identity["sources"]:
            path = artifact(origin, source["snapshot_path"])
            require(file_hash(path) == source["sha256"], "Identity source hash mismatch")
            destination = artifact(self.root, source["snapshot_path"])
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                require(file_hash(destination) == source["sha256"], "Identity source path collision")
            else:
                shutil.copyfile(path, destination)

    def accept_results(self, results_path):
        for result in read_rows(results_path):
            ident = result["request_id"]
            req = self.requests.get(ident)
            require(result["schema_version"] == VERSION and req is not None
                    and result["action"] == req["action"] and result["status"] in RESULTS,
                    "ToolResult has no matching request, action, version or status")
            expected_producer = {"verify_author_identity": "C", "stop": "D"}.get(req["action"], "B")
            allowed_producers = {expected_producer} if result["status"] == "succeeded" else {
                expected_producer, "D"}
            require(result["producer_module"] in allowed_producers, "ToolResult producer mismatch")
            portable = {k: v for k, v in result.items() if k != "output_package_path"}
            if ident in self.results:
                # B replays a saved outcome with a fresh completion timestamp.
                outcome_fields = ("action", "producer_module", "status", "result_refs", "error_code", "message")
                require(all(self.results[ident][k] == portable[k] for k in outcome_fields),
                        f"Conflicting ToolResult: {ident}")
                continue
            require(ident in self.assessments[req["candidate_id"]]["pending_request_ids"],
                    f"ToolResult does not refer to a pending request: {ident}")
            refs = result["result_refs"]
            require(all(isinstance(refs[x], list) and all(isinstance(y, str) for y in refs[x])
                        for x in ("document_ids", "context_ids", "identity_evidence_ids")),
                    "Invalid ToolResult references")
            path = result["output_package_path"]
            if result["status"] == "succeeded" and req["action"] in (SEMANTIC_ACTIONS | {"verify_author_identity"}):
                package = self.resolve_result_package(path, results_path)
                if req["action"] in SEMANTIC_ACTIONS:
                    self.check_b_result(req, refs, package)
                else:
                    self.import_identities(req, refs, package)
            elif (path is not None and req["action"] in SEMANTIC_ACTIONS
                  and result["producer_module"] == "B"
                  and result["status"] in {"failed", "cache_miss", "unsupported"}):
                self.check_b_failure(req, refs, self.resolve_result_package(path, results_path))
            else:
                require(path is None and not any(refs.values()), "ToolResult without a package has references")
            self.results[ident] = portable
            self.log("tool_result", request_id=ident, candidate_id=req["candidate_id"],
                     action=req["action"], status=result["status"], error_code=result["error_code"])

    @staticmethod
    def resolve_result_package(path, results_path):
        require(isinstance(path, str) and path and not Path(path).is_absolute(),
                "ToolResult needs a relative package path")
        return (results_path.parent / path).resolve()

    def check_b_failure(self, req, refs, package):
        metadata = read_json(package / "manifest.json")
        # B may archive attempts in a copied package even when it obtained no material.
        # Its context list can repeat existing refs, which cannot supply new evidence.
        require(metadata["module"] == "B" and metadata["schema_version"] == VERSION
                and not refs["document_ids"] and not refs["identity_evidence_ids"]
                and set(refs["context_ids"]) <= set(self.b.status[req["candidate_id"]]["context_ids"])
                and set(refs["context_ids"]) <= self.previous_state["b_contexts"].keys(),
                "Failed B ToolResult points to invalid or new evidence")

    def new_b_context_ids(self, req, refs):
        if req["action"] == "expand_context":
            return refs["context_ids"]
        documents = set(refs["document_ids"])
        return [cid for cid in refs["context_ids"] if self.b.contexts[cid]["document_id"] in documents]

    def check_b_result(self, req, refs, package):
        cid = req["candidate_id"]
        table = read_json(package / "manifest.json")
        row = self.b.status[cid]
        require(table["module"] == "B" and table["schema_version"] == VERSION
                and set(refs["document_ids"]) <= set(row["document_ids"])
                and set(refs["context_ids"]) <= set(row["context_ids"])
                and not refs["identity_evidence_ids"], "ToolResult references absent from current B package")
        if package != self.b.root.resolve():
            # D may supply the latest cumulative B snapshot after several successful B actions.
            earlier = table["artifact_index"]
            path = earlier.get("contexts", earlier.get("contexts.jsonl", "raw/contexts.jsonl"))
            contexts = indexed(read_rows(artifact(package, path)), "context_id")
            require(all(ctx in contexts and context_signature(contexts[ctx]) ==
                        context_signature(self.b.contexts[ctx]) for ctx in refs["context_ids"]),
                    "Earlier B result is inconsistent with the latest B snapshot")
        if req["action"] == "expand_context":
            origin = req["args"]["context_id"]
            require(all(self.b.contexts[x]["parent_context_id"] == origin for x in refs["context_ids"]),
                    "Expanded context does not descend from the requested context")
        else:
            excluded = set(req["args"]["exclude_document_ids"])
            require(not excluded.intersection(refs["document_ids"]), "Tool returned an excluded document")
            new_contexts = set(self.new_b_context_ids(req, refs))
            require(all(cid in self.previous_state["b_contexts"]
                        for cid in set(refs["context_ids"]) - new_contexts),
                    "Alternate version returned a new context outside its new documents")

    def import_identities(self, req, refs, package):
        require(refs["identity_evidence_ids"] and not refs["context_ids"] and not refs["document_ids"],
                "Invalid identity ToolResult references")
        metadata = read_json(package / "manifest.json")
        require(metadata["module"] == "C" and metadata["schema_version"] == VERSION
                and metadata["data_kind"] in KINDS and metadata["status"] in {"completed", "partial"}
                and metadata["upstream_runs"]["A"]["handoff_sha256"] == self.a.sha,
                "Invalid identity tool manifest")
        tool_result = read_json(package / "tool_result.json")
        require(tool_result["request_id"] == req["request_id"]
                and tool_result["result_refs"] == refs and tool_result["status"] == "succeeded",
                "Identity package was produced for a different request")
        self.data_kinds.add(metadata["data_kind"])
        identities = indexed(read_rows(artifact(package, ARTIFACTS["identity_evidence"])),
                             "identity_evidence_id")
        args = req["args"]
        for ident in refs["identity_evidence_ids"]:
            row = identities[ident]
            require(row["citing_author_id"] == args["citing_author_id"] and row["name"] == args["name"]
                    and row["citing_work_ids"] == args["citing_work_ids"], "Wrong author in identity result")
            self.copy_identity_sources(package, row)
            if ident in self.identities:
                require(stable_payload(row) == stable_payload(self.identities[ident]), "Identity ID collision")
            else:
                self.identities[ident] = row

    def process(self):
        by_candidate = defaultdict(list)
        for req in self.requests.values():
            by_candidate[req["candidate_id"]].append(req)
        for cid, candidate in self.a.candidates.items():
            self.assess(cid, candidate, by_candidate[cid])

    def assess(self, cid, candidate, history):
        b_status = self.b.status[cid]
        available = self.b.current_contexts(cid)
        previous = self.assessments.get(cid, {})
        old_ids = previous.get("active_evidence_ids", [])
        identities = sorted(row["identity_evidence_id"] for row in self.identities.values()
                            if row["status"] == "verified"
                            and candidate["citing_work_id"] in row["citing_work_ids"])
        available_ids = {ctx["context_id"] for ctx in available}
        active = []
        uncertain = []
        failures = []
        for ctx in available:
            if b_status["status"] not in {"context_ready", "context_unresolved"}:
                break
            ctx_id = ctx["context_id"]
            memo_key = key([FLOW_VERSION, ctx_id, context_signature(ctx), self.judge.backend,
                            self.judge.name, self.config_sha])
            cached = self.memo.get(memo_key)
            # Keep the original machine result for unchanged context. Explicitly changing
            # the model config creates a new judgment instead of replacing raw output.
            if cached is None:
                judgment, model_traces, error = self.judge.classify(
                    ctx, self.a.targets[candidate["target_work_id"]])
                cached = {"judgment": judgment, "model_trace_ids": model_traces, "error": error}
                self.memo[memo_key] = cached
            judgment = cached["judgment"]
            old_for_ctx = [eid for eid in old_ids if ctx_id in self.evidence[eid]["context_ids"]
                           or (ctx["parent_context_id"] in self.evidence[eid]["context_ids"]
                               and ctx["parent_context_id"] not in available_ids)
                           or (self.evidence[eid]["support_status"] != "supported"
                               and all(x not in available_ids
                                       for x in self.evidence[eid]["context_ids"]))]
            evidence = self.make_evidence(candidate, ctx, judgment, cached["model_trace_ids"],
                                          identities, old_for_ctx)
            active.append(evidence["evidence_id"])
            if judgment["needs_context"]:
                uncertain.append(ctx)
            if cached["error"]:
                failures.append({"context_id": ctx_id, "code": cached["error"]})
        if failures:
            self.errors[cid] = failures
        else:
            self.errors.pop(cid, None)

        pending = [req["request_id"] for req in history if req["request_id"] not in self.results]
        semantics = [req for req in history if req["action"] in SEMANTIC_ACTIONS]
        substantive = any(self.evidence[eid]["support_status"] == "supported"
                          for eid in active)
        terminal = any(req["action"] == "stop" and req["request_id"] in self.results for req in history)
        failed_semantic = any(req["request_id"] in self.results and (
            self.results[req["request_id"]]["status"] != "succeeded" or
            not self.new_b_context_ids(req, self.results[req["request_id"]]["result_refs"])
        ) for req in semantics)
        verify = B_STATUS[b_status["status"]]
        if verify == "body_checked" and not substantive:
            verify = "context_ambiguous"
        if not pending and not terminal and not failed_semantic and not failures:
            pending = self.decide(cid, candidate, b_status, history, active, uncertain, semantics)
        stops = [f"{item['status']}（{item['error_code']}）" if item["error_code"] else item["status"]
                 for req in history if (item := self.results.get(req["request_id"]))
                 and item["status"] != "succeeded"]
        reason = {
            "body_checked": "已按定位到的正文判断用途与方向，适用范围以证据为准。",
            "context_ambiguous": "当前正文片段的归属或用途仍未确定。",
        }.get(verify, f"沿用正文阶段状态：{b_status['reason_code']}。")
        if failures:
            reason += " 模型不可用：" + "、".join(sorted({r["code"] for r in failures})) + "。"
        if stops:
            reason += " 补查结果：" + "、".join(stops) + "。"
        if failed_semantic and not stops:
            reason += " 补查未返回新增语境，结束本候选。"
        self.assessments[cid] = record(self.run_id, **{k: candidate[k] for k in KEY_FIELDS},
                                       verification_status=verify,
                                       decision_status="needs_action" if pending else "final",
                                       active_evidence_ids=active, pending_request_ids=pending,
                                       reason=reason)
        if previous.get("active_evidence_ids") != active or previous.get("pending_request_ids") != pending:
            self.log("assessment", candidate_id=cid, verification_status=verify,
                     previous_evidence_ids=old_ids, active_evidence_ids=active, pending_request_ids=pending)

    def make_evidence(self, candidate, ctx, judgment, traces, identities, prior):
        supported = judgment["support_status"] == "supported"
        facts = {field: judgment[field] for field in
                 ("target_contribution", "usage_labels", "sentiment", "support_status",
                  "rationale", "limitations")}
        for field in ("attribution", "policy_downgrade"):
            if field in judgment:
                facts[field] = judgment[field]
        facts.update({field: candidate[field] for field in KEY_FIELDS})
        facts.update(context_ids=[ctx["context_id"]], document_ids=[ctx["document_id"]],
                     identity_evidence_ids=identities if supported else [],
                     source_quotes=[dict(context_id=ctx["context_id"], quote=x["quote"],
                                         quote_start_in_context=x["start"], quote_check=True,
                                         quote_end_in_context=x["start"] + len(x["quote"]))
                                    for x in judgment["quotes"]])
        ident = "EVIDENCE_" + key([RULE_VERSION, facts])[:24]
        if ident not in self.evidence:
            self.evidence[ident] = record(self.run_id, evidence_id=ident, **facts,
                                          supersedes_evidence_ids=[x for x in prior if x != ident],
                                          model_trace_ids=traces)
        return self.evidence[ident]

    def decide(self, cid, candidate, status, history, active, uncertain, semantics):
        state_hash = key([cid, status["status"], status["document_ids"], status["context_ids"],
                          active, [(req["request_id"], self.results[req["request_id"]]["status"])
                                   for req in history if req["request_id"] in self.results]])
        attempts = {(req["action"], key(req["args"])) for req in history}
        context_ids = [ctx["context_id"] for ctx in uncertain] or status["context_ids"]

        def request(action, args, reason, triggers=None):
            if (action, key(args)) in attempts:
                return []
            ident = "REQ_" + key([cid, action, args, state_hash])[:24]
            self.requests[ident] = record(
                self.run_id, request_id=ident, candidate_id=cid, action=action, args=args, reason=reason,
                trigger_context_ids=triggers if triggers is not None else context_ids,
                trigger_evidence_ids=active, attempt=1 + sum(req["action"] == action for req in history),
                input_state_sha256=state_hash,
            )
            self.log("decision_request", request_id=ident, candidate_id=cid, action=action, reason=reason)
            return [ident]

        if status["status"] != "not_attempted" and (uncertain or status["status"] != "context_ready"):
            if len(semantics) < self.actions.get("max_extra_context_actions", 2):
                for ctx in sorted(uncertain, key=lambda v: v["span_start"]):
                    if ctx["context_scope"] != "section":
                        scope = "paragraph" if ctx["context_scope"] == "sentence" else "section"
                        result = request("expand_context", {"context_id": ctx["context_id"], "scope": scope},
                                         "现有片段不足以判断用途或明确归属，扩读可查目标和限定语。",
                                         [ctx["context_id"]])
                        if result:
                            return result
                if status["status"] in {"fulltext_missing", "parse_failed", "citation_not_found", "context_unresolved"}:
                    result = request("find_alternate_version", {
                        "candidate_id": cid, "work_id": candidate["citing_work_id"],
                        "exclude_document_ids": sorted(status["document_ids"]),
                    }, "当前版本缺正文、无法定位或引用对象仍不明，请尝试未读版本。")
                    if result:
                        return result
            return request("stop", {"scope": "candidate", "reason_code": "insufficient_context"},
                           "在当前材料与补查上限内不能补足证据，保留未知或已有的有限判断。")

        strong = [eid for eid in active if self.evidence[eid]["support_status"] == "supported" and (
            self.evidence[eid]["sentiment"] == "positive" or
            set(self.evidence[eid]["usage_labels"]) & {"method_adoption", "method_extension", "resource_reuse"})]
        if not strong:
            return []
        existing = [req for req in history if req["action"] == "verify_author_identity"]
        known = {req["args"]["citing_author_id"] for req in existing}
        work_id = candidate["citing_work_id"]
        room = self.actions.get("max_identity_per_candidate", 2) - len(existing)
        pending = []
        # Prioritize structured clues. Missing IDs still get a per-work identity key.
        for author in sorted(self.a.actors[work_id], key=identity_sort):
            author_id = author["author_id"]
            if room <= 0:
                break
            if author_id in known or any(row["citing_author_id"] == author_id
                                        and work_id in row["citing_work_ids"]
                                        for row in self.identities.values()):
                continue
            pending.extend(request("verify_author_identity", {
                "citing_author_id": author_id, "name": author["name"], "citing_work_ids": [work_id],
                "identity_hints": {k: author[k] for k in ("external_ids", "affiliations") if author.get(k)},
            }, "当前正文出现实质用途或明确正面评价，需要独立核查引用论文作者名单中的学术身份。"))
            known.add(author_id)
            room -= 1
        return pending

    def coverage(self):
        active = [self.evidence[eid] for row in self.assessments.values() for eid in row["active_evidence_ids"]]
        pending = {rid for row in self.assessments.values() for rid in row["pending_request_ids"]}
        checked = [row for row in self.assessments.values() if row["verification_status"] == "body_checked"]
        return record(
            self.run_id, candidate_count=len(self.assessments),
            verification_status=dict(Counter(x["verification_status"] for x in self.assessments.values())),
            decision_status=dict(Counter(x["decision_status"] for x in self.assessments.values())),
            active_evidence_count=len(active), supported_evidence_count=sum(x["support_status"] == "supported" for x in active),
            verified_identity_count=len({row["citing_author_id"] for row in self.identities.values()
                                         if row["status"] == "verified"}),
            body_checked_pairs=len({(x["target_work_id"], x["citing_work_id"]) for x in checked}),
            body_checked_citing_works=len({x["citing_work_id"] for x in checked}),
            usage_labels=dict(Counter(label for row in active if row["support_status"] == "supported"
                                      for label in row["usage_labels"])),
            usage_counting="按当前受支持证据多标签计数，每条可计入多个用途。",
            sentiment=dict(Counter(row["sentiment"] for row in active)),
            pending_actions=dict(Counter(self.requests[rid]["action"] for rid in pending)),
            processed_actions=dict(Counter(row["action"] for row in self.results.values())),
            tool_outcomes=dict(Counter(row["status"] for row in self.results.values())),
            unknown_reasons=dict(Counter(row["reason"] for row in self.assessments.values()
                                         if row["verification_status"] != "body_checked")),
        )

    def write(self, results_path=None):
        errors = [{"candidate_id": candidate, **error} for candidate, errors in self.errors.items()
                  for error in errors]
        partial = bool(errors) or self.b.manifest["status"] == "partial" or any(
            item["status"] in {"failed", "cache_miss", "budget_exhausted", "unsupported"}
            for item in self.results.values())
        for name, rows in self.tables.items():
            write_rows(self.root / ARTIFACTS[name], rows.values())
        write_json(self.root / ARTIFACTS["coverage"], self.coverage())
        write_json(self.root / ARTIFACTS["state"], record(
            self.run_id, a_sha256=self.a.sha,
            b_contexts={ident: context_signature(row) for ident, row in self.b.contexts.items()},
            b_documents={ident: context_signature(row) for ident, row in self.b.docs.items()},
            input_kinds=sorted(self.data_kinds),
            processed_results=self.results, judgments=self.memo, candidate_errors=self.errors,
        ))
        inputs = [provenance(self.a.path, "a_handoff"), provenance(self.b.manifest_path, "b_manifest"),
                  provenance(self.config_path, "c_config")]
        parents = {"A": {"run_id": self.a.data["run_id"], "handoff_sha256": self.a.sha},
                   "B": upstream(self.b.manifest_path, self.b.manifest)}
        if self.previous_path:
            inputs.extend([provenance(self.previous_path, "c_previous_manifest"),
                           provenance(results_path, "tool_results")])
            parents["C"] = upstream(self.previous_path, self.previous_manifest)
        manifest(self.root, self.run_id, combined_kind(self.data_kinds), "partial" if partial else "completed",
                 self.config_path, inputs, parents, ARTIFACTS, errors)
        return 2 if partial else 0
