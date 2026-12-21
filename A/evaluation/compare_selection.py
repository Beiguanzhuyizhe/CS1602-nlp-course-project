"""Re-select both cohorts from one public discovery pool and recheck their actual bylines."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / name / "src") for name in "ABC"]
from discovery.honor_check import check_catalog, date_bylines, merge_checks, person_key
from discovery.influence import leads, provenance
from discovery.models import Spec, WorkRecord
from discovery.selection import candidates
from module_b.core import records, read
from module_c.scholar import byline, first_page


def scan(base, target):
    suffix = sha256(target.encode()).hexdigest()[:20]
    return [WorkRecord.model_validate(w) for w in records(base / "discovery", "scanned_" + suffix)]


def rank_pool(reference, new):
    handoff = read(new / "discovery/raw/handoff.json")
    spec = Spec.model_validate(read(new / "discovery/input.json"))
    strategies = {"stratified": reference, "influence": new}
    cohorts = {strategy: set() for strategy in strategies}
    eligible, work_map = set(), {}
    scanned = []
    for item in handoff["representatives"]:
        target = WorkRecord.model_validate(item)
        tid = target.work_id
        current = scan(new, tid)
        unique = {(w.work_id, w.source_id) for w in current}
        if len(unique) != len(current) or unique != {(w.work_id, w.source_id) for w in scan(reference, tid)}:
            raise ValueError("Different scanned paper pools")
        scanned.extend((tid, wid, key) for wid, key in unique)
        work_map.update({w.work_id: w.model_dump(mode="json") for w in current})
        for strategy in strategies:
            chosen, _, audit, _ = candidates(target, current, spec.model_copy(update={"candidate_strategy":strategy}))
            eligible.update((tid, x["citing_work_id"]) for x in audit if x["eligible"])
            cohorts[strategy].update((tid, w.work_id) for w in chosen)
    for strategy, base in strategies.items():
        actual = read(base / "discovery/raw/handoff.json")["candidates"]
        if cohorts[strategy] != {(c["target_work_id"], c["citing_work_id"]) for c in actual}:
            raise ValueError("Cannot reproduce the selected edges: " + strategy)
    return cohorts, work_map, spec.as_of, dict(scanned=len(scanned), eligible=len(eligible),
        shared=len(set.intersection(*cohorts.values())),
        pool_sha256=sha256(json.dumps(sorted(scanned), separators=(",",":")).encode()).hexdigest())


def proof(base, works, as_of):
    package = base / "page_verified"
    pointer=base/"b_final_verified_path.json"
    if pointer.exists():
        name=Path(read(pointer)["path"]).name
        if name.startswith("page_verified-") and name[14:].isdigit():
            package=base/name
    active = {entry["context_ids"][0] for entry in read(base / "resume_active.json")}
    valid = {(c["target_work_id"], c["citing_work_id"]) for c in records(package, "contexts")
             if c["context_id"] in active and c.get("citation_link_status") == "verified" and not c.get("link_diagnostics")}
    supported = {w for _, w in valid}
    people, parsed = [], set()
    for d in records(package, "documents"):
        if any(p.get("service") == "licensed" for p in d.get("provenance", [])):
            raise ValueError("Public sources only")
        if d["parse_status"] != "parsed":
            continue
        key = d["work_id"]
        parsed.add(key)
        if key not in supported:
            continue
        text = first_page(d, package)
        if sha256((package / d["file_path"]).read_bytes()).hexdigest() != d["sha256"]:
            raise ValueError("Document changed")
        work = works[key]
        direct = [dict(id=a.get("author_id"), name=a["name"], work=key, paper_year=work.get("year"),
                       affiliations=a.get("affiliations", []), evidence=e, status="verified", timing="unknown")
                  for a in work["authors"] if (e := byline(a["name"], text))]
        matches = merge_checks(date_bylines(direct, as_of.isoformat()), check_catalog(work,d,text,as_of))
        people.extend(p for p in matches if p["status"] == "verified")
    return parsed, valid, people


def measure(edges, works, as_of, parsed, valid, people):
    found = {w for _,w in valid & edges}
    authors = [p for p in people if p["work"] in found]
    leads_by_work = {w: leads(works[w]["authors"], as_of) for _,w in edges}
    return dict(candidates=len(edges), by_target=dict(Counter(t for t,_ in edges)),
        strong_lead_papers=sum(any(r["match"] == "name_institution" for r in entries)
                               for entries in leads_by_work.values()),
        strong_lead_names=len({r["name"] for entries in leads_by_work.values()
                               for r in entries if r["match"] == "name_institution"}),
        with_url=sum(bool(works[w]["fulltext_urls"]) for _,w in edges),
        parsed=len({w for _,w in edges} & parsed), located=len(found),
        verified_people=len({person_key(p) for p in authors}),
        verified_papers=len({p["work"] for p in authors}),
        awarded_before_publication=len({person_key(p) for p in authors if p["timing"]=="before_publication"}))


def compare(reference, new):
    cohorts, works, as_of, counts = rank_pool(reference, new)
    sources = {"stratified":proof(reference, works, as_of), "influence":proof(new, works, as_of)}
    pooled = (set.union(*(a[0] for a in sources.values())), set.union(*(a[1] for a in sources.values())),
              [person for a in sources.values() for person in a[2]])
    return dict(**counts, as_of=as_of.isoformat(), catalog=provenance(),
        observed={k:measure(edges,works,as_of,*sources[k]) for k,edges in cohorts.items()},
        same_available_evidence={k:measure(edges,works,as_of,*pooled) for k,edges in cohorts.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("influence", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.reference,args.influence), ensure_ascii=False, indent=2))
