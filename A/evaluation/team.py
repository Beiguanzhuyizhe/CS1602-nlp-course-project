"""Prepare separated offline reviews, retain first judgements and score only after adjudication."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / x) for x in ("D", "A/scripts", "B/src")]
from module_b.core import records
from verify_collaboration import check_package, check_file, EXPECTED
from score import score

FIELDS = {
    "usage_labels": {"background": "背景介绍", "method_adoption": "方法采用", "method_extension": "方法扩展",
                     "resource_reuse": "资源复用", "result_comparison": "结果比较", "other": "其他", "unknown": "缺证据"},
    "sentiment": {"positive": "正面", "neutral": "中性", "negative": "负面", "mixed": "混合", "unknown": "缺证据"},
    "impact": {"confirmed": "已确认", "not_observed": "未观察到", "unknown": "缺证据"},
}
SCOPES = {"group": "共同评价", "component": "组件采用", "design": "设计或概念借鉴",
          "direction": "研究方向延伸", "link": "引用位置或对象存疑"}
PRESETS = {"E0", "E1", "E2", "E3", "E4", "E5", "E6", "D0", "D1", "D3", "D5"}

# Commitments made before receiving any human answers. No excerpts or model labels.
FROZEN_SAMPLE = "2f3355c799fa4d8c5f545406a3b696f745f89bfa99cf2084cc35a96c6f90bb62"
FROZEN_INDEX = "a07cad556f748e893223feea955a0c4272d82086d39239d30af807c4b139218d"
FROZEN_OUTPUT = "3b0d011aa0f4dedfae0a2e4ed1c3b401a26435d34355dc3ab802e6f656100eb7"
EVIDENCE_FIELDS = ("candidate_id", "citing_work_id", "target_work_id", "usage_labels", "sentiment",
                   "impact", "support_status", "extent", "stop_reason", "source_quotes")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(items):
    result = {}
    for k, v in items:
        require(k not in result, "Duplicate key: " + str(k))
        result[k] = v
    return result


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Never silently replace an earlier judgement, receipt or frozen plan.
    if path.exists():
        require(read(path) == obj, "Different record already archived: " + path.name)
        return
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def digest(o):
    return hashlib.sha256(json.dumps(o, sort_keys=True).encode()).hexdigest()


def file_sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def tasks(items, kind):
    """Place a paper in exactly one double-blind pair. One item per holdout paper."""
    if kind == "blind":
        groups = defaultdict(list)
        for i, item in items.items():
            groups[item["target"]].append(i)
        require(len(items) == 40 and len({v["work"] for v in items.values()}) == 40 and
                sorted(map(len, groups.values())) == [20, 20], "Need 40 different papers, 20 per target")
        return {i: ("AB" if n % 2 == 0 else "CD") for keys in groups.values()
                for n, i in enumerate(sorted(keys, key=lambda k: digest(["A02", items[k]["work"]])))}
    require(kind in ("claims", "local"), "Unknown session")
    return {i: "AC" if kind == "claims" else "BR" for i in items}


def page_item(c, d, works, folder, private=False):
    """Explicit allowlist. Do not forward arbitrary fields from B or C to a participant."""
    title = works[c["citing_work_id"]]
    target = works[c["target_work_id"]]
    loc = c["location"]
    page = loc.get("page_start")
    source = (folder / d["file_path"]).resolve()
    require(source.is_relative_to(folder.resolve()) and d["work_id"] == title["work_id"], "Bad document")
    licensed = any(p.get("service") == "licensed" for p in d["provenance"])
    require(licensed == private, "Cannot mix authorized and public evidence")
    check_file(source, d["sha256"])
    canonical = (folder / d["canonical_text_path"]).resolve()
    require(canonical.is_relative_to(folder.resolve()), "Excerpt outside bundle")
    start, end = c["span_start"], c["span_end"]
    require(0 <= start < end and canonical.read_text(encoding="utf8")[start:end] == c["quote"]
            and c["callout"]["marker"] in c["quote"], "Unanchored evidence")
    target_url = ""
    if private:
        href = source.as_uri()
    else:
        aid = target["external_ids"]["arxiv"]
        require(re.fullmatch(r"\d{4}\.\d{4,5}", aid), "Unexpected target")
        target_url = "https://arxiv.org/pdf/" + aid
        href = d["source_url"] if page else "https://doi.org/" + title["external_ids"]["doi"]
        parsed = urlparse(href)
        require(parsed.scheme == "https" and not parsed.username and not parsed.password and parsed.hostname in
                {"arxiv.org", "www.nature.com", "www.mdpi.com", "aclanthology.org", "doi.org", "zhenqifu.github.io"}
                and (not parsed.query or re.fullmatch(r"version=\d+", parsed.query)), "Unreviewed source URL")
    return dict(id=c["context_id"], work=title["work_id"], title=title["title"], target=target["title"],
                location="PDF 第%d页" % page if page else str(loc["section"]) + " · " + str(loc["paragraph_id"]),
                url=href + ("#page=" + str(page) if page else ""), target_url=target_url,
                marker=c["callout"]["marker"], quote=c["quote"], ref=(c["bibliography_entry"] or {}).get("raw_text", ""))


def predictions(path, sample, items, expected=None):
    manifest = read(path / "experiment_manifest.json")
    require(manifest["sample"] == sample and manifest["n"] == len(items) and
            set(manifest["jobs"]) == PRESETS, "Experiment not paired to this holdout")
    files = {"manifest": file_sha(path / "experiment_manifest.json")}
    groups, evidence = {}, {}
    for job in sorted(PRESETS):
        f = path / job / "evidence_review_final.json"
        files[job] = file_sha(f)
        rows = read(f)
        group = {}
        evidence[job] = {}
        for r in rows:
            i, = r["context_ids"]
            require(i in items and i not in group and items[i]["work"] == r["citing_work_id"],
                    "Invalid, duplicated or mismatched prediction")
            group[i] = {k: r[k] for k in FIELDS}
            evidence[job][i] = {k: r.get(k) for k in EVIDENCE_FIELDS}
        require(set(group) == set(items), "Missing prediction")
        groups[job] = group
    if sample == FROZEN_SAMPLE:
        require(digest(evidence) == FROZEN_OUTPUT and manifest["models"] == ["deepseek-v4-flash", "BAAI/bge-m3"],
                "Predictions differ from the registered holdout run")
    require(expected is None or expected == files, "Frozen model output changed")
    return files, groups


def session(kind, bundle, local=None, model=None):
    if kind == "blind":
        freeze = read(bundle / "freeze.json")
        contexts = records(bundle / "b", "contexts")
        require(digest(contexts) == freeze["sample"] == FROZEN_SAMPLE and digest(freeze) == FROZEN_INDEX
                and freeze["fixed"] == EXPECTED, "Different holdout, register a new version separately")
        by_id = unique((r["context"], r) for r in freeze["papers"])
        require(set(by_id) == {c["context_id"] for c in contexts}, "Different freeze index")
        handoff = read(bundle / "handoff.json")
        folder = bundle / "b"
    else:
        check_package(bundle)
        handoff = read(bundle / "b/assets/a_handoff.json")
        if kind == "claims":
            folder = bundle / "b"
            all_c = {x["context_id"]: x for x in records(folder, "contexts")}
            contexts = [all_c[x["context_ids"][0]] for x in read(bundle / "verified/evidence_review_final.json")
                        if x["impact"] == "confirmed"]
            require(len(contexts) == 7, "Unexpected claims snapshot")
        else:
            folder = local / "augmented_b"
            contexts = [x["context"] for x in read(local / "local_only.json")]
            require(len(contexts) == 11 and len({c["citing_work_id"] for c in contexts}) == 10, "Unexpected local set")
    works = {x["work_id"]: x for x in handoff["representatives"] + handoff["citing_works"]}
    docs = {x["document_id"]: x for x in records(folder, "documents")}
    items = unique((c["context_id"], page_item(c, docs[c["document_id"]], works, folder, kind == "local"))
                   for c in contexts)
    sample = digest(contexts)
    plan = dict(kind=kind, sample=sample, pairs=tasks(items, kind), items=items)
    if kind == "blind":
        for c in contexts:
            row = by_id[c["context_id"]]
            require(row["work"] == c["citing_work_id"] and row["target"] == c["target_work_id"]
                    and row["sha256"] == docs[c["document_id"]]["sha256"]
                    and row["quote_sha256"] == hashlib.sha256(c["quote"].encode()).hexdigest(),
                    "Changed paper, quote or target")
        plan["locks"] = predictions(model, sample, items)[0]
    return plan


def payload(plan, stage, role, entries, disagreements=None):
    ids = sorted(entries, key=lambda i: digest([plan["sample"], role, i]))
    rows = [plan["items"][i] for i in ids]
    if disagreements:
        rows = [dict(item, votes=disagreements[item["id"]]) for item in rows]
    # The lock identifies the precise excerpts and adjudication inputs. No model keys.
    return dict(schema=1, kind=plan["kind"], stage=stage, role=role, sample=plan["sample"],
                task=digest([stage, role, rows]), rows=rows, fields=FIELDS, scopes=SCOPES)


def emit(out, job):
    name = stem(job) + ".html"
    path = out / name
    text = (HERE / "board.html").read_text(encoding="utf8")
    encoded = json.dumps(job, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    page = text.replace("__TASK_DATA__", encoded)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf8")


def stem(job):
    return "-".join(job[k] for k in ("kind", "stage", "role"))


def initial_jobs(plan):
    pairs = plan["pairs"]
    for role in sorted(set("".join(pairs.values()))):
        yield payload(plan, "initial", role, [i for i in pairs if role in pairs[i]])


def prepare(plan, out):
    require(not out.resolve().is_relative_to(ROOT.resolve()), "Use a new directory outside the repository")
    out.mkdir(parents=True, exist_ok=False)
    (out / "inbox").mkdir()
    save(out / "organizer/plan.json", dict(plan=plan, sha256=digest(plan)))
    for job in initial_jobs(plan):
        emit(out / "forms", job)


def validate_label(v, note_required):
    require(isinstance(v, dict) and set(v) == set(FIELDS) | {"note", "scope"}, "Wrong label fields")
    require(isinstance(v["note"], str) and len(v["note"]) <= 1200 and
            (not note_required or v["note"].strip()), "Missing or invalid reason")
    for field, options in {**FIELDS, "scope": SCOPES}.items():
        choices = v[field] if field in ("scope", "usage_labels") else [v[field]]
        require(isinstance(choices, list) and (choices or field == "scope")
                and all(isinstance(k, str) and k in options for k in choices)
                and len(set(choices)) == len(choices) and ("unknown" not in choices or len(choices) == 1),
                "Bad field " + field)


def validate(job, raw):
    meta = {"kind", "role", "sample", "stage", "task", "schema"}
    require(set(raw) == meta | {"first", "labels", "complete", "attested"} and
            all(job[k] == raw[k] for k in meta) and raw["attested"] is True and raw["complete"] is True,
            "Need the declared final export for " + stem(job))
    expected = {item["id"] for item in job["rows"]}
    for key in ("first", "labels"):
        require(isinstance(raw[key], dict) and set(raw[key]) == expected, "Missing or extra item")
        for label in raw[key].values():
            validate_label(label, job["kind"] != "blind" or job["stage"] == "resolve")


def load_job(out, job):
    path = out / "inbox" / (stem(job) + ".json")
    archive = out / "organizer/received" / path.name
    if not path.exists() and not archive.exists():
        return None
    raw = read(path if path.exists() else archive)
    validate(job, raw)
    save(archive, raw)
    return raw


def substantive(v):
    return {k: sorted(value) if isinstance(value, list) else value for k, value in v.items() if k != "note"}


def decide(plan, receipts):
    """Only the other pair sees a blind disagreement. Specialists decide their own review separately."""
    agreed, conflicts, assignments = {}, {}, defaultdict(list)
    for i, pair in sorted(plan["pairs"].items()):
        a, b = [receipts[r]["labels"][i] for r in pair]
        if substantive(a) == substantive(b):
            agreed[i] = a
            continue
        role = {"AB": "CD", "CD": "AB", "AC": "AC", "BR": "BR"}[pair]
        if plan["kind"] == "blind":
            role = min(role, key=lambda r: len(assignments[r]))
        assignments[role].append(i)
        # No names, participant notes or predictions in the blind adjudication form.
        votes = [substantive(a), substantive(b)]
        conflicts[i] = sorted(votes, key=digest)
    jobs = [payload(plan, "resolve", r, ids, conflicts) for r, ids in assignments.items() if ids]
    return agreed, jobs


def agreement(plan, data, key):
    hits = Counter()
    for i, pair in plan["pairs"].items():
        a, b = [substantive(data[r][key][i]) for r in pair]
        for field in (*FIELDS, "scope"):
            hits[field] += int(a[field] == b[field])
        hits["joint"] += int(a == b)
    return {k: {"matched": n, "n": len(plan["pairs"]), "rate": n / len(plan["pairs"])} for k, n in hits.items()}


def normalize(labels):
    # D/score.py encodes missing purpose as [] and treats it as an empty set.
    return {i: {k: ([] if k == "usage_labels" and v[k] == ["unknown"] else v[k]) for k in FIELDS}
            for i, v in labels.items()}


def measures(labels, predictions_by_job):
    result = {}
    for job, rows in predictions_by_job.items():
        require(set(rows) == set(labels), "Incomplete model output")
        pred = normalize(rows)
        scores = score(pred, normalize(labels))
        positive = scores["impact"]["per_label"].get("confirmed", {})
        counts = Counter((actual, predicted) for i, row in pred.items()
                         for actual, predicted in [(labels[i]["impact"], row["impact"])])
        unknown = {k: sum(not v[k] or v[k] == "unknown" for v in pred.values()) / len(pred) for k in FIELDS}
        # Multi-label purposes need one two-by-two table per label.
        for k in sorted(set(FIELDS["usage_labels"]) - {"unknown"}):
            scores["usage_labels"]["confusion"][k] = Counter(
                ("yes" if k in labels[i]["usage_labels"] else "no") + " → " +
                ("yes" if k in pred[i]["usage_labels"] else "no") for i in labels)
        result[job] = dict(sentiment_accuracy=scores["sentiment"]["exact"],
                           usage_macro_f1=scores["usage_labels"]["macro_f1"],
                           impact_precision=positive.get("precision"), impact_recall=positive.get("recall"),
                           impact_true_positive=counts["confirmed", "confirmed"],
                           actual_confirmed=sum(x["impact"] == "confirmed" for x in labels.values()),
                           predicted_confirmed=sum(x["impact"] == "confirmed" for x in pred.values()),
                           unknown_rate=unknown, all_metrics=scores)
    return result


def coverage(decisions):
    tags = Counter(x for v in decisions.values() for x in v["usage_labels"] + v["scope"])
    tags["unknown"] = sum("unknown" in (v["sentiment"], v["impact"]) or "unknown" in v["usage_labels"]
                          for v in decisions.values())
    return {k: tags[k] for k in ("background", "group", "component", "method_extension", "resource_reuse",
                                 "result_comparison", "unknown")}


def collect(out, model=None):
    packet = read(out / "organizer/plan.json")
    plan = packet["plan"]
    require(packet["sha256"] == digest(plan) and plan["pairs"] == tasks(plan["items"], plan["kind"]),
            "Session changed")
    groups = {}
    if model is not None:
        require(plan["kind"] == "blind", "Never score local or targeted review as test data")
        groups = predictions(model, plan["sample"], plan["items"], plan["locks"])[1]
    receipts = {}
    pending = []
    for job in initial_jobs(plan):
        data = load_job(out, job)
        if data is None:
            pending.append(stem(job))
        else:
            receipts[job["role"]] = data
    progress = dict(kind=plan["kind"], sample=plan["sample"], n=len(plan["items"]),
                    received=sum(len(x["labels"]) for x in receipts.values()), required=len(plan["items"]) * 2,
                    pending=pending, adjudicated=False)
    if not pending:
        decisions, jobs = decide(plan, receipts)
        progress["disagreements"] = len(plan["items"]) - len(decisions)
        progress["initial_agreement"] = agreement(plan, receipts, "first")
        progress["submitted_agreement"] = agreement(plan, receipts, "labels")
        for job in jobs:
            emit(out / "forms", job)
            answer = load_job(out, job)
            if answer is None:
                pending.append(stem(job))
            else:
                decisions.update(answer["labels"])
        if not pending:
            require(set(plan["items"]) == set(decisions), "Unresolved disagreement")
            save(out / "organizer/decisions.json", dict(sample=plan["sample"], decisions=decisions,
                                                       received={p.stem: file_sha(p) for p in
                                                                 sorted((out / "organizer/received").glob("*.json"))}))
            progress["adjudicated"] = True
            progress["coverage"] = coverage(decisions)
            progress["missing_categories"] = [k for k, n in progress["coverage"].items() if n == 0]
            if plan["kind"] == "blind":
                save(out / "organizer/gold.json", dict(sample=plan["sample"], labels=normalize(decisions)))
                if groups:
                    save(out / "organizer/metrics.json", dict(sample=plan["sample"], n=len(decisions),
                                                              initial=progress["initial_agreement"],
                                                              results=measures(decisions, groups)))
    (out / "progress.json").write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf8")
    return progress


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("blind", "claims", "local", "collect"))
    parser.add_argument("out", type=Path, help="Separate folder outside Git, one for each session")
    parser.add_argument("--bundle", type=Path, help="Frozen 40-paper directory (blind) or phase3 directory (review)")
    parser.add_argument("--local", type=Path, help="Restricted local directory, only for the local command")
    parser.add_argument("--predictions", type=Path, help="11 frozen public runs, prepare or score blind data only")
    args = parser.parse_args()
    if args.out.resolve().is_relative_to(ROOT.resolve()):
        parser.error("Keep all materials and personal annotations outside Git")
    if (args.local is not None) != (args.command == "local"):
        parser.error("Only local requires --local")
    if args.command != "collect":
        if not args.bundle or (args.predictions is not None) != (args.command == "blind"):
            parser.error("Provide --bundle and only for blind also --predictions")
        prepare(session(args.command, args.bundle, args.local, args.predictions), args.out)
    summary = collect(args.out, args.predictions if args.command == "collect" else None)
    print(summary["kind"], summary["received"], "/", summary["required"], "pending:", summary["pending"])


if __name__ == "__main__":
    main()
