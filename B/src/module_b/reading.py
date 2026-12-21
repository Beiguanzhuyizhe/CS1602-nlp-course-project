"""Prepare document-level reading hints before concurrent citation judgements."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re

from lxml import etree as ET
from .core import NS, read
from .evidence_audit import classify, hierarchy
from .genre_evidence import extract_abstract, identify
from .section_structure import infer, xml_section


def unlabelled_abstract(path):
    """ACM articles can print the opening summary between bylines and CCS Concepts."""
    import pymupdf
    with pymupdf.open(path) as pdf:
        blocks = [b[4].strip() for b in pdf[0].get_text('blocks') if b[6] == 0]
    stop = next((i for i, value in enumerate(blocks) if re.match(r'CCS Concepts\s*:',value,re.I)), None)
    if stop is None or stop < 3 or not any('ACM Reference Format' in b for b in blocks[stop:]):
        return ''
    start = stop
    while start > 1 and len(blocks[start-1]) >= 130 and blocks[start-1].endswith(('.', '!', '?')):
        start -= 1
    if start == stop or start < 2 or not re.search(r'\b[A-Z]{3,}\b.*,', blocks[start-1]):
        return ''
    return ' '.join(' '.join(blocks[start:stop]).split())


def overview(package, doc, index, title):
    """The whole available abstract and the end of the introduction are priors only."""
    xml = ET.parse(str(package/doc['structured_path']),
                   ET.XMLParser(resolve_entities=False, no_network=True))
    abstracts = xml.xpath('//t:teiHeader//t:abstract', namespaces=NS)
    abstract = ' '.join(' '.join(''.join(n.itertext()).split()) for n in abstracts)
    first = index['text'][:12000]
    if doc['media_type'] in ('application/xml', 'application/pdf'):
        pages, basis = extract_abstract(package, doc)
        if doc['media_type'] == 'application/xml':
            abstract = pages or abstract
            pages = first
        elif pages:
            pages = pages.split('\n\n', 1)[1] if abstract and '\n\n' in pages else pages
    else:
        pages, basis = first, 'structured_body'
    if not abstract:
        match = re.search(r'(?is)\babstract\b\s*[:—.-]?\s*(.{50,5000}?)\s*(?:\b(?:keywords?|index terms)\b|(?:\b1\.?|\bI\.?)?\s*\bintroduction\b)', pages)
        if match:
            abstract = ' '.join(match[1].split())
            basis = 'source_abstract_heading'
        elif doc['media_type'] == 'application/pdf':
            abstract = unlabelled_abstract(package/doc['file_path'])
            if abstract:
                basis = 'byline_to_ccs_concepts'
    blocks = index.get('blocks', [])
    headings = [b.get('section') for b in blocks if b.get('section')]
    intro = ' '.join(index['text'][b['start']:b['end']] for b in blocks
                     if re.search(r'\b(?:introduction|overview)\b', b.get('section') or '', re.I))
    intro_basis = 'intro_tail'
    if not intro:
        start = re.search(r'\bintroduction\b', first, re.I)
        intro_basis = 'intro_tail' if start else 'opening_excerpt'
        intro = first[start.end():] if start else first[:7000]
        intro = re.split(r'\b(?:2|II)\.?\s+(?:Background|Related Work|Methods?|Preliminaries|Approach)\b',
                         intro, maxsplit=1, flags=re.I)[0]
    statement = re.search(r'\b(?:our (?:main |key )?contributions?|we (?:make|summarize|contribute)|contributions? (?:are|of this))\b',
                          intro, re.I)
    lead = intro[max(0, statement.start()-100):statement.end()+1250] if statement else intro[-1000:]
    info = identify(title, abstract+'\n\n'+pages, headings)
    return dict(genre=info['genre_hint'], genre_basis=info['decision_basis'],
                abstract=abstract[:8000], abstract_basis=basis, abstract_truncated=len(abstract)>8000,
                introduction_excerpt=lead, introduction_basis='contributions' if statement else intro_basis)


def hints(package, docs, works, contexts):
    """One pass per document. Keep B offsets immutable. An unreadable heading is not a verdict."""
    package = Path(package)
    result, overview_cache = {}, {}
    for c in contexts:
        if c.get('citation_link_status') != 'verified' or c.get('link_diagnostics'):
            continue
        did = c['document_id']
        d = docs[did]
        title = works[c['citing_work_id']]['title']
        loc = c['location']
        try:
            if did not in overview_cache:
                overview_cache[did] = overview(package, d, read(package/d['index_path']), title)
            item = dict(overview_cache[did])
            survey = item['genre'] == 'survey'
            section = {}
            if d['media_type'] == 'application/pdf':
                section = infer(package/d['file_path'], c['quote'], c['callout']['marker'],
                                loc['page_start'], loc['page_end'], title, survey)
            elif d['media_type'] == 'application/xml':
                section = xml_section(package/d['file_path'], c['quote'], survey) or {}
            if section.get('section_kind', 'unknown') == 'unknown':
                headings = hierarchy((package/d['structured_path']).read_bytes(), c['quote'])
                if loc.get('section'):
                    headings.append(('original_context', loc['section']))
                section = classify(headings)
                if survey and section['section_kind'] == 'method':
                    section['section_kind'] = 'background'
            item.update(section_kind=section['section_kind'],
                        section=section.get('raw_heading') or loc.get('section'),
                        section_basis=section.get('heading_source') or section.get('reason'))
            result[c['context_id']] = item
        except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError, ET.XMLSyntaxError) as error:
            result[c['context_id']] = dict(structure_error=type(error).__name__)
    return result


def _page_anchor(text, marker, page):
    """Return a unique physical marker position only with a substantial literal neighbour."""
    def compact(s):
        return ''.join(c for c in s.casefold() if c.isalnum())

    if not marker or text.count(marker) != 1:
        return None
    left, right = map(compact, text.split(marker))
    token = compact(marker)
    if not token:
        return None
    offsets = set()
    for before, after in ((left[-64:], ''), ('', right[:64]), (left[-32:], right[:32])):
        phrase = before + token + after
        if len(before + after) >= 56 and page.count(phrase) == 1:
            offsets.add(page.index(phrase) + len(before))
    return offsets.pop() if len(offsets) == 1 else None


def unique_occurrences(package, docs, contexts):
    """GROBID may include the same callout in a paragraph and a table. Never collapse by page alone."""
    import pymupdf

    groups = defaultdict(list)
    for c in contexts:
        loc = c['location']
        doc = docs[c['document_id']]
        if (c.get('citation_link_status') != 'verified' or c.get('link_diagnostics')
                or doc['media_type'] != 'application/pdf' or not loc.get('page_start')
                or loc['page_start'] != loc.get('page_end')):
            continue
        groups[(c['document_id'], loc['page_start'], c['target_work_id'], c['callout']['marker'])].append(c)
    aliases = {}
    for (did, number, target, marker), group in groups.items():
        if len(group) < 2:
            continue
        try:
            with pymupdf.open(Path(package)/docs[did]['file_path']) as pdf:
                if not 1 <= number <= len(pdf):
                    continue
                page = ''.join(c for c in pdf[number - 1].get_text().casefold() if c.isalnum())
        except (ValueError, RuntimeError, OSError):
            continue  # Inconclusive evidence: keep both.
        primary = {}
        for c in sorted(group, key=lambda c: (not c['location'].get('section'), len(c['quote']), c['context_id'])):
            offset = _page_anchor(c['quote'], marker, page)
            if offset is None:
                continue
            key = c['context_id']
            winner = primary.setdefault(offset, key)
            if winner != key:
                aliases[key] = dict(retained=winner, document=did, page=number, target=target,
                                    marker=marker, normalized_offset=offset, reason='same_pdf_occurrence')
    return [c for c in contexts if c['context_id'] not in aliases], aliases
