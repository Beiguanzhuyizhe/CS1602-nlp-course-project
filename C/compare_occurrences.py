"""Paired diagnostic for the fixed phase3 sample. Exclude missing predictions, no gold."""
import argparse
from collections import Counter
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def rows(root):
    result = {}
    for row in read(root/'evidence_review_final.json'):
        cid, = row['context_ids']
        if cid in result:
            raise ValueError('duplicate '+cid)
        if row['stop_reason'] != 'link_conflict':
            result[cid] = row
    return result


def costs(group, cache, model):
    ids = {t['id'] for row in group for t in row.get('trace', []) if 'id' in t}
    receipts = [read(cache/'model'/(key+'.json')) for key in ids]
    if any(r['model'] != model for r in receipts):
        raise ValueError('different model in cache')
    return dict(responses=len(ids), tokens=sum(r['tokens'] for r in receipts))


def compare(bundle, run, cache, control=None):
    base = control or bundle/'verified'
    before, after = rows(base), rows(run)
    config, settings = read(base/'settings.json'), read(run/'settings.json')
    for obj in (config, settings):
        obj['flags'].pop('paper_context', None)
    if config['flags'] != settings['flags'] or config['depth'] != settings['depth']:
        raise ValueError('different model settings')
    exp = read(run/'paper_experiment.json')
    pairs = exp['pairs']
    hist = Counter(len(p['occurrences']) for p in pairs)
    if (hist != {1: 30, 2: 6, 3: 4, 5: 1} or before.keys() != after.keys()
            or sorted(k for p in pairs for k in p['occurrences']) != sorted(before)):
        raise ValueError('not the fixed phase3 sample')
    contexts = {r['context_id']: r for r in map(json.loads, (bundle/'b/raw/contexts.jsonl').read_bytes().splitlines())}
    counts = Counter()
    for pair in pairs:
        keys = pair['occurrences']
        changes, missing = {}, {}
        for cid in keys:
            a, b = before[cid], after[cid]
            ctx = contexts[cid]
            if any(a[k] != b[k] for k in ('candidate_id','evidence_id','citing_work_id','target_work_id','document_ids')):
                raise ValueError('different source '+cid)
            hints = b['metadata'].get('related_occurrences')
            if len(keys) == 1:
                if hints or a.get('trace') != b.get('trace'):
                    raise ValueError('changed singleton '+cid)
                continue
            if not hints or hints['count'] != len(keys):
                raise ValueError('incorrect occurrence count '+cid)
            peers = {i for other in hints['others'] for i in other['context_ids']}
            if peers != set(keys)-{cid}:
                raise ValueError('mixed citation group '+cid)
            for other in hints['others']:
                for k in other['context_ids']:
                    if other['sentence'] not in contexts[k]['quote'] or other['marker'] not in other['sentence']:
                        raise ValueError('unanchored hint '+k)
            if not a.get('source_quotes') or not b.get('source_quotes'):
                missing[cid] = [a['stop_reason'], b['stop_reason']]
                counts['unpaired'] += 1
                continue
            for q in b['source_quotes']:
                if (q['context_id'] != cid or ctx['callout']['marker'] not in q['quote']
                        or ctx['quote'][q['quote_start_in_context']:q['quote_end_in_context']] != q['quote']):
                    raise ValueError('nonlocal evidence '+cid)
            counts['paired'] += 1
            diff = {k: [a[k], b[k]] for k in ('usage_labels','sentiment','impact','attribution','source_quotes')
                    if a[k] != b[k]}
            if diff:
                counts.update(diff.keys())
                # Do not print any extracts in the summary.
                if 'source_quotes' in diff:
                    diff['source_quotes'] = 'changed'
                changes[cid] = diff
        if len(keys) > 1:
            group = [after[k] for k in keys]
            print(json.dumps(dict(paper=group[0]['paper'], changes=changes, missing=missing,
                                  costs=costs(group, cache, exp['model'])), ensure_ascii=False))
    print(json.dumps(dict(mode=exp['mode'], model=exp['model'], histogram=hist, counts=counts,
                          before=costs(before.values(), cache if control else bundle/'cache', exp['model']),
                          after=costs(after.values(), cache, exp['model']), run_calls=exp['run_calls'])))
    if counts['unpaired']:
        raise SystemExit('Incomplete comparison. Missing outputs are not predictions.')


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('bundle', type=Path)
    p.add_argument('run', type=Path)
    p.add_argument('--control', type=Path, help='Use local arm as control for the prompt-only difference')
    p.add_argument('--cache', type=Path)
    args = p.parse_args()
    compare(args.bundle, args.run, args.cache or args.bundle/'cache', args.control)
