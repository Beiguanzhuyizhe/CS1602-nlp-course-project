"""Short-lived reuse of public OpenAlex metadata. Does not select or score papers."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .models import Spec


def _json(path):
    return json.loads(path.read_bytes())


def validate_source(base, spec, now):
    """Check the original response date (not the run date), exact query, host, and body."""
    manifest = _json(base/"manifest.json")
    if (manifest["status"] != "completed" or manifest["started_mode"] != "online"
            or Spec.model_validate(_json(base/"input.json")) != spec
            or _json(base/"replay_cache/replay_context.json")["provider"] != "openalex"):
        return None
    rows = _json(base/"raw/source_manifest.json")
    if not rows or len(rows)>spec.max_requests or not any(r["source"]=="openalex" for r in rows):
        return None
    times = []
    for record in rows:
        key = record["cache_key"]
        if not re.fullmatch("[0-9a-f]{64}",key) or sha256(record["url"].encode()).hexdigest()!=key:
            return None
        host = urlsplit(record["url"]).hostname
        if record["source"]=="scholar_homepage":
            if host != urlsplit(spec.homepage).hostname:
                return None
        elif host!="api.openalex.org":
            return None
        path = base/"replay_cache"/key
        meta = _json(path.with_suffix(".json"))
        stamp = datetime.fromisoformat(record["retrieved_at"])
        if (stamp.tzinfo is None or not timedelta() <= now-stamp < timedelta(hours=24)
                or not 200 <= meta["status"] < 300 or meta["url"] != record["url"]
                or meta["retrieved_at"] != record["retrieved_at"]
                or meta["sha256"] != record["sha256"]
                or sha256(path.with_suffix(".body").read_bytes()).hexdigest() != record["sha256"]):
            return None
        times.append(stamp)
    return min(times)


def recent_metadata(spec_path, parent, current, *, now=None):
    """Select by time and metadata provider only. Never inspect downstream results."""
    spec = Spec.model_validate_json(Path(spec_path).read_text("utf-8-sig"))
    if spec.candidate_strategy != "influence" or spec.provider != "auto":
        return None
    now = now or datetime.now(timezone.utc)
    parent = Path(parent).resolve()
    options = []
    for base in parent.glob("*/discovery"):
        if (base.parent.resolve() == Path(current).resolve() or not base.resolve().is_relative_to(parent)
                or not (base/"manifest.json").is_file()):
            continue
        if not (base.parent/"selection.json").is_file():
            continue
        try:
            manifest = _json(base/"manifest.json")
            if manifest["started_mode"] != "online" or manifest["status"] != "completed":
                continue
            if _json(base/"replay_cache/replay_context.json")["provider"] != "openalex":
                continue
            if Spec.model_validate(_json(base/"input.json")) != spec:
                continue
            receipt = base.parent / "execution.json"
            if receipt.is_file() and _json(receipt).get("mode") != "online":
                continue
            options.append((manifest["finished_at"], receipt.exists(),base))
        except (OSError, ValueError, TypeError, KeyError):
            continue
    for _, _, base in sorted(options,reverse=True):
        try:
            fetched = validate_source(base, spec, now)
            if fetched:
                return base/"replay_cache", dict(provider="openalex",mode="recent_public_metadata",
                    fetched_at=fetched.isoformat(),max_age_hours=24)
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return None