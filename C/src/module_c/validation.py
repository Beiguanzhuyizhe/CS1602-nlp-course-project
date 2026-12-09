"""Check whether a C package can be consumed by D."""
import re
from collections import Counter
from datetime import date

from .identity import actor_from_request, match_directory
from .io import (ACTIONS, B_STATUS, KEY_FIELDS, KINDS, VERSION,
                 artifact, combined_kind, file_hash, indexed, key, read_json, read_rows, require)
from .judge import validate_judgment
from .pipeline import ARTIFACTS, TABLES, context_signature


def validate(root, handoff, b):
    manifest = read_json(root / "manifest.json")
    state = read_json(artifact(root, ARTIFACTS["state"]))
    require(manifest["module"] == "C" and manifest["schema_version"] == VERSION
            and manifest["status"] in {"completed", "partial"}
            and manifest["data_kind"] in KINDS and manifest["run_id"] == state["run_id"],
            "Invalid C manifest or state")
    require(b.kind in state["input_kinds"] and combined_kind(state["input_kinds"]) == manifest["data_kind"]
            and set(state["input_kinds"]) <= KINDS, "Input data_kind contamination")
    require(state["a_sha256"] == manifest["upstream_runs"]["A"]["handoff_sha256"] == handoff.sha
            and manifest["upstream_runs"]["B"]["manifest_sha256"] == file_hash(b.manifest_path)
            and manifest["upstream_runs"]["B"]["run_id"] == b.manifest["run_id"],
            "C package does not match supplied A/B inputs")
    for field, rows in (("b_contexts", b.contexts), ("b_documents", b.docs)):
        require(state[field] == {ident: context_signature(row) for ident, row in rows.items()},
                f"C state does not match current B {field}")
    for name, relative in ARTIFACTS.items():
        require(manifest["artifact_index"][name] == relative and artifact(root, relative).exists(),
                f"Missing artifact: {name}")
    tables = {name: indexed(read_rows(artifact(root, ARTIFACTS[name])), field)
              for name, field in TABLES.items()}
    for table in tables.values():
        require(all(row["schema_version"] == VERSION and isinstance(row["run_id"], str)
                    for row in table.values()), "Invalid C record envelope")
    identities = tables["identity_evidence"]
    for identity in identities.values():
        validate_identity(root, handoff, identity)
    evidence = tables["evidence"]
    for row in evidence.values():
        validate_evidence(root, handoff, b, evidence, identities, row)
    requests = tables["decision_requests"]
    for req in requests.values():
        validate_request(req, handoff, b, evidence)
    require(state["processed_results"].keys() <= requests.keys(), "Processed result without request")

    active = set()
    pending = set()
    assessments = tables["candidate_assessments"]
    require(assessments.keys() == handoff.candidates.keys(), "C candidate coverage differs from A")
    for cid, row in assessments.items():
        require(all(row[x] == handoff.candidates[cid][x] for x in KEY_FIELDS)
                and row["verification_status"] in set(B_STATUS.values())
                and row["decision_status"] == ("needs_action" if row["pending_request_ids"] else "final")
                and row["reason"].strip(), f"Invalid assessment: {cid}")
        for eid in row["active_evidence_ids"]:
            require(eid in evidence and evidence[eid]["candidate_id"] == cid and eid not in active,
                    f"Invalid or duplicate active evidence: {eid}")
            require(set(evidence[eid]["context_ids"]) <= set(b.status[cid]["context_ids"]),
                    f"Active evidence references non-current context: {eid}")
            active.add(eid)
        for rid in row["pending_request_ids"]:
            require(rid in requests and requests[rid]["candidate_id"] == cid and rid not in pending,
                    f"Invalid or duplicate request: {rid}")
            pending.add(rid)
        if row["verification_status"] == "body_checked":
            require(any(evidence[x]["support_status"] == "supported" for x in row["active_evidence_ids"]),
                    f"No supported evidence for body_checked: {cid}")
        if row["verification_status"] in {"not_attempted", "fulltext_missing", "parse_failed", "citation_not_found"}:
            require(not row["active_evidence_ids"], f"Evidence assigned without consumable full text: {cid}")
    require(not (active & {old for eid in active for old in evidence[eid]["supersedes_evidence_ids"]}),
            "Superseded evidence is still active")
    require(pending == requests.keys() - state["processed_results"].keys(), "Pending requests differ from state")
    coverage = read_json(artifact(root, ARTIFACTS["coverage"]))
    require(coverage["candidate_count"] == len(assessments) and coverage["active_evidence_count"] == len(active)
            and coverage["verification_status"] == dict(Counter(row["verification_status"] for row in assessments.values()))
            and coverage["decision_status"] == dict(Counter(row["decision_status"] for row in assessments.values()))
            and coverage["supported_evidence_count"] == sum(evidence[x]["support_status"] == "supported" for x in active),
            "C coverage does not match assessments")
    return 0


def validate_identity(root, handoff, row):
    require(row["citing_work_ids"] and all(
        any(x["author_id"] == row["citing_author_id"] and x["name"] == row["name"]
            for x in handoff.actors[wid]) for wid in row["citing_work_ids"]),
        f"Identity is not in citing authors: {row['identity_evidence_id']}")
    date.fromisoformat(row["as_of"])
    require(row["status"] in {"verified", "ambiguous", "not_found"}, "Invalid identity status")
    if row["status"] != "verified":
        require(row["title_name"] is None and row["title_start_year"] is None, "Unverified title")
    verified_sources = 0
    for source in row["sources"]:
        path = artifact(root, source["snapshot_path"])
        require(file_hash(path) == source["sha256"], "Identity source hash mismatch")
        if row["status"] == "verified":
            actors = [author for wid in row["citing_work_ids"] for author in handoff.actors[wid]
                      if author["author_id"] == row["citing_author_id"] and author["name"] == row["name"]]
            status, year, basis, quote = match_directory(path.read_text(encoding="utf-8"), actors)
            require(status == "verified" and year == row["title_start_year"]
                    and basis == row["identity_match_basis"] and quote == source["quote"]
                    and row["title_name"] == "ACL Fellow", "Identity evidence does not match its snapshot")
            verified_sources += 1
    if row["status"] == "verified":
        require(verified_sources, "Verified identity requires corroborated source")


def validate_evidence(root, handoff, b, evidence, identities, row):
    require("human_confirmed" not in row, "Raw C evidence contains a human confirmation")
    candidate = handoff.candidates[row["candidate_id"]]
    require(all(candidate[x] == row[x] for x in KEY_FIELDS), "Evidence candidate linkage mismatch")
    require(row["context_ids"] and row["document_ids"] and row["source_quotes"], "Evidence lacks source")
    context_ids = set(row["context_ids"])
    require(set(row["document_ids"]) == {b.contexts[x]["document_id"] for x in context_ids}
            and all(b.contexts[x]["candidate_id"] == row["candidate_id"] for x in context_ids),
            "Evidence context or document linkage mismatch")
    for cid in context_ids:
        ctx = b.contexts[cid]
        quotes = [q for q in row["source_quotes"] if q["context_id"] == cid]
        validate_judgment({**row, "needs_context": False,
                           "quotes": [{"quote": q["quote"], "start": q["quote_start_in_context"]} for q in quotes]},
                          ctx)
    for quote in row["source_quotes"]:
        require(quote["context_id"] in context_ids and quote["quote_check"] is True
                and type(quote["quote_end_in_context"]) is int
                and quote["quote_end_in_context"] == quote["quote_start_in_context"] + len(quote["quote"]),
                "Evidence quote check or end offset invalid")
    for old in row["supersedes_evidence_ids"]:
        require(old != row["evidence_id"] and evidence[old]["candidate_id"] == row["candidate_id"],
                "Superseded evidence candidate mismatch")
    for iid in row["identity_evidence_ids"]:
        identity = identities[iid]
        require(identity["status"] == "verified" and row["citing_work_id"] in identity["citing_work_ids"],
                "Evidence links an unverified or wrong identity")
    for mid in row["model_trace_ids"]:
        path = artifact(root, f"raw/model_outputs/{mid}.json")
        outcome = read_json(path)
        require(outcome["mode"] in {"online", "replay"} and key(outcome["request"]) == outcome["input_sha256"],
                "Model trace fingerprint mismatch")


def validate_request(req, handoff, b, evidence):
    cid, action, args = req["candidate_id"], req["action"], req["args"]
    require(cid in handoff.candidates and action in ACTIONS and req["reason"].strip()
            and type(req["attempt"]) is int and req["attempt"] > 0
            and re.fullmatch(r"[0-9a-f]{64}", req["input_state_sha256"]),
            "Invalid request fields")
    require(req["request_id"] == "REQ_" + key([cid, action, args, req["input_state_sha256"]])[:24],
            "DecisionRequest ID is inconsistent")
    require(all(b.contexts[x]["candidate_id"] == cid for x in req["trigger_context_ids"])
            and all(evidence[x]["candidate_id"] == cid for x in req["trigger_evidence_ids"]),
            "Request triggers belong to another candidate")
    if action == "expand_context":
        require(b.contexts[args["context_id"]]["candidate_id"] == cid
                and args["scope"] in {"paragraph", "section"}, "Invalid expansion request")
    elif action == "find_alternate_version":
        require(args["candidate_id"] == cid and args["work_id"] == handoff.candidates[cid]["citing_work_id"]
                and isinstance(args["exclude_document_ids"], list)
                and all(b.docs[did]["work_id"] == args["work_id"] for did in args["exclude_document_ids"]),
                "Invalid alternate version request")
    elif action == "verify_author_identity":
        require(isinstance(args["identity_hints"], dict), "Invalid identity hints")
        actor_from_request(handoff, args, cid)
    else:
        require(args["scope"] in {"candidate", "run"} and args["reason_code"], "Invalid stop request")
