"""Audit parser links without guessing a new bibliography target from numbers."""
import re


def annotate_refs(value, refs):
    cursor = 0
    clusters = list(re.finditer(r'\[[^\[\]\n]+\]|\([^()\n]*\b(?:19|20)\d{2}[^()\n]*\)|(?<![\w.])\d+(?:\s*[,–-]\s*\d+)+(?![\w.])', value))
    for ref in refs:
        pos = value.find(ref['marker'], cursor)
        if pos < 0:
            ref['link_warnings'] = ['marker_not_located']
            continue
        cursor = pos + len(ref['marker'])
        ref['marker_start'] = pos
        cluster = next((m for m in clusters if m.start() <= pos and cursor <= m.end()), None)
        ref['group_marker'] = cluster[0] if cluster else ref['marker']
        numeric = re.fullmatch(r'\[?\s*\d+(?:\s*[,–-]\s*\d+)+\s*\]?', ref['group_marker'])
        ref['is_group'] = bool(numeric or len(ref['targets']) > 1 or
                               re.search(r'\b(?:19|20)\d{2}[^;]*;.*\b(?:19|20)\d{2}', ref['group_marker']))
        if cluster:
            ref['group_targets'] = list(dict.fromkeys(t for other in refs
                if value.find(other['marker'], max(0, cluster.start()), cluster.end()) >= 0
                for t in other['targets']))
        else:
            ref['group_targets'] = ref['targets']


def conflicts(parsed, ref, entry, target):
    reasons = list(ref.get('link_warnings', []))
    years = set(entry.get('years', []))
    if len(years) > 1:
        reasons.append('mixed_bibliography_years')
    year = target.get('year')
    if year and years and str(year) not in years:
        reasons.append('bibliography_year_conflict')
    marker_years = set(re.findall(r'\b(?:19|20)\d{2}\b', ref['marker']))
    if year and marker_years and str(year) not in marker_years and not ref.get('is_group'):
        reasons.append('callout_year_conflict')
    quote = parsed['text'][ref['block']['start']:ref['block']['end']]
    pos = ref.get('marker_start', quote.find(ref['marker']))
    before = quote[max(0, pos - 300):pos]
    after = quote[pos + len(ref['marker']):pos + len(ref['marker']) + 50]
    if re.fullmatch(r'\(\d+\)', ref['marker']) and (
            re.search(r'(?:obtain|equations?|eqs?\.?|inequality|lemma|theorem|from|in)\s*$', before, re.I)
            or re.match(r'\s*(?:=|[+−]|holds|implies)', after, re.I)):
        reasons.append('equation_number_as_citation')
    # Only flag explicit named-work assertions; do not infer offsets like b10 -> [11].
    acronym = target.get('title', '').split(':')[0].strip()
    named = re.search(r'(?:exemplified by|called|namely)\s+([A-Z][A-Za-z0-9-]{2,24})', before)
    if named and re.fullmatch(r'[A-Z][A-Z0-9-]{2,24}', acronym) and named[1].casefold() != acronym.casefold():
        reasons.append('named_work_conflict')
    return list(dict.fromkeys(reasons))
