from __future__ import annotations
import hashlib, re, unicodedata
from .models import WorkRecord

def norm(text):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC", text or "").casefold())

def doi_norm(value):
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", (value or "").strip(), flags=re.I).lower()

def arxiv_norm(value):
    v = re.sub(r"^https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/", "", value or "", flags=re.I)
    return re.sub(r"v\d+$", "", re.sub(r"\.pdf$", "", v)).lower()

def work_id(ids, source, source_id):
    if ids.get("doi"):
        return "doi:" + doi_norm(ids["doi"])
    if ids.get("arxiv"):
        return "arxiv:" + arxiv_norm(ids["arxiv"])
    return source + ":" + source_id

def topics(title, patterns):
    text = (title or "").casefold()
    return [k for k, words in patterns.items() if any(w.casefold() in text for w in words)]

def normalize_work(raw, source, provenance, run_id, homepage_text="", patterns=None):
    if source == "s2":
        ext = raw.get("externalIds") or {}
        ids = {k: v for k, v in {"doi": doi_norm(ext.get("DOI")), "arxiv": arxiv_norm(ext.get("ArXiv")),
                                  "s2": raw["paperId"]}.items() if v}
        authors = [{"author_id": "s2:" + str(a["authorId"]) if a.get("authorId") else None,
                    "name": a.get("name", ""), "external_ids": {}} for a in raw.get("authors", [])]
        pdf = (raw.get("openAccessPdf") or {}).get("url")
        urls = [pdf] if pdf else []
        source_id = raw["paperId"]
        title, year, count = raw.get("title", ""), raw.get("year"), raw.get("citationCount")
        dt, url = raw.get("publicationDate"), raw.get("url")
    else:
        source_id = raw["id"].split("/")[-1]
        ext = raw.get("ids") or {}
        ids = {k: v for k, v in {"doi": doi_norm(raw.get("doi")), "openalex": source_id,
                                  "pmid": ext.get("pmid")}.items() if v}
        authors = [{"author_id": a["author"].get("id"), "name": a["author"].get("display_name", ""),
                    "external_ids": {"orcid": a["author"].get("orcid")}} for a in raw.get("authorships", [])]
        urls = [x["pdf_url"] for x in raw.get("locations", []) if x.get("pdf_url")]
        for x in raw.get("locations", []):
            landing = x.get("landing_page_url") or ""
            match = re.search(r"arxiv\.org/(?:abs|pdf)/([^?#]+)", landing)
            if match:
                ids["arxiv"] = arxiv_norm(match.group(1))
        title, year, count = raw.get("display_name", ""), raw.get("publication_year"), raw.get("cited_by_count")
        dt, url = raw.get("publication_date"), raw["id"]
    if ids.get("arxiv"):
        urls.append("https://arxiv.org/pdf/" + ids["arxiv"])
    urls = sorted(set(urls))
    listed = bool(norm(title) and norm(title) in norm(homepage_text))
    return WorkRecord(run_id=run_id, work_id=work_id(ids, source, source_id), title=title,
                      year=year, publication_date=dt, external_ids=ids, authors=authors,
                      citation_count=count, source=source, source_id=source_id, url=url,
                      fulltext_urls=urls, versions=[{"url": u, "status": "not_fetched"} for u in urls],
                      topics=topics(title, patterns or {}), homepage_listed=listed,
                      authorship_status="homepage_corroborated" if listed else "provider_asserted",
                      provenance=[provenance])

def deduplicate(works):
    """Merge only shared strong identifiers. Conflicting IDs remain separate and auditable."""
    groups = []
    conflicts = []
    for w in works:
        match = None
        for g in groups:
            same = any(g.external_ids.get(k) == v for k, v in w.external_ids.items() if k in {"doi", "arxiv", "s2", "openalex"})
            conflict = any(g.external_ids.get(k) and g.external_ids[k] != v
                           for k, v in w.external_ids.items() if k in {"doi", "arxiv"})
            if same and conflict:
                conflicts.append({"left": g.work_id, "right": w.work_id, "reason": "strong_id_conflict"})
            elif same:
                match = g
                break
        if match is None:
            groups.append(w.model_copy(deep=True))
        else:
            match.external_ids.update(w.external_ids)
            match.work_id = work_id(match.external_ids, match.source, match.source_id)
            match.fulltext_urls = sorted(set(match.fulltext_urls + w.fulltext_urls))
            match.versions = [{"url": u, "status": "not_fetched"} for u in match.fulltext_urls]
            match.provenance += [p for p in w.provenance if p not in match.provenance]
            counts = [c for c in [match.citation_count, w.citation_count] if c is not None]
            match.citation_count = max(counts) if counts else None  # never sum versions
    # Resolve transitive bridges (DOI-only A, arXiv-only B, then C carrying both).
    # Re-enter normalization only when a safe pair can be collapsed; group count decreases.
    for i, a in enumerate(groups):
        for b in groups[i+1:]:
            shared = any(a.external_ids.get(k) == v for k, v in b.external_ids.items()
                         if k in {"doi", "arxiv", "s2", "openalex"})
            conflict = any(a.external_ids.get(k) and a.external_ids[k] != v
                           for k, v in b.external_ids.items() if k in {"doi", "arxiv"})
            if shared and not conflict:
                merged, extra = deduplicate(groups)
                return merged, conflicts + extra
    # Same title without an ID is a review candidate, not an automatic merge.
    for i, a in enumerate(groups):
        for b in groups[i+1:]:
            if norm(a.title) == norm(b.title):
                conflicts.append({"left": a.work_id, "right": b.work_id, "reason": "same_title_manual_review"})
    return groups, conflicts

def chronology(target, citing, as_of):
    if citing.publication_date and citing.publication_date > str(as_of):
        return "after_cutoff"
    if citing.year and citing.year > as_of.year:
        return "after_cutoff"
    if not target.year or not citing.year:
        return "unknown"
    if target.publication_date and citing.publication_date:
        return "later" if citing.publication_date > target.publication_date else "not_later"
    if citing.year > target.year:
        return "later"
    if citing.year < target.year:
        return "not_later"
    return "same_year_unresolved"

def self_citation(target, citing):
    a = {x["author_id"] for x in target.authors if x.get("author_id")}
    b = {x["author_id"] for x in citing.authors if x.get("author_id")}
    if a & b:
        return True, "shared_provider_author_id"
    # Name agreement alone raises uncertainty, never auto-excludes namesakes.
    an = {norm(x["name"]) for x in target.authors if x.get("name")}
    bn = {norm(x["name"]) for x in citing.authors if x.get("name")}
    if an & bn:
        return None, "name_overlap_requires_identity_review"
    if not a or not b or any(not x.get("author_id") for x in target.authors + citing.authors):
        return None, "incomplete_author_ids"
    return False, "no_overlap_in_available_provider_author_ids"

def stable_id(prefix, *parts):
    return prefix + hashlib.sha256("|".join(parts).encode()).hexdigest()[:20]
