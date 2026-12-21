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


def remove_margin_numbers(lines, width):
    """Drop only an increasing left-gutter sequence aligned with prose on this page."""
    prose=[(x,y) for x,y,text in lines if len(text.split())>=4 and x>=width*.095]
    if len(prose)<5:
        return set()
    left=min(x for x,y in prose)
    aligned=[]
    for i,(x,y,text) in enumerate(lines):
        if (x<min(left-12,width*.09) and re.fullmatch(r"[0-9]{1,5}",text.strip())
                and any(abs(y-other_y)<2 and other_x-x>=20 for other_x,other_y in prose)):
            aligned.append((y,x,i,int(text)))
    removed=set()
    previous=None
    sequence=[]
    # A review service can overlay a second, independently numbered gutter.
    gutters=[]
    for point in sorted(aligned,key=lambda item:item[1]):
        if not gutters or point[1]-gutters[-1][0][1]>8:
            gutters.append([])
        gutters[-1].append(point)
    for y,x,i,n in (p for gutter in gutters for p in sorted(gutter)):
        if previous is not None:
            py,px,pn=previous
            if n!=pn+1 or abs(px-x)>8 or y-py<5 or y-py>60:
                sequence=[]
        sequence.append(i)
        if len(sequence)==5:
            removed.update(sequence)
        elif len(sequence)>5:
            removed.add(i)
        previous=(y,x,n)
    return removed


def margin_transcript(pdf, pages):
    transcript=list(pages)
    audit={}
    for i,page in enumerate(pdf):
        if len(re.findall(r'(?m)^[ \t]*[0-9]{1,5}[ \t]*$',pages[i]))<5:
            continue
        layout=page.get_text("dict",flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
        lines=[(*line["bbox"][:2],"".join(s["text"] for s in line["spans"]))
               for block in layout["blocks"] for line in block.get("lines",[])]
        dropped=remove_margin_numbers(lines,page.rect.width)
        if dropped:
            audit[str(i+1)]=[int(lines[k][2]) for k in sorted(dropped)]
            transcript[i]="\n".join(text for k,(_,_,text) in enumerate(lines) if k not in dropped)
    return transcript,audit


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
            # Respect the given name(s) printed between an entry number and surname.
            # Only allow tokens from the target's first author, never arbitrary nearby text.
            given=target['authors'][0]['name'].split()[:-1]
            prefix_name=''.join(r'(?:'+re.escape(v)+'|'+re.escape(v[0])+r'[.]?)\s+' for v in given if v)
            number=re.search(r'(?:^|\s)(?:\[(\d+)\]|(\d+)\.)\s*(?:'+prefix_name+r')?$',text[:pos],re.I)
            refs.append((page,text[pos:end]+tail,next((x for x in number.groups() if x),None) if number else None))
    if len(refs)!=1:
        return []
    page,bib,num=refs[0]
    pattern=r'\b'+re.escape(family[0])+r' et al\.\s*[(,]?\s*'+year+r'\b\)?'
    if num:
        # OCR can leave an uncertain member such as 46? in a group. group_contains
        # parses only unambiguous members, never erasing punctuation from the evidence.
        pattern+=r'|\[\s*\d{1,4}\??(?:\s*[,–-]\s*\d{1,4}\??){0,32}\s*\]'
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


def anchor_context(ctx, links):
    """A TEI parser can widen the marker to the full parenthesized list."""
    page, marker = ctx['location']['page_start'],ctx['callout']['marker']
    matches = [x for x in links if x['page']==page and x['snippet'] and
               ctx['quote'].count(x['snippet'])==1 and x['marker'] and
               x['marker'] in marker and marker in x['snippet'] and
               (x['marker']==marker or (ctx.get('citation_group') or {}).get('is_group'))]
    if len(matches)!=1:
        return False
    link=matches[0]
    ctx['span_start']+=ctx['quote'].index(link['snippet'])
    ctx['quote']=link['snippet']
    ctx['span_end']=ctx['span_start']+len(ctx['quote'])
    ctx['bibliography_entry'].update(raw_text=link['bib'],pdf_page=link['bib_page'])
    if (re.search(r';\s*[\w-]+ et al\.',link['snippet']) or
            (link['marker'].startswith('[') and re.search(r'[,–-]',link['marker']))):
        ctx['citation_group']['is_group']=True
    return True


def repair(package,out):
    package,out=Path(package),Path(out)
    tables={n:records(package,n) for n in TABLES}
    ap=package/'assets/a_handoff.json'
    _,works=load_a(ap)
    docs={d['document_id']:d for d in tables['documents']}
    shutil.copytree(package,out)
    changes=[]
    for row in tables['candidate_status']:
        if row['status'] not in ('context_unresolved','citation_not_found'):
            continue
        target=works[row['target_work_id']]
        # Prefer the primary verified version. Keep the first unambiguous document,
        # avoiding a second count when both versions carry the same citation.
        for did in row['document_ids']:
            d=docs[did]
            if d['media_type']!='application/pdf' or sum(did in x['document_ids'] for x in tables['candidate_status'])!=1:
                continue
            with pymupdf.open(package/d['file_path']) as pdf:
                pages=[p.get_text() for p in pdf]
                links=page_links(pages,target)
                removed={}
                if not links:
                    pages,removed=margin_transcript(pdf,pages)
                    if removed:
                        links=page_links(pages,target)
            if links:
                break
        else:
            continue
        raw=rebuild(pages,links,target)
        idx=parse_tei(raw)
        found,state=extract(idx,row,target,d)
        if state!='context_ready':
            continue
        if not found or not all(anchor_context(ctx,links) for ctx in found):
            # Keep the original unresolved record when page anchors conflict.
            continue
        # Keep the original package intact. The second pass replaces only unresolved links.
        (out/d['structured_path']).write_bytes(raw)
        (out/d['canonical_text_path']).write_bytes(idx['text'].encode())
        write(out/d['index_path'],idx)
        d['parser']={'name':'PyMuPDF page cross-check','version':pymupdf.VersionBind}
        tables['contexts']=[c for c in tables['contexts'] if c['candidate_id']!=row['candidate_id']]+found
        changes.append(dict(candidate=row['candidate_id'],old=row['context_ids'],new=[c['context_id'] for c in found],links=links))
        if removed:
            changes[-1]['excluded_margin_numbers']=removed
        row.update(status=state,reason_code='page_repaired',context_ids=changes[-1]['new'])
    write(out/'verification/page_links.json',changes)
    cfg=read(package/'effective_config.json')
    cfg['cache_dir']=str((package/cfg['cache_dir']).resolve())
    finish(out,ap,cfg,tables,'b_'+uuid.uuid4().hex)
    errors=validate(ap,out)
    if errors:
        raise ValueError(errors)
    return changes
