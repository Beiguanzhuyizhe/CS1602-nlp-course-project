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


def directories(fetch,sources=None):
    result={}
    for title,url in (sources or DIRECTORIES).items():
        try:
            row,data=fetch(url,'identity')
            if row['status']!=200:
                # A public copy already fetched by the metadata reader can be reused.
                import contextlib
                with contextlib.suppress(LookupError):
                    cached,body=fetch(url,'web')
                    if cached['status']==200:
                        row,data=cached,body
            lines=[]
            if row['status']==200:
                doc=html.fromstring(data)
                lines=[' '.join(x.text_content().split()) for x in doc.xpath('//li|//p|//tr|//dd')]
                lines=[s for s in lines if 4<len(s)<750]
            result[title]=dict(source=row,lines=lines)
        except Exception as exc:
            result[title]=dict(url=url,error=type(exc).__name__,lines=[])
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
        if actor.get('author_id','').startswith('s2:') and not ids.get('orcid'):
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
                    possibilities.append(dict(title=title+' Fellow',quote=line,source=item['source']))
        if not evidence and len(possibilities)==1:
            line=possibilities[0]['quote']
            if any(compact(x) in compact(line) for x in aff if len(x)>10) or any(
                k.lower()=='orcid' and v and str(v).split('/')[-1] in line for k,v in ids.items()):
                evidence=possibilities[0]
        state='verified' if evidence else 'ambiguous' if possibilities else 'not_found_in_checked_sources' if checked else 'unavailable'
        results.append(dict(name=name,id=actor.get('author_id'),work=work['work_id'],document=doc['document_id'],
                            source=doc['source_url'],status=state,evidence=evidence,affiliations=sorted(aff),
                            identifiers=ids,metadata=traces,checked=checked,possible=possibilities))
    return results
