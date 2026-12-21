"""Bind a numbered table and its row citations to a bibliography entry.

Only used if an evaluation phrase explicitly cites a table. Silence on a missing
row is never itself a sentiment classification.
"""
import re
import unicodedata
from pathlib import Path

import pymupdf


def compact(value):
    return "".join(ch for ch in unicodedata.normalize("NFKC", value).casefold() if ch.isalnum())


def target_number(marker, title, bibliography):
    """Resolve the number in the PDF itself. TEI identifiers can be off by one."""
    if not re.fullmatch(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]", marker):
        return None
    numbers = set(re.findall(r"\d+", marker))
    if len(numbers) > 30 or len(compact(title)) < 14:
        return None
    entries = list(re.finditer(r"(?m)^\s*\[(\d+)\][ \t]+", bibliography))
    matches = []
    for i, m in enumerate(entries):
        if m[1] not in numbers:
            continue
        end = entries[i + 1].start() if i + 1 < len(entries) else len(bibliography)
        block = bibliography[m.end():min(end, m.end()+650)]
        if compact(title) in compact(block):
            matches.append(int(m[1]))
    return matches[0] if len(matches) == 1 else None


def on_page(page, number):
    """A single nearby caption must unambiguously identify one extracted grid."""
    caption = re.compile(r"(?i)^\s*(?:table|tab\.)\s*"+str(number)+r"\s*[:.]\s+")
    boxes = [b for b in page.get_text("blocks") if caption.match(b[4])]
    if len(boxes) != 1:
        return None
    x0, y0, x1, y1, text = boxes[0][:5]
    candidates = []
    for table in page.find_tables().tables:
        a, b, c, d = table.bbox
        if min(c, x1) <= max(a, x0) or min(abs(b-y1),abs(y0-d)) > 26:
            continue
        refs = set()
        for row in table.extract():
            for cell in row:
                for group in re.findall(r"\[(\d+(?:\s*,\s*\d+)*)\]", cell or ""):
                    refs.update(int(n) for n in re.findall(r"\d+", group))
        if refs and len(refs) <= 80:
            candidates.append(dict(number=number, page=page.number+1, caption=text.strip()[:320],
                                   row_references=sorted(refs), bbox=list(table.bbox)))
    return candidates[0] if len(candidates) == 1 else None


def lookup(path: Path, ctx, title, phrase):
    tags = re.findall(r"(?i)\b(?:table|tab\.)\s*(\d+)\b", phrase or "")
    if not tags or len(set(tags)) != 1 or not phrase or phrase not in ctx["quote"]:
        return None
    marker = ctx["callout"]["marker"]
    if not marker or marker not in ctx["quote"] or ctx["citation_link_status"] != "verified":
        return None
    start = ctx["location"].get("page_start")
    if not start:
        return None
    with pymupdf.open(path) as pdf:
        # Limit work. No match or incomplete extraction means no extra evidence.
        if not 1 <= start <= len(pdf) or len(pdf) > 180:
            return None
        bibliography = "\n".join(page.get_text() for page in pdf)
        target = target_number(marker, title, bibliography)
        if target is None:
            return None
        matches = [item for i in range(max(0,start-2), min(len(pdf),start+1))
                   if (item := on_page(pdf[i],int(tags[0])))]
        if len(matches) == 1:
            return dict(matches[0],target_number=target, matched=target in matches[0]["row_references"])
    return None