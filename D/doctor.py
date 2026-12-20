"""Check a new environment before investigation. Never prints credential values."""
import argparse
import importlib
import json
import os
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from paths import B_RECOVERY, DEFAULT_SPEC, ENV_EXAMPLE, FIXED_HANDOFF, PHASE3, REPO, rel
from errors import credential_status

PACKAGES = ("requests", "numpy", "lxml", "pymupdf", "pydantic")
MODULES = (("discovery", REPO / "A/src"), ("module_b", REPO / "B/src"), ("module_c", REPO / "C/src"))


def python_check():
    version = sys.version_info
    ok = version >= (3, 11)
    return dict(name="python", ok=ok, detail=".".join(map(str, version[:3])),
                hint="使用 Python 3.12。" if not ok else "版本可用。")


def package_checks():
    rows = []
    for name in PACKAGES:
        try:
            importlib.import_module(name)
            rows.append(dict(name=name, ok=True, detail="imported"))
        except Exception as exc:
            rows.append(dict(name=name, ok=False, detail=type(exc).__name__,
                             hint="在仓库根目录执行 python -m pip install -e ./A -e ./B -e ./C numpy"))
    sys.path[:0] = [str(path) for _, path in MODULES]
    for name, path in MODULES:
        try:
            importlib.import_module(name)
            rows.append(dict(name=name, ok=True, detail=rel(path)))
        except Exception as exc:
            rows.append(dict(name=name, ok=False, detail=type(exc).__name__,
                             hint="安装对应模块：python -m pip install -e ./A -e ./B -e ./C"))
    return rows


def file_checks():
    rows = []
    for label, path in (("fixed_handoff", FIXED_HANDOFF), ("default_spec", DEFAULT_SPEC),
                        ("b_recovery", B_RECOVERY), ("env_example", ENV_EXAMPLE)):
        rows.append(dict(name=label, ok=path.is_file(), detail=rel(path),
                         hint="" if path.is_file() else "仓库文件缺失，请重新克隆。"))
    pack = PHASE3 / "b/manifest.json"
    rows.append(dict(name="phase3_pack", ok=pack.is_file(), optional=True, detail=rel(pack),
                     hint="完整离线回放需要组内 phase3_local.zip，解压到 D/runs。"))
    return rows


def grobid_check(url):
    target = url.rstrip("/") + "/api/isalive"
    try:
        with urlopen(target, timeout=2) as response:
            body = response.read().decode("utf-8", "replace").strip()
            ok = response.status == 200
            return dict(name="grobid", ok=ok, optional=True, detail=body or str(response.status),
                        hint="" if ok else "全新 PDF 解析需要 GROBID。")
    except (URLError, TimeoutError, OSError) as exc:
        return dict(name="grobid", ok=False, optional=True, detail=type(exc).__name__,
                    hint="本环境未检测到 GROBID。离线回放已有 B 包时可以继续；全新在线解析需要先启动服务。")


def path_check():
    offenders = []
    markers = ("C:" + "\\Users\\", "C:/Users/", "/Users/", "/" + "home/")
    for path in (REPO / "D").glob("*.py"):
        if path.name == "doctor.py":
            continue
        text = path.read_text(encoding="utf-8")
        if any(marker in text for marker in markers):
            offenders.append(rel(path))
    return dict(name="relative_paths", ok=not offenders,
                detail="no developer absolute path" if not offenders else ",".join(offenders),
                hint="" if not offenders else "删除开发机绝对路径。")


def collect(grobid_url):
    checks = [python_check(), path_check(), grobid_check(grobid_url)]
    checks.extend(package_checks())
    checks.extend(file_checks())
    credentials = [credential_status("DEEPSEEK"), credential_status("EMBEDDING")]
    public_ready = all(row["ok"] for row in checks if not row.get("optional"))
    online_ready = public_ready and all(item["readable"] for item in credentials) and next(c["ok"] for c in checks if c["name"] == "grobid")
    offline_ready = public_ready and (PHASE3 / "b/manifest.json").is_file()
    return dict(repo=rel(REPO), public_flow_needs_school_account=False, checks=checks,
                credentials=credentials, public_ready=public_ready, online_ready=online_ready,
                offline_ready=offline_ready)


def render(report):
    print("REPO", report["repo"])
    print("PUBLIC_FLOW_SCHOOL_ACCOUNT", "not_required")
    for row in report["checks"]:
        flag = "OK" if row["ok"] else ("MISSING" if row.get("optional") else "FAIL")
        print(flag, row["name"], row.get("detail", ""), row.get("hint", ""))
    for row in report["credentials"]:
        flag = "OK" if row["readable"] else "MISSING"
        print(flag, row["name"], row["hint"])
    print("PUBLIC_READY", report["public_ready"])
    print("ONLINE_READY", report["online_ready"])
    print("OFFLINE_READY", report["offline_ready"])


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check dependencies, credentials and local services.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--grobid-url", default=os.getenv("GROBID_URL", "http://localhost:8070"))
    parser.add_argument("--strict-online", action="store_true")
    args = parser.parse_args(argv)
    report = collect(args.grobid_url)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        render(report)
    if not report["public_ready"]:
        return 1
    if args.strict_online and not report["online_ready"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
