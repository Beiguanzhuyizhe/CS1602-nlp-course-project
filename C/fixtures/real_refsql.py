"""Reproduce a C-only real smoke test using the official ReFSQL PDF.

This is a single, visually cross-checked reference/position, supplied in a B-format
probe. It is independent of the future B module and does not run B's tools.
"""
import argparse
from pathlib import Path

import pdfplumber

from build import b_package, context, document
from module_c.__main__ import main
from module_c.io import Handoff, file_hash, now, read_rows, record, require, write_rows

URL = "https://aclanthology.org/2023.findings-emnlp.48.pdf"
CANDIDATE = "C17cbe56e4ca942bb99da"
MARKER = "(Qi et al., 2022)"
ARXIV = "2205.06983"


def stage(out, a, pdf, run_id, expanded, retrieved):
    edge = a.candidates[CANDIDATE]
    require(ARXIV in edge["target_work_id"], "This is not the pinned run's RASAT citation")
    with pdfplumber.open(pdf) as reader:
        pages = [page.extract_text(x_tolerance=1) for page in reader.pages]
        source = reader.pages[8]
        reference_text = source.crop((source.width / 2, 0, source.width, source.height)).extract_text(x_tolerance=2)
        ref_lines = reference_text.splitlines()
        index = next(i for i, line in enumerate(ref_lines) if line.startswith("Jiexing Qi,"))
        stop = next(i for i in range(index, len(ref_lines)) if ARXIV in ref_lines[i])
        entry = "\n".join(ref_lines[index:stop + 1])
    canonical = "\n\f\n".join(pages)
    page_text = pages[5]
    lines = page_text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("Table 1:"))
    end = next(i for i, line in enumerate(lines) if line.startswith("the questions."))
    row = next(line for line in lines[start:end] if line.startswith("RASAT + PICARD " + MARKER))
    full_table = "\n".join(lines[start:end]).rstrip()
    doc = document(out, run_id, edge["citing_work_id"], pdf.read_bytes(), canonical, URL,
                   pages=len(pages), parser="pdfplumber", parser_version=pdfplumber.__version__,
                   version_label="ACL Findings EMNLP 2023 PDF", retrieved=retrieved)
    details = {key: edge[key] for key in ("candidate_id", "target_work_id", "citing_work_id")}
    common = dict(page=6, entry=entry, basis="arxiv", section="Table 1",
                  warnings=["表格内数值由解析器读取。正文存在双栏，测试仅评价表格明确展示的比较用途。"])
    ctx = context(run_id, details, doc["document_id"], canonical, row, MARKER, **common)
    contexts = [ctx]
    if expanded:
        contexts.append(context(run_id, details, doc["document_id"], canonical, full_table, MARKER,
                                scope="paragraph", parent=ctx["context_id"], **common))
    statuses = []
    for candidate in a.candidates.values():
        current = candidate["candidate_id"] == CANDIDATE
        statuses.append(record(
            run_id, **{key: candidate[key] for key in details},
            status="context_ready" if current else "not_attempted",
            reason_code="table_callout_and_arxiv_reference" if current else "probe_scope_one_candidate",
            document_ids=[doc["document_id"]] if current else [],
            context_ids=[row["context_id"] for row in contexts] if current else [], attempt_ids=[],
        ))
    b_package(out, a.path, [doc], contexts, statuses, run_id, "real")
    return contexts


def run(args):
    a = Handoff(args.a_handoff)
    root = args.out
    root.mkdir(parents=True)
    base = ["--a-handoff", str(a.path), "--config", str(args.config), "--offline"]
    retrieved = now()
    stage(root / "b0", a, args.pdf, "b_probe_refsql_0", False, retrieved)
    result = main(["run", *base, "--b-package", str(root / "b0"), "--out", str(root / "c0")])
    require(result == 0, "Initial C run failed")
    requests = read_rows(root / "c0/raw/decision_requests.jsonl")
    require(len(requests) == 1 and requests[0]["action"] == "expand_context", "Expected one expansion")
    expanded = stage(root / "b1", a, args.pdf, "b_probe_refsql_1", True, retrieved)[1]
    req = requests[0]
    require(req["args"]["scope"] == expanded["context_scope"]
            and req["args"]["context_id"] == expanded["parent_context_id"],
            "Expanded real material does not answer the request")
    write_rows(root / "tool_results.jsonl", [record(
        "b_probe_refsql_1", request_id=req["request_id"], action="expand_context", producer_module="B",
        status="succeeded", output_package_path="b1",
        result_refs={"document_ids": [], "context_ids": [expanded["context_id"]], "identity_evidence_ids": []},
        error_code=None, message="C smoke probe supplied the pre-existing whole table from the real PDF.",
        started_at=retrieved, finished_at=now(),
    )])
    result = main(["resume", *base, "--b-package", str(root / "b1"),
                   "--previous-package", str(root / "c0"), "--tool-results", str(root / "tool_results.jsonl"),
                   "--out", str(root / "c1")])
    require(result == 0, "Expanded C run failed")
    final = next(row for row in read_rows(root / "c1/raw/candidate_assessments.jsonl")
                 if row["candidate_id"] == CANDIDATE)
    evidence = {row["evidence_id"]: row for row in read_rows(root / "c1/raw/evidence.jsonl")}
    require(final["verification_status"] == "body_checked" and final["decision_status"] == "final"
            and len(final["active_evidence_ids"]) == 1, "Expected one final body-checked real candidate")
    current = evidence[final["active_evidence_ids"][0]]
    require(current["usage_labels"] == ["result_comparison"] and current["sentiment"] == "neutral"
            and current["support_status"] == "supported" and len(current["supersedes_evidence_ids"]) == 1,
            "Expected an auditable neutral comparison and an earlier insufficient record")
    print(f"Real probe: {CANDIDATE} {req['request_id']} -> {current['evidence_id']} (PDF {file_hash(args.pdf)})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--a-handoff", type=Path, required=True)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
