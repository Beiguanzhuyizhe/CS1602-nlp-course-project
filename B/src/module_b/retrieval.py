"""Local BM25 + optional dense retrieval with source offsets."""
import re
from collections import Counter
from math import log
import numpy as np
import pymupdf


def tokens(s):
    return re.findall(r'[a-z0-9]+(?:-[a-z0-9]+)*',s.lower())


def genre(title):
    for kind,pattern in [('survey',r'\b(survey|review|systematic mapping)\b'),('benchmark',r'\bbenchmark'),('dataset',r'\b(dataset|corpus)\b')]:
        if re.search(pattern,title,re.I):
            return kind
    return 'unknown'


def section_kind(name):
    for k,p in [('intro','intro|abstract'),('background','related|prior|background|literature'),
                ('experiment','evaluat|experiment|result|ablation|baseline'),('discussion','discussion|limitation|conclu'),
                ('method','method|model|approach|architecture|design|framework')]:
        if re.search(p,name or '',re.I):
            return k
    return 'unknown'


def pdf_index(data):
    with pymupdf.open(stream=data,filetype='pdf') as pdf:
        blocks, text=[], ''
        for i,page in enumerate(pdf,1):
            start=len(text)
            text+=page.get_text()+'\n'
            blocks.append(dict(start=start,end=len(text),pages=[i],section='',paragraph_id='page'+str(i)))
    return dict(text=text,blocks=blocks)


def chunks(index, size=400, overlap=60):
    text=index['text']
    words=list(re.finditer(r'\S+',text))
    blocks=index['blocks']
    i=0
    while i<len(words):
        j=min(i+size,len(words))
        if j<len(words):
            cuts=[b['end'] for b in blocks if words[i+size//2].start()<b['end']<=words[j-1].end()]
            if cuts:
                while words[j-1].start()>=max(cuts):
                    j-=1
        start,end=words[i].start(),words[j-1].end()
        spanning=[b for b in blocks if b['start']<end and b['end']>start]
        yield dict(start=start,end=end,text=text[start:end],pages=sorted({p for b in spanning for p in b['pages']}),
                   section=next((b['section'] for b in spanning if b.get('section')),''))
        if j==len(words):
            break
        i=max(i+1,j-overlap)


class Index:
    def __init__(self, data, embed=None):
        self.rows=list(chunks(data))
        self.tf=[Counter(tokens(t['text'])) for t in self.rows]
        self.df=Counter(w for tf in self.tf for w in tf)
        self.avg=max(1,sum(sum(t.values()) for t in self.tf)/max(1,len(self.tf)))
        self.embed=embed
        self.matrix=embed([r['text'] for r in self.rows]) if embed and self.rows else None

    def search(self, query, n=5, vector=None):
        scores=Counter()
        def add(order):
            for j,i in enumerate(order[:10],1):
                scores[int(i)]+=1/(60+j)
        def score(tf):
            return sum(log((len(self.rows)+1)/(self.df[w]+.5))*tf[w]*2.2/
                       (tf[w]+1.2*(.25+.75*sum(tf.values())/self.avg)) for w in set(tokens(query)) if tf[w])
        bm=list(map(score,self.tf))
        add(sorted((i for i,v in enumerate(bm) if v>0),key=bm.__getitem__,reverse=True))
        if self.matrix is not None:
            if vector is None:
                vector=self.embed([query])[0]
            add(np.argsort(-(self.matrix @ vector)))
        return [dict(self.rows[i],rank=j,rrf=v) for j,(i,v) in enumerate(scores.most_common(n),1)]


def page_evidence(path, page, marker):
    """Keep formulae and text lost in TEI. Never mix PDF and TEI offsets."""
    with pymupdf.open(path) as pdf:
        if page and 1<=page<=len(pdf):
            text=pdf[page-1].get_text()
            i=text.lower().find(marker.lower())
            if i>=0:
                return dict(page=page,text=text[max(0,i-320):i+850],basis='pdf')
    return None
