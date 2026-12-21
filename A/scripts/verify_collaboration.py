"""Produce a shareable receipt. No PDFs, model outputs or machine paths in it."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "D"))
from baseline import FIXED, EXPECTED, results

BASE = "phase3-20261214"
# Exact bytes of the original external package. Never generate an expected
# value from the same directory that is being tested.
PINS = {
    "b/assets/a_handoff.json": EXPECTED,
    "verified/1703.03130.json": "bc1f03a6dc09424ed3dfd40f4c5a86f6fa046577a3c52aba534f1d5485ec106d",
    "verified/2205.06983.json": "20beab42fe9053da2325e063d43ec00a56bb0502593418334d52846a4f418992",
    "b/manifest.json": "f6d6fac9efeaed2caea4cd9110481465d9678166d67bdf355f6d5ef57aab66a1",
    "active.json": "fa267be826b1754832621da5b6de115e7a54a079275901d3dbeddeedab735292",
    "input.json": "e440eb6f54e256cdcdb467eb0fea34cb8b34685eaf5d6579d1c99ab0a8805444",
    "requested.json": "df0dd064962b4ff7b11828f7f881db2dc94691f10873bc7c5dfe4c2ddc05b6c2",
    "identity_supplement.json": "853346d86a73c026de55a46951b69af958a60268a675fbcf3bb877ec9d027403",
    "verified/evidence_review_final.json": "6f81180a3601bc19a88494ad5b43837d4d277a27a3df1f5d051b3e819a2abda9",
    "verified/claims.json": "dab082c17ecad8ef8586c769a1c12ed6dbe3a0cbfeaf43a7a083e5b511f1d099",
    "verified/summary.json": "9d778741bbf92f398f562ddd245fd65df2048e8b5e3fa22c87b04fb1fc3d53b7",
    "verified/people.json": "06634aa21809401619b67b47baa280362c20a246ffe42fa5ab1576c5312ad65c",
    "verified/supplemental_identities.json": "ba29466d84a3ade63de14184ac3eb29d9a5911bc2c383338936bfe38cba31b5f",
}


def read(path):
    return json.loads(path.read_bytes())


def check_file(path, expected):
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("Missing or changed input: " + path.name)


def check_package(bundle):
    for name, sha in PINS.items():
        check_file(bundle / name, sha)
    folder = (bundle / "b").resolve()
    for name, sha in read(folder / "manifest.json")["artifact_hashes"].items():
        f = (folder / name).resolve()
        if not f.is_relative_to(folder):
            raise ValueError("B manifest path outside package")
        check_file(f, sha)


def compare(bundle, replay):
    execution = read(replay / "execution.json")
    calls = execution["run_calls"]
    if execution["mode"] != "offline" or execution["channels"] or any(
        calls[k] != 0 for k in ("model", "vector", "web", "identity", "tokens")
    ):
        raise ValueError("Expected offline execution with zero service calls")
    # D's compact comparison excludes e.g. contribution scope. Audit every field
    # of each decision too, without putting examples or excerpts in the receipt.
    def decisions(folder):
        result = {}
        for row in read(folder / "evidence_review_final.json"):
            cid, = row["context_ids"]
            if cid in result:
                raise ValueError("Duplicate context")
            result[cid] = row
        return result

    expected = results(bundle / "verified")
    actual = results(replay)
    changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
    left_rows, right_rows = decisions(bundle / "verified"), decisions(replay)
    detail = {}
    for key in sorted(left_rows.keys() & right_rows.keys()):
        original, repeated = left_rows[key], right_rows[key]
        if original != repeated:
            detail[key] = sorted(k for k in original.keys() | repeated.keys()
                                 if k not in original or k not in repeated or original[k] != repeated[k])
    changed = sorted(set(changed) | set(detail))
    differences = []
    for name in ("claims.json", "people.json", "supplemental_identities.json", "summary.json"):
        left = read(bundle / "verified" / name)
        right = read(replay / name)
        # Lists are indexed by case, person or evidence. Case order is not semantic.
        if isinstance(left, list) and isinstance(right, list):
            def index(row):
                return json.dumps(row, sort_keys=True)
            left, right = sorted(left, key=index), sorted(right, key=index)
        if left != right:
            differences.append(name)
    rows = read(replay / "evidence_review_final.json")
    isolated = sum(r["stop_reason"] == "link_conflict" for r in rows)
    return dict(valid=len(rows)-isolated, isolated=isolated, changed=changed,
                changed_fields=detail, differing_tables=differences, calls=calls,
                passed=not changed and not differences and len(rows) == 63 and isolated == 4)


def drift(parsed, candidates):
    baseline = read(ROOT / "A/verification/public_reference.json")
    previous = set(baseline["parsed_ids"])
    if (baseline["snapshot"] != BASE or baseline["input_sha256"] != EXPECTED or
            not previous <= set(candidates) or len(previous) != 40):
        raise ValueError("Invalid public reference cohort")
    return dict(gained=sorted(set(parsed) - previous), lost=sorted(previous - set(parsed)))


def cold_stats(folder, candidates):
    summary = read(folder / "summary.json")
    calls = summary["calls"]
    if summary["replay"] or calls["web"] <= 0 or any(calls[k] for k in ("model", "identity", "vector")):
        raise ValueError("Not a public cold run")
    found = []
    counts = Counter()
    hashes = set()
    for key, work in candidates.items():
        row = read(folder / "results" / (key + ".json"))
        if row["candidate"] != key or row["work"] != work:
            raise ValueError("Mismatched candidate " + key)
        counts[row["status"]] += 1
        if row["status"] == "parsed":
            src = row["source"]
            if (src["service"] != "web" or src["status"] != 200 or
                    not src["url"].startswith("https://") or not re.fullmatch("[a-f0-9]{64}", src["id"])):
                raise ValueError("Expected a public document")
            check_file(folder / "cache/web" / src["id"], src["sha256"])
            hashes.add(src["sha256"])
            found.append(key)
    if counts != summary["counts"] or len(list((folder / "results").glob("*.json"))) != len(candidates):
        raise ValueError("Incomplete or inconsistent cold run")
    if sorted(hashes) != summary["hashes"] or len(hashes) != len(found):
        raise ValueError("Duplicated or inconsistent public document")
    return dict(parsed=len(found), counts=counts, ids=sorted(found), web=calls["web"],
                **drift(found, candidates))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="Unused local folder")
    p.add_argument("--bundle", type=Path, help="Unpacked phase3 directory for offline replay")
    p.add_argument("--cold", action="store_true", help="Also run 60 public candidates from scratch (network)")
    p.add_argument("--reviewer", choices=["A", "B", "C", "D", "local"], default="local")
    args = p.parse_args()
    if not args.bundle and not args.cold:
        p.error("Choose --bundle for offline or --cold for network or both")
    check_file(FIXED, EXPECTED)
    candidates = {c["candidate_id"]: c["citing_work_id"] for c in read(FIXED)["candidates"]}
    out = args.out.resolve()
    if args.bundle:
        base = args.bundle.resolve()
        if out.is_relative_to(base):
            p.error("Keep the source bundle unchanged, choose a different output folder")
        check_package(base)
    out.mkdir(parents=True, exist_ok=False)
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    receipt = dict(tag=BASE, fixed=EXPECTED, commit=git.stdout.strip(), python=platform.python_version(),
                   os=platform.system(), reviewer=args.reviewer, candidates=len(candidates),
                   started=datetime.now(timezone.utc).isoformat(), versions={
                       pkg: importlib.metadata.version(pkg) for pkg in ("pymupdf", "numpy", "requests", "lxml", "pydantic")
                   })
    def run(script, *params):
        subprocess.run([sys.executable, "-B", "-X", "utf8", "D/" + script, *params], cwd=ROOT, check=True)
    started = time.monotonic()
    try:
        if args.bundle:
            run("investigate.py", base / "b", out / "replay", "--spec", base / "input.json",
                "--discovery-cache", base / "discovery_cache", "--active", base / "active.json",
                "--requested", base / "requested.json", "--cache", base / "cache", "--mode", "offline",
                "--corroboration", base / "identity_supplement.json")
            receipt["offline"] = compare(base, out / "replay")
        if args.cold:
            run("cold.py", FIXED, out / "cold")
            receipt["cold"] = cold_stats(out / "cold", candidates)
        # #3 checks that a real public run produced documents. #4 has its own
        # two-run coverage target. A drop is always listed, even if totals match.
        receipt["passed"] = (receipt.get("offline", {}).get("passed", True) and
                             (not args.cold or receipt["cold"]["parsed"] > 0))
    finally:
        receipt["elapsed_seconds"] = round(time.monotonic() - started, 2)
        receipt.setdefault("passed", False)
        (out / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")
        print(out / "receipt.json", "OK" if receipt["passed"] else "CHECK")
    if not receipt["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
