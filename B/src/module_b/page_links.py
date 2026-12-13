"""Second pass over PDF pages when TEI loses a figure, appendix or merged reference."""
import re
import shutil
import uuid
from pathlib import Path
import pymupdf
from lxml import etree as ET
from .core import TABLES,parse_tei,extract,load_a,read,records,write,finish,norm
from .validation import validate


def group_contains(marker,number):
    for part in marker[1:-1].split(','):
        bounds=re.split(r'[-–]',part)
        if len(bounds)<=2 and all(v.strip().isdigit() for v in bounds):
            lo,hi=int(bounds[0]),int(bounds[-1])
            if lo<=int(number)<=hi and hi-lo<100:
                return True
    return False


def page_links(pages,target):
    title=norm(target['title'])
    if len(title)<25 or len(target['authors'])<2:
        return []
    family=[a['name'].split()[-1] for a in target['authors'][:2]]
    year=str(target['year'])
    pages=[' '.join(re.sub(r'[\x00-\x08\x0b-\x1f]',' ',p).split()) for p in pages]
    refs=[]
    for page,text in enumerate(pages,1):
        chars=[(i,c.lower()) for i,c in enumerate(text) if c.isascii() and c.isalnum()]
        clean=''.join(c for i,c in chars)
        for match in re.finditer(re.escape(title),clean):
            start=chars[match.start()][0]
            end=chars[match.end()-1][0]+1
            prefix=text[max(0,start-260):start]
            names=list(re.finditer(r'\b'+re.escape(family[0])+r'\b',prefix,re.I))
            for author in reversed(names):
                before=prefix[author.start():]
                aid=target.get('external_ids',{}).get('arxiv')
                abbreviated=aid and aid in text[end:end+100] and re.fullmatch(r'.{0,10}et al\.?[^;]{0,15}',before,re.I)
                if abbreviated or re.search(r'\b'+re.escape(family[1])+r'\b',before,re.I):
                    pos=start-len(before)
                    break
            else:
                continue
            # A conference's unabbreviated name may put the year beyond 85 characters.
            tail=text[end:end+85]
            venue=re.match(r'(?i)\s*\.?\s*In [^.;]{1,145},\s*(?:19|20)\d{2}\b',text[end:])
            if venue:
                tail=venue[0]
            years=re.findall(r'\b(?:19|20)\d{2}\b',text[pos:end]+tail)
            if year not in years:
                continue
            number=re.search(r'(?:^|\s)(?:\[(\d+)\]|(\d+)\.)\s*$',text[:pos])
            refs.append((page,text[pos:end]+tail,next((x for x in number.groups() if x),None) if number else None))
    if len(refs)!=1:
        return []
    page,bib,num=refs[0]
    pattern=r'\b'+re.escape(family[0])+r' et al\.\s*[(,]?\s*'+year+r'\b\)?'
    if num:
        pattern+=r'|\[\d{1,4}(?:\s*[,–-]\s*\d{1,4}){0,32}\]'
    found=[]
    for p,text in enumerate(pages,1):
        for m in re.finditer(pattern,text,re.I):
            if not m[0].startswith('[') and not num and not re.search(r'\bet al\.',m[0],re.I):
                continue
            if m[0].startswith('[') and not group_contains(m[0],num):
                continue
            short=text[max(0,m.start()-350):m.end()+300].strip()
            if re.search(r'(?i)\b(?:see|section|appendix)\s*$',text[:m.start()]) and m[0].startswith('['):
                continue
            if m[0].startswith('[') and p>=page:
                continue
            found.append(dict(page=p,marker=m[0],snippet=short,bib=bib,bib_page=page))
    if len({x['page'] for x in found})!=len(found):
        return []
    return found


def rebuild(pages,links,target):
    ns='{http://www.tei-c.org/ns/1.0}'
    root=ET.Element(ns+'TEI')
    text=ET.SubElement(root,ns+'text')
    body=ET.SubElement(text,ns+'body')
    for i,page in enumerate(pages,1):
        value=' '.join(re.sub(r'[\x00-\x08\x0b-\x1f]',' ',page).split())
        cursor=0
        for link in links:
            if link['page']!=i:
                continue
            snippet=link['snippet']
            pos=value.index(snippet,cursor)
            if pos>cursor:
                ET.SubElement(body,ns+'p',coords=f'{i},0,0,0,0').text=value[cursor:pos]
            p=ET.SubElement(body,ns+'p',coords=f'{i},0,0,0,0')
            p.text,marker,tail=snippet.partition(link['marker'])
            ref=ET.SubElement(p,ns+'ref',type='bibr',target='#checked')
            ref.text,ref.tail=marker,tail
            cursor=pos+len(snippet)
        if cursor<len(value):
            ET.SubElement(body,ns+'p',coords=f'{i},0,0,0,0').text=value[cursor:]
    entry=ET.SubElement(ET.SubElement(ET.SubElement(text,ns+'back'),ns+'listBibl'),ns+'biblStruct')
    entry.set('{http://www.w3.org/XML/1998/namespace}id','checked')
    ET.SubElement(entry,ns+'title',level='a').text=target['title']
    ET.SubElement(ET.SubElement(entry,ns+'author'),ns+'surname').text=target['authors'][0]['name'].split()[-1]
    ET.SubElement(entry,ns+'note').text=links[0]['bib']
    return ET.tostring(root,encoding='utf8')


def repair(package,out):
    package,out=Path(package),Path(out)
    tables={n:records(package,n) for n in TABLES}
    ap=package/'assets/a_handoff.json'
    _,works=load_a(ap)
    docs={d['document_id']:d for d in tables['documents']}
    shutil.copytree(package,out)
    changes=[]
    for row in tables['candidate_status']:
        if row['status'] not in ('context_unresolved','citation_not_found') or len(row['document_ids'])!=1:
            continue
        d=docs[row['document_ids'][0]]
        if d['media_type']!='application/pdf' or sum(d['document_id'] in x['document_ids'] for x in tables['candidate_status'])!=1:
            continue
        target=works[row['target_work_id']]
        with pymupdf.open(package/d['file_path']) as pdf:
            pages=[p.get_text() for p in pdf]
        links=page_links(pages,target)
        if not links:
            continue
        raw=rebuild(pages,links,target)
        idx=parse_tei(raw)
        found,state=extract(idx,row,target,d)
        if state!='context_ready':
            continue
        for ctx in found:
            link=next(x for x in links if x['page']==ctx['location']['page_start'] and x['marker']==ctx['callout']['marker'])
            at=ctx['quote'].index(link['snippet'])
            ctx['span_start']+=at
            ctx['quote']=link['snippet']
            ctx['span_end']=ctx['span_start']+len(ctx['quote'])
            ctx['bibliography_entry'].update(raw_text=link['bib'],pdf_page=link['bib_page'])
            if re.search(r';\s*[\w-]+ et al\.',link['snippet']):
                ctx['citation_group']['is_group']=True
        # Keep the original package intact. The second pass replaces only unresolved links.
        (out/d['structured_path']).write_bytes(raw)
        (out/d['canonical_text_path']).write_bytes(idx['text'].encode())
        write(out/d['index_path'],idx)
        d['parser']={'name':'PyMuPDF page cross-check','version':pymupdf.VersionBind}
        tables['contexts']=[c for c in tables['contexts'] if c['candidate_id']!=row['candidate_id']]+found
        changes.append(dict(candidate=row['candidate_id'],old=row['context_ids'],new=[c['context_id'] for c in found],links=links))
        row.update(status=state,reason_code='page_repaired',context_ids=changes[-1]['new'])
    write(out/'verification/page_links.json',changes)
    cfg=read(package/'effective_config.json')
    cfg['cache_dir']=str((package/cfg['cache_dir']).resolve())
    finish(out,ap,cfg,tables,'b_'+uuid.uuid4().hex)
    errors=validate(ap,out)
    if errors:
        raise ValueError(errors)
    return changes
