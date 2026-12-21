"""Auditable secondary retrieval. Validate the document itself before indexing."""
from collections import deque
import re
from .retrieval import pdf_index
from .recovery import classify_html, html_to_tei, normalize, doi
from .core import parse_tei


def check_pdf(work,raw):
    index=pdf_index(raw)
    first=index['text'][:5000].lower()
    doi=work.get('external_ids',{}).get('doi','').lower()
    doi_match=bool(doi and re.search(r'(?<![\w./])'+re.escape(doi)+r'(?![\w/-])',first[:1500]))
    terms=set(re.findall('[a-z0-9]{4,}',work['title'].lower()))
    names={a['name'].lower().split()[-1] for a in work['authors'] if a.get('name')}
    if (len(index['text'])<2000 or not terms or
        sum(t in first for t in terms)<.85*len(terms) or not (doi_match or any(re.search(r'\b'+re.escape(n)+r'(?=\b|\d{1,2}(?!\w))',first) for n in names))):
        raise ValueError('unconfirmed title, authors or incomplete PDF')
    return index


def inspect_version(work, raw, source, attachments):
    """Parse one response for A's recovery controller without issuing requests."""
    if raw.startswith(b'%PDF'):
        return dict(index=check_pdf(work,raw),kind='pdf',links=[])
    page,diag=classify_html(raw,source['url'])
    if diag['page_kind'] in ('challenge','access_page'):
        return dict(kind=diag['page_kind'],error=diag['page_kind'],links=[])
    links=list(dict.fromkeys(diag['redirects']+diag['pdf_urls']+list(attachments(raw,source['url']))))[:4]
    try:
        index=parse_tei(html_to_tei(page,work,diag))
        return dict(index=index,kind=diag['page_kind'],links=links)
    except ValueError as error:
        # A landing page may provide a valid PDF link without a structured body.
        # A declared conflicting identity invalidates its attachments too.
        expected_doi=doi(work.get('external_ids',{}).get('doi'))
        mismatch=bool(diag.get('declared_title') and
                      normalize(diag['declared_title'])!=normalize(work['title']))
        mismatch |= bool(expected_doi and diag.get('declared_doi') and
                         doi(diag['declared_doi'])!=expected_doi)
        failure='html_identity_mismatch' if mismatch else (
            'html_metadata_incomplete' if str(error)=='html_identity_mismatch' else str(error))
        return dict(kind=diag['page_kind'],error=failure,
                    links=[] if mismatch else links)


def investigate(work, fetch, discover, attachments, limit=12, excluded=(), hints=()):
    trace=[]
    queue=deque((url,'reviewed_public_source') for url in hints)
    searched=False
    seen=set()
    while (queue or not searched) and len(seen)<limit:
        if not queue:
            links,metadata=discover(work,fetch)
            searched=True
            trace.extend(metadata)
            queue.extend(links.items())
            if not queue:
                break
        url,reason=queue.popleft()
        if url in seen:
            continue
        seen.add(url)
        entry=dict(url=url,reason=reason)
        trace.append(entry)
        try:
            row,raw=fetch(url)
            entry.update(status=row['status'],source=row['id'],final_url=row['url'])
            if row['status']!=200 or not raw:
                entry['error']='empty' if not raw else 'access_or_http_error'
                continue
            if row['sha256'] in excluded:
                entry['error']='duplicate_document'
                continue
            if raw.startswith(b'%PDF'):
                index=check_pdf(work,raw)
            else:
                for link in list(attachments(raw,row['url']))[:4]:
                    queue.appendleft((link,'repository_attachment'))
                page,diag=classify_html(raw,row['url'])
                entry['kind']=diag.get('page_kind')
                index=parse_tei(html_to_tei(page,work,diag))
            return dict(trace=trace,status='parsed',index=index,source=row)
        except Exception as e:
            entry['error']=str(e)[:90] if isinstance(e,ValueError) else type(e).__name__
    reason='budget' if queue else 'duplicate_only' if any(x.get('error')=='duplicate_document' for x in trace) else 'no_verified_fulltext'
    if any(x.get('error') in ('LookupError','cache_miss') for x in trace):
        reason='cache_miss'
    return dict(trace=trace,status=reason)
