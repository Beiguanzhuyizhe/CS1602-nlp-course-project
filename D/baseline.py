"""Check the shared candidate snapshot and optionally compare two offline outputs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

FIXED = Path(__file__).resolve().parents[1] / "A/runs/lin_zhouhan_sources_20261210/handoff.json"
EXPECTED = "4bcecd9fac66bb38531cda292f2d9bf24ec0122185ee38279d9a34a2007c6287"


def snapshot():
    data = FIXED.read_bytes()
    if sha256(data).hexdigest() != EXPECTED:
        raise ValueError("Check fixed handoff bytes against the baseline tag")
    handoff = json.loads(data)
    print("SHA256", EXPECTED)
    print("Targets", len(handoff["representatives"]), "candidates", len(handoff["candidates"]))


def results(folder):
    rows = json.loads((folder / "evidence_review_final.json").read_bytes())
    valid = [r for r in rows if r["stop_reason"] != "link_conflict"]
    counts = Counter((r["citing_work_id"], r["target_work_id"]) for r in valid)
    print(folder, "valid", len(valid), "isolated", len(rows)-len(valid),
          "occurrences per pair", dict(sorted(Counter(counts.values()).items())))
    for field in ("section_kind", "genre"):
        print(field, dict(Counter(r["metadata"].get(field, "unknown") for r in valid)))
    fields = ("candidate_id", "evidence_id", "target_work_id", "citing_work_id",
              "sentiment", "impact", "stop_reason", "source_quotes")
    by_id = {}
    for r in rows:
        k, = r["context_ids"]
        if k in by_id:
            raise ValueError("duplicate context " + k)
        by_id[k] = (sorted(r["usage_labels"]), *(r[f] for f in fields))
    return by_id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    snapshot()
    if args.replay and not args.reference:
        parser.error("--replay needs --reference")
    if args.reference:
        evidence = args.reference / "evidence_review_final.json"
        if not evidence.is_file():
            raise SystemExit("Missing reference evidence: " + str(evidence) +
                             ". Unpack the authorized phase3 pack; missing cache is not an unknown conclusion.")
        ref = results(args.reference)
        if len(ref) != 63:
            raise ValueError("expected all 63 baseline contexts")
        ref_rows = json.loads((args.reference / "evidence_review_final.json").read_bytes())
        isolated = [r for r in ref_rows if r["stop_reason"] == "link_conflict"]
        valid = [r for r in ref_rows if r["stop_reason"] != "link_conflict"]
        print("Distinguish valid", len(valid), "isolated", len(isolated),
              "cache_miss_is_not_unknown")
        if args.replay:
            actual = results(args.replay)
            missing = sorted(ref.keys() - actual.keys())
            if missing:
                raise SystemExit("Replay cache or output missing contexts; not treated as unknown: " + ", ".join(missing))
            changed = sorted(k for k in ref.keys() | actual.keys() if ref.get(k) != actual.get(k))
            if changed:
                raise SystemExit("Missing or changed contexts: " + ", ".join(changed))
            print("Matched", len(ref), "context decisions and quotes")
