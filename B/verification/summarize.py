"""Create compact, auditable real-run summary without committing full PDFs."""
import argparse
from pathlib import Path
from module_b.core import read, write, records, digest


def main():
    p=argparse.ArgumentParser()
    p.add_argument('package')
    p.add_argument('out')
    args=p.parse_args()
    package=Path(args.package)
    docs={d['document_id']:d for d in records(package,'documents')}
    contexts=records(package,'contexts')
    write(args.out,dict(package=package.as_posix(), manifest_sha256=digest((package/'manifest.json').read_bytes()),
        coverage=read(package/'raw/coverage.json'),
        per_target={target:len({c['candidate_id'] for c in contexts if c['target_work_id']==target}) for target in {c['target_work_id'] for c in contexts}},
        documents=[{k:d[k] for k in ('document_id','work_id','source_url','sha256','page_count','parse_status')} for d in docs.values()],
        review_queue=[dict(context_id=c['context_id'], document_id=c['document_id'], page_start=c['location']['page_start'],
            page_end=c['location']['page_end'], quote=c['quote'], human_review_status='pending', reviewer=None) for c in contexts]))


if __name__=='__main__': main()
