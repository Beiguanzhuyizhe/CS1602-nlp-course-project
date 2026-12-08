"""Compare business outputs, excluding run IDs and online/cache provenance mode."""
import argparse, json
from pathlib import Path

def clean(value):
    if isinstance(value,dict):
        return {k:clean(v) for k,v in value.items() if k not in {"run_id","retrieval_mode"}}
    if isinstance(value,list):return [clean(v) for v in value]
    return value

def main():
    p=argparse.ArgumentParser()
    p.add_argument("original")
    p.add_argument("replay")
    p.add_argument("--out")
    a=p.parse_args()
    checks={}
    for name in ["handoff.json","coverage.json"]:
        x=json.loads((Path(a.original)/"raw"/name).read_text(encoding="utf-8"))
        y=json.loads((Path(a.replay)/"raw"/name).read_text(encoding="utf-8"))
        checks[name]=clean(x)==clean(y)
    manifest=json.loads((Path(a.replay)/"manifest.json").read_text(encoding="utf-8"))
    checks["offline_network_requests_zero"]=manifest["requests"]==0 and manifest["started_mode"]=="offline"
    result={"checks":checks,"passed":all(checks.values()),"ignored_fields":["run_id","retrieval_mode"]}
    text=json.dumps(result,ensure_ascii=False,indent=2)
    if a.out:Path(a.out).write_text(text,encoding="utf-8")
    print(text)
    return 0 if result["passed"] else 1

if __name__=="__main__":raise SystemExit(main())
