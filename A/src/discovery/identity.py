from html.parser import HTMLParser
import re
from urllib.parse import urlsplit
from .models import AuthorRecord
from .normalize import norm

class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.chunks, self.links, self.hidden = [], [], 0
        self.feed(text)
    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag == "a":
            self.links += [v for k, v in attrs if k == "href"]
    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden-1)
    def handle_data(self, data):
        if not self.hidden:
            self.chunks.append(data)
    @property
    def text(self):
        return " ".join(" ".join(self.chunks).split())

def s2_homepage_ids(page):
    ids = []
    for link in page.links:
        if urlsplit(link).hostname in {"www.semanticscholar.org", "semanticscholar.org"}:
            m = re.search(r"/author/(?:[^/]+/)?(\d+)(?:[/?#]|$)", link)
            if m:
                ids.append(m.group(1))
    return sorted(set(ids))

def match_author(raw, provider, spec, page, homepage_prov, graph_prov, run_id):
    is_s2 = provider == "s2"
    pid = str(raw["authorId"] if is_s2 else raw["id"].split("/")[-1])
    name = raw.get("name" if is_s2 else "display_name", "")
    graph_home = raw.get("homepage")
    aff = raw.get("affiliations", []) if is_s2 else [x.get("display_name", "") for x in
                raw.get("last_known_institutions", [])]
    reasons = []
    same_name = norm(name) == norm(spec.english_name)
    home_ok = norm(spec.english_name) in norm(page.text) and norm(spec.institution) in norm(page.text)
    linked = is_s2 and pid in s2_homepage_ids(page)
    def home_identity(url):
        parsed = urlsplit(url if "://" in url else "https://"+url)
        return parsed.hostname, parsed.path.rstrip("/")
    same_home = bool(graph_home and home_identity(graph_home) == home_identity(spec.homepage))
    institution = any(norm(spec.institution) in norm(x) for x in aff)
    if same_name: reasons.append("normalized_name_match")
    if home_ok: reasons.append("input_homepage_contains_name_and_institution")
    if linked: reasons.append("homepage_explicitly_links_this_s2_author_id")
    if same_home: reasons.append("graph_homepage_matches_input_homepage")
    if institution: reasons.append("graph_affiliation_matches_institution")
    # OpenAlex needs exact ORCID link or a later publication-anchor corroboration.
    orcid = raw.get("orcid")
    orcid_linked = bool(orcid and any(orcid.rstrip("/") == l.rstrip("/") for l in page.links))
    if orcid_linked: reasons.append("homepage_orcid_matches_graph")
    verified = same_name and home_ok and (linked or same_home or orcid_linked)
    status = "verified" if verified else ("needs_review" if same_name else "rejected")
    return AuthorRecord(run_id=run_id, author_id=("s2:"+pid if is_s2 else "https://openalex.org/"+pid),
                        name=name, provider=provider, provider_id=pid, homepage=graph_home,
                        affiliations=aff, external_ids=raw.get("externalIds", {}) if is_s2 else raw.get("ids", {}),
                        match_status=status, match_reasons=reasons, provenance=[homepage_prov, graph_prov])
