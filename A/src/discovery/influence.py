"""Rank leads using public election records, never treating selection as verification."""
from __future__ import annotations

import csv
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
import unicodedata

CATALOG = Path(__file__).with_name("honours.csv")
SOURCES = {
    "AAAI": "https://aaai.org/about-aaai/aaai-awards/the-aaai-fellows-program/elected-aaai-fellows/",
    "ACL": "https://www.aclweb.org/aclwiki/index.php?title=ACL_Fellows&oldid=14040",
    "ACM": "https://www.acm.org/binaries/content/assets/press-releases/2025/january/2024-acm-fellows-press-release_final.pdf",
    "IEEE": "https://dbgroup.cs.tsinghua.edu.cn/ligl/awards.html",
}
VERSION = "honours-v1"


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text or "").casefold() if c.isalnum())


def institution(text):
    """Remove documentary country suffixes, not campus names or distinguishing words."""
    value = re.sub(r"\s*\((?:China|USA|United States|Germany|Canada|United Kingdom)\)$", "", text, flags=re.I)
    value = re.sub(r",\s*(?:USA|United States|China|Germany|UK|Canada|Australia|Singapore)$", "", value, flags=re.I)
    key = normalized(re.sub(r"^The\s+", "", value, flags=re.I))
    # Exact institutional aliases only. Do not use a substring match, since
    # distinct campuses and the University of Washington are different entities.
    return {"washingtonuniversityinstlouis": "washingtonuniversity",
            "alibabacloud": "alibabagroup"}.get(key, key)


def matches_institution(official, observed):
    key = institution(official)
    return bool(key and len(key) >= 5 and any(key == institution(a) for a in (observed or []) if a))


@lru_cache(maxsize=1)
def roster():
    index = defaultdict(list)
    with CATALOG.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            name = row["name"]
            org = row["organization"]
            index[normalized(name)].append(dict(name=name, title=org+" Fellow", year=int(row["year"]),
                                                affiliation=row["affiliation"], url=SOURCES[org]))
    return dict(index)


def provenance():
    return dict(version=VERSION, sha256=sha256(CATALOG.read_bytes().replace(b'\r\n', b'\n')).hexdigest(), sources=SOURCES,
                entries=sum(map(len, roster().values())))


def leads(authors, as_of, index=None):
    """Full-name identity is a lead. Only retain rows elected by the year of the cutoff."""
    index = roster() if index is None else index
    hits = []
    for author in authors:
        key = normalized(author.get("name"))
        if not key:
            continue
        for record in index.get(key, ()):
            if record["year"] > as_of.year:
                continue
            agree = matches_institution(record["affiliation"], author.get("affiliations"))
            hits.append(dict(record, author_id=author.get("author_id"),
                             match="name_institution" if agree else "name_only"))
    return hits


def prioritise(target, eligible, n, spec, audit):
    """Choose distinct people first. Reserve room for high-cited, recent and related work."""
    by_id = {r["citing_work_id"]: r for r in audit}
    chosen, labels, represented = [], {}, set()
    terms = set(re.findall(r"[a-z0-9]{3,}", target.title.casefold())) - {
        "and", "the", "using", "with", "for", "from", "into", "model", "networks"}
    hints = {}
    for work in eligible:
        info = by_id[work.work_id]
        hits = leads(work.authors, spec.as_of)
        # A namesake of a target co-author should never be promoted as an independent author.
        if info["self_citation_basis"] == "name_overlap_requires_identity_review":
            hits = []
        info["author_leads"] = hits
        info["candidate_only"] = True
        words = set(re.findall(r"[a-z0-9]{3,}", work.title.casefold()))
        relevant = len(words & terms) + int(bool(set(work.topics) & set(target.topics)))
        info["title_overlap"] = relevant
        known_institution = {normalized(a["name"]) for a in work.authors if a.get("affiliations") and a.get("name")}
        hints[work.work_id] = dict(strong={normalized(h["name"]) for h in hits if h["match"] == "name_institution"},
                                   names={normalized(h["name"]) for h in hits},
                                   unresolved={normalized(h["name"]) for h in hits
                                               if not h["affiliation"] or normalized(h["name"]) not in known_institution},
                                   relevant=relevant)

    def add(work, reason):
        chosen.append(work)
        labels[work.work_id] = [reason]
        represented.update(hints[work.work_id]["names"])

    def order(work):
        return (-int(bool(work.fulltext_urls)), -hints[work.work_id]["relevant"],
                -(work.citation_count or 0), work.work_id)

    def fill(cut, reason, key, condition=None):
        for work in sorted(eligible, key=key):
            if len(chosen) >= cut:
                return
            if work.work_id not in labels and (condition is None or condition(work)):
                add(work, reason)

    # Prefer affiliation-corroborated leads. Leave ambiguous names for later verification.
    lead_limit = max(1, n // 2)
    for field, reason in (("strong", "fellow_name_and_institution"), ("unresolved", "fellow_name_lead")):
        quota = lead_limit if field == "strong" else min(lead_limit, len(chosen) + max(1, n//6))
        while len(chosen) < quota:
            candidates = [w for w in eligible if w.work_id not in labels and
                          hints[w.work_id][field] - represented and (field == "strong" or w.fulltext_urls)]
            if not candidates:
                break
            add(min(candidates, key=lambda w: (-len(hints[w.work_id][field] - represented), *order(w))), reason)

    fill(min(n, len(chosen) + n//3), "high_citation_in_retrieved_pool",
         lambda w: (-(w.citation_count or 0), w.work_id))
    fill(min(n, len(chosen) + n//6), "recent_public_candidate",
         lambda w: (-(w.year or 0), *order(w)), lambda w: bool(w.fulltext_urls))
    # Once a person has a lead, a second paper must stand on its own merits.
    fill(n, "related_public_candidate", order)
    for work in chosen:
        info = by_id[work.work_id]
        info["selected"] = True
        info["reason"] = labels[work.work_id][0]
    return chosen, labels
