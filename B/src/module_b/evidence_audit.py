"""Offline, additive B-02 audit. Never modifies canonical text or context IDs."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
from lxml import etree as ET
import pymupdf
from .core import read, records, write, norm, text, NS, digest,parse_tei,match_entries
from .citation_links import conflicts
from .section_structure import infer,xml_section
from .genre_evidence import extract_abstract,identify
from .layout_evidence import inspect_page,sentence


RULES=[('intro',r'\b(introduction|overview)\b'),
 ('background',r'\b(related|prior|background|literature|preliminar\w*)\b'),
 ('experiment',r'\b(experiment\w*|evaluat\w*|results?|ablation\w*|baselines?|datasets?|preprocessing|RQ\d+)\b'),
 ('discussion',r'\b(discussion|limitations?|conclusions?|future work)\b'),
 ('method',r'\b(method\w*|models?|approach\w*|architecture|design|framework|encoder\w*|decoder\w*|attention|extract\w*|construction|algorithm\w*|guidance|sampling|representation\w*|regularization|transformer\w*|utilization|semantic validation)\b')]


def classify(headings):
    for source,heading in headings:
        if len(heading)>160 or re.search(r'article in press|^table\b|^figure\b|^\(?\d+\)?$',heading,re.I):
            continue
        for kind,pattern in RULES:
            if re.search(pattern,heading,re.I):
                return dict(section_kind=kind,raw_heading=heading,heading_source=source,reason='heading_rule:'+pattern)
    return dict(section_kind='unknown',raw_heading=None,heading_source=None,reason='no_supported_heading')


def hierarchy(data,quote):
    root=ET.fromstring(data,ET.XMLParser(resolve_entities=False,no_network=True))
    needle=norm(quote[:120])
    matches=[p for p in root.xpath('//t:body//t:p',namespaces=NS) if needle and needle in norm(text(p))]
    if len(matches)!=1:
        return []
    headings=[]
    for div in matches[0].iterancestors():
        for h in div.findall('{'+NS['t']+'}head'):
            headings.append(('tei_ancestor',text(h)))
    return headings


def pdf_headings(path,page,quote,title=None):
    headings=[]
    if not page:
        return []
    with pymupdf.open(path) as pdf:
        for number in range(max(1,page-2),min(page,len(pdf))+1):
            lines=[]
            all_lines=[]
            for b in pdf[number-1].get_text('dict')['blocks']:
                for line in b.get('lines',[]):
                    value=' '.join(s['text'] for s in line['spans']).strip()
                    all_lines.append((value,line))
            # Use a uniquely located quote to exclude headings below its start.
            needle=norm(quote[:90]);flat=''.join(norm(v) for v,l in all_lines)
            cut=flat.find(needle) if needle else -1
            if number==page and (cut<0 or flat.count(needle)!=1):
                return []
            cursor=0
            for value,line in all_lines:
                    before=cursor;cursor+=len(norm(value))
                    if number==page and cut>=0 and before>cut:break
                    if title and len(norm(value))>25 and norm(value) in norm(title):continue
                    bold=any(s.get('flags',0)&16 for s in line['spans'])
                    peers=[v for v,l in all_lines if abs(l['bbox'][1]-line['bbox'][1])<3]
                    prefix=next((v for v in peers if re.fullmatch(r'(?:\d{1,2}(?:\.\d{1,2})*|[A-Z](?:\.\d{1,2})*)\.?',v)),None)
                    inline=bool(re.match(r'^(?:\d+(?:\.\d+)*\.?|[A-Z](?:\.\d+)*\.?)\s+[A-Z]',value))
                    # Bold table cells and bullet labels are not structural headings.
                    major=bool(re.fullmatch(r'(?:Introduction|Related Works?|Background|Preliminaries|Methods?|Methodology|Experiments?|Experimental Results|Results|Discussion|Conclusions?)',value,re.I))
                    if (inline or (bold and prefix) or (bold and major)) and 3<len(value)<140 and len(value.split())<18 and line['bbox'][1]>30 and not value.endswith(('.',',',';')):
                        lines.append((prefix+' ' if prefix and not inline else '')+value)
            headings.extend(('pdf_numbered_heading:p'+str(number),h) for h in lines)
    # Conservative candidates; page association requires human review.
    return list(reversed(headings))


def audit(bundle,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    bundle=Path(bundle);package=bundle/'b'
    ctx={c['context_id']:c for c in records(package,'contexts')}
    docs={d['document_id']:d for d in records(package,'documents')}
    works={w['work_id']:w for w in read(package/'assets/a_handoff.json')['citing_works']}
    genre_map={}
    for wid in sorted({d['work_id'] for d in docs.values()}):
        doc=next(d for d in docs.values() if d['work_id']==wid)
        abstract,basis=extract_abstract(package,doc)
        index=read(package/doc['index_path'])
        headings=[b.get('section') for b in index['blocks'] if b.get('section')]
        genre_map[wid]=dict(work_id=wid,title=works[wid]['title'],document_id=doc['document_id'],
            abstract_or_first_pages=abstract,abstract_basis=basis,**identify(works[wid]['title'],abstract,headings))
    rows=read(bundle/'verified/evidence_review_final.json')
    conflict_contexts={cid for r in rows if r['stop_reason']=='link_conflict' for cid in r['context_ids']}
    good=[r for r in rows if r['stop_reason']!='link_conflict']
    results=[]
    for r in good:
        c=ctx[r['context_ids'][0]];d=docs[c['document_id']]
        heads=hierarchy((package/d['structured_path']).read_bytes(),c['quote'])
        if c['location'].get('section'):
            heads.append(('original_context',c['location']['section']))
        survey=genre_map[c['citing_work_id']]['is_survey_hint'] is True
        if d['media_type']=='application/pdf':
            result=infer(package/d['file_path'],c['quote'],c['callout']['marker'],c['location']['page_start'],c['location']['page_end'],works[c['citing_work_id']]['title'],survey)
        else:
            result=xml_section(package/d['file_path'],c['quote'],survey) or classify(heads)
        if result['section_kind']=='unknown':
            fallback=classify(heads)
            if fallback['section_kind']!='unknown':
                result.update(fallback)
                if survey and result['section_kind']=='method':result['section_kind']='background'
                result['reason']='tei_fallback_requires_review;'+result['reason']
        results.append(dict(context_id=c['context_id'],candidate_id=c['candidate_id'],document_id=c['document_id'],
            quote=c['quote'],location=c['location'],original_section_kind=r.get('metadata',{}).get('section_kind','unknown'),
            heading_evidence=heads,**result,human_review_status='pending'))
    grouped=defaultdict(list)
    for r in results:
        c=ctx[r['context_id']]
        key=(c['citing_work_id'],c['target_work_id'])
        if not any(x['document_id']==c['document_id'] and x['span_start']==c['span_start'] and x['span_end']==c['span_end'] for x in grouped[key]):
            grouped[key].append(dict(context_id=c['context_id'],document_id=c['document_id'],span_start=c['span_start'],span_end=c['span_end'],
                quote=c['quote'],location=c['location'],section_kind=r['section_kind']))
    write(out/'sections.json',results)
    write(out/'pair_windows.json',[dict(citing_work_id=k[0],target_work_id=k[1],window_count=len(v),
        section_distribution=dict(Counter(x['section_kind'] for x in v)),windows=v) for k,v in grouped.items()])
    genres=list(genre_map.values())
    write(out/'genre_review.json',genres)
    a=read(package/'assets/a_handoff.json')
    targets={w['work_id']:w for w in a['representatives']}
    occurrences=[];isolated=[];seen=set()
    for candidate in a['candidates']:
        for d in docs.values():
            if d['work_id']!=candidate['citing_work_id'] or d['parse_status']!='parsed':
                continue
            index=parse_tei((package/d['structured_path']).read_bytes())
            matches=match_entries(index,targets[candidate['target_work_id']])
            if len(matches)!=1: continue
            entry,basis=matches[0]
            for ref in index['refs']:
                if '#'+entry['entry_id'] not in ref['targets']: continue
                b=ref['block'];pos=ref.get('marker_start')
                if pos is None: continue
                start=b['start']+pos;end=start+len(ref['marker'])
                key=(d['document_id'],candidate['target_work_id'],start,end)
                if key in seen: continue
                seen.add(key)
                row=dict(candidate_id=candidate['candidate_id'],citing_work_id=d['work_id'],target_work_id=candidate['target_work_id'],
                    document_id=d['document_id'],marker=ref['marker'],marker_start=start,marker_end=end,
                    paragraph_start=b['start'],paragraph_end=b['end'],paragraph=index['text'][b['start']:b['end']],
                    section=b['section'],physical_pages=ref['pages'],bibliography_entry_id=entry['entry_id'],
                    context_ids=[c['context_id'] for c in ctx.values() if c['candidate_id']==candidate['candidate_id'] and c['document_id']==d['document_id'] and c['span_start']<=start and end<=c['span_end']],
                    text_basis='parser_canonical_text',human_review_status='pending')
                row['isolation_reasons']=conflicts(index,ref,entry,targets[candidate['target_work_id']])
                if conflict_contexts.intersection(row['context_ids']):
                    row['isolation_reasons'].append('fixed_baseline_link_conflict')
                assert index['text'][start:end]==ref['marker']
                row['citation_sentence']=sentence(index['text'],start,end,b['start'],b['end'])
                if d['media_type']=='application/pdf':
                    pages=ref['pages'] or b['pages']
                    row['section_metadata']=infer(package/d['file_path'],row['paragraph'],row['marker'],min(pages) if pages else None,max(pages) if pages else None,works[d['work_id']]['title'],genre_map[d['work_id']]['is_survey_hint'] is True)
                else:
                    row['section_metadata']=xml_section(package/d['file_path'],row['paragraph'],genre_map[d['work_id']]['is_survey_hint'] is True) or classify(hierarchy((package/d['structured_path']).read_bytes(),row['paragraph']))
                row['neighbor_sections']=[x.get('section') for x in index['blocks'] if b['start']-2500<=x['start']<=b['end']+2500 and x.get('section')]
                if d['media_type']=='application/pdf':
                    with pymupdf.open(package/d['file_path']) as pdf:
                        row['page_backlinks']=[dict(page=p,text=pdf[p-1].get_text(),basis='PDF visual text, separate from canonical offsets') for p in ref['pages'] if 1<=p<=len(pdf)]
                (isolated if row['isolation_reasons'] else occurrences).append(row)
    layouts={}
    for row in occurrences:
        doc=docs[row['document_id']]
        if doc['media_type']!='application/pdf':continue
        anchor=row['section_metadata'].get('anchor') or {}
        pages=[anchor['page']] if anchor.get('page') else row['physical_pages']
        row['layout_refs']=[]
        for page in pages:
            for n in range(max(1,page-1),min(doc['page_count'],page+1)+1):
                key=doc['document_id']+':'+str(n)
                if key not in layouts:layouts[key]=dict(document_id=doc['document_id'],**inspect_page(str(package/doc['file_path']),n))
                row['layout_refs'].append(key)
    write(out/'page_layout_backlinks.json',layouts)
    write(out/'isolated_baseline_contexts.json',[dict(context_id=cid,reason='fixed_baseline_link_conflict') for cid in sorted(conflict_contexts)])
    dimerec=[]
    for doc in docs.values():
        if '3703555' in doc['work_id'] and doc['media_type']=='application/pdf':
            dimerec.extend(dict(document_id=doc['document_id'],**inspect_page(str(package/doc['file_path']),n)) for n in (5,6))
    write(out/'dimerec_pages_5_6.json',dimerec)
    parsed_ids={d['document_id'] for d in docs.values() if d['parse_status']=='parsed'}
    states=records(package,'candidate_status')
    denominator=[r for r in states if parsed_ids.intersection(r['document_ids'])]
    located={r['candidate_id'] for r in occurrences}
    write(out/'location_coverage.json',dict(parsed_candidates=len(denominator),located_candidates=sum(r['candidate_id'] in located for r in denominator),
        rate=sum(r['candidate_id'] in located for r in denominator)/len(denominator) if denominator else None,
        occurrence_count=len(occurrences),isolated_occurrences=len(isolated),isolated_baseline_contexts=len(conflict_contexts),
        basis='structured_callout_rules_not_human_accuracy'))
    write(out/'occurrences.json',occurrences)
    write(out/'isolated_occurrences.json',isolated)
    occurrence_pairs=defaultdict(list)
    for row in occurrences:occurrence_pairs[(row['citing_work_id'],row['target_work_id'])].append(row)
    write(out/'pair_occurrence_counts.json',[dict(citing_work_id=k[0],target_work_id=k[1],occurrence_count=len(v),
        sections=dict(Counter(x['section_metadata']['section_kind'] for x in v))) for k,v in occurrence_pairs.items()])
    # Fixed, stratified sample: include DimeRec and original unknown first, then stable IDs.
    ordered=sorted(results,key=lambda r:(0 if '3703555' in ctx[r['context_id']]['citing_work_id'] else 1 if r['original_section_kind']=='unknown' else 2,r['context_id']))
    write(out/'review30.json',ordered[:30])
    counts=dict(Counter(r['section_kind'] for r in results))
    write(out/'summary.json',dict(valid_contexts=len(results),isolated_contexts=len(rows)-len(good),
        section_counts=counts,classified=len(results)-counts.get('unknown',0),
        human_accuracy=None,genre_papers=len(genres),genre_precision=None,genre_recall=None,
        limitation='Window counts are not citation occurrence counts. This audit does not close issue #5.',
        input_sha256=digest((package/'assets/a_handoff.json').read_bytes())))
    print(read(out/'summary.json'))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--bundle',required=True);parser.add_argument('--out',required=True)
    args=parser.parse_args();audit(args.bundle,args.out)
