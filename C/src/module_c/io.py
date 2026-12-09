"""File boundary for contract 1.0.0."""
import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

VERSION = "1.0.0"
KINDS = {"real", "synthetic_fixture", "mixed"}
B_STATUS = {
    "not_attempted": "not_attempted", "fulltext_missing": "fulltext_missing",
    "parse_failed": "parse_failed", "citation_not_found": "citation_not_found",
    "context_unresolved": "context_ambiguous", "context_ready": "body_checked",
}
USAGES = {"background", "resource_reuse", "method_adoption", "method_extension",
          "result_comparison", "other"}
SENTIMENTS = {"positive", "neutral", "negative", "mixed", "unknown"}
SUPPORT = {"supported", "insufficient", "contradictory"}
ACTIONS = {"expand_context", "find_alternate_version", "verify_author_identity", "stop"}
SEMANTIC_ACTIONS = {"expand_context", "find_alternate_version"}
RESULTS = {"succeeded", "failed", "budget_exhausted", "unsupported", "cache_miss", "stopped"}
KEY_FIELDS = ("candidate_id", "target_work_id", "citing_work_id")


class ContractError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContractError(message)


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def key(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode())


def file_hash(path):
    with path.open("rb") as stream:
        hasher = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def artifact(root, relative):
    require(isinstance(relative, str) and relative and not Path(relative).is_absolute(),
            f"Invalid package path: {relative!r}")
    path = (root / relative).resolve()
    require(path.is_relative_to(root.resolve()), f"Package path escapes the root: {relative}")
    return path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n"
                            for row in rows), encoding="utf-8")


def indexed(rows, field):
    result = {}
    for row in rows:
        value = row[field]
        require(isinstance(value, str) and value and value not in result,
                f"Missing or duplicate {field}: {value!r}")
        result[value] = row
    return result


def record(run_id, **fields):
    return {"schema_version": VERSION, "run_id": run_id, **fields}


def provenance(path, role):
    return {"path": path.name, "role": role, "sha256": file_hash(path)}


def upstream(manifest_path, manifest):
    return {"run_id": manifest["run_id"], "manifest_sha256": file_hash(manifest_path)}


def combined_kind(kinds):
    kinds = set(kinds)
    return next(iter(kinds)) if len(kinds) == 1 else "mixed"


def code_version():
    return key({file.name: file_hash(file) for file in Path(__file__).parent.iterdir()
                if file.suffix in {".py", ".txt"}})


def manifest(root, run_id, kind, status, config, inputs, parents, artifacts, errors):
    write_json(root / "manifest.json", record(
        run_id, module="C", data_kind=kind, status=status, created_at=now(),
        code_version_or_sha256=code_version(), config_sha256=file_hash(config),
        upstream_runs=parents, input_files=inputs, artifact_index=artifacts, errors=errors,
    ))


@contextmanager
def new_package(out):
    require(not out.exists() and not out.is_symlink(), f"Output already exists: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".module-c-", dir=out.parent) as temporary:
        root = Path(temporary) / "package"
        (root / "raw").mkdir(parents=True)
        (root / "verification").mkdir()
        yield root
        # A sibling lock reserves publication without creating the destination:
        # Windows cannot replace an existing directory, even when it is empty.
        lock = out.parent / ("." + out.name + ".publish.lock")
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        try:
            require(not out.exists() and not out.is_symlink(), f"Output already exists: {out}")
            root.rename(out)
        finally:
            os.close(fd)
            lock.unlink()


class Handoff:
    def __init__(self, path):
        self.path = path
        self.data = read_json(path)
        self.sha = file_hash(path)
        require(self.data["schema_version"] == VERSION, "Unsupported A schema")
        self.targets = indexed(self.data["representatives"], "work_id")
        self.works = indexed(self.data["citing_works"], "work_id")
        self.candidates = indexed(self.data["candidates"], "candidate_id")
        self.actors = {}
        for cid, item in self.candidates.items():
            require(item["target_work_id"] in self.targets and item["citing_work_id"] in self.works,
                    f"Unknown A work for {cid}")
        for wid, work in self.works.items():
            actors = []
            for position, author in enumerate(work.get("authors") or []):
                name = author.get("name")
                if not name:
                    continue
                author_id = author.get("author_id") or (
                    "unresolved_author:" + key([wid, position, name])[:24]
                )
                actors.append({**author, "author_id": author_id})
            self.actors[wid] = actors


def matches_context_span(text, context):
    start, end = context["span_start"], context["span_end"]
    return (type(start) is int and type(end) is int and 0 <= start < end <= len(text)
            and text[start:end] == context["quote"])


class ContextPackage:
    def __init__(self, root, handoff):
        self.root = root
        self.manifest_path = root / "manifest.json"
        self.manifest = read_json(self.manifest_path)
        self.kind = self.manifest["data_kind"]
        require(self.manifest["module"] == "B" and self.manifest["schema_version"] == VERSION
                and self.kind in KINDS and self.manifest["status"] in {"completed", "partial"},
                "Invalid or unusable B manifest")
        paths = self.manifest["artifact_index"]
        records = {}
        for name, field in (("documents", "document_id"), ("contexts", "context_id"),
                            ("candidate_status", "candidate_id")):
            relative = paths.get(name, paths.get(f"{name}.jsonl", f"raw/{name}.jsonl"))
            records[name] = indexed(read_rows(artifact(root, relative)), field)
        self.docs, self.contexts, self.status = (
            records["documents"], records["contexts"], records["candidate_status"]
        )
        require(self.status.keys() == handoff.candidates.keys(), "B candidate coverage differs from A")
        self.canonical = {}
        for doc in self.docs.values():
            require(doc["schema_version"] == VERSION and isinstance(doc["run_id"], str),
                    "Invalid B document record version")
            require(doc["work_id"] in handoff.works or doc["work_id"] in handoff.targets,
                    f"Unknown B document work: {doc['work_id']}")
            if doc["parse_status"] == "parsed":
                raw = artifact(root, doc["file_path"])
                require(file_hash(raw) == doc["sha256"], f"Document hash mismatch: {doc['document_id']}")
                if doc["media_type"] == "application/pdf":
                    require(type(doc["page_count"]) is int and doc["page_count"] > 0,
                            f"Invalid PDF page count: {doc['document_id']}")
                self.canonical[doc["document_id"]] = artifact(
                    root, doc["canonical_text_path"]
                ).read_bytes().decode("utf-8")
        for item in (*self.contexts.values(), *self.status.values()):
            require(item["schema_version"] == VERSION and isinstance(item["run_id"], str),
                    "Invalid B record version")
            candidate = handoff.candidates.get(item["candidate_id"])
            require(candidate and all(item[field] == candidate[field] for field in KEY_FIELDS),
                    f"B candidate linkage mismatch: {item['candidate_id']}")
        self._resolve_windows_newlines()
        for ctx in self.contexts.values():
            self._verify_context(ctx)
        for cid, row in self.status.items():
            require(row["status"] in B_STATUS
                    and all(did in self.docs and self.docs[did]["work_id"] == row["citing_work_id"]
                            for did in row["document_ids"])
                    and all(x in self.contexts and self.contexts[x]["candidate_id"] == cid
                            and self.contexts[x]["document_id"] in row["document_ids"]
                            for x in row["context_ids"]), f"Invalid B status for {cid}")
            if row["status"] == "context_ready":
                require(any(self.contexts[x]["citation_link_status"] == "verified"
                            for x in row["context_ids"]), f"No verified context for {cid}")

    def _resolve_windows_newlines(self):
        # B computes offsets before writing text. Windows may serialize LF as CRLF.
        # Choose one representation for the whole document, then verify every context.
        for ctx in self.contexts.values():
            document_id = ctx["document_id"]
            text = self.canonical.get(document_id)
            if text is None or "\r\n" not in text or matches_context_span(text, ctx):
                continue
            lf_text = text.replace("\r\n", "\n")
            if matches_context_span(lf_text, ctx):
                self.canonical[document_id] = lf_text

    def _verify_context(self, ctx):
        cid = ctx["context_id"]
        doc = self.docs.get(ctx["document_id"])
        require(doc is not None and doc["document_id"] in self.canonical
                and doc["work_id"] == ctx["citing_work_id"], f"Invalid document link for {cid}")
        text = self.canonical[ctx["document_id"]]
        require(matches_context_span(text, ctx) and ctx["text_basis"] == "parser_canonical_text",
                f"Canonical quote or span mismatch for {cid}")
        require(ctx["context_scope"] in {"sentence", "paragraph", "section"}
                and ctx["citation_link_status"] in {"verified", "ambiguous", "not_found"},
                f"Invalid scope or link status for {cid}")
        parent = ctx["parent_context_id"]
        if parent is not None:
            require(parent != cid and parent in self.contexts
                    and all(ctx[k] == self.contexts[parent][k] for k in (*KEY_FIELDS, "document_id")),
                    f"Invalid parent context for {cid}")
        if ctx["citation_link_status"] == "verified":
            ref, callout = ctx["bibliography_entry"], ctx["callout"]
            require(ref["target_match_basis"] in {"doi", "arxiv", "title_authors"}
                    and ref["entry_id"] and ref["entry_id"] == callout["bibliography_entry_id"]
                    and callout["marker"] and callout["marker"] in ctx["quote"],
                    f"Missing verified bibliography link for {cid}")
        loc = ctx["location"]
        first, last = loc["page_start"], loc["page_end"]
        if loc["kind"] == "pdf":
            require(doc["media_type"] == "application/pdf" and type(first) is int
                    and type(last) is int and 1 <= first <= last <= doc["page_count"],
                    f"Invalid PDF location for {cid}")
        else:
            require(loc["kind"] == "html" and doc["media_type"] != "application/pdf"
                    and first is None and last is None
                    and (loc.get("section") or loc.get("paragraph_id")), f"Invalid HTML location for {cid}")

    def current_contexts(self, cid):
        contexts = [self.contexts[value] for value in self.status[cid]["context_ids"]]
        # A verified expanded view covers its old span. Ambiguous children cannot erase it.
        covered = {ctx["parent_context_id"] for ctx in contexts
                   if ctx["citation_link_status"] == "verified"}
        return [ctx for ctx in contexts if ctx["context_id"] not in covered]
