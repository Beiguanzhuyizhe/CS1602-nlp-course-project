"""Additional public metadata discovery; downloads still pass the existing identity check."""
import json
import re
from difflib import SequenceMatcher
from urllib.parse import quote,urlencode


def extra_versions(work,fetch,*,providers=None):
    def matches(work,title,authors,year):
        normalize=lambda s:re.sub('[^a-z0-9]','',s.lower())
        names={a['name'].lower().split()[-1] for a in work.get('authors',[]) if a.get('name')}
        try:valid_year=abs(int(work['year'])-int(year))<=2
        except (ValueError,TypeError,KeyError):return False
        return valid_year and SequenceMatcher(None,normalize(work['title']),normalize(title)).ratio()>=.94 and any(a.lower().split()[-1] in names for a in authors if a.strip())
    doi=work.get('external_ids',{}).get('doi','')
    title=work['title'];links={};trace=[]
    sources=[]
    if doi:
        sources.append(('s2_doi','https://api.semanticscholar.org/graph/v1/paper/DOI:'+quote(doi,safe='')+'?fields=title,authors,year,openAccessPdf,externalIds'))
        sources.append(('hal_doi','https://api.archives-ouvertes.fr/search/?'+urlencode(dict(q='doiId_s:"'+doi+'"',fl='title_s,authFullName_s,producedDateY_i,doiId_s,fileMain_s,uri_s',rows=5,wt='json'))))
    sources.append(('openalex_search','https://api.openalex.org/works?'+urlencode(dict(search=title,per_page=5))))
    for provider,url in sources:
        if providers is not None and provider not in providers:
            continue
        item=dict(provider=provider,url=url,action='additional_public_metadata');trace.append(item)
        try:
            row,raw=fetch(url);item.update(status=row['status'],final_url=row['url'],source=row['id'])
            if row['status']!=200:continue
            data=json.loads(raw)
            if provider=='s2_doi':
                entries=[dict(title=data.get('title',''),authors=[a['name'] for a in data.get('authors',[])],year=data.get('year'),
                    urls=[(data.get('openAccessPdf') or {}).get('url')]+(['https://arxiv.org/pdf/'+data['externalIds']['ArXiv']] if data.get('externalIds',{}).get('ArXiv') else []))]
            elif provider=='hal_doi':
                entries=[dict(title=(r.get('title_s') or [''])[0],authors=r.get('authFullName_s',[]),year=r.get('producedDateY_i'),urls=[r.get('fileMain_s'),r.get('uri_s')]) for r in data.get('response',{}).get('docs',[])]
            else:
                entries=[dict(title=r.get('title',''),authors=[a['author']['display_name'] for a in r.get('authorships',[])],year=r.get('publication_year'),
                    urls=[v for loc in r.get('locations',[]) for v in (loc.get('pdf_url'),loc.get('landing_page_url'))]) for r in data.get('results',[])]
            accepted=0
            for entry in entries:
                if not matches(work,entry['title'],entry['authors'],entry['year']):continue
                for link in entry['urls']:
                    if isinstance(link,str) and link.startswith('https://'):
                        links.setdefault(link,provider+':title_author_year');accepted+=1
            item['matched_links']=accepted
        except Exception as exc:
            if type(exc).__name__ in ('BudgetExceeded', 'Limit') or str(exc)=='cache integrity failure':
                raise
            item['error']=type(exc).__name__
    return links,trace
