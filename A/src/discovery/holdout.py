"""Candidate sampling uses only bibliographic data, never C labels."""
import re
import json
import hashlib
from difflib import SequenceMatcher
from pathlib import Path
from discovery.normalize import arxiv_norm, doi_norm, norm

ROOT = Path(__file__).resolve().parents[3]
SEED = "A-02-20261214"
FIXED = ROOT / "A/runs/lin_zhouhan_sources_20261210/handoff.json"
DISCOVERY = ROOT / "A/runs/lin_zhouhan_final/raw"


def stable(*strings):
    return hashlib.sha256(json.dumps(strings, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    return [json.loads(x) for x in path.read_bytes().splitlines() if x.strip()]


def identifiers(w):
    ids = set()
    ext = w["external_ids"]
    if w.get("work_id"):
        ids.add(w["work_id"].casefold())
    for k in ("arxiv", "doi", "s2", "openalex"):
        v = ext.get(k)
        if not v:
            continue
        v = doi_norm(v) if k == "doi" else v.casefold()
        if k == "doi" and v.startswith("10.48550/arxiv."):
            ids.add("arxiv:" + arxiv_norm(v.split("arxiv.", 1)[1]))
        ids.add(k + ":" + (arxiv_norm(v) if k == "arxiv" else v))
    for u in w.get("fulltext_urls", []):
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", u, re.I)
        if m:
            ids.add("arxiv:" + m[1])
    return ids


def same(a, b):
    if identifiers(a) & identifiers(b):
        return True
    x, y = norm(a['title']), norm(b['title'])
    # Err towards discarding an uncertain version, never infer two publications.
    return x == y or SequenceMatcher(None, x, y).ratio() >= .92


def frame():
    """Iterate deterministic preprint order. No model predictions or human labels."""
    base = read(FIXED)
    dev = base['citing_works'] + base['representatives']
    # The registered early snapshots and the baseline currently have the
    # same 60 papers. Keep excluding the union in case they diverge.
    known = {w['work_id'] for w in dev}
    for name in ('lin_zhouhan_v1', 'lin_zhouhan_final'):
        for w in read(ROOT / 'A/runs' / name / 'raw/handoff.json')['citing_works']:
            if w['work_id'] not in known:
                dev.append(w)
                known.add(w['work_id'])
    targets = {t['work_id']: t for t in base['representatives']}
    works = {w['work_id']: w for f in sorted(DISCOVERY.glob('scanned_*.jsonl')) for w in rows(f)}
    pool = []
    for edge in rows(DISCOVERY/'citation_filter_audit.jsonl'):
        if not edge['eligible'] or edge['self_citation'] is not False or edge['chronology_status'] != 'later':
            continue
        w = works[edge['citing_work_id']]
        aid = w['external_ids'].get('arxiv', '')
        if not re.fullmatch(r'\d{4}\.\d{4,5}', aid):
            continue
        pool.append((stable(SEED, edge['target_work_id'], aid), aid, w, edge))
    ordered = []
    for rank, aid, work, edge in sorted(pool):
        if any(same(work, other) for other in dev):
            continue
        dev.append(work)
        ordered.append((aid, work, targets[edge['target_work_id']], edge))
    return ordered
