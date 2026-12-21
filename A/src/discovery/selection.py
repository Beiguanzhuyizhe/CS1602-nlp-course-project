import random
from .normalize import chronology, self_citation

def representatives(works, spec):
    eligible, audit = [], []
    for w in works:
        reasons = []
        if not w.year or not spec.from_year <= w.year <= spec.as_of.year:
            reasons.append("outside_or_unknown_year")
        if w.publication_date and w.publication_date > str(spec.as_of):
            reasons.append("after_cutoff")
        if spec.require_homepage_listing and not w.homepage_listed:
            reasons.append("not_corroborated_on_homepage")
        if spec.topic_patterns and not w.topics:
            reasons.append("outside_declared_topic_patterns")
        audit.append({"work_id": w.work_id, "eligible": not reasons, "reasons": reasons})
        if not reasons:
            eligible.append(w)
    ranked = sorted(eligible, key=lambda w: (-(w.citation_count or 0), w.work_id))
    chosen, decisions = [], []
    if ranked:
        chosen.append(ranked[0])
        decisions.append({"work_id": ranked[0].work_id, "rule": "highest_cited_in_corroborated_scope"})
    if len(chosen) < spec.representatives:
        recent = [w for w in ranked if w not in chosen and w.year >= spec.recent_since]
        diverse = [w for w in recent if set(w.topics).isdisjoint(set(chosen[0].topics))] if chosen else recent
        pool = diverse or recent
        if pool:
            chosen.append(pool[0])
            decisions.append({"work_id": pool[0].work_id, "rule": "highest_cited_recent_distinct_topic" if diverse else "highest_cited_recent"})
    for w in ranked:
        if len(chosen) >= spec.representatives:
            break
        if w not in chosen:
            chosen.append(w)
            decisions.append({"work_id": w.work_id, "rule": "remaining_citation_rank"})
    return chosen, audit, decisions

def candidates(target, works, spec):
    eligible, audit, meta = [], [], {}
    for w in works:
        time_status = chronology(target, w, spec.as_of)
        self_flag, basis = self_citation(target, w)
        reasons = []
        if w.work_id == target.work_id:
            reasons.append("same_work")
        if time_status != "later":
            reasons.append("chronology_" + time_status)
        if spec.exclude_self_citations and self_flag is True:
            reasons.append("shared_author_self_citation")
        meta[w.work_id] = dict(chronology_status=time_status, self_citation=self_flag, self_citation_basis=basis)
        audit.append(dict(target_work_id=target.work_id, citing_work_id=w.work_id, eligible=not reasons,
                          reasons=reasons, **meta[w.work_id]))
        if not reasons:
            eligible.append(w)
    n = spec.candidates_per_work
    if getattr(spec, "candidate_strategy", "stratified") == "influence":
        from .influence import prioritise
        selected, reasons = prioritise(target, eligible, n, spec, audit)
        return selected, reasons, audit, meta
    chosen, labels = [], {}
    def take(pool, count, label):
        count = max(0, count)
        for w in [w for w in pool if w.work_id not in labels][:count]:
            chosen.append(w)
            labels[w.work_id] = [label]
    take(sorted(eligible, key=lambda w: (-(w.citation_count or 0), w.work_id)), n//3, "high_citation_in_retrieved_pool")
    take(sorted(eligible, key=lambda w: (-(w.year or 0), w.work_id)), n//3, "recent_in_retrieved_pool")
    remaining = sorted([w for w in eligible if w.work_id not in labels], key=lambda w:w.work_id)
    random.Random(spec.seed).shuffle(remaining)
    take(remaining, n-len(chosen), "seeded_random_in_remaining_retrieved_pool")
    return chosen, labels, audit, meta
