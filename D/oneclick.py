"""One-click entries for a new environment. Paths stay relative to the repository."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from paths import DEFAULT_REPLAY, FIXED_HANDOFF, PHASE3, PUBLIC_SOURCES, REPO, rel, resolve_repo
from errors import abort, credential_status
from scholar_spec import resolve_spec

PYTHON = sys.executable


def load_env_file(path):
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def run(command, stage):
    print("RUN", " ".join(command), flush=True)
    completed = subprocess.run(command, cwd=REPO)
    if completed.returncode:
        raise SystemExit(completed.returncode)
    return completed.returncode


def require_public():
    code = subprocess.run([PYTHON, str(REPO / "D/doctor.py")], cwd=REPO).returncode
    if code:
        raise SystemExit(code)


def require_keys():
    missing = [row["name"] for row in (credential_status("DEEPSEEK"), credential_status("EMBEDDING")) if not row["readable"]]
    if missing:
        abort(KeyError(",".join(missing)), stage="credentials")


def require_grobid():
    from doctor import grobid_check
    row = grobid_check(os.getenv("GROBID_URL", "http://localhost:8070"))
    if not row["ok"]:
        abort(ConnectionError("GROBID unavailable"), stage="grobid")


def load_json(path):
    path = Path(path)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def require_pack(bundle):
    manifest = bundle / "b/manifest.json"
    if not manifest.is_file():
        abort(FileNotFoundError(manifest), stage="offline-pack")


def unused(path):
    if path.exists():
        abort(FileExistsError("输出目录已存在：" + rel(path) + "。请换新目录，或对同一目录使用 resume。"), stage="output")


def cmd_check(_args):
    require_public()


def cmd_baseline(_args):
    run([PYTHON, str(REPO / "D/baseline.py")], "baseline")


def cmd_replay(args):
    bundle = resolve_repo(args.bundle)
    out = resolve_repo(args.out)
    require_public()
    require_pack(bundle)
    unused(out)
    command = [PYTHON, "-B", str(REPO / "D/investigate.py"), str(bundle / "b"), str(out),
               "--spec", str(bundle / "input.json"), "--discovery-cache", str(bundle / "discovery_cache"),
               "--active", str(bundle / "active.json"), "--requested", str(bundle / "requested.json"),
               "--cache", str(bundle / "cache"), "--mode", "offline"]
    corroboration = bundle / "identity_supplement.json"
    if corroboration.is_file():
        command.extend(["--corroboration", str(corroboration)])
    run(command, "replay")
    run([PYTHON, str(REPO / "D/baseline.py"), "--reference", str(bundle / "verified"), "--replay", str(out)], "compare")


def cmd_replay_run(args):
    from replay_run import replay
    replay(resolve_repo(args.source), resolve_repo(args.out), run)


def resume_command(args):
    root = resolve_repo(args.out)
    cache = resolve_repo(args.cache)
    settings = load_json(root / "settings.json") or {}
    execution = load_json(root / "execution.json") or {}
    selection = load_json(root / "selection.json") or {}
    mode = args.mode or execution.get("mode") or "offline"
    depth = settings.get("depth", execution.get("depth", 10)) if args.depth is None else args.depth
    command = [PYTHON, "-B", str(REPO / "D/investigate.py"), str(resolve_repo(args.package)), str(root),
               "--cache", str(cache), "--mode", mode, "--resume", "--depth", str(depth)]
    spec = resolve_repo(args.spec) if args.spec else None
    if spec is None and selection.get("spec"):
        spec = root / "resume_spec.json"
        spec.write_text(json.dumps(selection["spec"], ensure_ascii=False, indent=2), encoding="utf-8")
    if spec:
        command.extend(["--spec", str(spec)])
    public = resolve_repo(args.public_sources) if args.public_sources else None
    if public is None and (root / "public_sources.json").is_file():
        public = root / "public_sources.json"
    if public:
        command.extend(["--public-sources", str(public)])
    if args.corroboration:
        command.extend(["--corroboration", str(resolve_repo(args.corroboration))])
    elif (resolve_repo(args.package).parent / "identity_supplement.json").is_file():
        command.extend(["--corroboration", str(resolve_repo(args.package).parent / "identity_supplement.json")])
    if args.repair_pages or (root / "page_verified").exists():
        command.append("--repair-pages")
    flags = settings.get("flags") or execution.get("flags") or {}
    if flags.get("evidence_policy") or (not settings and (selection.get("spec") or {}).get("candidate_strategy") == "influence"):
        command.append("--evidence-policy")
        if flags.get("policy_version"):
            command.extend(["--policy-version",str(flags["policy_version"])])
    elif flags.get("focused_review"):
        command.append("--focused-review")
    for flag, enabled in flags.items():
        if enabled is False:
            command.extend(["--" + flag.replace("_", "-"), "false"])
    if args.enable:
        command.extend(["--enable", *args.enable])
    elif execution.get("channels") and mode == "hybrid":
        command.extend(["--enable", *execution["channels"]])
    return command, mode


def cmd_resume(args):
    root = resolve_repo(args.out)
    if not root.exists():
        abort(FileNotFoundError(root), stage="resume")
    command, mode = resume_command(args)
    if mode in ("online", "hybrid"):
        require_keys()
        if not (root / "b_final_verified_path.json").is_file():
            require_grobid()
    run(command, "resume")


def cmd_cold(args):
    out = resolve_repo(args.out)
    unused(out)
    run([PYTHON, str(REPO / "D/cold.py"), str(FIXED_HANDOFF), str(out)], "cold")


def cmd_name(args):
    require_public()
    require_keys()
    require_grobid()
    package = resolve_repo(args.package)
    out = resolve_repo(args.out)
    unused(out)
    spec_path = resolve_spec(
        args.scholar,
        args.institution,
        spec=resolve_repo(args.spec) if args.spec else None,
        homepage=args.homepage,
        english_name=args.english_name,
        anchors=args.anchor_title,
        dest=REPO / "D/runs/generated_specs" / (out.name + ".json"),
    )
    command = [PYTHON, "-B", str(REPO / "D/investigate.py"), str(package), str(out),
               "--spec", str(spec_path), "--scholar", args.scholar,
               "--institution", args.institution, "--mode", "online", "--repair-pages", "--evidence-policy",
               "--depth", str(args.depth)]
    if args.fresh_discovery:
        command.append("--fresh-discovery")
    if args.public_sources:
        command.extend(["--public-sources", str(resolve_repo(args.public_sources))])
    elif PUBLIC_SOURCES.is_file() and args.scholar in ("林洲汉", "Zhouhan Lin"):
        command.extend(["--public-sources", str(PUBLIC_SOURCES)])
    run(command, "name-entry")


def cmd_online_fixed(args):
    require_public()
    require_keys()
    bundle = resolve_repo(args.bundle)
    require_pack(bundle)
    out = resolve_repo(args.out)
    unused(out)
    command = [PYTHON, "-B", str(REPO / "D/investigate.py"), str(bundle / "b"), str(out),
               "--spec", str(bundle / "input.json"), "--mode", "online",
               "--cache", str(resolve_repo(args.cache))]
    run(command, "online-fixed")


def build_parser():
    parser = argparse.ArgumentParser(description="New-environment investigation entry.")
    parser.add_argument("--env-file", type=Path, help="Optional env file with credential file paths, never key values.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="Dependency, path and credential-file check.")
    sub.add_parser("baseline", help="Verify the frozen 60-candidate input.")

    replay = sub.add_parser("replay", help="Offline replay of the phase3 pack.")
    replay.add_argument("--bundle", default=str(PHASE3))
    replay.add_argument("--out", default=str(DEFAULT_REPLAY))

    recent = sub.add_parser("replay-run", help="Recompute a completed public name investigation offline.")
    recent.add_argument("--source", required=True)
    recent.add_argument("--out", required=True)

    resume = sub.add_parser("resume", help="Resume a previous investigation without repeating finished contexts.")
    resume.add_argument("--package", required=True)
    resume.add_argument("--out", required=True)
    resume.add_argument("--cache", required=True)
    resume.add_argument("--mode", choices=["online", "hybrid", "offline"])
    resume.add_argument("--spec")
    resume.add_argument("--depth", type=int, choices=range(11))
    resume.add_argument("--public-sources")
    resume.add_argument("--corroboration")
    resume.add_argument("--repair-pages", action="store_true")
    resume.add_argument("--enable", nargs="*", choices=["web", "model", "vector", "identity"])

    cold = sub.add_parser("cold", help="Public cold start from the frozen 60 candidates.")
    cold.add_argument("--out", default="D/runs/cold01")

    name = sub.add_parser("name", help="Fresh online investigation from scholar name and institution.")
    name.add_argument("--scholar", default="林洲汉")
    name.add_argument("--institution", default="Shanghai Jiao Tong University")
    name.add_argument("--english-name")
    name.add_argument("--homepage")
    name.add_argument("--anchor-title", action="append", default=[])
    name.add_argument("--spec")
    name.add_argument("--public-sources")
    name.add_argument("--fresh-discovery", action="store_true", help="Fetch the publication and citation pool again")
    name.add_argument("--depth", type=int, choices=range(11), default=10)
    name.add_argument("--package", default="D/runs/new_b")
    name.add_argument("--out", default="D/runs/new_report")

    online = sub.add_parser("online-fixed", help="Online 60-candidate investigation using an existing B pack.")
    online.add_argument("--bundle", default=str(PHASE3))
    online.add_argument("--out", default="D/runs/online60")
    online.add_argument("--cache", default="D/runs/online60_cache")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.env_file:
        load_env_file(resolve_repo(args.env_file))
    commands = dict(check=cmd_check, baseline=cmd_baseline, replay=cmd_replay, resume=cmd_resume,
                    cold=cmd_cold, name=cmd_name)
    commands["online-fixed"] = cmd_online_fixed
    commands["replay-run"] = cmd_replay_run
    try:
        commands[args.command](args)
    except SystemExit:
        raise
    except Exception as exc:
        abort(exc, stage=args.command)


if __name__ == "__main__":
    main()
