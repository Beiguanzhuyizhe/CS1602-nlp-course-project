"""Local, deterministic cross-check between an election record and a paper's byline."""
from __future__ import annotations

import csv
from pathlib import Path
import re
from datetime import date
from hashlib import sha256
from .influence import leads, matches_institution, normalized, provenance


def byline_span(name, page):
    """Return literal text and offsets. Never use references or acknowledgement mentions."""
    header = re.split(r'(?im)^\s*(?:abstract\b|references\b|ACM Reference Format\b|CCS Concepts\b|Additional Key Words\b|acknowledg\w+\b|(?:1|I)\.?\s+introduction\b)',
                      page[:2400], maxsplit=1)[0]
    if not header.strip():
        return None
    tokens = re.split(r'[-\s.]+', name.strip(' .'))
    if len(tokens) < 2 or len(tokens[0]) < 2:
        return None
    # Compare whole names, preserving word boundaries. Track offsets across accents and ligatures.
    text, positions = [], []
    for number, char in enumerate(header):
        norm = normalized(char) if char.isalpha() else char
        for c in norm:
            text.append(c)
            positions.append(number)
    key = r'[\s.\-‐‑]+'.join(re.escape(normalized(t)) for t in tokens if normalized(t))
    # A university email often contains the same token sequence as the author.
    visible = re.sub(r'[^\s@]+@[^\s@]+', lambda m: ' '*len(m[0]), ''.join(text))
    matches = list(re.finditer(r'(?<![^\W\d_])'+key+r'(?![^\W\d_])', visible))
    if len(matches) != 1:
        return None
    start = positions[matches[0].start()]
    end = positions[matches[0].end()-1]+1
    return dict(quote=page[start:end], start=start, end=end, page=1)


def timing(year, published):
    if not year or not published:
        return 'unknown'
    return ('after_publication' if year > published else
            'same_year' if year == published else 'before_publication')


def check_catalog(work, document, first_page, cutoff, index=None):
    """Require a stable author ID, unambiguous paper name, matching affiliation and first page."""
    if isinstance(cutoff, str):
        cutoff = date.fromisoformat(cutoff)
    people = work['authors']
    record = provenance()
    result = []
    for actor in people:
        candidates = leads([actor], cutoff, index)
        if not candidates:
            continue
        name, identifier = actor['name'], actor.get('author_id')
        name_count = sum(normalized(a.get('name')) == normalized(name) for a in people)
        id_count = sum(a.get('author_id') == identifier for a in people)
        signature = byline_span(name, first_page)
        matches = [c for c in candidates if c['match'] == 'name_institution']
        if not signature and matches and actor.get('affiliation_source'):
            # A cross-provider record may split a given name with a hyphen.
            # Match a documented spelling in the actual byline, never just a stripped string.
            spans = {s['start']:s for match in matches
                     if normalized(match['name'])==normalized(name)
                     and (s:=byline_span(match['name'],first_page))}
            if len(spans)==1:
                signature=next(iter(spans.values()))
        reasons = []
        if not identifier or name_count != 1 or id_count != 1:
            reasons.append('ambiguous_author')
        if not signature:
            reasons.append('byline_not_unique')
        if not matches:
            reasons.append('missing_or_conflicting_affiliation')
        if len({(r['title'], r['year']) for r in matches}) < len(matches):
            reasons.append('duplicate_directory_name')
        evidence = None
        if not reasons:
            primary = min(matches, key=lambda x: (x['year'], x['title']))
            # 'quote' is the verbatim byline. The award is a structured catalog fact, not a quote.
            evidence = dict(signature, title=primary['title'], year=primary['year'],
                            source=dict(url=primary['url']), affiliation=primary['affiliation'],
                            honors=matches, catalog_sha256=record['sha256'], method='catalog_and_byline',
                            document_sha256=document['sha256'],
                            byline_page_sha256=sha256(first_page.encode('utf-8')).hexdigest())
            if actor.get('affiliation_source'):
                evidence['affiliation_source']=actor['affiliation_source']
        result.append(dict(name=name, id=identifier, work=work['work_id'], document=document['document_id'],
                           paper_year=work.get('year'), source=document['source_url'],
                           status='verified' if evidence else 'ambiguous', evidence=evidence,
                           timing=timing((evidence or {}).get('year'), work.get('year')),
                           affiliations=actor.get('affiliations') or [], identifiers=actor.get('external_ids') or {},
                           metadata=[], checked=[record['version']], possible=candidates, reasons=reasons))
    return result


def date_bylines(live, cutoff, years=None):
    """A reviewed date may qualify an already verified, explicit byline, never select an author."""
    if isinstance(cutoff, str):
        cutoff = date.fromisoformat(cutoff)
    if years is None:
        with Path(__file__).with_name('byline_years.csv').open(encoding='utf-8', newline='') as stream:
            years = list(csv.DictReader(stream))
    for person in live:
        evidence = person.get('evidence') or {}
        if (person['status'] != 'verified' or evidence.get('page') != 1 or not person.get('id')
                or evidence.get('year') or not evidence.get('quote')):
            continue
        matches = [row for row in years if normalized(row['name']) == normalized(person['name'])
                   and row['title'] == evidence.get('title') and int(row['year']) <= cutoff.year
                   and matches_institution(row['affiliation'], person.get('affiliations'))]
        if len(matches) != 1:
            continue
        row = matches[0]
        year = int(row['year'])
        person.update(timing=timing(year, person.get('paper_year')),
                      evidence=dict(evidence, year=year, method='byline_with_reviewed_year',
                                    source=dict(url=row['election_url']), affiliation=row['affiliation'],
                                    affiliation_url=row['affiliation_url']))
    return live


def person_key(person):
    """Collapse provider aliases only if the full name and documented honor agree."""
    record = person.get('evidence') or {}
    if person.get('status') == 'verified' and all(record.get(k) for k in ('affiliation','title','year')):
        key = (person['name'], record['title'], str(record['year']), record['affiliation'])
        return 'honor.' + sha256('|'.join(normalized(v) for v in key).encode()).hexdigest()[:24]
    return person.get('id') or (person['work'] + '/' + normalized(person['name']))


def merge_checks(live, catalog):
    """One row per paper/author. An explicit Fellowship in the byline remains independent evidence."""
    joined = {(x['work'], x['id'] or x['name']): x for x in live}
    for person in catalog:
        key = (person['work'], person['id'] or person['name'])
        earlier = joined.get(key)
        if earlier:
            person['checked'] = sorted(set(person['checked'] + earlier.get('checked', [])))
            person['metadata'] = earlier.get('metadata', [])
            person['live_status'] = earlier['status']
            person['live_evidence'] = earlier.get('evidence')
            # Retain all memberships, but date the earliest documented one.
            dated = earlier.get('evidence') or {}
            if (earlier['status'] == 'verified' and dated.get('page') == 1 and dated.get('year')
                    and person['status'] == 'verified' and dated['year'] < person['evidence']['year']):
                person['catalog_evidence'] = person['evidence']
                person.update(evidence=dated, timing=earlier['timing'])
            # A competing name match in an online directory cannot override an ambiguous byline.
            if person['status'] != 'verified' and (earlier.get('evidence') or {}).get('page') == 1:
                earlier['catalog_reasons'] = person['reasons']
                continue
        joined[key] = person
    return list(joined.values())
