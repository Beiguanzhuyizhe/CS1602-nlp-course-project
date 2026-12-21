"""Build a paper-disjoint, prediction-free evaluation sample from the frozen A pool."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ('A/src', 'B/src', 'D')]
import pymupdf
from discovery.holdout import FIXED, SEED, frame, read, stable
from discovery.models import Handoff
from discovery.normalize import stable_id
from module_b.alternates import check_pdf
from module_b.core import (TABLES, create_out, extract, finish, norm, parse_tei,
                           write)
from module_b.page_links import group_contains, page_links, rebuild
from module_b.validation import validate
from services import Services, digest, key, save
from verify_collaboration import EXPECTED, PINS, check_file


def numbered(pages, target):
    """An independent check for numbered references such as '[9] J. Qi, J. Tang'.
    Require both authors, the exact normalized title and a year or arXiv id.
    Do not infer a number from position in the reference list.
    """
    title = norm(target["title"])
    family = [a["name"].split()[-1] for a in target["authors"][:2]]
    matches = []
    for page, text in enumerate(pages, 1):
        if title not in norm(text):
            continue
        for m in re.finditer(r"(?:^|\s)\[(\d{1,4})\]\s+(.{1,850}?)(?=\s\[\d{1,4}\]\s+|$)", text):
            bib = m[2]
            if title not in norm(bib):
                continue
            if not all(re.search(r"\b" + re.escape(n) + r"\b", bib[:180], re.I) for n in family):
                continue
            if not (target["external_ids"]["arxiv"] in bib or
                    re.search(r"\b" + str(target["year"]) + r"\b", bib)):
                continue
            matches.append((page, m[1], m[0].strip()))
    if len(matches) != 1:
        return []
    page, num, bib = matches[0]
    hits = []
    for i, text in enumerate(pages[:page-1], 1):
        # A bibliography entry at the end of the text is not a body occurrence.
        body = re.split(r"\b(?:References|REFERENCES|Bibliography)\s+(?:\[\d+\]|1\.)", text)[0]
        for m in re.finditer(r"\[\d{1,4}(?:\s*[,–-]\s*\d{1,4}){0,32}\]", body):
            if not group_contains(m[0], num):
                continue
            if re.search(r"(?:eq\.?|see|section|figure|table|appendix)\s*$", body[:m.start()], re.I):
                continue
            hits.append(dict(page=i, marker=m[0], snippet=body[max(0, m.start()-350):m.end()+300].strip(),
                             bib=bib, bib_page=page))
    return hits


def locate(pages, target, aid):
    cleaned = [' '.join(re.sub(r'[\x00-\x08\x0b-\x1f]', ' ', p).split()) for p in pages]
    links = numbered(cleaned, target)
    method = "numbered"
    if not links:
        links = page_links(pages, target)
        method = "page_links"
    valid = []
    for link in links:
        quote, marker = link['snippet'], link['marker']
        if quote.count(marker) != 1 or cleaned[link['page']-1].count(quote) != 1:
            continue
        if not marker.startswith('[') and link['page'] >= link['bib_page'] and 'References' in quote:
            continue
        if len(quote) < 150:
            continue
        valid.append(link)
    # Only one actual occurrence per citing paper. Order independent of predictions.
    return min(valid, key=lambda v: stable(SEED, aid, v['page'], v['snippet']), default=None), method


def inspect(raw, work, target, edge, source):
    aid = work["external_ids"]["arxiv"]
    if not raw.startswith(b"%PDF") or source["sha256"] != digest(raw):
        raise ValueError("bad_pdf")
    check_pdf(work, raw)
    with pymupdf.open(stream=raw, filetype='pdf') as pdf:
        pages = [p.get_text() for p in pdf]
    link, method = locate(pages, target, aid)
    if not link:
        raise ValueError("no_reliable_location")
    cid = stable_id("C", target["work_id"], work["work_id"])
    candidate = dict(schema_version="1.0.0", run_id=SEED, candidate_id=cid,
                     target_work_id=target["work_id"], citing_work_id=work["work_id"],
                     source_edge=dict(provider="s2", direction="citing_work -> target_work",
                                      target_provider_id=target["source_id"], citing_provider_id=work["source_id"],
                                      provenance=work["provenance"]),
                     selection_reason=["heldout_public_fulltext", SEED], dedup_group=work["work_id"],
                     **{k: edge[k] for k in ("self_citation", "self_citation_basis", "chronology_status")})
    sha = source["sha256"]
    path = "assets/" + sha
    doc = dict(document_id="DOC_" + sha, work_id=work["work_id"], source_url=source["url"],
               final_url=source["url"], sha256=sha, media_type="application/pdf", page_count=len(pages),
               file_path=path+".pdf", canonical_text_path=path+".txt", structured_path=path+".tei.xml",
               index_path=path+".index.json", version_label="arXiv snapshot", parse_status="parsed",
               retrieved_at=source["at"], parser=dict(name=method, version=pymupdf.VersionBind),
               provenance=[source])
    xml = rebuild(pages, [link], target)
    index = parse_tei(xml)
    contexts, status = extract(index, candidate, target, doc)
    if len(contexts) != 1 or status != "context_ready" or contexts[0]["quote"] != link["snippet"]:
        raise ValueError("unverified_link")
    ctx = contexts[0]
    ctx['bibliography_entry'].update(raw_text=link['bib'], pdf_page=link['bib_page'])
    return candidate, doc, ctx, xml, index


def add(out, tables, handoff, work, raw, verified):
    candidate, doc, ctx, xml, index = verified
    (out / doc["file_path"]).write_bytes(raw)
    (out / doc["structured_path"]).write_bytes(xml)
    (out / doc["canonical_text_path"]).write_bytes(index["text"].encode())
    write(out / doc["index_path"], index)
    handoff["candidates"].append(candidate)
    handoff["citing_works"].append(work)
    tables["documents"].append(doc)
    tables["contexts"].append(ctx)
    attempt = "A_" + doc["sha256"][:22]
    tables["candidate_status"].append(dict(
        **{k: candidate[k] for k in ("candidate_id", "target_work_id", "citing_work_id")},
        document_ids=[doc["document_id"]], attempt_ids=[attempt], context_ids=[ctx["context_id"]],
        status="context_ready", reason_code="heldout_public"))
    tables["acquisition_attempts"].append(dict(attempt_id=attempt, work_id=work["work_id"],
        candidate_ids=[candidate["candidate_id"]], url=doc["source_url"], document_id=doc["document_id"],
        status="succeeded", started_at=doc["retrieved_at"], finished_at=doc["retrieved_at"]))


def build(base, cache, out, online=False, freeze=None):
    """Select without model output. A frozen receipt pins exact documents on repeat."""
    if digest(FIXED.read_bytes()) != EXPECTED:
        raise ValueError("Unexpected development snapshot")
    if out.resolve().is_relative_to(ROOT) or cache.resolve().is_relative_to(ROOT):
        raise ValueError("Keep private evaluation data outside the checkout")
    base_ref = read(FIXED)
    n = 20
    if freeze is not None and (freeze.get("seed") != SEED or freeze.get("fixed") != EXPECTED):
        raise ValueError("Wrong split version")
    selected = {x['arxiv']: x for x in freeze["papers"]} if freeze is not None else {}
    if freeze and len(selected) != 2*n:
        raise ValueError("Incomplete paper manifest")
    out.mkdir(parents=True, exist_ok=False)
    package = create_out(out/'b')
    inputs = Services(base/'cache', set())
    targets = Services(out/'cache', set())
    for t in base_ref["representatives"]:
        aid = t['external_ids']['arxiv']
        rel = 'verified/'+aid+'.json'
        check_file(base / rel, PINS[rel])
        profile = read(base / rel)
        url = 'https://arxiv.org/pdf/' + aid
        row, data = inputs.fetch(url)
        if profile["work_id"] != t["work_id"] or profile["source"] != url or profile["sha256"] != digest(data):
            raise ValueError("Wrong target")
        save(out/'verified'/(aid+'.json'), profile)
        dest = targets.root / 'web' / key(url)
        save(dest.with_suffix('.json'), row)
        dest.write_bytes(data)
    sources = Services(cache, {'web'} if online else set(), dict(web=180))
    counts = Counter()
    history, papers = [], []
    tables = {name: [] for name in TABLES}
    handoff = dict(base_ref, run_id=SEED, candidates=[], citing_works=[])
    for aid, work, t, edge in frame():
        tid = t["work_id"]
        if counts[tid] >= n or (freeze and aid not in selected):
            continue
        url = 'https://arxiv.org/pdf/' + aid
        log = dict(arxiv=aid, target=tid)
        history.append(log)
        try:
            if online and not (cache/'web'/(key(url)+'.json')).exists():
                time.sleep(5)
            row, data = sources.fetch(url)
            if row['status'] in (403, 429):
                raise RuntimeError("Stop on upstream refusal or rate limit")
            if row['status'] != 200 or row['url'] != url or row['id'] != key(url):
                raise ValueError("Unexpected status or redirect")
            verified = inspect(data, work, t, edge, row)
        except (LookupError, ValueError, pymupdf.FileDataError) as e:
            if freeze:
                raise ValueError("Frozen article unavailable: " + aid) from e
            log["skip"] = str(e)[:90]
            continue
        _, doc, ctx, _, _ = verified
        item = dict(arxiv=aid, sha256=doc['sha256'], target=tid, work=work["work_id"],
                    context=ctx['context_id'], page=ctx['location']['page_start'],
                    method=doc['parser']['name'], quote_sha256=digest(ctx["quote"].encode()))
        if freeze and selected[aid] != item:
            raise ValueError("Frozen evidence changed: " + aid)
        log["selected"] = True
        add(package, tables, handoff, work, data, verified)
        counts[tid] += 1
        papers.append(item)
    save(out/'screening.json', history)
    print("Selected:", dict(counts), "skipped:", Counter(x['skip'] for x in history if "skip" in x))
    if sorted(counts.values()) != [n, n] or len({p['sha256'] for p in papers}) != 2*n:
        raise ValueError("Not enough independent papers. See screening.json. Do not change the quota.")
    a = out/'handoff.json'
    save(a, Handoff.model_validate(handoff).model_dump(mode="json"))
    finish(package, a, dict(cache_dir=str(cache), data_kind="real"), tables, SEED)
    errors = validate(a, package)
    if errors:
        raise ValueError(errors[:8])
    contexts = tables['contexts']
    sample = digest(json.dumps(contexts, sort_keys=True).encode())
    # This is the same fingerprint that D/ablation.py embeds for offline scoring.
    lock = dict(seed=SEED, fixed=EXPECTED, papers=papers, sample=sample)
    if freeze and lock != freeze:
        raise ValueError("Frozen sample mismatch")
    save(out/'active.json', [dict(context_ids=[c['context_id']]) for c in contexts])
    save(out/'freeze.json', lock)
    print("Frozen", sample)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path, required=True, help="Public phase3 bundle with target profiles")
    p.add_argument("--cache", type=Path, required=True, help="Independent public arXiv request cache")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--online", action="store_true", help="Opt in to uncached public arXiv downloads")
    p.add_argument("--freeze", type=Path, help="Recreate an exact sample or stop if any source changed")
    args = p.parse_args()
    build(args.bundle, args.cache, args.out, args.online, read(args.freeze) if args.freeze else None)
