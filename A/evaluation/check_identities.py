"""Reconcile bibliographic records against the seven pinned public papers. No scoring or network."""
from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import csv
import re
import unicodedata

import pymupdf
from lxml import etree
from team import HERE, ROOT, check_package, check_file, read, records, require, save, unique


def norm(text):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKC", text).lower())


def attribution(actual, catalog):
    if norm(actual) == norm(catalog):
        return "spelling_matches"
    pieces = catalog.split()
    full = actual.split()
    if (len(pieces) == len(full) and norm(pieces[-1]) == norm(full[-1]) and
            all(len(norm(x)) == 1 and norm(y).startswith(norm(x)) for x, y in zip(pieces[:-1], full[:-1]))):
        return "initials_only"
    return "conflict"


def timing(item, paper_year):
    years = [item["class_year"], item["announcement_year"]]
    if max(years) < paper_year:
        return "before_publication"
    if min(years) > paper_year:
        return "after_publication"
    return "needs_exact_date"


def header(path):
    if path.suffix == ".pdf":
        with pymupdf.open(path) as pdf:
            return norm(pdf[0].get_text()), "PDF p1"
    xml = etree.parse(str(path), etree.XMLParser(resolve_entities=False, no_network=True))
    meta = xml.xpath('//*[local-name()="article-meta"]')[0]
    names = [a.xpath('string(.//*[local-name()="given-names"])') + " " +
             a.xpath('string(.//*[local-name()="surname"])')
             for a in meta.xpath('.//*[local-name()="contrib"]')]
    affs = meta.xpath('.//*[local-name()="aff"]//text()')
    return norm(" ".join(names + affs)), "JATS article-meta"


def align(byline, authors):
    """Match names before checking order. A residual pair is only a discrepancy,
    never evidence that the catalogue identity belongs to the printed name.
    """
    require(len(byline) == len(authors), "Inconsistent byline length")
    remaining = set(range(len(authors)))
    assigned = {}
    for level in ("spelling_matches", "initials_only"):
        for i, (name, *_) in enumerate(byline):
            if i in assigned:
                continue
            choices = [k for k in remaining if attribution(name, authors[k]["name"]) == level]
            if len(choices) == 1:
                k, = choices
                collisions = [j for j, (other, *_) in enumerate(byline) if j not in assigned
                              and attribution(other, authors[k]["name"]) == level]
                if len(collisions) == 1:
                    assigned[i] = k
                    remaining.remove(k)
    require(len(remaining) <= 1, "Unresolved homonyms or multiple unmatched bylines")
    if remaining:
        missing, = set(range(len(byline))) - set(assigned)
        assigned[missing] = remaining.pop()
    return [assigned[i] for i in range(len(byline))]


def verify_byline(work, entry, by_id, text, doc, location):
    """The affiliation links are assisted transcriptions, checked against pinned header text.
    Machine verification and auxiliary evidence stay in separate columns.
    """
    people = []
    pos = 0
    order = align(entry["byline"], work["authors"])
    for n, byline in enumerate(entry["byline"], 1):
        index = order[n-1]
        author = work["authors"][index]
        name, *indices = byline
        listed = [entry["institutions"][k-1] for k in indices]
        start = text.find(norm(name), pos)
        require(start != -1 and listed and all(norm(org) in text for org in listed), "Check byline: " + name)
        pos = start + len(norm(name))
        key = (work["work_id"], author["author_id"])
        p = by_id[key]
        require(p["name"] == author["name"] and p["document"] == doc["document_id"], "Different author/document")
        match = attribution(name, author["name"])
        people.append(dict(work=work["work_id"], year=work["year"], order=n, byline=name,
                           organization=" / ".join(listed), position=location, document=doc["sha256"],
                           catalogue=author["name"], catalogue_id=key[1], catalogue_order=index+1, match=match,
                           has_catalogue_affiliation=bool(p["affiliations"]), automatic=p["status"],
                           automatic_timing=p["timing"], automatic_title=(p["evidence"] or {}).get("title", "")))
    supplementary = []
    for item in entry.get("credentials", []):
        author, = [p for p in people if p["byline"] == item["author"]]
        require(author["match"] == "spelling_matches" and author["catalogue_id"] == item["id"],
                "No credential transfer across ambiguous names")
        supplementary.append(dict(item, work=work["work_id"], paper_year=work["year"],
                                  timing=timing(item, work["year"]), verification="assisted",
                                  auto_also=author["automatic"] == "verified" and author["automatic_title"] == item["title"]))
    return people, supplementary


def audit(bundle):
    check_package(bundle)
    registry = read(HERE / "bylines.json")
    folder = bundle / "b"
    works = {x["work_id"]: x for x in read(folder / "assets/a_handoff.json")["citing_works"]}
    docs = {x["document_id"]: x for x in records(folder, "documents")}
    contexts = {x["context_id"]: x for x in records(folder, "contexts")}
    results = [x for x in read(bundle / "verified/evidence_review_final.json") if x["impact"] == "confirmed"]
    by_id = unique(((p["work"], p["id"]), p) for p in read(bundle / "verified/people.json") if p["work"] in registry)
    require(len(results) == len(registry) == 7 and {r["citing_work_id"] for r in results} == set(registry),
            "Expected seven original public claims")
    authors, honors, links = [], [], []
    for r in results:
        wid = r["citing_work_id"]
        cid, = r["context_ids"]
        ctx = contexts[cid]
        doc = docs[ctx["document_id"]]
        require(wid == ctx["citing_work_id"] == doc["work_id"] and r["target_work_id"] == ctx["target_work_id"]
                and r["document_ids"] == [doc["document_id"]], "Mismatched paper")
        path = folder / doc["file_path"]
        check_file(path, doc["sha256"])
        text, loc = header(path)
        ps, hs = verify_byline(works[wid], registry[wid], by_id, text, doc, loc)
        authors.extend(ps)
        honors.extend(hs)
        for s in r["source_quotes"]:
            a, b = s["quote_start_in_context"], s["quote_end_in_context"]
            require(s["context_id"] == cid and 0 <= a < b <= len(ctx["quote"]) and ctx["quote"][a:b] == s["quote"],
                    "Evidence not an exact substring")
        require(r["source_quotes"], "No quote")
        links.append(dict(context=cid, work=wid, page=ctx["location"]["page_start"],
                          section=ctx["location"]["section"], authors=len(ps), anchored=True))
    require(len(authors) == len(by_id) == 58, "Incomplete author coverage")
    summary = dict(papers=len(links), bylines=len(authors), spelling=Counter(a["match"] for a in authors),
                   order_changes=sum(a["order"] != a["catalogue_order"] for a in authors),
                   catalogue_affiliation=sum(p["has_catalogue_affiliation"] for p in authors),
                   header_affiliation=sum(bool(p["organization"]) for p in authors),
                   automatic=sum(a["automatic"] == "verified" for a in authors),
                   assisted_titles=len(honors), assisted_people=len({r["id"] for r in honors}),
                   assisted_before=len({r["id"] for r in honors if r["timing"] == "before_publication"}),
                   assisted_after=len({r["id"] for r in honors if r["timing"] == "after_publication"}))
    return dict(summary=summary, authors=authors, credentials=honors, evidence=links)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("bundle", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT.resolve()), "Use a new directory outside Git")
    result = audit(args.bundle)
    args.out.mkdir(parents=True, exist_ok=False)
    save(args.out / "audit.json", result)
    for k in ("authors", "credentials", "evidence"):
        with (args.out / (k + ".csv")).open("x", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(result[k][0]))
            w.writeheader()
            w.writerows(result[k])
    print(result["summary"])


if __name__ == "__main__":
    main()
