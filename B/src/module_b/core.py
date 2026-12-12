import hashlib
import json
import os
import re
import shutil
import unicodedata
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
import requests
from lxml import etree as ET
from .citation_links import annotate_refs, conflicts

NS = {'t': 'http://www.tei-c.org/ns/1.0'}
XML_ID = '{http://www.w3.org/XML/1998/namespace}id'
TABLES = ('documents', 'contexts', 'candidate_status', 'acquisition_attempts', 'trace')


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stable(*parts):
    return digest(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode())[:24]


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def records(root, name):
    return [json.loads(s) for s in (Path(root) / 'raw' / (name + '.jsonl')).read_text(encoding='utf-8').splitlines() if s.strip()]


def norm(s):
    return re.sub(r'[^a-z0-9]', '', unicodedata.normalize('NFKD', s).lower())


def text(node):
    return ' '.join(''.join(node.itertext()).split())


def parse_tei(data):
    root = ET.fromstring(data, parser=ET.XMLParser(resolve_entities=False, no_network=True))
    canonical, blocks, refs = '', [], []
    for i, p in enumerate(root.xpath('//t:text/t:body//t:p', namespaces=NS)):
        value = text(p)
        if not value:
            continue
        start = len(canonical)
        canonical += value + '\n\n'
        heads = p.xpath('ancestor::t:div[1]/t:head', namespaces=NS)
        section = text(heads[0]) if heads else None
        div = p.xpath('ancestor::t:div[1]', namespaces=NS)
        section_id = root.getroottree().getpath(div[0]) if div else 'body'
        coords = [p.get('coords', '')] + p.xpath('.//@coords')
        block_pages = sorted({int(c.split(',')[0]) for coord in coords for c in coord.split(';') if c and c.split(',')[0].isdigit()})
        block = dict(start=start, end=start+len(value), paragraph_id=f'p{i}', section=section, section_id=section_id, pages=block_pages)
        blocks.append(block)
        paragraph_refs = []
        for ref in p.xpath('.//t:ref[@type="bibr"]', namespaces=NS):
            coords = ref.get('coords', '') or p.get('coords', '')
            pages = [int(c.split(',')[0]) for c in coords.split(';') if c and c.split(',')[0].isdigit()]
            paragraph_refs.append(dict(block=block, targets=ref.get('target', '').split(), marker=text(ref), pages=pages))
        annotate_refs(value, paragraph_refs)
        refs.extend(paragraph_refs)
    bib = []
    for b in root.xpath('//t:listBibl/t:biblStruct', namespaces=NS):
        titles = b.xpath('.//t:title[@level="a"]', namespaces=NS) or b.xpath('.//t:title', namespaces=NS)
        bib.append(dict(entry_id=b.get(XML_ID), raw_text=text(b), title=text(titles[0]) if titles else '',
                        ids=[text(x).lower() for x in b.xpath('.//t:idno', namespaces=NS)],
                        surnames=[norm(text(x)) for x in b.xpath('.//t:author//t:surname', namespaces=NS)],
                        years=sorted(set(re.findall(r'\b(?:19|20)\d{2}\b', ' '.join(
                            text(x) + ' ' + x.get('when', '') for x in b.xpath('.//t:date', namespaces=NS)))))))
    return dict(text=canonical, blocks=blocks, refs=refs, bibliography=bib)


def match_entries(parsed, target):
    result = []
    ids = [str(v).lower() for k, v in target.get('external_ids', {}).items() if k.lower() in ('doi', 'arxiv')]
    names = {norm(a['name'].split()[-1]) for a in target.get('authors', []) if a.get('name')}
    for b in parsed['bibliography']:
        basis = None
        for identifier in ids:
            if identifier in b['ids']:
                basis = 'doi' if identifier.startswith('10.') else 'arxiv'
        if not basis and norm(b['title']) == norm(target['title']) and len(norm(b['title'])) > 15 and names.intersection(b['surnames']):
            basis = 'title_authors'
        if basis:
            result.append((b, basis))
    return result


def extract(parsed, candidate, target, doc):
    contexts = []
    matches = match_entries(parsed, target)
    if len(matches) != 1:
        return [], 'context_unresolved' if matches else 'citation_not_found'
    entry, basis = matches[0]
    for ref in parsed['refs']:
        if '#' + str(entry['entry_id']) not in ref['targets']:
            continue
        b = ref['block']
        pages = b['pages'] or ref['pages']
        is_pdf = doc.get('media_type', 'application/pdf') == 'application/pdf'
        if is_pdf and (not pages or min(pages) < 1 or max(pages) > doc['page_count']):
            continue
        start, end = b['start'], b['end']
        issues = conflicts(parsed, ref, entry, target)
        is_group = ref.get('is_group', len(ref['targets']) > 1)
        marker = ref.get('group_marker', ref['marker']) if is_group else ref['marker']
        members = [dict(entry_id=x['entry_id'], title=x['title']) for x in parsed['bibliography']
                   if '#' + str(x['entry_id']) in ref.get('group_targets', ref['targets'])]
        contexts.append(dict(context_id='CTX_' + stable(doc['document_id'], candidate['candidate_id'], start, end, marker, 'v2'),
            candidate_id=candidate['candidate_id'], target_work_id=candidate['target_work_id'], citing_work_id=candidate['citing_work_id'],
            document_id=doc['document_id'], parent_context_id=None, context_scope='paragraph', citation_link_status='ambiguous' if issues else 'verified',
            bibliography_entry=dict(entry_id=entry['entry_id'], raw_text=entry['raw_text'], target_match_basis=basis),
            callout=dict(marker=marker, bibliography_entry_id=entry['entry_id']),
            citation_group=dict(is_group=is_group, marker=marker, members=members,
                                target_entry_id=entry['entry_id'], membership_complete=False),
            link_diagnostics=issues,
            quote=parsed['text'][start:end], span_start=start, span_end=end, text_basis='parser_canonical_text',
            location=dict(kind='pdf' if is_pdf else 'html', page_start=min(pages) if is_pdf else None,
                          page_end=max(pages) if is_pdf else None, section=b['section'], paragraph_id=b['paragraph_id'], bbox=None),
            extraction_warnings=['Parser reading order and physical page range require visual review.'] +
                (['Grouped citation: semantic attribution requires review.'] if is_group else []) + issues))
    contexts = list({c['context_id']: c for c in contexts}.values())
    return contexts, 'context_ready' if any(c['citation_link_status']=='verified' for c in contexts) else 'context_unresolved'


def load_a(path):
    a = read(path)
    works = {w['work_id']: w for w in a['representatives'] + a['citing_works']}
    ids = [c['candidate_id'] for c in a['candidates']]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate A candidate')
    for c in a['candidates']:
        if c['target_work_id'] not in works or c['citing_work_id'] not in works:
            raise ValueError('dangling A work')
    return a, works


def urls(work):
    values = list(work.get('fulltext_urls', []))
    arxiv = work.get('external_ids', {}).get('arxiv')
    if arxiv:
        values.append('https://arxiv.org/pdf/' + arxiv)
    return list(dict.fromkeys(values))


def _acquire_pdf(work, candidates, cfg, out, offline, excluded=()):
    cache = Path(cfg['cache_dir'])
    cache.mkdir(parents=True, exist_ok=True)
    attempts, docs = [], []
    for url in urls(work):
        item = dict(attempt_id='ATT_' + uuid.uuid4().hex, work_id=work['work_id'], candidate_ids=candidates,
                    url=url, started_at=now(), status='failed', error_code=None, document_id=None)
        key = cache / stable(url)
        try:
            if key.with_suffix('.json').exists():
                meta = read(key.with_suffix('.json'))
                data = key.with_suffix('.pdf').read_bytes()
                if digest(data) != meta['sha256']:
                    raise ValueError('cache_hash_mismatch')
                mode = 'cache'
            else:
                if offline:
                    raise ValueError('cache_miss')
                with requests.get(url, timeout=cfg.get('timeout', 45), stream=True) as response:
                    response.raise_for_status()
                    chunks, size = [], 0
                    for chunk in response.iter_content(65536):
                        size += len(chunk)
                        if size > cfg.get('max_bytes', 50000000):
                            raise ValueError('document_too_large')
                        chunks.append(chunk)
                    data = b''.join(chunks)
                    meta = dict(final_url=response.url, retrieved_at=now(), sha256=digest(data))
                if not data.startswith(b'%PDF-'):
                    raise ValueError('not_pdf_or_unsupported_html')
                with pymupdf.open(stream=data, filetype='pdf') as pdf:
                    if pdf.page_count < 1:
                        raise ValueError('empty_pdf')
                key.with_suffix('.pdf').write_bytes(data)
                write(key.with_suffix('.json'), meta)
                mode = 'network'
            docid = 'DOC_' + digest(data)
            if docid in excluded:
                raise ValueError('excluded_document')
            rel = 'assets/' + digest(data)
            (out / (rel + '.pdf')).write_bytes(data)
            with pymupdf.open(stream=data, filetype='pdf') as pdf:
                count = pdf.page_count
            doc = dict(document_id=docid, work_id=work['work_id'], source_url=url, **meta, media_type='application/pdf',
                version_label=None, file_path=rel+'.pdf', page_count=count, parse_status='parse_failed',
                parser=dict(name='GROBID', version=cfg.get('parser_version', 'unknown'), config_sha256=digest(json.dumps(cfg, sort_keys=True).encode())),
                canonical_text_path=None, structured_path=None,
                provenance=[dict(source='A_fulltext_or_arxiv', url=url, retrieved_at=meta['retrieved_at'], sha256=meta['sha256'], retrieval_mode=mode)])
            try:
                tei_cache = cache / (digest(data) + '.tei.xml')
                if tei_cache.exists():
                    tei = tei_cache.read_bytes()
                    if digest(tei) != read(tei_cache.with_suffix('.hash.json'))['sha256']:
                        raise ValueError('tei_cache_hash_mismatch')
                else:
                    if offline:
                        raise ValueError('cache_miss_tei')
                    response = requests.post(cfg['grobid_url'].rstrip('/')+'/api/processFulltextDocument',
                        files={'input': ('document.pdf', data, 'application/pdf')},
                        data=[('teiCoordinates', x) for x in ('ref', 'p', 's')] + [('segmentSentences', '1')], timeout=cfg.get('parse_timeout', 300))
                    response.raise_for_status()
                    tei = response.content
                    parse_tei(tei)
                    tei_cache.write_bytes(tei)
                    write(tei_cache.with_suffix('.hash.json'), dict(sha256=digest(tei)))
                parsed = parse_tei(tei)
                if not parsed['blocks']:
                    raise ValueError('empty_body')
                (out / (rel+'.tei.xml')).write_bytes(tei)
                (out / (rel+'.txt')).write_text(parsed['text'], encoding='utf-8')
                write(out / (rel+'.index.json'), parsed)
                doc.update(parse_status='parsed', canonical_text_path=rel+'.txt', structured_path=rel+'.tei.xml', index_path=rel+'.index.json')
            except (ValueError, OSError, requests.RequestException, ET.XMLSyntaxError) as exc:
                doc['parse_error'] = type(exc).__name__ + ': ' + str(exc)[:300]
            docs.append(doc)
            item.update(status='succeeded', document_id=docid)
        except (ValueError, OSError, requests.RequestException) as exc:
            item['error_code'] = type(exc).__name__ + ': ' + str(exc)[:300]
        item['finished_at'] = now()
        attempts.append(item)
        if docs and docs[-1]['parse_status'] == 'parsed':
            break
    return docs, attempts


def acquire(work, candidates, cfg, out, offline, excluded=()):
    docs, attempts = _acquire_pdf(work, candidates, cfg, out, offline, excluded)
    if not cfg.get('recovery', {}).get('enabled') or any(d['parse_status']=='parsed' for d in docs):
        return docs, attempts
    from .recovery import recover
    extra, log = recover(work, candidates, cfg, out, offline, set(excluded) | {d['document_id'] for d in docs})
    return docs + extra, attempts + log


def finish(out, a_path, cfg, tables, runid):
    for name, rows in tables.items():
        for row in rows:
            row.setdefault('schema_version', '1.0.0')
            row.setdefault('run_id', runid)
        (out / 'raw' / (name+'.jsonl')).write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows), encoding='utf-8')
    counts = dict(Counter(s['status'] for s in tables['candidate_status']))
    coverage = dict(candidate_count=len(tables['candidate_status']), status_counts=counts,
        independent_document_work_count=len({d['work_id'] for d in tables['documents']}),
        parsed_document_count=sum(d['parse_status']=='parsed' for d in tables['documents']),
        located_edge_count=counts.get('context_ready', 0))
    write(out/'raw/coverage.json', coverage)
    saved_cfg = dict(cfg)
    try:
        saved_cfg['cache_dir'] = os.path.relpath(Path(cfg['cache_dir']).resolve(), out.resolve()).replace('\\', '/')
    except ValueError:
        # Windows cannot express a relative path across drives. A moved package
        # remains self-contained; alternate acquisition can build a fresh cache.
        saved_cfg['cache_dir'] = 'cache'
    write(out/'effective_config.json', saved_cfg)
    shutil.copyfile(a_path, out/'assets/a_handoff.json')
    status = 'completed' if counts.get('context_ready', 0)==coverage['candidate_count'] else 'partial'
    artifacts = {str(p.relative_to(out)).replace('\\', '/'): digest(p.read_bytes()) for p in out.rglob('*') if p.is_file() and p.name != 'manifest.json'}
    source = b''.join(p.read_bytes() for p in sorted(Path(__file__).parent.glob('*.py')))
    write(out/'manifest.json', dict(module='B', schema_version='1.0.0', run_id=runid, created_at=now(),
        code_version_or_sha256=digest(source), config_sha256=digest((out/'effective_config.json').read_bytes()),
        upstream_runs=[read(a_path)['run_id']], input_files=[dict(path='assets/a_handoff.json', sha256=digest(Path(a_path).read_bytes()))],
        data_kind=cfg.get('data_kind', 'real'), status=status,
        artifact_index={name:'raw/'+name+'.jsonl' for name in TABLES} | {'coverage':'raw/coverage.json', 'effective_config':'effective_config.json'},
        artifact_hashes=artifacts, errors=[]))
    return 0 if status=='completed' else 2


def create_out(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    for name in ('raw', 'assets', 'verification'):
        (out/name).mkdir()
    return out


def reextract(a_path, package, out):
    """Rebuild links from a hash-checked portable package without network/cache."""
    source = Path(package)
    meta = read(source/'manifest.json')
    if digest(Path(a_path).read_bytes()) != meta['input_files'][0]['sha256']:
        raise ValueError('A input hash mismatch')
    for rel, sha in meta['artifact_hashes'].items():
        path = (source/rel).resolve()
        if not path.is_relative_to(source.resolve()) or digest(path.read_bytes()) != sha:
            raise ValueError('input artifact mismatch: '+rel)
    out = create_out(out)
    shutil.copytree(source/'assets', out/'assets', dirs_exist_ok=True)
    tables = {name: records(source, name) for name in TABLES}
    tables['contexts'] = []
    a, works = load_a(a_path)
    candidates = {c['candidate_id']:c for c in a['candidates']}
    docs = {d['document_id']:d for d in tables['documents']}
    parsed = {}
    for did, doc in docs.items():
        if doc['parse_status']=='parsed':
            parsed[did] = parse_tei((out/doc['structured_path']).read_bytes())
            write(out/doc['index_path'], parsed[did])
            (out/doc['canonical_text_path']).write_text(parsed[did]['text'], encoding='utf-8', newline='')
    runid = 'b_'+uuid.uuid4().hex
    for row in tables['candidate_status']:
        candidate = candidates[row['candidate_id']]
        contexts, state = [], row['status']
        for did in row['document_ids']:
            if did in parsed:
                found, state = extract(parsed[did], candidate, works[candidate['target_work_id']], docs[did])
                contexts.extend(found)
        if contexts:
            state = 'context_ready' if any(c['citation_link_status']=='verified' for c in contexts) else 'context_unresolved'
        row.update(context_ids=[c['context_id'] for c in contexts], status=state, reason_code=state, run_id=runid)
        tables['contexts'].extend(contexts)
    cfg = read(source/'effective_config.json')
    cfg['cache_dir'] = str((source/cfg['cache_dir']).resolve())
    return finish(out, a_path, cfg, tables, runid)


def run(a_path, config, out, offline=False):
    a, works = load_a(a_path)
    cfg = read(config)
    cfg['cache_dir'] = str((Path(config).resolve().parent / cfg.get('cache_dir', '../cache/module_b')).resolve())
    out = create_out(out)
    tables = {name: [] for name in TABLES}
    runid = 'b_' + uuid.uuid4().hex
    for wid in dict.fromkeys(c['citing_work_id'] for c in a['candidates']):
        candidates = [c for c in a['candidates'] if c['citing_work_id']==wid]
        print('Processing', works[wid]['title'], flush=True)
        docs, attempts = acquire(works[wid], [c['candidate_id'] for c in candidates], cfg, out, offline)
        tables['documents'].extend(docs)
        tables['acquisition_attempts'].extend(attempts)
        for c in candidates:
            contexts, state = [], 'parse_failed' if docs else 'fulltext_missing'
            for doc in docs:
                if doc['parse_status']=='parsed':
                    found, state = extract(read(out/doc['index_path']), c, works[c['target_work_id']], doc)
                    contexts.extend(found)
            tables['contexts'].extend(contexts)
            tables['candidate_status'].append(dict(candidate_id=c['candidate_id'], target_work_id=c['target_work_id'], citing_work_id=wid,
                document_ids=[d['document_id'] for d in docs], context_ids=[x['context_id'] for x in contexts], status=state,
                reason_code=state if attempts else 'no_fulltext_urls', attempt_ids=[x['attempt_id'] for x in attempts]))
        tables['trace'].append(dict(event='work_processed', work_id=wid, timestamp=now()))
    return finish(out, a_path, cfg, tables, runid)
