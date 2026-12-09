"""Auditable source enrichment; keep the original candidate sample and IDs intact."""
from pathlib import Path
from urllib.parse import urlsplit
import json
import re
import hashlib
import shutil

from .models import Handoff
from .normalize import doi_norm, norm
from .transport import Transport, DiscoveryError, now


def location_urls(work):
    """Only use URLs explicitly supplied by metadata, never guess publisher PDFs."""
    urls = []
    locations = work.get('locations') or []
    for extra in ('best_oa_location', 'primary_location'):
        if work.get(extra):
            locations = [*locations, work[extra]]
    for loc in locations:
        if loc.get('pdf_url'):
            urls.append(loc['pdf_url'])
        landing = loc.get('landing_page_url') or ''
        match = re.search(r'arxiv\.org/(?:abs|pdf)/([^?#]+)', landing)
        if match:
            urls.append('https://arxiv.org/pdf/' + re.sub(r'\.pdf$', '', match[1]))
        # ACL Anthology declares an article landing URL with a stable PDF sibling.
        if urlsplit(landing).hostname == 'aclanthology.org':
            urls.append(landing.rstrip('/') + '.pdf')
    return sorted({u for u in urls if urlsplit(u).scheme == 'https'})


def enrich(handoff, out, cache, *, offline=False, catalog=None):
    original = Path(handoff)
    data = Handoff.model_validate_json(original.read_text(encoding='utf-8'))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    http = Transport(cache, offline=offline, max_requests=150, max_seconds=1200, interval=0.3)
    audit = []
    catalog_path = Path(catalog) if catalog else None
    supplements = json.loads(catalog_path.read_text(encoding='utf-8')) if catalog else []
    before = sum(bool(w.fulltext_urls) for w in data.citing_works)
    for work in data.citing_works:
        doi = work.external_ids.get('doi')
        event = dict(work_id=work.work_id, title=work.title, before=list(work.fulltext_urls),
                     status='no_doi', added=[], error=None)
        if doi:
            try:
                raw, prov = http.fetch('https://api.openalex.org/works/https://doi.org/' + doi,
                                       source='openalex_fulltext_locations')
                if doi_norm(raw.get('doi')) != doi_norm(doi) or norm(raw.get('title')) != norm(work.title):
                    event['status'] = 'metadata_mismatch'
                else:
                    added = sorted(set(location_urls(raw)) - set(work.fulltext_urls))
                    work.fulltext_urls = sorted(set(work.fulltext_urls + added))
                    work.versions += [dict(url=u, status='not_fetched', source='openalex_location') for u in added]
                    work.provenance.append(prov)
                    event.update(status='matched', added=added, metadata_url=prov.url)
            except DiscoveryError as exc:
                event.update(status='lookup_failed', error=str(exc))
            if not work.fulltext_urls:
                try:
                    cr, prov = http.fetch('https://api.crossref.org/works/' + doi,
                                          source='crossref_fulltext_links')
                    item = cr['message']
                    titles = item.get('title') or []
                    if doi_norm(item.get('DOI')) == doi_norm(doi) and any(norm(t) == norm(work.title) for t in titles):
                        found = [x['URL'] for x in item.get('link', [])
                                 if x.get('content-type') == 'application/pdf' and x.get('URL', '').startswith('https://')]
                        added = sorted(set(found) - set(work.fulltext_urls))
                        work.fulltext_urls += added
                        work.versions += [dict(url=u, status='not_fetched', source='crossref_link') for u in added]
                        work.provenance.append(prov)
                        event['added'] += added
                        event['crossref_status'] = 'matched'
                    else:
                        event['crossref_status'] = 'metadata_mismatch'
                except DiscoveryError as exc:
                    event['crossref_error'] = str(exc)
        for source in supplements:
            if doi_norm(source['doi']) == doi_norm(doi) and norm(source['title']) == norm(work.title):
                from .models import Provenance
                added = sorted(set(source['pdf_urls']) - set(work.fulltext_urls))
                work.fulltext_urls += added
                work.versions += [dict(url=u, status='not_fetched', source='reviewed_source_catalog') for u in added]
                work.provenance.append(Provenance(source='reviewed_source_catalog', url=source['source_url'],
                    retrieved_at=source['checked_at'], sha256=hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
                    cache_key='source_catalog', retrieval_mode='cache'))
                event['added'] += added
                event['catalog_source'] = source['source_url']
                event['catalog_discovery'] = 'Manually researched source hints, not automatic web search'
        audit.append(event)
        print(work.title[:65], event['status'], len(event['added']), flush=True)
    data.run_id = out.name
    # Preserve record IDs and original record run IDs; the new snapshot manifest links inputs.
    (out/'handoff.json').write_text(data.model_dump_json(indent=2), encoding='utf-8')
    (out/'source_audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = dict(created_at=now(), input='lin_zhouhan_final/raw/handoff.json', candidates=len(data.candidates),
                   before_with_urls=before, after_with_urls=sum(bool(w.fulltext_urls) for w in data.citing_works),
                   added_urls=sum(len(e['added']) for e in audit), network_calls=http.calls,
                   note='URLs are discovery hints; only B download/parse establishes usable fulltext.')
    (out/'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    sources = out/'sources'
    sources.mkdir()
    if catalog_path:
        shutil.copyfile(catalog_path, sources/'catalog.json')
    for key in http.used:
        for suffix in ('.body', '.json'):
            shutil.copyfile(Path(cache)/(key+suffix), sources/(key+suffix))
    manifest = dict(module='A_fulltext_enrichment', schema_version='1.0.0',
                    input_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
                    handoff_sha256=hashlib.sha256((out/'handoff.json').read_bytes()).hexdigest(),
                    data_kind='real', sources=list(http.used.values()),
                    code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (out/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary
