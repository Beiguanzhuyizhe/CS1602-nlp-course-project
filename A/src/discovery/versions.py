"""Discover alternative public copies. A title alone cannot approve a version."""
import json
import re
from urllib.parse import quote, urljoin
from lxml import html, etree
from .contributions import matches


def publisher_urls(work):
    doi=work['external_ids'].get('doi','').lower()
    # MDPI OA asset layout uses journal, volume and article number.
    match=re.fullmatch(r'10[.]3390/([a-z]+)\d+',doi)
    if match:
        for url in work.get('fulltext_urls',[]):
            loc=re.fullmatch(r'https?://www[.]mdpi[.]com/[-0-9]+/(\d+)/\d+/(\d+)(?:/pdf)?(?:[?]version=(\d+))?',url)
            if loc:
                name=f'{match[1]}-{int(loc[1]):02d}-{int(loc[2]):05d}'
                base=f'https://mdpi-res.com/d_attachment/{match[1]}/{name}/article_deploy/{name}.pdf'
                if loc[3]:
                    yield base+'?version='+loc[3]
                yield base
    warse=re.fullmatch(r'10[.]30534/ijatcse/\d{4}/(\d+)',doi)
    if warse:
        yield f'https://www.warse.org/IJATCSE/static/pdf/file/ijatcse{warse[1]}.pdf'
    if doi.startswith('10.1145/'):
        yield 'https://dl.acm.org/doi/pdf/'+doi
    if doi.startswith('10.1007/'):
        yield 'https://link.springer.com/content/pdf/'+doi+'.pdf'


def _publication_year(record):
    for field in ("published", "published-online", "published-print", "issued"):
        date = record.get(field)
        parts = date.get("date-parts") if isinstance(date, dict) else None
        if not (isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]):
            continue
        value = str(parts[0][0])
        if re.fullmatch(r"[1-9][0-9]{3}", value):
            return int(value)
    return None


def _related_versions(work, items, log, add):
    """Screen one Crossref item at a time. Supplements are not paper versions."""
    original = (work["external_ids"].get("doi") or "").casefold()

    def skip(reason):
        counts = log.setdefault("skipped", {})
        counts[reason] = counts.get(reason, 0) + 1

    for item in items:
        if not isinstance(item, dict):
            skip("malformed")
            continue
        relation = item.get("relation")
        if item.get("type") == "component" or (isinstance(relation, dict) and relation.get("is-component-of")):
            skip("component")
            continue
        doi = item.get("DOI")
        if not isinstance(doi, str) or not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            skip("missing_doi")
            continue
        if doi.casefold() == original:
            continue
        year = _publication_year(item)
        titles = item.get("title")
        authors = item.get("author")
        families = []
        if isinstance(authors, list):
            for author in authors:
                family = author.get("family") if isinstance(author, dict) else None
                if isinstance(family, str) and family.strip():
                    families.append(family.strip())
        if not (year and families and isinstance(titles, list) and titles and
                isinstance(titles[0], str) and titles[0].strip()):
            skip("missing_metadata")
            continue
        if not matches(work, titles[0], families, year):
            continue
        add("https://doi.org/" + doi, "preprint:title_author_year")
        links = item.get("link")
        if isinstance(links, list):
            for link in links:
                if isinstance(link, dict) and isinstance(link.get("URL"), str):
                    add(link["URL"], "preprint:link")


def discover(work, fetch, *, providers=None, include_history=True):
    title=work['title']
    doi=work['external_ids'].get('doi','')
    q=quote(title,safe='')
    sources=[
        ('openalex','https://api.openalex.org/works/https://doi.org/'+doi),
        ('title','https://api.openalex.org/works?filter=title.search:'+q+'&per_page=5'),
        ('s2','https://api.semanticscholar.org/graph/v1/paper/search/bulk?query='+q+'&fields=title,authors,year,openAccessPdf,externalIds'),
        ('arxiv','https://export.arxiv.org/api/query?search_query=ti:%22'+q+'%22&max_results=4'),
        ('crossref','https://api.crossref.org/works/'+doi),
        ('related','https://api.crossref.org/works?query.title='+q+'&rows=4'),
        ('openaire','https://api.openaire.eu/search/publications?doi='+doi+'&format=json')]
    links,trace={},[]
    def add(url,reason):
        if url and url.startswith(('http://','https://')):
            links.setdefault(url.replace('http://','https://',1),reason)
    for link in publisher_urls(work):
        add(link,'publisher:doi')
    for name,url in sources:
        if providers is not None and name not in providers:
            continue
        if not doi and name in ('crossref','openalex'):
            continue
        log=dict(provider=name,url=url)
        trace.append(log)
        try:
            row,raw=fetch(url)
            log.update(status=row['status'],source=row['id'])
            if row['status']!=200:
                continue
            if name=='arxiv':
                for item in etree.fromstring(raw,parser=etree.XMLParser(resolve_entities=False,no_network=True)).findall('{*}entry'):
                    if matches(work,item.findtext('{*}title'),[x.text for x in item.findall('{*}author/{*}name')],item.findtext('{*}published')[:4]):
                        add(item.findtext('{*}id').replace('/abs/','/pdf/'),'arxiv:title_author_year')
                continue
            data=json.loads(raw)
            if name=='openaire':
                for link in re.findall(r'https://[^"\\ ]+',raw.decode()):
                    if any(part in link.lower() for part in ('bitstream/','arxiv.org/','/handle/','.pdf','/repository/')):
                        add(link,'openaire:doi')
                continue
            if name=='related':
                _related_versions(work, data["message"]["items"], log, add)
                continue
            if name=='crossref':
                record=data['message']
                if record['DOI'].lower()==doi.lower():
                    for entry in record.get('link',[]):
                        add(entry.get('URL'),'crossref:doi')
                continue
            for result in ([data] if name=='openalex' else data.get('results',data.get('data',[]))):
                if name=='s2':
                    if matches(work,result['title'],[x['name'] for x in result['authors']],result.get('year')):
                        add((result.get('openAccessPdf') or {}).get('url'),'s2:title_author_year')
                        arx=result.get('externalIds',{}).get('ArXiv')
                        if arx:
                            add('https://arxiv.org/pdf/'+arx,'arxiv:s2')
                    continue
                same=doi and (result.get('doi') or '').lower()=='https://doi.org/'+doi.lower()
                if same or matches(work,result['title'],[x['author']['display_name'] for x in result['authorships']],result['publication_year']):
                    for loc in result['locations']:
                        for k in ['pdf_url','landing_page_url']:
                            add(loc.get(k),name+(':doi' if same else ':title_author_year'))
        except Exception as e:
            if type(e).__name__ in ('BudgetExceeded','Limit'):
                raise
            log['error']=type(e).__name__
    for url in work.get('fulltext_urls',[]):
        add(url,'handoff')
    if doi:
        add('https://doi.org/'+doi,'doi')
    arxiv=work.get('external_ids',{}).get('arxiv') or doi.lower().removeprefix('10.48550/arxiv.')
    if include_history and re.fullmatch(r'\d{4}\.\d{4,5}',arxiv):
        try:
            row,raw=fetch('https://arxiv.org/abs/'+arxiv)
            versions=sorted({int(v) for v in re.findall(rb'\[v(\d+)\]',raw)})
            older=versions[:-1]
            selected=sorted(set(older[:1]+older[-2:]))
            trace.append(dict(provider='arxiv_history',status=row['status'],versions=selected))
            links={**{'https://arxiv.org/pdf/'+arxiv+'v'+str(n):'history' for n in selected},**links}
        except Exception as exc:
            if type(exc).__name__ in ('BudgetExceeded','Limit'):
                raise
            trace.append(dict(provider='arxiv_history',error=type(exc).__name__))
    return links,trace


def attachments(raw,url):
    tree=html.fromstring(raw)
    for dest in tree.xpath('//meta[@name="citation_pdf_url"]/@content | //link[@type="application/pdf"]/@href'):
        yield urljoin(url,dest)
    for anchor in tree.xpath('//a[@href]'):
        href=anchor.get('href')
        label=anchor.text_content().strip().lower()
        if '.pdf' in href.lower() or '/download/' in href.lower() or '/server/api/core/bitstreams/' in href or 'bitstream/' in href or label in ('download','full text','view pdf','download pdf'):
            yield urljoin(url,href)
