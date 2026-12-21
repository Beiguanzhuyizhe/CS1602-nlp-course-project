"""Resolve a scholar spec from name and institution, or from homepage fields."""
import json
import re
from datetime import date
from pathlib import Path

from paths import DEFAULT_SPEC, REPO, rel


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def names_of(spec):
    return {str(spec.get("scholar_name") or "").strip(), str(spec.get("english_name") or "").strip()} - {""}


def spec_matches(spec, scholar, institution):
    scholar = str(scholar or "").strip()
    institution = str(institution or "").strip()
    return scholar in names_of(spec) and str(spec.get("institution") or "").strip() == institution


def iter_known_specs():
    roots = [REPO / "A/runs", REPO / "D/runs"]
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.glob("*/input.json"):
            resolved = path.resolve()
            if resolved in seen or not path.is_file():
                continue
            seen.add(resolved)
            try:
                yield path, load_json(path)
            except (OSError, json.JSONDecodeError):
                continue
    if DEFAULT_SPEC.is_file():
        yield DEFAULT_SPEC, load_json(DEFAULT_SPEC)


def find_spec(scholar, institution):
    matches = []
    for path, spec in iter_known_specs():
        if spec_matches(spec, scholar, institution):
            matches.append(path)
    if not matches:
        return None
    preferred = [path for path in matches if path.resolve() == DEFAULT_SPEC.resolve()]
    return preferred[0] if preferred else matches[0]


def slugify(value):
    text = re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_").lower()
    return text or "scholar"


def build_spec(scholar, institution, homepage, english_name=None, anchors=None, as_of=None):
    scholar = str(scholar or "").strip()
    institution = str(institution or "").strip()
    homepage = str(homepage or "").strip()
    if not scholar or not institution:
        raise ValueError("姓名入口需要学者姓名和机构。")
    if not homepage.startswith("https://"):
        raise ValueError("没有现成学者配置时，需要提供 https 主页，不能只凭姓名猜测身份。")
    english = str(english_name or scholar).strip()
    titles = [str(item).strip() for item in (anchors or []) if str(item).strip()]
    return {
        "slug": slugify(english),
        "scholar_name": scholar,
        "english_name": english,
        "institution": institution,
        "homepage": homepage,
        "anchor_titles": titles,
        "as_of": str(as_of or date.today()),
        "from_year": 1900,
        "recent_since": 2022,
        "representatives": 2,
        "candidates_per_work": 30,
        "seed": 42,
        "candidate_strategy": "influence",
        "exclude_self_citations": True,
        "require_homepage_listing": True,
        "max_author_works": 500,
        "max_citing_scan": 300,
        "max_requests": 80,
        "max_seconds": 600,
        "provider": "auto",
        "topic_patterns": {},
    }


def resolve_spec(scholar, institution, spec=None, homepage=None, english_name=None, anchors=None, dest=None):
    if spec:
        path = Path(spec)
        if not path.is_file():
            raise FileNotFoundError(path)
        data = load_json(path)
        if not spec_matches(data, scholar, institution):
            raise ValueError("提供的学者配置与姓名、机构不一致：" + rel(path))
        return path
    found = find_spec(scholar, institution)
    if found:
        return found
    payload = build_spec(scholar, institution, homepage, english_name=english_name, anchors=anchors)
    if dest is None:
        raise ValueError("没有现成学者配置时，需要提供 https 主页，不能只凭姓名猜测身份。")
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return dest
