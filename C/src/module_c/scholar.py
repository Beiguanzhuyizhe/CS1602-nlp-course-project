"""Prioritise explicit byline credentials before author order, then check directories."""
import json
import re
from lxml import html
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor
import pymupdf

DIRECTORIES={
    'ACL':'https://www.aclweb.org/aclwiki/ACL_Fellows',
    'AAAI':'https://aaai.org/about-aaai/aaai-awards/the-aaai-fellows-program/elected-aaai-fellows/',
    'ACM':'https://awards.acm.org/fellows/alpha',
    'IEEE':'https://services27.ieee.org/fellowsdirectory/home.html',
}


def compact(s):
    return re.sub(r'[\W_]+','',s.casefold())


def byline(name,text):
    clean=' '.join(text.split())[:1500]
    pattern=r'[\s-]*'.join(map(re.escape,re.split(r'[-\s]+',name)))
    m=re.search(r'\b'+pattern+r',?\s+(?:Fellow,?\s+(IEEE|ACM|AAAI|ACL)|(IEEE|ACM|AAAI|ACL)\s+Fellow)\b',clean,re.I)
    if m:
        return dict(title=(m[1] or m[2]).upper()+' Fellow',quote=m[0],page=1)


ANNOUNCEMENTS={
    'ACL':('https://www.aclweb.org/portal/content/acl-fellows-2024',2024),
    'ACM':('https://www.acm.org/binaries/content/assets/press-releases/2025/january/2024-acm-fellows-press-release_final.pdf',2024),
    'IEEE':('https://www.ieee.org/content/dam/ieee-org/ieee/web/org/about/fellows/2024-fellow-class.pdf',2024),
    'CCF':('https://www.ccf.org.cn/Membership/Individual_member/Updates/2025-12-24/855538.shtml',2025)
}


def directory_lines(data):
    if data.startswith(b'%PDF'):
        with pymupdf.open(stream=data,filetype='pdf') as pdf:
            # A single name is only a lead. Never concatenate neighbouring authors.
            return [v.strip() for page in pdf for v in page.get_text().splitlines() if len(v.strip())>4]
    doc=html.fromstring(data)
    return [' '.join(x.text_content().split()) for x in doc.xpath('//li|//p|//tr|//dd')
            if 4<len(x.text_content().strip())<750]


def directories(fetch,sources=None):
    result={}
    for title in (sources or dict(DIRECTORIES,CCF=None)):
        urls=[((sources or DIRECTORIES).get(title),None)]
        if title in ANNOUNCEMENTS and sources is None:
            urls.append(ANNOUNCEMENTS[title])
        attempts=[]
        item=dict(lines=[],attempts=attempts,health='unavailable')
        result[title]=item
        for url,year in urls:
            if not url:
                continue
            attempt=dict(url=url,year=year)
            attempts.append(attempt)
            try:
                row,data=fetch(url,'identity')
                attempt.update(status=row['status'],sha256=row['sha256'])
                if row['status']!=200:
                    continue
                lines=directory_lines(data)
                attempt['lines']=len(lines)
                content=' '.join(lines).lower()
                if len(lines)>=20 and ('fellow' in content or '会士' in content):
                    item.update(lines=lines,source=row,year=year,health='annual' if year else 'directory')
                    break
                attempt['error']='unusable_content'
            except Exception as exc:
                attempt['error']=type(exc).__name__
    return result


def first_page(doc,package):
    if doc['media_type']=='application/pdf':
        with pymupdf.open(package/doc['file_path']) as pdf:
            return pdf[0].get_text()
    return ''


def audit(work,doc,page,lists,fetch,required=(),count=3):
    actors=work['authors']
    def priority(a):
        return (bool(byline(a['name'],page)),a.get('author_id') in required,
                bool(a.get('external_ids')),a.get('citation_count') or 0)
    chosen=sorted(actors,key=priority,reverse=True)[:count]
    chosen.extend(a for a in actors if a.get('author_id') in required and a not in chosen)
    doi=work['external_ids'].get('doi')
    results=[]
    authors=[]
    refs=[]
    if doi:
        try:
            row,raw=fetch('https://api.openalex.org/works/https://doi.org/'+doi,'identity')
            refs.append(row)
            if row['status']==200:
                obj=json.loads(raw)
                if (obj.get('doi') or '').lower()=='https://doi.org/'+doi.lower():
                    authors=obj['authorships']
        except Exception as exc:
            refs.append(dict(error=type(exc).__name__))
    for actor in chosen:
        name=actor['name']
        aff=set(actor.get('affiliations') or [])
        ids=dict(actor.get('external_ids') or {})
        linked=[person for person in authors if compact(person['author']['display_name'])==compact(name)]
        traces=list(refs)
        if len(linked)==1:
            person=linked[0]
            aff.update(i['display_name'] for i in person['institutions'] if i.get('display_name'))
            ids.update({k:v for k,v in person['author'].items() if k in ('id','orcid') and v})
        if (actor.get('author_id') or '').startswith('s2:') and not ids.get('orcid'):
            try:
                row,raw=fetch('https://api.semanticscholar.org/graph/v1/author/'+quote(actor['author_id'][3:])+
                    '?fields=name,affiliations,externalIds,homepage,citationCount','identity')
                traces.append(row)
                if row['status']==200:
                    a=json.loads(raw)
                    if compact(a['name'])==compact(name):
                        ids.update(a.get('externalIds') or {})
                        aff.update(a.get('affiliations') or [])
                        if a.get('homepage'):
                            ids['homepage']=a['homepage']
            except Exception as exc:
                traces.append(dict(error=type(exc).__name__))
        evidence=byline(name,page)
        possibilities=[]
        checked=[]
        for title,item in lists.items():
            if len(item['lines'])<20:
                continue
            checked.append(title)
            for line in item['lines']:
                if compact(line).startswith(compact(name)) and re.match(r'\b'+r'[\s-]*'.join(map(re.escape,re.split('[- ]+',name)))+r'\b',line,re.I):
                    possibilities.append(dict(title=title+' Fellow',quote=line,source=item['source'],year=item.get('year')))
        if not evidence and len(possibilities)==1:
            line=possibilities[0]['quote']
            if any(compact(x) in compact(line) for x in aff if len(x)>10) or any(
                k.lower()=='orcid' and v and str(v).split('/')[-1] in line for k,v in ids.items()):
                evidence=possibilities[0]
        state='verified' if evidence else 'ambiguous' if possibilities else 'not_found_in_checked_sources' if checked else 'unavailable'
        year=(evidence or {}).get('year')
        timing=('unknown' if not year or not work.get('year') else
                'after_publication' if year>work['year'] else 'same_year' if year==work['year'] else 'before_publication')
        results.append(dict(name=name,timing=timing,paper_year=work.get('year'),id=actor.get('author_id'),work=work['work_id'],document=doc['document_id'],
                            source=doc['source_url'],status=state,evidence=evidence,affiliations=sorted(aff),
                            identifiers=ids,metadata=traces,checked=checked,possible=possibilities))
    return results
