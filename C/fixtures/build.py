"""Build deterministic small B contract packages with accessible source documents."""
import json
from html import escape
from pathlib import Path

from module_c.io import digest, file_hash, key, provenance, record, write_json, write_rows

AT = "2026-12-08T00:00:00+00:00"
ACL_URL = "https://www.aclweb.org/aclwiki/ACL_Fellows"
EXAMPLES = {
    "adopt": ("We adopt the compression method [1] in our pipeline.", "[1]", "verified"),
    "praise": ("The cited method [1] is particularly efficient on small corpora.", "[1]", "verified"),
    "resource": ("We reuse the annotated dataset [1] in our experiments.", "[1]", "verified"),
    "background": ("Prior work [1] discusses long document retrieval.", "[1]", "verified"),
    "baseline": ("We compare the parser with the cited method [1] as a baseline.", "[1]", "verified"),
    "extension": ("We extend the compression method [1] by adding an encoder.", "[1]", "verified"),
    "mixed": ("The cited method [1] is effective on short text but fails to generalize to long text.", "[1]", "verified"),
    "negative": ("The cited method [1] fails to generalize to long text.", "[1]", "verified"),
    "missing": (None, None, None),
    "untried": (None, None, None),
    "expand": ("Following [1], we construct our pipeline.", "[1]", "verified"),
    "group": ("The cited method [1, 2] is efficient.", "[1, 2]", "verified"),
    "ambiguous": ("The cited method [1] is efficient.", "[1]", "ambiguous"),
}
EXPANDED = "Following [1], we construct our pipeline. We adopt the original compression method [1] in our pipeline."


def candidate(cid, target, work):
    return {"candidate_id": cid, "target_work_id": target, "citing_work_id": work}


def b_package(root, handoff_path, docs, contexts, statuses, run_id, data_kind):
    artifacts = {}
    for name, rows in (("documents", docs), ("contexts", contexts), ("candidate_status", statuses),
                       ("acquisition_attempts", []), ("trace", [])):
        relative = f"raw/{name}.jsonl"
        write_rows(root / relative, rows)
        artifacts[name] = relative
    write_json(root / "raw/coverage.json", {"candidate_count": len(statuses)})
    artifacts["coverage"] = "raw/coverage.json"
    (root / "verification").mkdir(exist_ok=True)
    write_json(root / "manifest.json", record(
        run_id, module="B", created_at=AT, data_kind=data_kind, status="completed",
        code_version_or_sha256=file_hash(Path(__file__)), config_sha256=key({}),
        upstream_runs={"A": {"run_id": json.loads(handoff_path.read_text())["run_id"],
                             "handoff_sha256": file_hash(handoff_path)}},
        input_files=[provenance(handoff_path, "a_handoff")], artifact_index=artifacts, errors=[],
    ))


def document(root, run_id, work, content, text, url, *, pages=None, retrieved=AT,
             parser="fixture_html", parser_version="1", version_label=None):
    sha = digest(content)
    did = "DOC_" + sha[:24]
    suffix = ".html" if pages is None else ".pdf"
    raw, canonical = f"assets/{did}{suffix}", f"assets/{did}.txt"
    (root / "assets").mkdir(parents=True, exist_ok=True)
    (root / raw).write_bytes(content)
    (root / canonical).write_bytes(text.encode("utf-8"))
    return record(
        run_id, document_id=did, work_id=work, source_url=url, final_url=url,
        retrieved_at=retrieved, sha256=sha, media_type="text/html" if pages is None else "application/pdf",
        version_label=version_label, file_path=raw, page_count=pages, parse_status="parsed",
        parser={"name": parser, "version": parser_version, "config_sha256": key({})},
        canonical_text_path=canonical, structured_path=None,
        provenance=[{"source": parser, "url": url, "retrieved_at": retrieved, "sha256": sha,
                     "retrieval_mode": "supplied_file" if pages else "fixture"}],
    )


def context(run_id, edge, document_id, text, quote, marker, *, scope="sentence", parent=None,
            link="verified", page=None, entry="Fictional target work", basis="title_authors",
            section=None, warnings=()):
    start = text.index(quote)
    cid = "CTX_" + key([document_id, edge["target_work_id"], start, start + len(quote), scope])[:24]
    return record(
        run_id, **edge, context_id=cid, document_id=document_id, parent_context_id=parent,
        context_scope=scope, citation_link_status=link,
        bibliography_entry={"entry_id": "ref-1", "raw_text": entry, "target_match_basis": basis},
        callout={"marker": marker, "bibliography_entry_id": "ref-1" if link == "verified" else None},
        quote=quote, span_start=start, span_end=start + len(quote), text_basis="parser_canonical_text",
        location={"kind": "html" if page is None else "pdf", "page_start": page, "page_end": page,
                  "paragraph_id": "p1" if page is None else None, "section": section, "bbox": None},
        extraction_warnings=list(warnings),
    )


def create(root):
    root.mkdir(parents=True, exist_ok=True)
    a = root / "a.json"
    edges, works = [], []
    for cid in EXAMPLES:
        work = "work:" + cid
        edges.append(candidate(cid, "target:1", work))
        author = {"name": "Lin Example", "affiliations": ["Example Institute"]} if cid == "adopt" else {
            "name": "Lin Example"} if cid == "resource" else None
        works.append({"work_id": work, "title": cid, "authors": [author] if author else []})
    write_json(a, record("a_fixture", data_kind="synthetic_fixture", candidates=edges,
                         citing_works=works, representatives=[{"work_id": "target:1", "title": "Fictional compression method"}]))
    for expanded in (False, True):
        b = root / ("b1" if expanded else "b0")
        run_id = "b1" if expanded else "b0"
        docs, contexts, statuses = [], [], []
        for cid, edge in zip(EXAMPLES, edges):
            quote, marker, link = EXAMPLES[cid]
            if quote:
                text = cid + "\n" + (EXPANDED if cid == "expand" else quote)
                doc = document(b, run_id, edge["citing_work_id"], f"<pre>{escape(text)}</pre>".encode(),
                               text, "https://example.invalid/" + cid)
                docs.append(doc)
                did = doc["document_id"]
                ctx = context(run_id, edge, did, text, quote, marker, link=link)
                contexts.append(ctx)
                active = [ctx["context_id"]]
                if expanded and cid == "expand":
                    new = context(run_id, edge, did, text, EXPANDED, marker, scope="paragraph", parent=ctx["context_id"])
                    contexts.append(new)
                    active.append(new["context_id"])
                statuses.append(record(run_id, **edge, document_ids=[did], context_ids=active,
                                       status="context_ready" if link == "verified" else "context_unresolved",
                                       reason_code="fixture", attempt_ids=[]))
            else:
                statuses.append(record(run_id, **edge, document_ids=[], context_ids=[], attempt_ids=[],
                                       status="fulltext_missing" if cid == "missing" else "not_attempted",
                                       reason_code="fixture"))
        b_package(b, a, docs, contexts, statuses, run_id, "synthetic_fixture")
    html = b"<h2>2024 Fellows</h2><ul><li>Lin Example<ul><li>Example Institute</li></ul></li></ul>"
    (root / "identity.html").write_bytes(html)
    write_json(root / "config.json", {
        "model": {"backend": "rules"}, "actions": {"max_identity_per_candidate": 2},
        "identity": {"directory_url": ACL_URL, "snapshot_path": "identity.html",
                     "snapshot_sha256": digest(html), "snapshot_retrieved_at": AT,
                     "snapshot_data_kind": "synthetic_fixture"},
    })


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    create(parser.parse_args().out)
