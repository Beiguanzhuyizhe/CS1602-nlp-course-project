"""Recompute an online name investigation offline, without copying any decisions."""
from pathlib import Path
import sys

from paths import REPO
from investigate import load, save, snapshot, records
from baseline import results
from services import digest
import json
from module_b.validation import validate
from entry import edges


def facts(person):
    proof = person.get("evidence") or {}
    source = proof.get("source") or {}
    return (person["work"], person.get("id"), person["name"], person["status"],
            person.get("identity_key"), person.get("timing"), proof.get("title"),
            proof.get("year"), proof.get("quote"), proof.get("affiliation"),
            source.get("url") if isinstance(source, dict) else source)


def verify_identity_cache(cache):
    # Optional directory failures may be unavailable offline. Every successful
    # identity response must still be present, even when no award was found.
    for line in (cache / "requests.jsonl").read_bytes().splitlines():
        record = json.loads(line)
        if record["service"] != "identity" or record.get("status") != 200:
            continue
        key = record["id"]
        if len(key) != 64 or not all(c in "0123456789abcdef" for c in key):
            raise ValueError("Invalid response identifier")
        body = cache / "identity" / key
        if (not body.is_file() or not body.with_suffix(".json").is_file()
                or record["sha256"] != digest(body.read_bytes())
                or record["sha256"] != load(body.with_suffix(".json"))["sha256"]):
            raise ValueError("Missing or corrupt identity cache")


def check_input(source):
    settings = load(source / "settings.json")
    package = source / "page_verified"
    pointer = source/"b_final_verified_path.json"
    if pointer.is_file():
        name = Path(load(pointer)["path"]).name
        if name.startswith("page_verified-") and name[14:].isdigit():
            package = source/name
    if not settings["flags"].get("evidence_policy") or (source / "experimental.json").exists():
        raise ValueError("Expected a completed public name investigation with evidence policy")
    if not (source / "summary.json").is_file() or not (source / "cache").is_dir():
        raise ValueError("Investigation or cache incomplete")
    if (source / "supplemental_identities.json").exists():
        raise ValueError("Supplemental reviews require their original separate inputs")
    verify_identity_cache(source / "cache")
    if load(source / "verified_input.json") != snapshot(package, source):
        raise ValueError("Verified package or active set changed")
    if any(p.get("service") == "licensed" for doc in records(package, "documents")
           for p in doc.get("provenance", [])):
        raise ValueError("Local-only materials cannot enter a public replay")
    errors = validate(package / "assets/a_handoff.json", package)
    if errors:
        raise ValueError("Invalid public input: " + errors[0])
    return package, settings


def report_counts(folder, summary):
    """Derive missing per-pair fields of older reports from their own frozen claims."""
    from collections import defaultdict
    from report import result_profile
    groups=defaultdict(lambda:defaultdict(list))
    for claim in load(folder/"claims.json"):
        if claim["impact"]=="confirmed" and claim["stop"]!="link_conflict":
            groups[claim["target"]][claim["citing"]].append(
                dict(sentiment=claim["sentiment"],usage_labels=claim["labels"]))
    by_target={}
    for key,values in summary["by_target"].items():
        counts=dict(result_profile(groups[key].values()))
        if "influence_by_pair" in values and values["influence_by_pair"]!=counts:
            raise ValueError("Pair counts inconsistent with evidence table")
        by_target[key]=dict(values,influence_by_pair=counts)
    return dict(summary,by_target=by_target)


def compare(source, out):
    a, b = (report_counts(folder,load(folder/"summary.json")) for folder in (source,out))
    selected = lambda p: edges(load(p / "discovery/raw/handoff.json"))
    people = lambda p: sorted(map(facts, load(p / "people.json")), key=str)
    check = {
        "candidates": selected(source) == selected(out),
        "verified_input": load(source / "verified_input.json") == load(out / "verified_input.json"),
        "decisions_and_quotes": results(source) == results(out),
        "claims": load(source / "claims.json") == load(out / "claims.json"),
        "identities": people(source) == people(out),
        "counts": all(a[k] == b[k] for k in (
            "coverage", "raw_contexts", "contexts", "valid", "isolated", "by_target",
            "independent_pairs", "verified_citing_authors", "verified_citing_works")),
    }
    discovery = load(out / "discovery/manifest.json")["requests"]
    calls = load(out / "execution.json")["run_calls"]
    check["no_external_calls"] = not discovery and not any(calls.values())
    save(out / "comparison.json", dict(checks=check, candidates=b["candidates"],
         contexts=b["contexts"], valid=b["valid"], isolated=b["isolated"], external_calls=discovery + sum(
             calls[k] for k in ("web", "identity", "model", "vector"))))
    failed = [k for k in check if not check[k]]
    if failed:
        raise ValueError("Replay mismatch: " + ", ".join(failed))
    print("Verified offline", b["candidates"], "candidates,", b["contexts"], "contexts, 0 external calls")


def replay(source, out, run):
    source, out = Path(source).resolve(), Path(out).resolve()
    if out.exists() or out.is_relative_to(source):
        raise ValueError("Select a new replay directory outside the original run")
    package, settings = check_input(source)
    out.mkdir(parents=True)
    # Provenance for occurrences counted once, never a model answer.
    save(out / "duplicate_occurrences.json", load(source / "duplicate_occurrences.json"))
    command = [sys.executable, "-B", str(REPO / "D/investigate.py"), str(package), str(out),
               "--cache", str(source / "cache"), "--mode", "offline", "--evidence-policy",
               "--policy-version", str(settings["flags"].get("policy_version", 4)),
               "--depth", str(settings["depth"])]
    for flag in ("embedding", "retrieval"):
        if not settings["flags"][flag]:
            command.extend(["--" + flag, "false"])
    judge = command + ["--stage", "judge", "--spec", str(source / "discovery/input.json"),
                       "--discovery-cache", str(source / "discovery/replay_cache"),
                       "--active", str(source / "resume_active.json")]
    if (source / "requested.json").is_file():
        judge.extend(["--requested", str(source / "requested.json")])
    run(judge, "replay-judge")
    run(command + ["--stage", "identity"], "replay-identity")
    compare(source, out)
