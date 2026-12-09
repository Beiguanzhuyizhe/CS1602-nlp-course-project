"""Independent, source-grounded identity lookup for citing authors."""
import re
import unicodedata
from datetime import date
from html.parser import HTMLParser
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .io import (VERSION, KINDS, digest, key, manifest, now, provenance, read_json,
                 record, require, write_json, write_rows)


ACL_HOSTS = {"aclweb.org", "www.aclweb.org"}
TITLE = "ACL Fellow"


def normalized(value):
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))


class DirectoryParser(HTMLParser):
    """Keep one heading and one person's entry together in the source excerpt."""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.year = None
        self.entries = []

    def handle_starttag(self, tag, attrs):
        if tag in {"li", "h2", "h3", "dt", "dd", "p", "tr"}:
            self.stack.append((tag, []))
        if tag == "a" and self.stack:
            href = dict(attrs).get("href", "")
            if "orcid.org/" in href:
                self.handle_data(" " + href + " ")

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            return
        _, parts = self.stack.pop()
        text = " ".join(" ".join(parts).split())
        if tag in {"h2", "h3"}:
            found = re.search(r"\b((?:19|20)\d{2})\s+(?:ACL\s+)?Fellows\b", text, re.I)
            self.year = int(found[1]) if found else None
        if tag in {"li", "dt", "dd", "p", "tr"} and self.year is not None and text:
            self.entries.append((self.year, text))

    def handle_data(self, data):
        for _, parts in self.stack:
            parts.append(data)


def actor_from_request(handoff, args, candidate_id):
    work_ids = args["citing_work_ids"]
    require(isinstance(work_ids, list) and work_ids and len(work_ids) == len(set(work_ids))
            and handoff.candidates[candidate_id]["citing_work_id"] in work_ids,
            "Identity request must include the citing work")
    actors = []
    for work_id in work_ids:
        matches = [author for author in handoff.actors[work_id]
                   if author["author_id"] == args["citing_author_id"] and author["name"] == args["name"]]
        require(len(matches) == 1, "Author is missing or ambiguous on the A author list")
        actors.extend(matches)
    return actors


def match_directory(html, actors):
    parser = DirectoryParser()
    parser.feed(html)
    name = normalized(actors[0]["name"])
    matches = {(year, line) for year, line in parser.entries if re.match(
        r"^" + re.escape(name) + r"(?: |$)", normalized(line))}
    affiliations = {normalized(hint) for actor in actors
                    for hint in (actor.get("affiliations") or [])
                    if isinstance(hint, str) and len(normalized(hint)) >= 8}
    orcids = set()
    for actor in actors:
        for name_key, values in (actor.get("external_ids") or {}).items():
            if name_key.lower() == "orcid":
                values = values if isinstance(values, list) else [values]
                orcids.update(re.findall(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]", str(values), re.I))
    corroborated = {}
    for year, line in matches:
        # Keep the lookup grounded in upstream clues, even when the request supplies hints.
        aligned_orcids = sorted(value for value in orcids if value.casefold() in line.casefold())
        aligned_affiliations = sorted(value for value in affiliations
                                      if f" {value} " in " " + normalized(line) + " ")
        if aligned_orcids or aligned_affiliations:
            corroborated[year, line] = [f"ORCID:{x}" for x in aligned_orcids] + [
                f"author_list_affiliation:{x}" for x in aligned_affiliations]
    # Nested list items can yield both a short and a longer version of the same entry.
    distinct = [entry for entry in matches
                if not any(entry[0] == other[0] and entry[1] != other[1] and
                           other[1].startswith(entry[1] + " ") for other in matches)]
    if len(distinct) == 1 and distinct[0] in corroborated:
        year, quote = distinct[0]
        return "verified", year, ["exact_full_name", *corroborated[distinct[0]]], quote
    if distinct:
        return "ambiguous", None, ["exact_full_name"], sorted(distinct)[0][1]
    return "not_found", None, [], None


def directory_snapshot(settings, config_path, offline):
    url = settings.get("directory_url", "https://www.aclweb.org/aclwiki/ACL_Fellows")
    require(urlsplit(url).scheme == "https" and urlsplit(url).hostname in ACL_HOSTS
            and urlsplit(url).path.rstrip("/") == "/aclwiki/ACL_Fellows",
            "Identity directory URL is outside the registered ACL source")
    cached = settings.get("snapshot_path")
    if cached:
        raw = (config_path.parent / cached).read_bytes()
        require(digest(raw) == settings["snapshot_sha256"], "Identity snapshot hash mismatch")
        date.fromisoformat(settings["snapshot_retrieved_at"][:10])
        return raw, url, settings["snapshot_retrieved_at"], settings.get("snapshot_data_kind", "real")
    if offline:
        raise FileNotFoundError
    req = Request(url, headers={"User-Agent": "CS1602 citation evidence coursework"})
    with urlopen(req, timeout=settings.get("directory_timeout_seconds", 12)) as response:
        final = response.geturl()
        require(urlsplit(final).scheme == "https" and urlsplit(final).hostname in ACL_HOSTS,
                "ACL directory redirected outside the registered domain")
        raw = response.read(4_000_001)
    require(0 < len(raw) <= 4_000_000, "Invalid identity directory response size")
    return raw, final, now(), "real"


def run_identity(root, handoff, request_path, config_path, config, offline, run_id):
    req = read_json(request_path)
    require(req["schema_version"] == VERSION and req["action"] == "verify_author_identity",
            "C tool supports verify_author_identity")
    args = req["args"]
    actors = actor_from_request(handoff, args, req["candidate_id"])
    start = now()
    errors = []
    sources = []
    basis = []
    title_year = None
    identity_status = "not_found"
    result_status = "succeeded"
    settings = config.get("identity", {})
    kind = settings.get("snapshot_data_kind", "real") if settings.get("snapshot_path") else "real"
    require(kind in KINDS, "Invalid identity snapshot data_kind")
    try:
        raw, url, retrieved, kind = directory_snapshot(settings, config_path, offline)
        identity_status, title_year, basis, quote = match_directory(raw.decode("utf-8"), actors)
        relative = f"raw/identity_sources/{digest(raw)}.html"
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        # Archive the consulted directory even when there is no matching entry.
        sources = [{"url": url, "retrieved_at": retrieved, "snapshot_path": relative,
                    "sha256": digest(raw), "quote": quote or ""}]
    except FileNotFoundError:
        result_status = "cache_miss" if offline else "failed"
        errors.append({"code": result_status})
    except (URLError, TimeoutError, UnicodeError):
        result_status = "failed"
        errors.append({"code": "identity_source_unavailable"})
    limitation = {
        "verified": "以名录入选年份记录头衔。共同署名只支持团队参与，不支持个人表态。",
        "ambiguous": "有同名或近似条目，但可能存在同名者，或缺少可独立比对的机构/ORCID。",
        "not_found": "本次名录范围内未确认身份，未覆盖其他头衔及所有公开来源。",
    }[identity_status]
    if errors:
        limitation = "目录快照缺失或无法读取，身份仍待核验。"
    facts = dict(citing_author_id=args["citing_author_id"], name=args["name"],
                 citing_work_ids=args["citing_work_ids"], status=identity_status,
                 title_name=TITLE if identity_status == "verified" else None,
                 title_start_year=title_year, as_of=(sources[0]["retrieved_at"] if sources else start)[:10],
                 identity_match_basis=basis, sources=sources, limitations=limitation)
    result_ids = ["IDENTITY_" + key(facts)[:24]] if result_status == "succeeded" else []
    identity = [record(run_id, identity_evidence_id=result_ids[0], **facts)] if result_ids else []
    write_rows(root / "raw/identity_evidence.jsonl", identity)
    write_rows(root / "raw/trace.jsonl", [record(run_id, event="identity_lookup", request_id=req["request_id"],
                                               status=result_status, identity_status=identity_status)])
    write_json(root / "tool_result.json", record(
        run_id, request_id=req["request_id"], action=req["action"], producer_module="C",
        status=result_status, output_package_path="." if result_ids else None,
        result_refs={"document_ids": [], "context_ids": [], "identity_evidence_ids": result_ids},
        error_code=errors[0]["code"] if errors else None,
        message=limitation, started_at=start, finished_at=now(),
    ))
    manifest(root, run_id, kind, "partial" if errors else "completed", config_path,
             [provenance(handoff.path, "a_handoff"), provenance(request_path, "request")],
             {"A": {"run_id": handoff.data["run_id"], "handoff_sha256": handoff.sha}},
             {"identity_evidence": "raw/identity_evidence.jsonl", "trace": "raw/trace.jsonl",
              "tool_result": "tool_result.json"}, errors)
    return 2 if errors else 0
