"""Aggregate paired exploratory scores without replacing frozen labels or adjudication."""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import json

from team import (FIELDS, FROZEN_SAMPLE, ROOT, agreement, coverage, digest, file_sha, initial_jobs,
                  measures, predictions, read, require, substantive, validate)


def blind_votes(session, inbox):
    obj = read(session / "organizer/plan.json")
    plan = obj["plan"]
    require(digest(plan)==obj["sha256"] and plan["kind"]=="blind" and plan["sample"]==FROZEN_SAMPLE,
            "Use the original registered blind session")
    data = {}
    for task in initial_jobs(plan):
        role = task["role"]
        receipt = read(inbox / ("blind-initial-" + role + ".json"))
        validate(task, receipt)
        data[role] = receipt
    return plan, data


def paired_rows(plan, path):
    rows = {}
    for r in read(path / "evidence_review_final.json"):
        key, = r["context_ids"]
        require(key in plan["items"] and key not in rows and plan["items"][key]["work"] == r["citing_work_id"],
                "Unpaired evidence")
        rows[key] = {k:r[k] for k in FIELDS}
    require(rows.keys() == plan["items"].keys(), "Missing items")
    return rows


def agreement_scores(plan, votes, rows):
    results = {}
    for field in FIELDS:
        total = matching = rate = 0
        for key, pair in plan["pairs"].items():
            left, right = [substantive(votes[role]["labels"][key])[field] for role in pair]
            predicted = substantive(rows[key])[field]
            if left == right:
                total += 1
                matching += int(predicted == left)
            rate += int(predicted == left) + int(predicted == right)
        results[field] = dict(on_consensus=matching, both=total, pooled=rate, total=2*len(rows))
    return results


def reference(plan, path):
    obj = read(path)
    require(obj["sample"] == plan["sample"], "Unpaired reference sample")
    if obj.get("kind") == "AI_assisted_review_not_independent_human_gold":
        labels = {}
        for key, row in obj["reviews"].items():
            require(row["reason"].strip() and row["work"] == plan["items"][key]["work"],
                    "Unexplained correction or mismatched paper")
            labels[key] = row["adjudication"]
        kind = "assisted_development"
    else:
        require(path.name == "decisions.json" and bool(obj.get("received")), "Require a completed team decision archive")
        labels = obj["decisions"]
        kind = "team_decisions"
    require(labels.keys() == plan["items"].keys(), "Incomplete reference")
    return kind, labels


def evaluate(args):
    plan, votes = blind_votes(args.session, args.inbox)
    files, groups = predictions(args.predictions, plan["sample"], plan["items"], plan["locks"])
    hashes = {}
    for folder in args.compare:
        # The ablation runner writes one 'policy' subfolder per named run.
        name = folder.parent.name if folder.name == 'policy' else folder.name
        require(name not in groups, "Choose a distinct name for each comparison")
        groups[name] = paired_rows(plan,folder)
        hashes[name] = file_sha(folder / "evidence_review_final.json")
    result = dict(sample=plan["sample"], n=len(plan["items"]), baseline=files, comparison=hashes,
                  initial=agreement(plan,votes,"first"), submitted=agreement(plan,votes,"labels"),
                  agreement={k:agreement_scores(plan,votes,rows) for k,rows in groups.items()})
    if args.reference:
        kind, labels = reference(plan, args.reference)
        result.update(reference=kind, reference_sha256=file_sha(args.reference), coverage=coverage(labels),
                      metrics=measures(labels, groups))
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("session",type=Path)
    p.add_argument("inbox",type=Path)
    p.add_argument("predictions",type=Path)
    p.add_argument("--reference",type=Path)
    p.add_argument("--compare",nargs="*",type=Path,default=[])
    p.add_argument("--out",type=Path,required=True)
    args = p.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT.resolve()), "Save evaluation outside the repository")
    result = evaluate(args)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(result,stream,indent=2,ensure_ascii=False)
    print("Paired", result["n"], "contexts,", len(result["agreement"]), "configurations,",
          result.get("reference","raw_votes_only"))
