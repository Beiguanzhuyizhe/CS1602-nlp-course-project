import argparse, json, sys
from pathlib import Path
from dotenv import load_dotenv
from .pipeline import run, write_json
from .models import Spec, AuthorRecord, WorkRecord, CitationCandidate, DecisionEvent, Handoff

def main():
    p=argparse.ArgumentParser(description="A: scholar identity, representative works, FORWARD citation discovery")
    sub=p.add_subparsers(dest="command",required=True)
    r=sub.add_parser("run")
    r.add_argument("--spec",required=True)
    r.add_argument("--out",required=True)
    r.add_argument("--cache",default="cache/http")
    r.add_argument("--env-file",default=".env")
    r.add_argument("--offline",action="store_true")
    v=sub.add_parser("validate")
    v.add_argument("handoff")
    e=sub.add_parser("enrich", help="Add traceable fulltext locations without resampling candidates")
    e.add_argument("--handoff", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--cache", required=True)
    e.add_argument("--offline", action="store_true")
    e.add_argument("--catalog", help="Optional explicitly reviewed source hints; not automatic search")
    s=sub.add_parser("schemas")
    s.add_argument("--out",default="schemas")
    args=p.parse_args()
    if args.command=="enrich":
        from .fulltext import enrich
        print(json.dumps(enrich(args.handoff,args.out,args.cache,offline=args.offline,catalog=args.catalog),ensure_ascii=False))
        return 0
    if args.command=="run":
        load_dotenv(args.env_file, override=False)
        manifest, coverage=run(args.spec,args.out,args.cache,offline=args.offline)
        print(json.dumps({"manifest":manifest,"counts":{k:v for k,v in coverage.items() if isinstance(v,(int,str))}},ensure_ascii=False,indent=2))
        return 0 if manifest["status"]=="completed" else 2
    if args.command=="validate":
        h=Handoff.model_validate_json(Path(args.handoff).read_text(encoding="utf-8"))
        print(f"VALID: {len(h.representatives)} representatives, {len(h.candidates)} edges")
        return 0
    Path(args.out).mkdir(parents=True,exist_ok=True)
    for cls in [Spec,AuthorRecord,WorkRecord,CitationCandidate,DecisionEvent,Handoff]:
        write_json(Path(args.out)/(cls.__name__+".schema.json"),cls.model_json_schema())
    return 0

if __name__=="__main__":
    sys.exit(main())
