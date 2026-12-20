import shutil
import uuid
from pathlib import Path
from .core import read, write, records, load_a, now, stable, TABLES, finish, extract, acquire
from .validation import validate


def execute_tool(request, a_path, package, out, offline=False):
    errors = validate(a_path, package)
    if errors:
        raise ValueError(str(errors))
    req = read(request)
    source, out = Path(package), Path(out)
    if out.exists():
        raise ValueError('output exists')
    shutil.copytree(source, out)
    tables = {n: records(out, n) for n in TABLES}
    cfg = read(out/'effective_config.json')
    cfg['cache_dir'] = str((source.resolve()/cfg['cache_dir']).resolve())
    runid = 'b_' + uuid.uuid4().hex
    result = dict(schema_version='1.0.0', run_id=runid, request_id=req['request_id'], action=req['action'], producer_module='B',
        status='failed', output_package_path='.', result_refs=dict(document_ids=[], context_ids=[], identity_evidence_ids=[]),
        error_code=None, message=None, started_at=now())
    previous = next((t for t in tables['trace'] if t.get('request_id')==req['request_id']), None)
    try:
        if previous:
            result.update(previous['result'])
        elif req['action']=='expand_context':
            args = req['args']
            context = next(c for c in tables['contexts'] if c['context_id']==args['context_id'])
            if context['candidate_id']!=req['candidate_id'] or args['scope'] not in ('paragraph','section'):
                raise ValueError('invalid expansion request')
            doc = next(d for d in tables['documents'] if d['document_id']==context['document_id'])
            parsed = read(out/doc['index_path'])
            block = next(b for b in parsed['blocks'] if b['paragraph_id']==context['location']['paragraph_id'])
            blocks = [b for b in parsed['blocks'] if b['section_id']==block['section_id']] if args['scope']=='section' else [block]
            start, end = min(b['start'] for b in blocks), max(b['end'] for b in blocks)
            if not (start <= context['span_start'] and end >= context['span_end']) or (start==context['span_start'] and end==context['span_end']):
                raise ValueError('no_additional_context')
            c = dict(context, context_id='CTX_'+stable(context['context_id'], args['scope'], start, end), parent_context_id=context['context_id'],
                context_scope=args['scope'], span_start=start, span_end=end, quote=parsed['text'][start:end], run_id=runid)
            pages = [page for b in blocks for page in b.get('pages', [])]
            if doc['media_type']=='application/pdf' and not pages:
                raise ValueError('section_coordinates_missing')
            c['location'] = dict(context['location'], page_start=min(pages) if pages else None, page_end=max(pages) if pages else None)
            equivalent=next((old for old in tables['contexts'] if
                old['candidate_id']==c['candidate_id'] and old['document_id']==c['document_id'] and
                old['span_start']==start and old['span_end']==end and old['context_scope']==c['context_scope']),None)
            if equivalent:
                c=equivalent
            else:
                tables['contexts'].append(c)
                next(s for s in tables['candidate_status'] if s['candidate_id']==c['candidate_id'])['context_ids'].append(c['context_id'])
            result.update(status='succeeded', result_refs=dict(document_ids=[doc['document_id']], context_ids=[c['context_id']], identity_evidence_ids=[]))
        elif req['action']=='find_alternate_version':
            a, works = load_a(a_path)
            args = req['args']
            candidate = next(c for c in a['candidates'] if c['candidate_id']==req['candidate_id'])
            if args['candidate_id']!=req['candidate_id'] or args['work_id']!=candidate['citing_work_id']:
                raise ValueError('candidate/work mismatch')
            excluded = set(args['exclude_document_ids']) | {d['document_id'] for d in tables['documents'] if d['work_id']==args['work_id']}
            docs, attempts = acquire(works[args['work_id']], [candidate['candidate_id']], cfg, out, offline, excluded)
            tables['documents'].extend(docs); tables['acquisition_attempts'].extend(attempts)
            s = next(s for s in tables['candidate_status'] if s['candidate_id']==candidate['candidate_id'])
            s['document_ids'].extend(d['document_id'] for d in docs)
            s['attempt_ids'].extend(t['attempt_id'] for t in attempts)
            for d in docs:
                if d['parse_status']=='parsed':
                    contexts, state = extract(read(out/d['index_path']), candidate, works[candidate['target_work_id']], d)
                    tables['contexts'].extend(contexts)
                    s['context_ids'].extend(c['context_id'] for c in contexts)
                    if s['status']!='context_ready':
                        s['status']=state; s['reason_code']=state
            result.update(status='succeeded' if docs else ('cache_miss' if offline else 'failed'),
                result_refs=dict(document_ids=[d['document_id'] for d in docs], context_ids=s['context_ids'], identity_evidence_ids=[]))
            if not docs:
                result['error_code']='no_new_version'
        else:
            result.update(status='unsupported', error_code='unsupported_action')
    except (KeyError, ValueError, StopIteration) as exc:
        result.update(status='failed', error_code=str(exc) or 'unknown_record')
    result['finished_at']=now()
    tables['trace'].append(dict(event='tool', request_id=req['request_id'], result=result))
    write(out/'tool_result.json', result)
    finish(out, a_path, cfg, tables, runid)
    return 0 if result['status']=='succeeded' else 2
