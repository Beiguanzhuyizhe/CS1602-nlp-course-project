"""Map a real investigation directory into the dashboard schema."""
import json
from pathlib import Path


def load_json(path, default=None):
    path = Path(path)
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def scholar_fields(selection):
    spec = (selection or {}).get("spec") or {}
    name = str(spec.get("scholar_name") or "").strip()
    english = str(spec.get("english_name") or "").strip()
    institution = str(spec.get("institution") or "").strip()
    if name and english and name != english:
        display = name + "（" + english + "）"
    else:
        display = name or english
    return {
        "name": display or "报告未记录学者",
        "institution": institution or "报告未记录机构",
        "english_name": english,
    }


def load_titles(run_dir, claims):
    titles = {}
    for claim in claims:
        target = claim.get("target")
        if not target or target in titles:
            continue
        arxiv = None
        text = str(target)
        if "arxiv." in text.lower():
            arxiv = text.lower().split("arxiv.", 1)[1]
        if not arxiv:
            continue
        data = load_json(Path(run_dir) / (arxiv + ".json"), {})
        if data.get("title"):
            titles[target] = data["title"]
    return titles


def load_cases(run_dir):
    cases = {}
    folder = Path(run_dir) / "cases"
    if not folder.is_dir():
        return cases
    for path in folder.glob("*.json"):
        row = load_json(path, {})
        if row.get("evidence_id"):
            cases[row["evidence_id"]] = row
        for context_id in row.get("context_ids") or []:
            cases[context_id] = row
        cases[path.stem] = row
    return cases


def case_for(claim, cases):
    if claim.get("evidence_id") in cases:
        return cases[claim["evidence_id"]]
    for quote in claim.get("quotes") or []:
        context_id = quote.get("context_id")
        if context_id in cases:
            return cases[context_id]
    return {}


def table_view(table_rows):
    if not table_rows:
        return None
    first = table_rows[0]
    if isinstance(first, dict) and isinstance(first.get("rows"), list):
        return first
    rows = [["方法或设置", "指标", "页码"]]
    for item in table_rows:
        if not isinstance(item, dict):
            rows.append([str(item), "", ""])
            continue
        metrics = item.get("metrics") or {}
        if isinstance(metrics, dict):
            metric_text = "；".join("%s %s" % (key, value) for key, value in metrics.items())
        else:
            metric_text = str(metrics)
        rows.append([
            str(item.get("approach") or item.get("caption") or ""),
            metric_text,
            str(item.get("page") or ""),
        ])
    return {"caption": "原文表格", "rows": rows}


def review_steps(case, claim):
    steps = []
    source = case.get("trace") or case.get("actions") or claim.get("steps") or []
    stop = case.get("stop_reason") or claim.get("stop") or ""
    for index, step in enumerate(source, 1):
        if isinstance(step, dict):
            action = step.get("query") or step.get("action") or step.get("mode") or json.dumps(step, ensure_ascii=False)
            level = step.get("level")
            label = ("深度 %s · " % level) if level is not None else ""
            steps.append({"round": index, "action": label + str(action), "stop": stop})
        else:
            steps.append({"round": index, "action": str(step), "stop": stop})
    if not steps and stop:
        steps.append({"round": 1, "action": "未启动回查", "stop": stop})
    return steps


def pair_impact(occurrences):
    valid = [row for row in occurrences if not row.get("isolated")]
    rows = valid or occurrences
    if any(row.get("impact") == "confirmed" for row in rows):
        return "confirmed"
    if any(row.get("impact") == "unknown" for row in rows):
        return "unknown"
    return "not_observed"


def authors_from_run(people, supplemental):
    authors = []
    for person in people or []:
        if person.get("status") != "verified":
            continue
        evidence = person.get("evidence") or {}
        detail = " · ".join(part for part in (
            evidence.get("title"),
            "论文 " + str(person.get("paper_year") or ""),
            evidence.get("quote"),
        ) if part)
        authors.append({
            "id": person.get("id") or person.get("name"),
            "name": person.get("name"),
            "work": person.get("work"),
            "kind": "identity",
            "detail": detail or "公开来源已核验",
        })
    for record in supplemental or []:
        if record.get("status") != "corroborated":
            continue
        entry = record.get("entry") or {}
        authors.append({
            "id": entry.get("author_id") or entry.get("name_local"),
            "name": entry.get("name_local") or entry.get("name"),
            "work": entry.get("work"),
            "kind": "identity",
            "detail": "辅助核验 · %s · %s 年获评，论文发表于 %s 年" % (
                entry.get("title") or "",
                entry.get("year") or "",
                record.get("paper_year") or "",
            ),
        })
    return authors


def authorized_pairs(claims, run_dir):
    count = 0
    seen = set()
    for claim in claims:
        source = str(claim.get("source") or "")
        authorized = bool(claim.get("authorized")) or source.startswith("local:") or "authorized" in source
        key = (claim.get("citing"), claim.get("target"))
        if authorized and key not in seen:
            seen.add(key)
            count += 1
    marker = Path(run_dir) / "authorized_supplement.json"
    extra = load_json(marker, None)
    if isinstance(extra, dict):
        count = max(count, int(extra.get("pairs") or 0))
    elif isinstance(extra, list):
        count = max(count, len(extra))
    return count


def map_run(run_dir):
    run_dir = Path(run_dir)
    claims = load_json(run_dir / "claims.json", [])
    summary = load_json(run_dir / "summary.json", {})
    selection = load_json(run_dir / "selection.json", {})
    people = load_json(run_dir / "people.json", [])
    supplemental = load_json(run_dir / "supplemental_identities.json", [])
    titles = load_titles(run_dir, claims)
    cases = load_cases(run_dir)
    groups = {}
    for claim in claims:
        case = case_for(claim, cases)
        location = claim.get("location") or {}
        isolated = claim.get("stop") == "link_conflict"
        quote = ((claim.get("quotes") or [{}])[0] or {})
        occurrence = {
            "id": claim.get("evidence_id"),
            "section": location.get("section"),
            "section_kind": location.get("section_kind") or case.get("section_kind"),
            "page": location.get("page_start"),
            "page_end": location.get("page_end"),
            "paragraph_id": location.get("paragraph_id"),
            "kind": location.get("kind"),
            "usage": claim.get("labels") or [],
            "sentiment": claim.get("sentiment"),
            "impact": claim.get("impact"),
            "scope": claim.get("scope"),
            "quote": quote.get("quote") or "",
            "quote_check": quote.get("quote_check"),
            "context_id": quote.get("context_id"),
            "source": claim.get("source") or "",
            "sha256": claim.get("sha256") or "",
            "rationale": case.get("rationale") or claim.get("rationale") or claim.get("reason") or "",
            "limitations": claim.get("limitations") or case.get("limitations") or "",
            "table": table_view(claim.get("table_rows") or (case.get("metadata") or {}).get("table_rows")),
            "review": review_steps(case, claim),
            "unknown_reason": (claim.get("limitations") or case.get("limitations") or "影响未知") if claim.get("impact") == "unknown" else "",
            "isolated": isolated,
            "stop": claim.get("stop"),
        }
        key = (claim.get("citing"), claim.get("target"))
        if key not in groups:
            groups[key] = {
                "citing_id": claim.get("citing"),
                "citing_title": claim.get("paper"),
                "target_id": claim.get("target"),
                "target_title": titles.get(claim.get("target")) or claim.get("target"),
                "relation": "citation",
                "impact": claim.get("impact"),
                "occurrences": [],
            }
        groups[key]["occurrences"].append(occurrence)
    pairs = []
    for pair in groups.values():
        pair["impact"] = pair_impact(pair["occurrences"])
        pair["occurrence_count"] = len(pair["occurrences"])
        pair["valid_count"] = sum(1 for row in pair["occurrences"] if not row.get("isolated"))
        pair["isolated_count"] = pair["occurrence_count"] - pair["valid_count"]
        pairs.append(pair)
    coverage_raw = summary.get("coverage") or {}
    candidates = summary.get("candidates") or len({pair["citing_id"] for pair in pairs})
    missing = coverage_raw.get("fulltext_missing")
    fulltext = candidates - missing if isinstance(missing, int) else coverage_raw.get("fulltext") or coverage_raw.get("context_ready") or 0
    valid = summary.get("valid")
    isolated = summary.get("isolated")
    if valid is None:
        valid = sum(1 for claim in claims if claim.get("stop") != "link_conflict")
    if isolated is None:
        isolated = sum(1 for claim in claims if claim.get("stop") == "link_conflict")
    authorized = authorized_pairs(claims, run_dir)
    unique_pairs = len(pairs)
    return {
        "data_kind": "run",
        "notice": "本地报告",
        "scholar": scholar_fields(selection),
        "representatives": [
            {"id": work_id, "title": titles.get(work_id) or work_id}
            for work_id in dict.fromkeys(pair["target_id"] for pair in pairs)
        ],
        "coverage": {
            "candidate_papers": candidates,
            "fulltext_papers": fulltext,
            "located_papers": coverage_raw.get("context_ready") or 0,
            "citation_occurrences": summary.get("contexts") or len(claims),
            "valid_occurrences": valid,
            "isolated_occurrences": isolated,
            "unique_pairs": unique_pairs,
            "public_auto_pairs": max(0, unique_pairs - authorized),
            "authorized_supplement_pairs": authorized,
            "human_assisted_identities": summary.get("supplemental_records") or sum(1 for row in supplemental or [] if row.get("status") == "corroborated"),
            "public_auto_identities": (summary.get("identity") or {}).get("verified") or 0,
        },
        "progress": {
            "stage": "报告导出",
            "percent": 100,
            "current_paper": "已完成",
            "stages": [{"id": "report", "label": "报告导出", "status": "done"}],
            "failures": [],
        },
        "authors": authors_from_run(people, supplemental),
        "pairs": pairs,
    }
