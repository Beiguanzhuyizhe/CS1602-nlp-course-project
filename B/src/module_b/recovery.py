"""Bounded, source-aware recovery. Abstract and access pages never count as fulltext."""
import json
import re
import time
from collections import deque
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlencode

import requests
from lxml import etree as ET, html

TEI = 'http://www.tei-c.org/ns/1.0'


def tx(node):
    return ' '.join(' '.join(node.itertext()).split())


def normalize(value):
    return re.sub(r'[^a-z0-9]', '', (value or '').lower())


def doi(value):
    return re.sub(r'^https?://(?:dx\.)?doi.org/', '', value or '', flags=re.I).lower()


def classify_html(content, base):
    if not content.strip():
        raise ValueError('empty_response_body')
    page = html.fromstring(content, base_url=base)
    titles = page.xpath('//title/text()')
    title = titles[0].strip() if titles else ''
    meta = {n.get('name', '').lower(): n.get('content', '') for n in page.xpath('//meta[@name]')}
    pdfs = [urljoin(base, meta['citation_pdf_url'])] if meta.get('citation_pdf_url') else []
    # Follow declared navigation, not JavaScript execution or login/challenge forms.
    links = page.xpath('//meta[translate(@http-equiv,"REFSH","refsh")="refresh"]/@content')
    redirects = []
    for value in links:
        m = re.search(r'url\s*=\s*[\'"]?([^\'";]+)', value, re.I)
        if m:
            redirects.append(urljoin(base, m[1].strip()))
    if title.casefold() == 'redirecting':
        redirects += [urljoin(base, u) for u in page.xpath('//a[@href]/@href')
                      if 'sciencedirect.com/' in u]
    text = tx(page).casefold()
    if any(s in title.casefold() for s in ('access denied', 'just a moment', 'captcha')):
        kind = 'challenge'
    elif any(s in text for s in ('access this article', 'buy now', 'purchase this article')):
        kind = 'access_page'
    elif redirects:
        kind = 'redirect_page'
    else:
        kind = 'article_or_abstract'
    return page, dict(page_title=title, page_kind=kind, declared_doi=meta.get('citation_doi'),
                      declared_title=meta.get('citation_title'), pdf_urls=pdfs, redirects=redirects)


def jats_to_tei(content, work):
    root = ET.fromstring(content, ET.XMLParser(resolve_entities=False, no_network=True))
    for node in root.iter():
        if isinstance(node.tag,str):
            node.tag=ET.QName(node).localname
    articles = root.xpath('//*[local-name()="article"]')
    article = articles[0] if articles else root
    front = article.find('front')
    if front is None:
        raise ValueError('not_jats_fulltext')
    title = ' '.join(tx(n) for n in front.xpath('.//article-title'))
    ids = [doi(tx(n)) for n in front.xpath('.//article-id[@pub-id-type="doi"]')]
    expected = doi(work.get('external_ids', {}).get('doi'))
    if not expected or expected not in ids or normalize(title) != normalize(work.get('title')):
        raise ValueError('fulltext_identity_mismatch')
    if article.find('body') is None or not article.xpath('./body//p'):
        raise ValueError('no_article_body')
    out = ET.Element('{'+TEI+'}TEI', nsmap={None:TEI})
    text = ET.SubElement(out, '{'+TEI+'}text')
    body = ET.SubElement(text, '{'+TEI+'}body')
    sections = {}
    previous_key = None
    for i, para in enumerate(article.xpath('./body//p')):
        ancestors=para.xpath('ancestor::sec[1]')
        section_key=article.getroottree().getpath(ancestors[0]) if ancestors else 'body'
        if section_key not in sections or section_key != previous_key:
            div = ET.SubElement(body, '{'+TEI+'}div')
            heads = para.xpath('ancestor::sec[1]/title')
            ET.SubElement(div, '{'+TEI+'}head').text = tx(heads[0]) if heads else 'Body'
            sections[section_key]=div
        div=sections[section_key]
        previous_key = section_key
        p = ET.SubElement(div, '{'+TEI+'}p')
        def copy(src, dest):
            dest.text = src.text
            for child in src:
                if child.tag == 'xref' and child.get('ref-type')=='bibr':
                    node = ET.SubElement(dest, '{'+TEI+'}ref', type='bibr',
                                         target=' '.join('#'+x for x in child.get('rid','').split()))
                else:
                    node = ET.SubElement(dest, '{'+TEI+'}hi')
                copy(child, node)
                node.tail = child.tail
        copy(para, p)
    back = ET.SubElement(text, '{'+TEI+'}back')
    bib = ET.SubElement(back, '{'+TEI+'}listBibl')
    for ref in article.xpath('./back//ref-list/ref'):
        if not ref.get('id'):
            continue
        b = ET.SubElement(bib, '{'+TEI+'}biblStruct')
        b.set('{http://www.w3.org/XML/1998/namespace}id', ref.get('id'))
        analytic = ET.SubElement(b, '{'+TEI+'}analytic')
        titles = ref.xpath('.//article-title')
        ET.SubElement(analytic, '{'+TEI+'}title', level='a').text = tx(titles[0]) if titles else tx(ref)
        for surname in ref.xpath('.//surname'):
            author = ET.SubElement(analytic, '{'+TEI+'}author')
            ET.SubElement(ET.SubElement(author, '{'+TEI+'}persName'), '{'+TEI+'}surname').text = tx(surname)
        for node in ref.xpath('.//pub-id | .//ext-link'):
            value = tx(node)
            if node.get('pub-id-type')=='doi' or 'doi.org/' in value:
                ET.SubElement(b, '{'+TEI+'}idno', type='DOI').text = doi(value)
            elif 'arxiv' in value.lower():
                m = re.search(r'(\d{4}\.\d{4,5})(?:v\d+)?', value)
                if m:
                    ET.SubElement(b, '{'+TEI+'}idno', type='arXiv').text = m[1]
        # Preserve raw reference for audit without using it as an inferred title.
        ET.SubElement(b, '{'+TEI+'}note').text = tx(ref)
    return ET.tostring(out, encoding='utf-8')


def html_to_tei(page, work, diagnosis):
    """Convert explicitly structured, complete article bodies; never whole-page text."""
    if diagnosis['page_kind'] in ('access_page','challenge','redirect_page'):
        raise ValueError('html_not_open_fulltext')
    if doi(diagnosis.get('declared_doi')) != doi(work.get('external_ids',{}).get('doi')) or \
       normalize(diagnosis.get('declared_title')) != normalize(work.get('title')):
        raise ValueError('html_identity_mismatch')
    sections=page.xpath('//section[@data-title]')
    main=[s for s in sections if re.match(r'^(?:\d+[.\s]*)?(?:introduction|methods?|materials|results|discussion|conclusions?)\b',s.get('data-title',''),re.I)]
    refs=page.xpath('//*[starts-with(@id,"ref-CR")]')
    if len(main)<2 or not refs:
        raise ValueError('html_abstract_or_unsupported_layout')
    article=ET.Element('article'); front=ET.SubElement(article,'front')
    ET.SubElement(front,'article-title').text=work['title']
    ET.SubElement(front,'article-id',{'pub-id-type':'doi'}).text=work['external_ids']['doi']
    body=ET.SubElement(article,'body')
    for section in main:
        sec=ET.SubElement(body,'sec');ET.SubElement(sec,'title').text=section.get('data-title')
        for para in section.xpath('.//p'):
            # Preserve text and actual bibliography hyperlink targets.
            p=ET.SubElement(sec,'p');p.text=para.text
            def copy(src,dest):
                dest.text=src.text
                for child in src:
                    href=child.get('href','')
                    if '#ref-CR' in href:
                        node=ET.SubElement(dest,'xref',{'ref-type':'bibr','rid':href.split('#')[-1]})
                    else:
                        node=ET.SubElement(dest,'italic')
                    copy(child,node);node.tail=child.tail
            copy(para,p)
    ref_list=ET.SubElement(ET.SubElement(article,'back'),'ref-list')
    for r in refs:
        ref=ET.SubElement(ref_list,'ref',id=r.get('id'))
        ET.SubElement(ref,'mixed-citation').text=tx(r)
        for href in r.xpath('.//a/@href'):
            if 'doi.org/' in href:
                ET.SubElement(ref,'pub-id',{'pub-id-type':'doi'}).text=doi(href)
            elif 'arxiv.org/' in href:
                ET.SubElement(ref,'ext-link').text=href
    return jats_to_tei(ET.tostring(article),work)


def recover(work, candidates, cfg, out, offline, excluded):
    from .core import stable, digest, now, write, read, parse_tei, _acquire_pdf
    cache = Path(cfg['cache_dir'])
    options = cfg.get('recovery', {})
    limit = options.get('max_requests_per_work', 8)
    timeout = options.get('timeout', 15)
    attempts, docs, seen = [], [], set()
    queue = deque(work.get('fulltext_urls', []))
    expected_doi = work.get('external_ids', {}).get('doi')
    if expected_doi:
        queue.append('https://doi.org/'+expected_doi)
        queue.append('https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?'+
                     urlencode({'ids':expected_doi,'format':'json'}))
        queue.append('https://api.openalex.org/works/https://doi.org/'+expected_doi)
    pmc_ids = set(re.findall(r'PMC\d+', ' '.join(queue)))
    def add_pmc(ident):
        queue.appendleft('https://pmc.ncbi.nlm.nih.gov/api/oai/v1/mh/?'+urlencode({
            'verb':'GetRecord','metadataPrefix':'pmc','identifier':'oai:pubmedcentral.nih.gov:'+ident.removeprefix('PMC')}))
    for ident in pmc_ids:
        add_pmc(ident)
    for _ in range(limit):
        while queue and queue[0] in seen:
            queue.popleft()
        if not queue:
            break
        url = queue.popleft(); seen.add(url)
        if urlsplit(url).scheme not in ('http','https'):
            continue
        key = cache/(stable(url)+'-recovery')
        item = dict(attempt_id='REC_'+stable(work['work_id'],url), work_id=work['work_id'],
                    candidate_ids=candidates, url=url, started_at=now(), status='failed',
                    document_id=None, error_code=None, recovery=True)
        try:
            if key.with_suffix('.json').exists():
                meta = read(key.with_suffix('.json')); data = key.with_suffix('.body').read_bytes()
                if digest(data)!=meta['sha256']:
                    raise ValueError('recovery_cache_hash_mismatch')
                mode='cache'
            else:
                if offline:
                    raise ValueError('cache_miss')
                for retry in range(2):
                    try:
                        with requests.get(url, timeout=timeout, stream=True,
                                          headers={'User-Agent':'ScholarCitationCourse/1.0'}) as response:
                            chunks, size = [], 0
                            for chunk in response.iter_content(65536):
                                size += len(chunk)
                                if size>cfg.get('max_bytes',50000000):
                                    raise ValueError('document_too_large')
                                chunks.append(chunk)
                            data=b''.join(chunks)
                            meta=dict(final_url=response.url, status_code=response.status_code,
                                      content_type=response.headers.get('Content-Type',''),
                                      retrieved_at=now(), sha256=digest(data))
                        if meta['status_code'] in (408,429,500,502,503,504) and retry==0:
                            try: delay=float(response.headers.get('Retry-After','1'))
                            except ValueError: delay=1
                            if delay>10:
                                break
                            time.sleep(max(1,delay)); continue
                        break
                    except (requests.Timeout,requests.ConnectionError):
                        if retry: raise
                        time.sleep(1)
                key.with_suffix('.body').write_bytes(data); write(key.with_suffix('.json'),meta)
                mode='network'
            item.update({k:meta[k] for k in ('final_url','status_code','content_type')})
            item['response_sha256']=meta['sha256']
            item['retrieval_mode']=mode
            diagnostic='assets/response_'+meta['sha256']+'.body'
            (out/diagnostic).write_bytes(data)
            item['response_path']=diagnostic
            if meta['status_code']>=400:
                item.update(error_code='http_'+str(meta['status_code']),
                            next_action='try_structured_service_or_alternate_source')
                continue
            if data.startswith(b'%PDF-'):
                # Populate the existing PDF cache, then use the existing GROBID path.
                pdfkey=cache/stable(url)
                pdfkey.with_suffix('.pdf').write_bytes(data)
                write(pdfkey.with_suffix('.json'),{k:meta[k] for k in ('final_url','retrieved_at','sha256')})
                extra, log = _acquire_pdf(dict(work,fulltext_urls=[url]),candidates,cfg,out,offline,excluded)
                attempts.extend(log); docs.extend(extra)
                item.update(status='succeeded' if extra else 'failed',next_action='parse_pdf')
            elif 'api.openalex.org/works/' in url:
                raw=json.loads(data)
                if doi(raw.get('doi'))==doi(expected_doi) and normalize(raw.get('title'))==normalize(work.get('title')):
                    for loc in raw.get('locations') or []:
                        for field in ('pdf_url','landing_page_url'):
                            if loc.get(field): queue.append(loc[field])
                item.update(error_code='metadata_only',next_action='try_alternate_locations')
            elif 'idconv/api' in url:
                raw=json.loads(data)
                for record in raw.get('records',[]):
                    if doi(record.get('doi'))==doi(expected_doi) and record.get('pmcid'):
                        add_pmc(record['pmcid'])
                item.update(error_code='metadata_only',next_action='try_pmc_oai')
            elif 'metadataPrefix=pmc' in url:
                tei=jats_to_tei(data,work); parsed=parse_tei(tei)
                if not parsed['blocks']:
                    raise ValueError('empty_structured_body')
                docid='DOC_'+digest(data)
                if docid in excluded:
                    raise ValueError('excluded_document')
                rel='assets/'+digest(data)
                (out/(rel+'.xml')).write_bytes(data)
                (out/(rel+'.tei.xml')).write_bytes(tei)
                (out/(rel+'.txt')).write_bytes(parsed['text'].encode('utf-8'))
                write(out/(rel+'.index.json'),parsed)
                doc=dict(document_id=docid,work_id=work['work_id'],source_url=url,
                    final_url=meta['final_url'],retrieved_at=meta['retrieved_at'],sha256=digest(data),
                    media_type='application/xml',version_label='PMC JATS full text',file_path=rel+'.xml',
                    page_count=None,parse_status='parsed',parser=dict(name='PMC-JATS-to-TEI',version='1',config_sha256=digest(json.dumps(cfg,sort_keys=True).encode())),
                    canonical_text_path=rel+'.txt',structured_path=rel+'.tei.xml',index_path=rel+'.index.json',
                    provenance=[dict(source='PMC_OAI',url=url,retrieved_at=meta['retrieved_at'],sha256=digest(data),retrieval_mode=mode)])
                docs.append(doc);item.update(status='succeeded',document_id=docid,next_action='extract_xml_citations')
            else:
                page, diagnosis=classify_html(data,meta['final_url'])
                item.update({k:v for k,v in diagnosis.items() if k not in ('pdf_urls','redirects')})
                if (diagnosis.get('declared_doi') and doi(diagnosis['declared_doi'])!=doi(expected_doi)) or \
                   (diagnosis.get('declared_title') and normalize(diagnosis['declared_title'])!=normalize(work.get('title'))):
                    item.update(error_code='html_identity_mismatch',next_action='try_alternate_source')
                    continue
                if diagnosis['page_kind'] not in ('challenge','access_page'):
                    queue.extendleft(reversed(diagnosis['pdf_urls']+diagnosis['redirects']))
                item.update(error_code=diagnosis['page_kind'],next_action='try_alternate_source')
                if diagnosis['page_kind']=='article_or_abstract':
                    try:
                        tei=html_to_tei(page,work,diagnosis)
                        parsed=parse_tei(tei); docid='DOC_'+digest(data)
                        if docid in excluded: raise ValueError('excluded_document')
                        rel='assets/'+digest(data)
                        (out/(rel+'.html')).write_bytes(data);(out/(rel+'.tei.xml')).write_bytes(tei)
                        (out/(rel+'.txt')).write_bytes(parsed['text'].encode('utf-8'));write(out/(rel+'.index.json'),parsed)
                        docs.append(dict(document_id=docid,work_id=work['work_id'],source_url=url,
                            final_url=meta['final_url'],retrieved_at=meta['retrieved_at'],sha256=digest(data),
                            media_type='text/html',version_label='Publisher HTML full text',file_path=rel+'.html',
                            page_count=None,parse_status='parsed',parser=dict(name='HTML-to-TEI',version='1',config_sha256=digest(json.dumps(cfg,sort_keys=True).encode())),
                            canonical_text_path=rel+'.txt',structured_path=rel+'.tei.xml',index_path=rel+'.index.json',
                            provenance=[dict(source='publisher_html',url=url,retrieved_at=meta['retrieved_at'],sha256=digest(data),retrieval_mode=mode)]))
                        item.update(status='succeeded',document_id=docid,error_code=None,next_action='extract_html_citations')
                    except ValueError as exc:
                        item['error_code']=str(exc)
        except (ValueError,OSError,requests.RequestException,ET.LxmlError) as exc:
            item['error_code']=type(exc).__name__+': '+str(exc)[:250]
            item['next_action']='try_next_source'
        finally:
            item['finished_at']=now(); attempts.append(item)
        if any(d['parse_status']=='parsed' for d in docs):
            break
    if not docs:
        attempts.append(dict(attempt_id='STOP_'+stable(work['work_id'],len(attempts)),
            work_id=work['work_id'],candidate_ids=candidates,url=None,started_at=now(),finished_at=now(),
            status='failed',document_id=None,error_code='recovery_exhausted',
            next_action='stop_with_unknown',stop_reason='budget_exhausted' if any(u not in seen for u in queue) else 'sources_exhausted'))
    return docs, attempts
