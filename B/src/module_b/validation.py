from pathlib import Path
from .core import read, records, digest, load_a, TABLES, parse_tei, match_entries
from .citation_links import conflicts


def validate(a_path, package):
    root = Path(package).resolve()
    errors = []
    def check(ok, message):
        if not ok:
            errors.append(message)
    def asset(rel):
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            raise ValueError('unsafe or missing asset: ' + rel)
        return p
    try:
        a, works = load_a(a_path)
        manifest = read(root/'manifest.json')
        check(manifest['schema_version']=='1.0.0' and manifest['module']=='B', 'manifest version/module')
        check(digest(Path(a_path).read_bytes())==manifest['input_files'][0]['sha256'], 'A input hash')
        check(digest(asset('effective_config.json').read_bytes())==manifest['config_sha256'], 'config hash')
        for rel, sha in manifest['artifact_hashes'].items():
            check(digest(asset(rel).read_bytes())==sha, 'artifact hash: '+rel)
        tables = {n: records(root, n) for n in TABLES}
        for name, rows in tables.items():
            for row in rows:
                check(row.get('schema_version')=='1.0.0' and bool(row.get('run_id')), 'record metadata: '+name)
        candidates = {c['candidate_id']: c for c in a['candidates']}
        states = tables['candidate_status']
        check(len(states)==len(candidates) and {s['candidate_id'] for s in states}==set(candidates), 'candidate coverage/duplicates')
        docs = {d['document_id']:d for d in tables['documents']}
        contexts = {c['context_id']:c for c in tables['contexts']}
        attempts = {t['attempt_id']:t for t in tables['acquisition_attempts']}
        check(len(docs)==len(tables['documents']), 'duplicate document')
        check(len(contexts)==len(tables['contexts']), 'duplicate context')
        for d in docs.values():
            check(d['work_id'] in works, 'document work')
            check(digest(asset(d['file_path']).read_bytes())==d['sha256'], 'document hash')
            if d['media_type']=='application/pdf':
                check(d['page_count']>0, 'PDF metadata')
            else:
                check(d['media_type'] in ('application/xml','text/html') and d['page_count'] is None, 'structured document metadata')
            check(d['parse_status'] in ('parsed','parse_failed'), 'parse status')
            if d['parse_status']=='parsed':
                asset(d['canonical_text_path']); asset(d['structured_path']); asset(d['index_path'])
        for c in contexts.values():
            a_candidate = candidates[c['candidate_id']]
            d = docs[c['document_id']]
            check(c['target_work_id']==a_candidate['target_work_id'] and c['citing_work_id']==a_candidate['citing_work_id']==d['work_id'], 'context work mismatch')
            value = asset(d['canonical_text_path']).read_text(encoding='utf-8')
            check(0 <= c['span_start'] < c['span_end'] <= len(value) and value[c['span_start']:c['span_end']]==c['quote'], 'quote/span')
            loc = c['location']
            if d['media_type']=='application/pdf':
                check(loc['kind']=='pdf' and 1 <= loc['page_start'] <= loc['page_end'] <= d['page_count'], 'page range')
            else:
                check(loc['kind']=='html' and loc['page_start'] is None and loc['page_end'] is None
                      and bool(loc['section'] or loc['paragraph_id']), 'structured location')
            check(c['text_basis']=='parser_canonical_text', 'text basis')
            if c['citation_link_status']=='verified':
                check(c['bibliography_entry']['entry_id']==c['callout']['bibliography_entry_id'] and c['bibliography_entry']['target_match_basis']!='unresolved', 'bibliography link')
                parsed = parse_tei(asset(d['structured_path']).read_bytes())
                check(parsed['text']==value, 'canonical differs from TEI')
                matches = match_entries(parsed, works[c['target_work_id']])
                check(len(matches)==1 and matches[0][0]['entry_id']==c['bibliography_entry']['entry_id'], 'target bibliography mismatch')
                check(any('#'+str(c['bibliography_entry']['entry_id']) in r['targets'] and
                          c['span_start'] <= r['block']['start'] and r['block']['end'] <= c['span_end']
                          and not conflicts(parsed, r, matches[0][0], works[c['target_work_id']])
                          for r in parsed['refs']), 'callout absent from context')
            if c['parent_context_id']:
                check(c['parent_context_id'] in contexts, 'parent context')
        for s in states:
            original = candidates[s['candidate_id']]
            check(s['target_work_id']==original['target_work_id'] and s['citing_work_id']==original['citing_work_id'], 'status A IDs')
            check(s['status'] in ('not_attempted','fulltext_missing','parse_failed','citation_not_found','context_unresolved','context_ready'), 'candidate status')
            check(all(x in docs and docs[x]['work_id']==s['citing_work_id'] for x in s['document_ids']), 'status documents')
            check(all(x in contexts and contexts[x]['candidate_id']==s['candidate_id'] for x in s['context_ids']), 'status contexts')
            check(all(x in attempts for x in s['attempt_ids']), 'status attempts')
            if s['status']=='context_ready':
                check(any(contexts[x]['citation_link_status']=='verified' for x in s['context_ids']), 'ready without verified context')
    except (KeyError, ValueError, OSError, TypeError) as exc:
        errors.append(str(exc))
    return errors
