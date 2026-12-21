"""Repository-relative paths. Never depend on a developer machine absolute path."""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
D_DIR = Path(__file__).resolve().parent
FIXED_HANDOFF = REPO / "A/runs/lin_zhouhan_sources_20261210/handoff.json"
DEFAULT_SPEC = REPO / "A/configs/lin_zhouhan.json"
PUBLIC_SOURCES = REPO / "A/configs/public_sources_reviewed.json"
B_RECOVERY = REPO / "B/configs/recovery.json"
PHASE3 = REPO / "D/runs/phase3"
DEFAULT_REPLAY = REPO / "D/runs/replay"
ENV_EXAMPLE = D_DIR / ".env.example"


def portable_path(path, base):
    """Store a relative run pointer on the same drive, an absolute one across drives."""
    path = Path(path).resolve()
    try:
        return Path(os.path.relpath(path,Path(base).resolve())).as_posix()
    except ValueError:
        return path.as_posix()


def local_link(path, base):
    from urllib.parse import quote
    pointer = portable_path(path,base)
    return Path(pointer).as_uri() if Path(pointer).is_absolute() else quote(pointer)


def rel(path):
    path = Path(path)
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def resolve_repo(path):
    path = Path(path)
    return path if path.is_absolute() else (REPO / path)
