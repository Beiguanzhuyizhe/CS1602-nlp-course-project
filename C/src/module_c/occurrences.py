"""Build position-only hints before judging. Keep every recorded decision independent."""
from collections import Counter, defaultdict
import re

GUIDANCE = ('Judge only the current full context and its marker. Other occurrences are search clues. '
            'Never quote them or copy their uses or sentiment. Count affects priority only. '
            'Titles and sections are priors. Keep combination scores separate from individual methods.')
IMPLEMENTATION = re.compile(r'\bwe (?:apply|use|follow|implement|adopt|extend|build on)\b', re.I)


def _position(ctx, index):
    text = ctx['quote']
    marker = ctx['callout']['marker']
    matches = list(re.finditer(r'(?<!\d)' + re.escape(marker) + r'(?!\d)', text)) if marker else []
    loc = ctx['location']
    section = loc.get('section') or ''
    first, last = loc.get('page_start'), loc.get('page_end')
    pages = list(range(first, (last or first)+1)) if first else []
    # An ambiguous marker must not silently point to the first occurrence.
    if len(matches) != 1:
        return None
    left, right = matches[0].span()
    anchor = ctx['span_start'] + left
    if index and index['text'][anchor:anchor+len(marker)] == marker:
        for block in index['blocks']:
            if block['start'] <= anchor < block['end']:
                pages = block.get('pages') or pages
                section = block.get('section') or section
                break
        # A paragraph may span several pages. Prefer the physical pages of its marker.
        precise = {page for ref in index.get('refs', [])
                   if ref.get('marker_start') is not None
                   and anchor <= ref['block']['start'] + ref['marker_start'] < anchor + len(marker)
                   and (ref.get('group_marker') or ref.get('marker')) == marker
                   for page in ref.get('pages', []) if page}
        pages = sorted(precise) or sorted(set(pages))
    # Extract an exact excerpt without splitting author initials or decimals in the callout.
    breaks = r'(?:[!?。！？\n]|(?<!et al)\.(?=\s*[A-Z]))'
    start = max((m.end() for m in re.finditer(breaks, text[:left])), default=0)
    end = re.search(breaks, text[right:])
    stop = right + end.end() if end else len(text)
    if left-start > 125:
        cut = text.find(' ', left-125, left)
        start = cut+1 if cut >= 0 else left-125
    if stop-right > 125:
        cut = text.rfind(' ', right, right+125)
        stop = cut if cut > right else right+125
    quote = text[start:stop].strip()
    return dict(document_id=ctx['document_id'], offset=anchor, marker=marker, sentence=quote,
                section=section, pages=pages)


def packets(contexts, index_for=None):
    """Group active verified B contexts. Collapse expansions by document and marker offset."""
    pairs = defaultdict(list)
    for ctx in contexts:
        if ctx['citation_link_status'] == 'verified' and not ctx.get('link_diagnostics'):
            pairs[ctx['citing_work_id'], ctx['target_work_id']].append(ctx)
    output = {}
    for group in pairs.values():
        if len(group) < 2:
            continue
        indexes, unique = {}, {}
        for ctx in sorted(group, key=lambda c: (len(c['quote']), c['context_id'])):
            doc = ctx['document_id']
            if index_for and doc not in indexes:
                indexes[doc] = index_for(doc)
            pos = _position(ctx, indexes.get(doc))
            if pos is None:
                continue
            key = (doc, pos['offset'], pos['marker'])
            unique.setdefault(key, dict(pos, context_ids=[]))['context_ids'].append(ctx['context_id'])
        if len(unique) < 2:
            continue
        places = [unique[k] for k in sorted(unique)]
        counts = Counter((p['section'], tuple(p['pages'])) for p in places)
        distribution = [dict(section=s, pages=list(p), count=n) for (s, p), n in counts.items()]
        for current in places:
            for cid in current['context_ids']:
                output[cid] = dict(count=len(places), distribution=distribution,
                                   current_pages=current['pages'], current_section=current['section'],
                                   others=[p for p in places if p is not current], guidance=GUIDANCE)
    return output


def annotate(row, packet, aliases):
    """Apply the same conservative attribution check in local and model experiments."""
    row['metadata']['related_occurrences'] = packet
    # Rank sibling passages for inspection, without importing their labels or evidence.
    row['inspect_related'] = [cid for peer in packet['others']
                              if IMPLEMENTATION.search(peer['sentence'])
                              for cid in peer['context_ids']]
    if 'result_comparison' not in row['usage_labels'] or not row.get('source_quotes'):
        return
    text = row['source_quotes'][0]['quote']
    # A combination label must name the target itself. An unrelated row with '+' is insufficient.
    names = [re.escape(x) for x in aliases if x and '+' not in x]
    if not names:
        return
    name = r'(?<!\w)(?:' + '|'.join(names) + r')(?!\w)'
    pattern = name + r'\s*\+\s*[A-Za-z]|[A-Za-z0-9]\s*\+\s*' + name
    if re.search(pattern, text, re.I) and re.search(r'\d+\.\d+|\bscores?\b', text, re.I):
        row['attribution']['scope'] = 'shared_group'
        note = '该处报告的是组合或多方法分数，不能单独归给其中一篇。'
        if note not in row['limitations']:
            row['limitations'] = note + row['limitations']


def pair_report(rows):
    """An index for navigation and review, never a paper-level classification."""
    pairs = defaultdict(list)
    for row in rows:
        if row['stop_reason'] != 'link_conflict':
            pairs[row['citing_work_id'], row['target_work_id']].append(row)
    result = []
    for (citing, target), group in pairs.items():
        uses, moods, review = defaultdict(list), defaultdict(list), {}
        for row in group:
            cid, = row['context_ids']
            for label in row['usage_labels']:
                uses[label].append(cid)
            moods[row['sentiment']].append(cid)
            if len(group) > 1 and row['impact'] == 'unknown':
                # Route a potential component to review using only the current passage.
                # An implementation verb alone cannot establish which paper supplied it.
                shared_use = (row['attribution']['scope'] == 'shared_group'
                              and any(IMPLEMENTATION.search(q['quote']) for q in row['source_quotes']))
                review[cid] = 'component_attribution' if shared_use else row['stop_reason']
        result.append(dict(citing_work_id=citing, target_work_id=target, uses=dict(uses),
                           review_needed=review,
                           sentiments=dict(moods), occurrences=[r['context_ids'][0] for r in group],
                           opposing_evaluations={'positive', 'negative'} <= moods.keys()))
    return result
