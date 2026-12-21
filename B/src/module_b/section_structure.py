"""Document structure, not citation usage. Never reads annotations or work/context IDs."""
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
import re
import unicodedata
import pymupdf
from lxml import etree as ET


def compact(value):
    return ''.join(c.lower() for c in unicodedata.normalize('NFKD',value) if c.isascii() and c.isalnum())


def heading_text(value):
    value=' '.join(re.sub(r'[\x00-\x1f]', ' ', value).split())
    return re.sub(r'\b([A-Z])\s+(?=[A-Z]{2,}\b)',r'\1',value)


def kind(title,survey=False):
    value=heading_text(title)
    if re.match(r'^2(?:\s|\.)',value) and re.search('motivation',value,re.I):return 'background'
    rules=[('background',r'related|background|literature|preliminar|overview|existing|prior work|text.to.sql systems'),
           ('intro',r'introduction|motivation'),
           ('experiment',r'experiment|evaluation|results|ablation|robustness|datasets?|preprocessing|\bRQ\d+|\bpilot stud(?:y|ies)\b'),
           ('discussion',r'limitation|discussion|conclusion|future work'),
           ('method',r'method|model|framework|architecture|design|approach|encoder|decoder|attention|extraction|construction|representation|utilization|validation|guidance|sampling|transformer|\b(?:gru|lstm|layers?|network|projection fusion|implementation details)\b')]
    for label,pattern in rules:
        if re.search(pattern,value,re.I):
            return 'background' if survey and label=='method' else label
    if survey and re.search(r'\b(?:applications?|types of|taxonomy|classification)\b',value,re.I):
        return 'background'
    return 'unknown'


PREFIX=re.compile(r'^([0-9]{1,2}(?:\.[0-9]{1,2})*|[IVX]{1,5}|[A-H])\.?\s+(.+)')
MAJOR=re.compile(r'^(Introduction|Related Works?|Background|Preliminaries|Overview|Motivation|Methods?|Methodology|Experiments?|Results|Discussion|Conclusions?|Limitations|References)$',re.I)


@lru_cache(maxsize=48)
def pdf_structure(path):
    lines=[];headings=[];flat='';ends=[]
    with pymupdf.open(path) as pdf:
        for page_num,page in enumerate(pdf,1):
            page_lines=[line for b in page.get_text('dict',flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)['blocks'] for line in b.get('lines',[])]
            modal=Counter(round(s['size'],1) for line in page_lines for s in line['spans'] for _ in range(max(1,len(s['text'])//8))).most_common(1)
            body_size=modal[0][0] if modal else 10
            # Only neighboring baselines can provide a detached heading number.
            baselines=defaultdict(list)
            for line in page_lines:
                baselines[int(line['bbox'][1]//3)].append(line)
            for line in page_lines:
                raw=' '.join(s['text'] for s in line['spans']).strip();value=heading_text(raw)
                offset=len(flat);flat+=compact(raw);ends.append(len(flat))
                row=dict(text=raw,page=page_num,bbox=list(line['bbox']),start=offset,end=len(flat),line_index=len(lines))
                lines.append(row)
                if line['bbox'][1]<25 or line['bbox'][1]>page.rect.height-30 or len(value)>150:continue
                match=PREFIX.match(value)
                bucket=int(line['bbox'][1]//3)
                peers=(other for b in (bucket-1,bucket,bucket+1) for other in baselines[b]
                       if abs(other['bbox'][1]-line['bbox'][1])<3 and 0<=line['bbox'][0]-other['bbox'][2]<48)
                numbers=(heading_text(' '.join(s['text'] for s in other['spans'])) for other in peers)
                prefix=next((v.rstrip('.') for v in numbers if re.fullmatch(r'(?:[0-9]{1,2}(?:\.[0-9]{1,2})*|[IVX]{1,5}|[A-H])\.?',v)),None)
                if match:prefix,caption=match.groups()
                else:caption=value
                bold=any(s.get('flags',0)&16 or re.search('bold|black|heavy',s.get('font',''),re.I) for s in line['spans'])
                large=max((s['size'] for s in line['spans']),default=0)>body_size+.6
                capitals=caption.upper()==caption and bool(re.search('[A-Z]{3}',caption))
                if not ((prefix and (bold or large or capitals)) or (bold and MAJOR.fullmatch(caption))):continue
                if prefix and prefix[0].isdigit() and int(prefix.split('.')[0])>20:continue
                if len(caption)<4 or len(caption.split())>18 or re.match(r'figure|table|https?|doi\b',caption,re.I):continue
                if caption.endswith(('.',',',';','-')) and not MAJOR.fullmatch(caption):continue
                if sum(ch.isdigit() for ch in caption)>max(3,len(caption)*.12):continue
                if prefix and '.' not in prefix and kind(caption)=='unknown' and re.search(r'[A-Z]{2,}.*\d',caption):continue
                if not re.search('[A-Za-z]{3}',caption):continue
                if prefix and kind(caption)=='unknown' and re.fullmatch(r'[A-Z0-9+() -]{2,12}',caption) and any(ch.isdigit() for ch in caption):continue
                words=re.findall(r'[A-Za-z][A-Za-z-]*',caption)
                if len(words)>6 and sum(w[0].isupper() for w in words)/len(words)<.3:continue
                level=len(prefix.split('.')) if prefix else 1
                headings.append(dict(row,raw_heading=(prefix+' ' if prefix else '')+caption,caption=caption,prefix=prefix,level=level,source='pdf_heading'))
    return dict(lines=lines,headings=headings,text=flat,ends=ends)


def locate(index,quote,marker,page_start,page_end):
    pos=quote.find(marker) if marker else -1
    needles=[]
    if pos>=0:
        needles.extend([compact(quote[max(0,pos-100):pos+len(marker)+90]),compact(quote[max(0,pos-65):pos+len(marker)])])
    needles.append(compact(quote[:140]))
    for needle in needles:
        if len(needle)<25:continue
        hits=[];start=0
        while (at:=index['text'].find(needle,start))>=0:
            line=index['lines'][bisect_right(index['ends'],at)]
            if not page_start or page_start<=line['page']<=(page_end or page_start):hits.append(at)
            start=at+1
        if len(hits)==1:
            line=index['lines'][bisect_right(index['ends'],hits[0])]
            return dict(offset=hits[0],page=line['page'],bbox=line['bbox'],basis='unique_normalized_pdf_phrase',phrase=needle)
    return None


def resolve_path(headings,survey=False):
    stack=[];highest=0
    for h in headings:
        prefix=h.get('prefix')
        if prefix and prefix[0].isdigit():
            if not prefix.isascii():
                continue
            number=int(prefix.split('.')[0])
            if number<highest:continue
            highest=max(highest,number)
        while stack and stack[-1]['level']>=h['level']:stack.pop()
        stack.append(h)
    # Specific physical chapter controls the label; do not label a method mention
    # inside Related Work as the paper's own Method chapter.
    for h in stack:
        label=kind(h['raw_heading'],survey)
        if label!='unknown':return label,stack,h
    return 'unknown',stack,None


def infer(path,quote,marker,page_start,page_end,title='',survey=False):
    index=pdf_structure(str(path));anchor=locate(index,quote,marker,page_start,page_end)
    if not anchor:return dict(section_kind='unknown',raw_heading=None,reason='no_unique_pdf_anchor',section_path=[],anchor=None)
    candidates=[h for h in index['headings'] if h['start']<anchor['offset'] and not (len(compact(h['caption']))>25 and compact(h['caption']) in compact(title))]
    label,stack,chosen=resolve_path(candidates,survey)
    return dict(section_kind=label,raw_heading=chosen['raw_heading'] if chosen else None,
        heading_source=('pdf_structure:p'+str(chosen['page'])) if chosen else None,
        reason='physical_heading_ancestry' if chosen else 'unclassified_structural_path',
        section_path=stack,anchor=anchor)


def xml_section(path,quote,survey=False):
    root=ET.parse(str(path),ET.XMLParser(resolve_entities=False,no_network=True))
    for node in root.iter():
        if isinstance(node.tag,str):node.tag=ET.QName(node).localname
    needle=compact(quote[:120])
    matches=[p for p in root.xpath('//body//p') if needle in compact(''.join(p.itertext()))]
    if len(matches)!=1:return None
    headings=[]
    for sec in reversed(list(matches[0].iterancestors())):
        title=sec.find('title')
        if title is not None:
            value=' '.join(''.join(title.itertext()).split())
            headings.append(dict(caption=value,raw_heading=value,level=len(headings)+1,page=None,source='xml_section'))
    label,stack,h=resolve_path(headings,survey)
    return dict(section_kind=label,raw_heading=h['raw_heading'] if h else None,heading_source='xml_ancestor',reason='source_xml_ancestry',section_path=stack,anchor=dict(basis='unique_normalized_xml_paragraph',page=None))
