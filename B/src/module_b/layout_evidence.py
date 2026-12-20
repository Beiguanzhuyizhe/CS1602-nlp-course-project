"""Literal PDF table/numbered-equation back-links; no automatic attribution."""
from functools import lru_cache
import re
import pymupdf


@lru_cache(maxsize=160)
def inspect_page(path,number):
    with pymupdf.open(path) as pdf:
        page=pdf[number-1];text=page.get_text()
        result=dict(page=number,text=text,text_basis='pdf_page_text_not_canonical_offsets',tables=[],equation_number_candidates=[])
        try:
            for table in page.find_tables().tables:
                result['tables'].append(dict(bbox=list(table.bbox),grid=table.extract(),
                    header=table.header.names,header_external=table.header.external,
                    attribution='unverified_table_on_or_near_citation_page'))
        except (ValueError,RuntimeError) as exc:result['table_error']=type(exc).__name__
        for match in re.finditer(r'\((\d{1,3})\)',text):
            result['equation_number_candidates'].append(dict(number=int(match[1]),
                start=max(0,match.start()-500),end=min(len(text),match.end()+500),
                quote=text[max(0,match.start()-500):match.end()+500],
                status='number_candidate_not_verified_equation'))
        return result


def sentence(text,start,end,lower,upper):
    boundaries=[lower]
    for m in re.finditer(r'[.!?](?:\s+|(?=[A-Z]))',text[lower:upper]):
        pos=lower+m.start();prefix=text[max(lower,pos-8):pos]
        if re.search(r'\b(?:al|et|Fig|Eq|Dr|vs|e\.g|i\.e)$',prefix,re.I):continue
        if pos>0 and pos+1<len(text) and text[pos-1].isdigit() and text[pos+1].isdigit():continue
        boundaries.append(lower+m.end())
    left=max(b for b in boundaries if b<=start)
    right=next((b for b in boundaries if b>=end),upper)
    return dict(quote=text[left:right],span_start=left,span_end=right,text_basis='parser_canonical_text',boundary_method='punctuation_rule_requires_review')
