"""Paired diagnostic for the fixed phase3 sample. Exclude missing predictions, no gold."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re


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


def receipts_for(group, cache, model):
    ids = {t['id'] for row in group for t in row.get('trace', []) if 'id' in t}
    receipts = {key: read(cache/'model'/(key+'.json')) for key in ids}
    if any(r['model'] != model for r in receipts.values()):
        raise ValueError('different model in cache')
    return receipts


def costs(group, cache, model):
    receipts = receipts_for(group, cache, model)
    return dict(responses=len(receipts), tokens=sum(r['tokens'] for r in receipts.values()))


def retrieval(group):
    actions = [row.get('actions', []) for row in group]
    return dict(searched=sum(bool(a) for a in actions), documents=sum(map(len, actions)),
                fallback=sum(any(x['mode'].startswith('bm25') for x in a) for a in actions))


def paired_costs(group, cache, model):
    """Keep frozen singletons out of both route checks and paired costs."""
    receipts = receipts_for(group, cache, model)
    routes = set()
    for ident, receipt in receipts.items():
        returned = receipt.get('returned_id')
        if 'returned_id' not in receipt:
            returned = read(cache/'model'/ident).get('model')
        routes.add((receipt.get('requested_id', model), returned))
    if len(routes) > 1:
        raise ValueError('mixed model routes in paired sample')
    first = {t['id'] for row in group for t in row.get('trace', [])
             if t['action'] == 'judge' and t['level'] == 0 and 'id' in t}
    return dict(responses=len(receipts), tokens=sum(r['tokens'] for r in receipts.values()),
                first_tokens=sum(receipts[i]['tokens'] for i in first), retrieval=retrieval(group),
                route=next(iter(routes), None))


def marker_span(ctx):
    marker = ctx['callout']['marker']
    hits = list(re.finditer(r'(?<!\d)' + re.escape(marker) + r'(?!\d)', ctx['quote']))
    if not marker or len(hits) != 1:
        raise ValueError('ambiguous marker '+ctx['context_id'])
    return hits[0].span()


def check_quote(ctx, quote):
    left, right = marker_span(ctx)
    start, end = quote['quote_start_in_context'], quote['quote_end_in_context']
    if (quote['context_id'] != ctx['context_id'] or not 0 <= start <= left < right <= end <= len(ctx['quote'])
            or ctx['quote'][start:end] != quote['quote']):
        raise ValueError('nonlocal evidence '+ctx['context_id'])


def check_peer(ctx, peer):
    left, right = marker_span(ctx)
    start = ctx['quote'].find(peer['sentence'])
    if (peer['document_id'] != ctx['document_id'] or peer['marker'] != ctx['callout']['marker']
            or peer['offset'] != ctx['span_start'] + left
            or not 0 <= start <= left < right <= start + len(peer['sentence'])):
        raise ValueError('unanchored hint '+ctx['context_id'])


def check_prompts(before, after, hint):
    """Compare the initial inputs only. Later reviews depend on intermediate decisions."""
    def split(payload):
        messages = payload['messages']
        data = json.loads(messages[1]['content'])
        peer = data.pop('related_occurrences', None)
        return peer, dict(payload, messages=[messages[0], dict(messages[1], content=data), *messages[2:]])
    old, a = split(before)
    new, b = split(after)
    if old is not None or new != hint or a != b:
        raise ValueError('different prompt beyond related occurrences')


def first_prompt(row, cache):
    first, = [t['id'] for t in row['trace'] if t['action'] == 'judge' and t['level'] == 0]
    return read(cache/'prompts'/(first+'.json'))


def compare(bundle, run, cache, control=None):
    base = control or bundle/'verified'
    before, after = rows(base), rows(run)
    config, settings = read(base/'settings.json'), read(run/'settings.json')
    for obj in (config, settings):
        obj['flags'].pop('paper_context', None)
    if config['flags'] != settings['flags'] or config['depth'] != settings['depth']:
        raise ValueError('different model settings')
    exp = read(run/'paper_experiment.json')
    original = cache if control else bundle/'cache'
    paired = []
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
            paired.append(cid)
            if (pair['citing_work_id'], pair['target_work_id']) != (b['citing_work_id'], b['target_work_id']):
                raise ValueError('wrong paper pair '+cid)
            if not hints or hints['count'] != len(keys):
                raise ValueError('incorrect occurrence count '+cid)
            peers = {i for other in hints['others'] for i in other['context_ids']}
            if peers != set(keys)-{cid}:
                raise ValueError('mixed citation group '+cid)
            for other in hints['others']:
                for k in other['context_ids']:
                    check_peer(contexts[k], other)
            for row in (a, b):
                for q in row.get('source_quotes', []):
                    check_quote(ctx, q)
            if not a.get('source_quotes') or not b.get('source_quotes'):
                missing[cid] = [a['stop_reason'], b['stop_reason']]
                counts['unpaired'] += 1
                continue
            if exp['mode'] == 'model':
                check_prompts(first_prompt(a, original), first_prompt(b, cache), hints)
            counts['paired'] += 1
            fields = ('usage_labels','sentiment','impact','attribution','source_quotes','extent','stop_reason')
            diff = {k: [a.get(k), b.get(k)] for k in fields if a.get(k) != b.get(k)}
            if diff:
                counts.update(diff.keys())
                # Do not print any extracts in the summary.
                if 'source_quotes' in diff:
                    diff['source_quotes'] = 'changed'
                changes[cid] = diff
        if len(keys) > 1:
            group = [after[k] for k in keys]
            print(json.dumps(dict(paper=group[0]['paper'], changes=changes, missing=missing,
                                  control_costs=costs([before[k] for k in keys], original, exp['model']),
                                  costs=costs(group, cache, exp['model'])), ensure_ascii=False))
    left = paired_costs([before[k] for k in paired], original, exp['model'])
    right = paired_costs([after[k] for k in paired], cache, exp['model'])
    if not counts['unpaired'] and (not left['route'] or not left['route'][1] or left['route'] != right['route']):
        raise ValueError('different model routes between arms')
    print(json.dumps(dict(mode=exp['mode'], model=exp['model'], histogram=hist, counts=counts,
                          paired_before=left, paired_after=right,
                          control_calls=read(control/'paper_experiment.json')['run_calls'] if control else None,
                          before=costs(before.values(), original, exp['model']),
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
