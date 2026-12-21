from __future__ import annotations
import csv, hashlib, html, importlib.metadata, json, os, shutil, sys, time
from pathlib import Path
from . import __version__
from .models import Spec, DecisionEvent, CitationCandidate, Handoff
from .transport import Transport, DiscoveryError, BudgetExceeded, now
from .providers import S2, OpenAlex
from .identity import Page, s2_homepage_ids, match_author
from .normalize import doi_norm, norm, normalize_work, deduplicate, stable_id
from .selection import representatives, candidates

def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")

def write_jsonl(path, values):
    with Path(path).open("w", encoding="utf-8") as f:
        for x in values:
            f.write(json.dumps(x.model_dump(mode="json") if hasattr(x, "model_dump") else x, ensure_ascii=False)+"\n")

def run(spec_path, out_dir, cache_dir, *, offline=False):
    spec_text = Path(spec_path).read_text(encoding="utf-8-sig")
    spec = Spec.model_validate_json(spec_text)
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise DiscoveryError("Output directory must be empty; preserve original runs")
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw"
    raw.mkdir()
    run_id = out.name
    trace = []
    def event(action, observation, reason, result):
        e = DecisionEvent(run_id=run_id, event_id=f"EV{len(trace)+1:05}", timestamp=now(),
                          action=action, observation=observation, reason=reason, result=result)
        trace.append(e)
        with (raw/"trace.jsonl").open("a",encoding="utf-8") as f:
            f.write(e.model_dump_json()+"\n")
    http = Transport(cache_dir, offline=offline, max_requests=spec.max_requests, max_seconds=spec.max_seconds, event=event)
    authors, publication_pool, reps, citing_pool, candidate_rows = [], [], [], [], []
    paper_audit, candidate_audit, duplicate_audit, pages, errors = [], [], [], [], []
    selection_rules, homepage_prov = [], None
    start = time.monotonic()
    status = "failed"
    try:
        homepage, homepage_prov = http.fetch(spec.homepage, source="scholar_homepage", json_response=False)
        page = Page(homepage)
        if norm(spec.english_name) not in norm(page.text) or norm(spec.institution) not in norm(page.text):
            raise DiscoveryError("Input homepage does not corroborate scholar name and institution; needs human review")
        replay_context = Path(cache_dir)/"replay_context.json"
        if offline and spec.provider == "auto" and replay_context.exists():
            # Freeze actual provider, independent of keys installed after the original run.
            replay_provider = json.loads(replay_context.read_text(encoding="utf-8"))["provider"]
            if replay_provider not in {"s2", "openalex"}:
                raise DiscoveryError("Invalid replay provider")
            provider_names = [replay_provider]
        else:
            provider_names = (["openalex", "s2"] if os.getenv("OPENALEX_API_KEY") else ["s2", "openalex"]) if spec.provider == "auto" else [spec.provider]
        if spec.candidate_strategy == "influence" and len(provider_names) > 1:
            # OpenAlex exposes the institutions on the citing paper. S2 is a fallback.
            provider_names = ["openalex", "s2"]
        provider, author, works = None, None, []
        for name in provider_names:
            if http.calls >= spec.max_requests:
                break
            p = S2(http) if name == "s2" else OpenAlex(http)
            try:
                if name == "s2" and s2_homepage_ids(page):
                    entries = [p.author(i) for i in s2_homepage_ids(page)]
                    event("resolve_author_from_homepage", {"linked_ids":s2_homepage_ids(page)},
                          "Use explicit scholar-controlled profile link before ambiguous name search", {})
                else:
                    entries = p.search_authors(spec.english_name)
                possible = []
                for entry, prov in entries:
                    a = match_author(entry, name, spec, page, homepage_prov, prov, run_id)
                    authors.append(a)
                    if a.match_status != "rejected":
                        possible.append(a)
                resolved = []
                for a in possible:
                    ws = p.works(a.provider_id, spec.max_author_works)
                    normalized = [normalize_work(w, name, prov, run_id, page.text, spec.topic_patterns)
                                  for w, prov, _ in ws if w.get("paperId" if name=="s2" else "id")]
                    # Two independent publication anchors + institution + name corroborate OA identity.
                    anchor_hits = [t for t in spec.anchor_titles if any(norm(t)==norm(w.title) for w in normalized)
                                   and norm(t) in norm(page.text)]
                    if a.match_status != "verified" and len(anchor_hits) >= 2 and "graph_affiliation_matches_institution" in a.match_reasons:
                        a.match_status = "verified"
                        a.match_reasons.append("two_homepage_publication_anchors_match_graph:"+";".join(anchor_hits))
                    if a.match_status == "verified":
                        resolved.append((a, normalized))
                if len(resolved) != 1:
                    raise DiscoveryError(f"Expected exactly one verified author; got {len(resolved)} for {name}")
                author, works = resolved[0]
                provider = p
                pages.extend(p.pages)
                break
            except BudgetExceeded:
                raise
            except DiscoveryError as e:
                errors.append({"stage":"author_discovery", "provider":name, "error":str(e)})
                event("switch_provider", {"provider":name, "error":str(e)},
                      "Do not guess identity or fabricate data after failed API call", {"next": "next_configured_provider"})
        if not provider or not author:
            raise DiscoveryError("No verified provider available. Configure OPENALEX_API_KEY or S2_API_KEY and retry to a new run directory.")
        for failure in errors:
            if failure["stage"] == "author_discovery":
                failure["resolved_by"] = provider.name
        publication_pool, duplicate_audit = deduplicate(works)
        reps, paper_audit, selection_rules = representatives(publication_pool, spec)
        event("select_representatives", {"pool":len(publication_pool),"eligible":sum(x["eligible"] for x in paper_audit)},
              "Homepage-corroborated scope; citation ranking plus recent topic diversification", {"selections":selection_rules})
        if not reps:
            raise DiscoveryError("No representative passes declared scope; review rules instead of silently widening scope")
        publication_page_count = len(pages)
        for target in reps:
            try:
                citation_provider, citation_target_id, citation_target = provider, target.source_id, target
                try:
                    rows = provider.citations(citation_target_id, spec.max_citing_scan)
                except BudgetExceeded:
                    raise
                except DiscoveryError as exc:
                    doi = target.external_ids.get("doi")
                    if spec.provider != "auto" or provider.name != "s2" or not doi:
                        raise
                    original_error = str(exc)
                    record, provenance = http.fetch("https://api.openalex.org/works/https://doi.org/" + doi,
                                                    source="openalex_citation_fallback")
                    if doi_norm(record.get("doi")) != doi_norm(doi) or norm(record.get("display_name")) != norm(target.title):
                        raise DiscoveryError("Fallback citation target DOI or title mismatch")
                    citation_provider = OpenAlex(http)
                    citation_target_id = record["id"].rsplit("/", 1)[-1]
                    fallback_target = normalize_work(record, "openalex", provenance, run_id)
                    citation_target = target.model_copy(update={"authors": fallback_target.authors or target.authors})
                    rows = citation_provider.citations(citation_target_id, spec.max_citing_scan)
                    pages.extend(citation_provider.pages)
                    errors.append({"stage": "citations", "target": target.work_id,
                                   "error": original_error, "resolved_by": citation_provider.name})
                    event("switch_citation_provider", {"target": target.work_id, "error": original_error},
                          "Match DOI and title before using another citation provider",
                          {"provider": citation_provider.name, "target_provider_id": citation_target_id})
                normalized = [normalize_work(w, citation_provider.name, prov, run_id, patterns=spec.topic_patterns)
                              for w, prov, _ in rows if w.get("paperId" if citation_provider.name=="s2" else "id")]
                if spec.candidate_strategy == "influence" and citation_provider.name == "openalex":
                    # Keep historical inputs byte-compatible. Never borrow the affiliation
                    # of a same-named author from a different paper or a current profile.
                    by_source = {r["id"].split("/")[-1]: r for r, _, _ in rows if r.get("id")}
                    for work in normalized:
                        people = by_source[work.source_id].get("authorships") or []
                        for actor, authorship in zip(work.authors, people, strict=True):
                            actor["affiliations"] = sorted({org["display_name"] for org in authorship.get("institutions") or []
                                                            if org.get("display_name")})
                merged, conflicts = deduplicate(normalized)
                duplicate_audit.extend(conflicts)
                selected, labels, audit, metadata = candidates(citation_target, merged, spec)
                author_hints = {x["citing_work_id"]: {"identity_leads": x["author_leads"]}
                                for x in audit if x.get("author_leads") and x.get("selected")}
                candidate_audit.extend(audit)
                citing_pool += selected
                for w in selected:
                    candidate_rows.append(CitationCandidate(run_id=run_id,
                        candidate_id=stable_id("C", target.work_id, w.work_id), target_work_id=target.work_id,
                        citing_work_id=w.work_id, source_edge={"provider":citation_provider.name,
                          "direction":"citing_work -> target_work", "target_provider_id":citation_target_id,
                          **author_hints.get(w.work_id, {}),
                          "citing_provider_id":w.source_id, "provenance":[x.model_dump() for x in w.provenance]},
                        selection_reason=labels[w.work_id], dedup_group=w.work_id, **metadata[w.work_id]))
                # Preserve scanned but not selected metadata, including filtered papers.
                write_jsonl(raw/("scanned_"+stable_id("",target.work_id)+".jsonl"), merged)
                event("filter_and_sample_citations", {"target":target.work_id,"retrieved":len(rows),
                      "deduplicated":len(merged)}, "Exclude definite self-citations and unresolved chronology; stratify within retrieved pool",
                      {"selected":len(selected),"excluded":sum(not x["eligible"] for x in audit)})
            except BudgetExceeded:
                raise
            except DiscoveryError as e:
                errors.append({"stage":"citations", "target":target.work_id,"error":str(e)})
                event("stop_target", {"target":target.work_id,"error":str(e)},
                      "Preserve unknown coverage rather than claiming no citations", {})
        pages = pages[:]
        # p.pages already includes publication call(s); add only citation pagination records.
        pages.extend(provider.pages[publication_page_count:])
        unique_citing = {w.work_id:w for w in citing_pool}
        citing_pool = list(unique_citing.values())
        status = "completed" if len(reps)==spec.representatives and all("resolved_by" in e for e in errors) and all(
            sum(c.target_work_id==r.work_id for c in candidate_rows)>=spec.candidates_per_work for r in reps) else "partial"
    except (DiscoveryError, ValueError, KeyError) as e:
        errors.append({"stage":"pipeline","error":str(e)})
        status = "partial" if candidate_rows else "failed"
        event("stop_run", {"error":str(e)}, "Bounded failure; raw outputs remain available for review", {"status":status})
    write_json(out/"input.json", spec.model_dump(mode="json"))
    write_jsonl(raw/"authors.jsonl", authors)
    write_jsonl(raw/"publication_pool.jsonl", publication_pool)
    write_jsonl(raw/"representatives.jsonl", reps)
    write_jsonl(raw/"citing_works.jsonl", citing_pool)
    write_jsonl(raw/"candidates.jsonl", candidate_rows)
    write_jsonl(raw/"publication_filter_audit.jsonl", paper_audit)
    write_jsonl(raw/"citation_filter_audit.jsonl", candidate_audit)
    write_jsonl(raw/"dedup_review.jsonl", duplicate_audit)
    write_jsonl(raw/"selection_decisions.jsonl", selection_rules)
    handoff = Handoff(run_id=run_id, authors=authors, representatives=reps, citing_works=citing_pool, candidates=candidate_rows)
    write_json(raw/"handoff.json", handoff.model_dump(mode="json"))
    eligible_count = sum(x["eligible"] for x in candidate_audit)
    coverage = dict(run_id=run_id, status=status, publication_pool=len(publication_pool), representatives=len(reps),
        scanned_citation_edges=len(candidate_audit), eligible_citation_edges=eligible_count,
        selected_citation_edges=len(candidate_rows), unique_selected_citing_works=len(citing_pool),
        selected_with_fulltext_url=sum(bool(w.fulltext_urls) for w in citing_pool),
        fulltexts_fetched=0, bodies_verified=0, positive_influence_confirmed=None,
        citation_pages=pages, errors=errors,
        notes=["Selected candidates are graph edges, not confirmed positive influence.",
               "Sampling and recent/high-citation ranking are restricted to retrieved pool; not global citation recall.",
               "Fulltext URLs are untested hints; B must fetch and verify versions.",
               "Citation counts reflect fetch time, not a reconstructed as-of historical count."])
    if spec.candidate_strategy == "influence":
        from .influence import provenance
        from collections import Counter
        picked = [x for x in candidate_audit if x.get("selected")]
        coverage["strategy"] = dict(name=spec.candidate_strategy, catalog=provenance(),
            strata=dict(Counter(x["reason"] for x in picked)),
            candidate_leads=sum(bool(x.get("author_leads")) for x in picked),
            institution_leads=sum(any(h["match"]=="name_institution" for h in x["author_leads"]) for x in picked))
        event("prioritise_author_leads", {"scope": "retrieved citation pool"},
              "Check source, affiliation and the citing text before counting a lead.", coverage["strategy"])
    write_json(raw/"coverage.json", coverage)
    used = list(http.used.values())
    write_json(raw/"source_manifest.json", used)
    export_cache = out/"replay_cache"
    export_cache.mkdir()
    for key in http.used:
        for suffix in [".body", ".json"]:
            shutil.copy2(Path(cache_dir)/(key+suffix), export_cache/(key+suffix))
    verified_authors = [a for a in authors if a.match_status == "verified"]
    if verified_authors:
        write_json(export_cache/"replay_context.json", {"provider": verified_authors[-1].provider})
    packages = {}
    for name in ["pydantic","pyalex","requests","tenacity","python-dotenv"]:
        packages[name] = importlib.metadata.version(name)
    code_hash = hashlib.sha256()
    for file in sorted(Path(__file__).parent.glob("*.py")):
        code_hash.update(file.name.encode()+file.read_bytes())
    manifest = dict(run_id=run_id, module_version=__version__, schema_version="1.0.0", started_mode="offline" if offline else "online",
        finished_at=now(), input_sha256=hashlib.sha256(spec_text.encode()).hexdigest(), code_sha256=code_hash.hexdigest(),
        requests=http.calls, cache_hits=http.hits, elapsed_seconds=round(time.monotonic()-start,2), packages=packages,
        status=status, model=None, training_required=False, credentials_logged=False)
    write_json(out/"manifest.json", manifest)
    with (raw/"candidates.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=["candidate_id","target_work_id","citing_work_id","title","year","citation_count","fulltext_urls","self_citation","verification_status"])
        writer.writeheader()
        by_id={w.work_id:w for w in citing_pool}
        for c in candidate_rows:
            w=by_id[c.citing_work_id]
            writer.writerow(dict(candidate_id=c.candidate_id,target_work_id=c.target_work_id,citing_work_id=c.citing_work_id,
                 title=w.title,year=w.year,citation_count=w.citation_count,fulltext_urls=" | ".join(w.fulltext_urls),
                 self_citation=c.self_citation,verification_status=c.verification_status))
    review = []
    by_work = {w.work_id:w for w in citing_pool}
    review_edges = []
    per_rep = max(1, 10//max(1,len(reps)))
    for representative in reps:
        group = [c for c in candidate_rows if c.target_work_id==representative.work_id]
        group.sort(key=lambda c: not bool(by_work[c.citing_work_id].fulltext_urls))
        review_edges.extend(group[:per_rep])
    for c in review_edges[:10]:
        w = next(w for w in citing_pool if w.work_id==c.citing_work_id)
        review.append({"candidate_id":c.candidate_id,"title":w.title,"fulltext_urls":w.fulltext_urls,
                       "body_context":None,"label":None,"review_status":"awaiting_B_context_and_human_review"})
    write_jsonl(raw/"first10_review_queue.jsonl", review)
    def esc(x): return html.escape(str(x))
    report = ["<!doctype html><html lang='zh-CN'><meta charset='utf-8'><title>A 模块发现报告</title>",
        "<style>body{font:16px/1.7 system-ui;max-width:1100px;margin:40px auto;padding:0 24px;color:#162a3a}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccd5df;padding:8px;text-align:left}h1,h2{color:#124b68}.note{background:#eef6fa;padding:18px}a{color:#145d9c}</style>",
        f"<h1>{esc(spec.scholar_name)}：A 模块发现报告</h1><p>运行 {esc(run_id)} · 截止范围 {spec.as_of} · 状态 {status}</p>",
        "<p class='note'>本报告仅确认元数据与后续被引候选。尚未进入正文核查，不据此判断正面评价、方法采用或高影响力学者认可。</p>",
        "<h2>身份消歧</h2><ul>"]
    for a in authors:
        report.append(f"<li>{esc(a.name)} [{a.match_status}]：{esc('; '.join(a.match_reasons))}</li>")
    report += ["</ul><h2>代表作</h2><table><tr><th>题名</th><th>年份</th><th>抓取时被引量</th><th>选中规则</th></tr>"]
    rules = {x["work_id"]:x["rule"] for x in selection_rules}
    for w in reps:
        report.append(f"<tr><td>{esc(w.title)}</td><td>{w.year}</td><td>{w.citation_count}</td><td>{esc(rules.get(w.work_id))}</td></tr>")
    report += ["</table><h2>覆盖统计</h2><pre>"+esc(json.dumps(coverage,ensure_ascii=False,indent=2))+"</pre>",
        "<h2>后续引用候选</h2><table><tr><th>目标作品</th><th>后续论文</th><th>年份</th><th>筛选层</th><th>全文线索（未测试）</th></tr>"]
    for c in candidate_rows:
        w = next(w for w in citing_pool if w.work_id==c.citing_work_id)
        links=" ".join(f"<a href='{esc(u)}'>公开版本</a>" for u in w.fulltext_urls if u.startswith("https://"))
        report.append(f"<tr><td>{esc(c.target_work_id)}</td><td>{esc(w.title)}</td><td>{w.year}</td><td>{esc(', '.join(c.selection_reason))}</td><td>{links or '无可用线索'}</td></tr>")
    report += ["</table><p>筛选细节见 publication_filter_audit.jsonl、citation_filter_audit.jsonl；过程见 trace.jsonl。原始产物保留，人工修订应另存 reviewed。</p></html>"]
    (raw/"discovery_report.html").write_text("\n".join(report),encoding="utf-8")
    return manifest, coverage
