"""Build a fresh, validated B package for genuine alternative versions."""
import re
import shutil
import pymupdf
from .page_links import page_links,rebuild
import uuid
from pathlib import Path
from lxml import etree as ET
from .core import TABLES,load_a,read,records,finish,parse_tei,write,digest,extract
from .validation import validate
from .recovery import classify_html,html_to_tei


def numeric_tei(index,target):
    """Conservative fallback: only a unique numbered reference with exact title and author."""
    title=target['title']
    author=target['authors'][0]['name'].split()[-1]
    body=re.sub(r'[\x00-\x08\x0b-\x1f]',' ',index['text'])
    split=re.search(r'(?im)^\s*(?:\d+\.?\s+)?(?:references|bibliography)\s*$',body)
    entries=list(re.finditer(r'(?ms)^\[(\d{1,4})\]\s+(.{1,1100}?)(?=^\[\d{1,4}\]\s+|\Z)',body[split.end():])) if split else []
    norm=lambda s: re.sub('[^a-z0-9]','',s.lower())
    choices=[e for e in entries if len(norm(title))>15 and norm(title) in norm(e[2]) and
             re.search(r'\b'+re.escape(author)+r'\b',e[2],re.I)]
    ok=len(choices)==1
    ns='{http://www.tei-c.org/ns/1.0}'
    root=ET.Element(ns+'TEI')
    text=ET.SubElement(root,ns+'text')
    front=ET.SubElement(text,ns+'body')
    if ok:
        m=choices[0]
        ref=ET.SubElement(ET.SubElement(ET.SubElement(text,ns+'back'),ns+'listBibl'),ns+'biblStruct')
        ref.set('{http://www.w3.org/XML/1998/namespace}id','b'+m[1])
        ET.SubElement(ref,ns+'title',level='a').text=title
        ET.SubElement(ET.SubElement(ref,ns+'author'),ns+'surname').text=author
        ET.SubElement(ref,ns+'note').text=m[0]
    for b in index['blocks']:
        value=body[b['start']:min(b['end'],split.start() if split else len(body))]
        for paragraph in re.split(r'\n\s*\n',value):
            if not paragraph.strip():
                continue
            p=ET.SubElement(front,ns+'p',coords=str(b['pages'][0])+',0,0,0,0')
            p.text=paragraph
            if not ok:
                continue
            for match in re.finditer(r'\['+m[1]+r'\]',paragraph):
                if not len(p):
                    p.text=paragraph[:match.start()]
                else:
                    p[-1].tail=paragraph[end:match.start()]
                part=ET.SubElement(p,ns+'ref',type='bibr',target='#b'+m[1])
                part.text=match[0]
                end=match.end()
                part.tail=paragraph[end:]
    return ET.tostring(root,encoding='utf-8')


def promote(package,root,cache):
    table={name:records(package,name) for name in TABLES}
    fresh=[]
    seen={d['sha256'] for d in table['documents']}
    for x in table['candidate_status']:
        path=root/'recovery'/(x['candidate_id']+'.json')
        if path.exists():
            data=read(path)
            if data['status']=='parsed' and data['source']['sha256'] not in seen:
                fresh.append((x,data))
                seen.add(data['source']['sha256'])
    if not fresh:
        return package,[]
    out=root/'augmented_b'
    if out.exists():
        raise FileExistsError('Use a fresh output folder for recovery')
    shutil.copytree(package,out)
    a_path=package/'assets/a_handoff.json'
    _,works=load_a(a_path)
    extra=[]
    for x,data in fresh:
        src=data['source']
        sha=src['sha256']
        raw=(cache/src['service']/src['id']).read_bytes()
        if digest(raw)!=sha:
            raise ValueError('supplement hash mismatch')
        pdf=raw.startswith(b'%PDF')
        rel='assets/'+sha
        work=works[x['citing_work_id']]
        target=works[x['target_work_id']]
        if pdf:
            with pymupdf.open(stream=raw,filetype='pdf') as pdf_doc:
                pages=[page.get_text() for page in pdf_doc]
            links=page_links(pages,target)
            tei=rebuild(pages,links,target) if links else numeric_tei(data['index'],target)
        else:
            page,diag=classify_html(raw,src['url'])
            tei=html_to_tei(page,work,diag)
        parsed=parse_tei(tei)
        doc=dict(document_id='DOC_'+sha,work_id=work['work_id'],source_url=src['url'],final_url=src['url'],
                 sha256=sha,media_type='application/pdf' if pdf else 'text/html',retrieved_at=src['at'],
                 version_label='alternative',file_path=rel+('.pdf' if pdf else '.html'),parse_status='parsed',
                 parser={'name':('PyMuPDF page links' if links else 'PyMuPDF numbered references') if pdf else 'structured HTML'},provenance=[src],
                 page_count=len(data['index']['blocks']) if pdf else None,canonical_text_path=rel+'.txt',
                 structured_path=rel+'.tei.xml',index_path=rel+'.index.json')
        (out/doc['file_path']).write_bytes(raw)
        (out/doc['canonical_text_path']).write_bytes(parsed['text'].encode())
        (out/doc['structured_path']).write_bytes(tei)
        write(out/doc['index_path'],parsed)
        found,state=extract(parsed,x,target,doc)
        for ctx in found:
            if re.fullmatch(r'\[\d+(?:\s*[,–-]\s*\d+)+\]',ctx['callout']['marker']):
                ctx['citation_group']['is_group']=True
        table['documents'].append(doc)
        table['contexts'].extend(found)
        extra.extend(found)
        x['document_ids'].append(doc['document_id'])
        x['context_ids'].extend(c['context_id'] for c in found)
        x.update(status=state,reason_code='alternative_'+state)
        attempt='ALT_'+sha[:24]
        x['attempt_ids'].append(attempt)
        table['acquisition_attempts'].append(dict(attempt_id=attempt,work_id=work['work_id'],candidate_ids=[x['candidate_id']],
            url=src['url'],document_id=doc['document_id'],status='succeeded',started_at=src['at'],finished_at=src['at']))
    cfg=read(package/'effective_config.json')
    cfg['cache_dir']=str(cache.resolve())
    finish(out,a_path,cfg,table,'b_'+uuid.uuid4().hex)
    problems=validate(a_path,out)
    if problems:
        raise ValueError(problems)
    return out,extra
