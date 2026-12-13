"""Conservative extraction of baseline rows from PDF tables with aligned metric headers."""
import re
import pymupdf


def compact(text):
    return re.sub(r'[^a-z0-9]', '', text.lower())


def aligned_rows(grid, alias):
    """Only split merged cells when row counts and metric widths agree."""
    if len(grid)<2 or len(grid[0])<2 or not alias:
        return
    header=[(c or '').strip() for c in grid[0]]
    if any(not cell for cell in header):
        return
    columns=[]
    for cell in header[1:]:
        *parent,leaf=cell.splitlines()
        keys=leaf.split()
        if len(keys)>1 and all(re.fullmatch('[A-Z]{1,6}',k) for k in keys):
            columns.append([' '.join(parent+[k]) for k in keys])
        else:
            columns.append([' '.join(cell.split())])
    names=sum(columns,[])
    if len(names)!=len(set(names)):
        return
    for row in grid[1:]:
        cells=[(c or '').strip().splitlines() for c in row]
        if len(cells)!=len(header) or len({len(c) for c in cells})!=1:
            continue
        for label,*values in zip(*cells):
            if not re.search(r'(?<![A-Za-z0-9])'+re.escape(alias)+r'(?![A-Za-z0-9])',label,re.I):
                continue
            fields=[v.split() for v in values]
            if any(len(field)!=len(col) for field,col in zip(fields,columns)):
                continue
            values=sum(fields,[])
            if not all(re.fullmatch(r'[-−–—]+|[+-]?\d+(?:\.\d+)?%?[*†‡]?',v) for v in values):
                continue
            yield dict(approach=label,metrics=dict(zip(names,values)))


def table_rows(path,ctx,target):
    title=target['title']
    alias=title.split(':')[0]
    if not re.fullmatch(r'[A-Z][A-Z0-9-]{2,15}',alias) or alias not in ctx['quote']:
        return []
    if len(re.findall(r'\d+\.\d+',ctx['quote']))<2:
        return []
    loc=ctx['location']
    if not loc.get('page_start'):
        return []
    result=[]
    with pymupdf.open(path) as pdf:
        for n in range(loc['page_start'],min(loc['page_end'],loc['page_start']+2)+1):
            page=pdf[n-1]
            tables=page.find_tables()
            for table in tables.tables:
                for row in aligned_rows(table.extract(),alias):
                    metrics=row['metrics']
                    numeric=[v for v in metrics.values() if re.search(r'\d',v)]
                    if not numeric or not all(re.search(r'(?<![\d.])'+re.escape(v)+r'(?![\d.])',ctx['quote']) for v in numeric):
                        continue
                    # Avoid attributing a combined system's score to a single component.
                    if ('picard' in compact(row['approach']))!=('picard' in compact(ctx['quote'])):
                        continue
                    result.append(dict(row,page=n,bbox=list(table.bbox)))
    return result
