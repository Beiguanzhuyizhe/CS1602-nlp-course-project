"""Map a real investigation directory into the dashboard schema."""
import json
from pathlib import Path
from urllib.parse import quote, urlsplit
from functools import lru_cache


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


@lru_cache(maxsize=1)
def reviewed_publications():
    return load_json(Path(__file__).with_name("reviewed_publications.json"), {})


def publication(work_id, title, metadata=None):
    reviewed = reviewed_publications().get(work_id)
    if reviewed:
        return reviewed
    metadata = metadata or {}
    external = metadata.get("external_ids") or {}
    identifier = str(work_id or "")
    doi = str(external.get("doi") or (identifier[4:] if identifier.lower().startswith("doi:") else ""))
    arxiv = str(external.get("arxiv") or (identifier[6:] if identifier.lower().startswith("arxiv:") else ""))
    if doi.startswith("10.48550/arxiv."):
        arxiv = doi.split("arxiv.", 1)[1]
    if doi.startswith("10.") and "/" in doi and not doi.startswith("10.48550/arxiv."):
        url = "https://doi.org/" + quote(doi, safe="/.()")
    elif arxiv:
        url = "https://arxiv.org/abs/" + quote(arxiv, safe="/.")
    else:
        url = str(metadata.get("url") or "")
        if urlsplit(url).scheme not in ("http", "https"):
            url = ""
    return {
        "title": title,
        "authors": [row["name"] for row in metadata.get("authors") or [] if isinstance(row, dict) and row.get("name")],
        "year": metadata.get("year"),
        "url": url,
    }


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


REVIEW_ACTIONS = {
    "search": "查阅补充文献",
    "review": "复核引用语境",
    "focused_review": "复核具体贡献与来源",
    "attribution_review": "核对评价对象及转折",
    "table_binding": "核对表格中的研究与文献编号",
    "review_rejected": "复核证据未通过原文校验",
    "speaker_check": "核对评价对象",
    "repair": "校准原文位置",
    "expand_context": "扩展引用上下文",
}
REVIEW_STOPS = {
    "repeated_query": "补查已覆盖当前问题",
    "no_new_material": "暂无新增证据",
    "no_new_evidence": "暂无新增证据",
    "budget": "补查达到本次上限",
    "depth_limit": "补查达到本次上限",
    "link_conflict": "引用归属待核",
    "technical_failure": "补查暂未完成",
    "tool_error": "补查工具未完成",
    "invalid_quote": "原文位置校验未通过",
}


def review_steps(case, claim):
    source = case.get("trace") or case.get("actions") or claim.get("steps") or []
    steps = []
    for step in source:
        if isinstance(step, dict):
            key = step.get("action") or step.get("mode")
        else:
            key = step
        action = REVIEW_ACTIONS.get(key) if isinstance(key, str) else None
        if action:
            steps.append({"round": len(steps) + 1, "action": action})
    stop = REVIEW_STOPS.get(case.get("stop_reason") or claim.get("stop"))
    if stop:
        steps.append({"action": stop})
    return steps


def evidence_statement(text):
    """Leave the meaning and limitations of the recorded judgment intact."""
    return (text or "").strip()


def pair_impact(occurrences):
    valid = [row for row in occurrences if not row.get("isolated")]
    rows = valid or occurrences
    if any(row.get("impact") == "confirmed" for row in rows):
        return "confirmed"
    if any(row.get("impact") == "unknown" for row in rows):
        return "unknown"
    return "not_observed"


def identity_detail(person):
    evidence = person.get("evidence") or {}
    source = evidence.get("source") or {}
    url = source.get("url") if isinstance(source, dict) else source
    if not url:
        url = person.get("source")
    year = evidence.get("year")
    timing = {"before_publication": "发文前已获评", "after_publication": "发文后获评",
              "same_year": "同年，先后待核", "unknown": "获评年份未核实"}.get(person.get("timing"))
    parts = [evidence.get("title"), evidence.get("affiliation"),
             str(year) + " 年获评" if year else None,
             "论文 " + str(person["paper_year"]) if person.get("paper_year") else None, timing,
             evidence.get("quote")]
    return " · ".join(v for v in parts if v), url if str(url).startswith("https://") else None


def authors_from_run(people, supplemental):
    authors = []
    for person in people or []:
        if person.get("status") != "verified":
            continue
        detail, url = identity_detail(person)
        authors.append({
            "id": person.get("id") or person.get("name"),
            "identity_key": person.get("identity_key") or person.get("id") or person.get("name"),
            "timing": person.get("timing") or "unknown",
            "name": person.get("name"),
            "work": person.get("work"),
            "kind": "identity",
            "source": url,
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
            "human_assisted": True,
            "detail": "辅助核验 · %s · %s 年获评，论文发表于 %s 年" % (
                entry.get("title") or "",
                entry.get("year") or "",
                record.get("paper_year") or "",
            ),
        })
    return authors


def authorized_claim(claim):
    source = str(claim.get("source") or "").lower()
    return bool(claim.get("authorized")) or source.startswith(("local:", "file:")) or "authorized" in source


def authorized_pairs(claims, run_dir):
    count = 0
    seen = set()
    for claim in claims:
        authorized = authorized_claim(claim)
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
    handoff = load_json(run_dir / "discovery/raw/handoff.json", {})
    works = {work["work_id"]: work for key in ("representatives", "citing_works") for work in handoff.get(key, [])}
    groups = {}
    for claim in claims:
        case = case_for(claim, cases)
        location = claim.get("location") or {}
        isolated = claim.get("stop") == "link_conflict"
        quote = ((claim.get("quotes") or [{}])[0] or {})
        occurrence = {
            "id": claim.get("evidence_id"),
            "section": claim.get("section") or location.get("section"),
            "section_kind": claim.get("section_kind") or location.get("section_kind") or case.get("section_kind"),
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
            "context_id": claim.get("context_id") or quote.get("context_id"),
            "version": claim.get("version"),
            "extent": claim.get("extent"),
            "source": claim.get("version_url") or claim.get("source") or "",
            "sha256": claim.get("sha256") or "",
            "rationale": evidence_statement(case.get("rationale") or claim.get("rationale") or claim.get("reason")),
            "limitations": claim.get("limitations") or case.get("limitations") or "",
            "table": table_view(claim.get("table_rows") or (case.get("metadata") or {}).get("table_rows")),
            "review": review_steps(case, claim),
            "unknown_reason": (claim.get("limitations") or case.get("limitations") or "影响未知") if claim.get("impact") == "unknown" else "",
            "isolated": isolated,
            "authorized": authorized_claim(claim),
            "stop": claim.get("stop"),
        }
        key = (claim.get("citing"), claim.get("target"))
        if key not in groups:
            groups[key] = {
                "citing_id": claim.get("citing"),
                "citing_title": claim.get("paper"),
                "target_id": claim.get("target"),
                "target_title": titles.get(claim.get("target")) or works.get(claim.get("target"), {}).get("title") or "代表作",
                "citing_paper": publication(claim.get("citing"), claim.get("paper"), works.get(claim.get("citing"))),
                "relation": "citation",
                "impact": claim.get("impact"),
                "occurrences": [],
            }
        pair = groups[key]
        pair["target_paper"] = publication(pair["target_id"], pair["target_title"], works.get(pair["target_id"]))
        pair["occurrences"].append(occurrence)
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
    fulltext = summary.get("parsed_works")
    if fulltext is None:
        fulltext = (candidates - missing - coverage_raw.get("parse_failed",0) - coverage_raw.get("not_attempted",0)
                    if isinstance(missing, int) else coverage_raw.get("fulltext") or coverage_raw.get("context_ready") or 0)
    valid = summary.get("valid")
    isolated = summary.get("isolated")
    if valid is None:
        valid = sum(1 for claim in claims if claim.get("stop") != "link_conflict")
    if isolated is None:
        isolated = sum(1 for claim in claims if claim.get("stop") == "link_conflict")
    authorized = authorized_pairs(claims, run_dir)
    unique_pairs = len(pairs)
    execution = load_json(run_dir / "execution.json", {})
    settings = load_json(run_dir / "settings.json", {})
    reproduce = None
    if execution:
        spec = selection.get("spec") or {}
        reproduce = {
            "scholar": scholar_fields(selection),
            "origin": selection.get("origin"),
            "input": {name: spec[name] for name in ("scholar_name", "institution", "anchor_titles", "as_of", "max_citing_scan", "candidates_per_work", "candidate_strategy") if name in spec},
            "execution": {name: execution[name] for name in ("package_hash", "mode", "channels", "run_calls", "limits", "depth", "flags") if name in execution},
            "settings_id": settings.get("id"),
        }
    return {
        "data_kind": "run",
        "origin": selection.get("origin"),
        "notice": "调查报告",
        "scholar": scholar_fields(selection),
        "representatives": [
            {"id": work_id, "title": titles.get(work_id) or works.get(work_id, {}).get("title") or "代表作",
             "paper": publication(work_id, titles.get(work_id) or works.get(work_id, {}).get("title") or "代表作", works.get(work_id))}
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
            "public_auto_identities": summary.get("verified_citing_authors", (summary.get("identity") or {}).get("verified") or 0),
        },
        "progress": {
            "stage": "报告导出",
            "percent": 100,
            "current_paper": "已完成",
            "stages": [{"id": "report", "label": "报告导出", "status": "done"}],
            "failures": [],
        },
        "authors": [a for a in authors_from_run(people, supplemental) if a.get("human_assisted") or
                    any(p["citing_id"] == a["work"] and any(not o["isolated"] for o in p["occurrences"])
                        for p in pairs)],
        "reproduction": reproduce,
        "pairs": pairs,
    }
