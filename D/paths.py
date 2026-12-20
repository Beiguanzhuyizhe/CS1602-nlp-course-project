"""Repository-relative paths. Never depend on a developer machine absolute path."""
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
D_DIR = Path(__file__).resolve().parent
FIXED_HANDOFF = REPO / "A/runs/lin_zhouhan_sources_20261210/handoff.json"
DEFAULT_SPEC = REPO / "A/runs/lin_zhouhan_final/input.json"
PUBLIC_SOURCES = REPO / "A/configs/public_sources_reviewed.json"
B_RECOVERY = REPO / "B/configs/recovery.json"
PHASE3 = REPO / "D/runs/phase3"
DEFAULT_REPLAY = REPO / "D/runs/replay"
ENV_EXAMPLE = D_DIR / ".env.example"


def rel(path):
    path = Path(path)
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def resolve_repo(path):
    path = Path(path)
    return path if path.is_absolute() else (REPO / path)
