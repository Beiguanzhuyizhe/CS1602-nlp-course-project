"""Audit fixed development outputs locally. No model calls or human labels."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def load(path):
    return json.loads(path.read_bytes())


def indexed(path, field):
    return {r[field]: r for r in map(json.loads, path.read_bytes().splitlines())}


def check(bundle, run, cache):
    import pymupdf
    contexts = indexed(bundle/'b/raw/contexts.jsonl', 'context_id')
    docs = indexed(bundle/'b/raw/documents.jsonl', 'document_id')
    rows = load(run/'evidence_review_final.json')
    valid = [r for r in rows if r['stop_reason'] != 'link_conflict']
    ids = {t['id'] for r in valid for t in r.get('trace', []) if 'id' in t}
    summary = dict(valid=len(valid), usage=Counter(u for r in valid for u in r['usage_labels']),
                   sentiment=Counter(r['sentiment'] for r in valid), impact=Counter(r['impact'] for r in valid),
                   actions=sum(len(r['actions']) for r in valid), model_responses=len(ids),
                   tokens=sum(load(cache/'model'/(k+'.json'))['tokens'] for k in ids),
                   live=load(run/'execution.json')['run_calls'], confirmed_located=0)
    decisions = {}
    for row in rows:
        cid, = row['context_ids']
        if cid in decisions:
            raise ValueError('duplicate '+cid)
        decisions[cid] = (sorted(row['usage_labels']), row['sentiment'], row['impact'], row['attribution']['scope'])
        if row['impact'] != 'confirmed':
            continue
        ctx = contexts[cid]
        doc = docs[ctx['document_id']]
        path = bundle/'b'/doc['file_path']
        body = (bundle/'b'/doc['canonical_text_path']).read_text(encoding='utf8')
        if (ctx['citation_link_status'] != 'verified' or ctx.get('link_diagnostics')
                or sha256(path.read_bytes()).hexdigest() != doc['sha256']
                or body[ctx['span_start']:ctx['span_end']] != ctx['quote'] or not row['source_quotes']):
            raise ValueError('unverified source '+cid)
        for q in row['source_quotes']:
            if (q['context_id'] != cid or ctx['callout']['marker'] not in q['quote']
                    or ctx['quote'][q['quote_start_in_context']:q['quote_end_in_context']] != q['quote']):
                raise ValueError('unverified quote '+cid)
        # D/report.py already checks the target PDF hash and exact target offsets during export.
        if row.get('formula_check'):
            ref = row['formula_check']['citing']
            with pymupdf.open(path) as pdf:
                if pdf[ref['page']-1].get_text()[ref['start']:ref['end']] != ref['quote']:
                    raise ValueError('unverified formula '+cid)
        summary['confirmed_located'] += 1
    print(run, json.dumps(summary, ensure_ascii=False))
    return decisions


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('bundle', type=Path)
    parser.add_argument('run', type=Path)
    parser.add_argument('--cache', type=Path)
    args = parser.parse_args()
    before = check(args.bundle, args.bundle/'verified', args.bundle/'cache')
    after = check(args.bundle, args.run, args.cache or args.bundle/'cache')
    if before.keys() != after.keys():
        raise ValueError('different samples')
    for key in sorted(before):
        if before[key] != after[key]:
            print(key, before[key], '->', after[key])
