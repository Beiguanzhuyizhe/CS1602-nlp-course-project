"""Export a reproducible, hash-checked metadata sidecar for the shared B package."""
import argparse
from pathlib import Path
import shutil
import json
from .core import read,records,write,digest,now,stable
from .validation import validate

FILES=('sections.json','genre_review.json','occurrences.json','isolated_occurrences.json',
       'isolated_baseline_contexts.json','pair_occurrence_counts.json','pair_windows.json',
       'page_layout_backlinks.json','dimerec_pages_5_6.json','location_coverage.json','summary.json')

def export(audit,package,out):
    audit,package,out=map(Path,(audit,package,out))
    errors=validate(package/'assets/a_handoff.json',package)
    if errors:raise ValueError(errors)
    contexts={c['context_id']:c for c in records(package,'contexts')}
    docs={d['document_id']:d for d in records(package,'documents')}
    rows=read(audit/'sections.json')
    if len({r['context_id'] for r in rows})!=len(rows):raise ValueError('duplicate overlay context')
    for row in rows:
        if row['quote']!=contexts[row['context_id']]['quote']:raise ValueError('original context changed')
    for row in read(audit/'occurrences.json'):
        doc=docs[row['document_id']]
        body=(package/doc['canonical_text_path']).read_text(encoding='utf-8')
        if body[row['marker_start']:row['marker_end']]!=row['marker']:raise ValueError('marker offsets')
        sentence=row['citation_sentence']
        if body[sentence['span_start']:sentence['span_end']]!=sentence['quote']:raise ValueError('sentence offsets')
    out.mkdir(parents=True,exist_ok=False)
    for name in FILES:shutil.copyfile(audit/name,out/name)
    runid='b_metadata_'+stable(now(),digest((audit/'sections.json').read_bytes()))
    overlay=[dict(schema_version='1.0.0',run_id=runid,context_id=r['context_id'],document_id=r['document_id'],
        original_section=r['location'].get('section'),section_kind=r['section_kind'],section_path=r.get('section_path',[]),
        callout_anchor=r.get('anchor'),source_heading=r['raw_heading'],reason=r['reason'],human_confirmed=False) for r in rows]
    (out/'context_metadata.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in overlay),encoding='utf-8',newline='\n')
    write(out/'manifest.json',dict(module='B_metadata_overlay',schema_version='1.0.0',run_id=runid,created_at=now(),
        data_kind='real',status='partial',upstream_package_sha256=digest((package/'manifest.json').read_bytes()),
        upstream_input_sha256=digest((package/'assets/a_handoff.json').read_bytes()),
        code_sha256=digest(b''.join(p.read_bytes() for p in sorted(Path(__file__).parent.glob('*.py')))),
        import_rule='Left join by unchanged context_id to the matching phase3 B package; do not overwrite quotes, raw files or C semantic labels.',
        artifact_index={p.stem:p.name for p in out.iterdir() if p.is_file()},
        artifact_hashes={p.name:digest(p.read_bytes()) for p in out.iterdir() if p.is_file()},
        limitations=['Not a complete fulltext B package.','Classification and genre candidates require adjudication; no private human annotations included.']))
    print('Verified metadata overlay:',out)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--audit',required=True);p.add_argument('--package',required=True);p.add_argument('--out',required=True)
    a=p.parse_args();export(a.audit,a.package,a.out)
