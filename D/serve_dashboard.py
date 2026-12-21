"""Serve the offline dashboard, mapped run files, and a local investigation job."""
import argparse
import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from uuid import uuid4
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from dashboard_map import map_run
from paths import REPO, rel
from onboarding import CONNECTIONS
from scholar_spec import find_spec

ROOT = Path(__file__).resolve().parent
DASH = ROOT / "dashboard"
PYTHON = sys.executable
JOB_LOCK = threading.Lock()
JOB = {
    "status": "idle",
    "stage": "尚未开始",
    "percent": 0,
    "current_paper": "",
    "scholar": "",
    "institution": "",
    "out": "",
    "error": "",
    "failures": [],
    "stages": [],
}


def job_snapshot():
    with JOB_LOCK:
        return dict(JOB)


def update_job(**fields):
    with JOB_LOCK:
        JOB.update(fields)


def infer_progress(out):
    out = Path(out)
    stages = [
        {"id": "identity", "label": "学者确认", "status": "pending"},
        {"id": "select", "label": "代表作筛选", "status": "pending"},
        {"id": "fulltext", "label": "全文获取", "status": "pending"},
        {"id": "locate", "label": "引用定位", "status": "pending"},
        {"id": "judge", "label": "语境判断", "status": "pending"},
        {"id": "people", "label": "身份核验", "status": "pending"},
        {"id": "report", "label": "报告导出", "status": "pending"},
    ]
    current = "学者确认"
    paper = ""
    percent = 5
    failures = []
    stages[0]["status"] = "running"
    if (out / "discovery" / "raw" / "handoff.json").is_file():
        stages[0]["status"] = "done"
        stages[1]["status"] = "running"
        current = "代表作筛选"
        percent = 15
    if (out / "enriched" / "handoff.json").is_file():
        stages[1]["status"] = "done"
        stages[2]["status"] = "running"
        current = "全文获取"
        percent = 25
    if (out / "selection.json").is_file():
        stages[0]["status"] = "done"
        stages[1]["status"] = "done"
        stages[2]["status"] = "running"
        current = "全文获取"
        percent = 36
        spec = json.loads((out / "selection.json").read_text(encoding="utf-8")).get("spec") or {}
        paper = spec.get("scholar_name") or ""
    if (out / "recovery").is_dir():
        completed = len(list((out / "recovery").glob("*.json")))
        stages[2]["status"] = "running"
        current = "全文补查"
        paper = f"已核查 {completed} 条待补记录"
        percent = min(48, 36+completed)
    if (out / "page_verified").exists():
        stages[2]["status"] = "done"
        stages[3]["status"] = "running"
        current = "引用定位"
        percent = 49
    if (out / "b_final_verified_path.json").is_file():
        stages[2]["status"] = "done"
        stages[3]["status"] = "done"
        stages[4]["status"] = "running"
        current = "语境判断"
        percent = 50
        paper = "正在提取章节和引用线索"
    cases = list((out / "cases").glob("*.json")) if (out / "cases").is_dir() else []
    if cases:
        stages[4]["status"] = "running"
        current = "语境判断"
        active = out / "resume_active.json"
        total = len(json.loads(active.read_bytes())) if active.is_file() else 0
        percent = min(85, 50 + (35*len(cases)//total if total else len(cases)))
        paper = f"已处理 {len(cases)} / {total} 处引用" if total else f"已处理 {len(cases)} 处引用"
    if (out / "evidence_review_final.json").is_file():
        stages[4]["status"] = "done"
        stages[5]["status"] = "running"
        current = "身份核验"
        paper = "核对署名和获评时间"
        percent = 88
    if (out / "people.json").is_file():
        stages[4]["status"] = "done"
        stages[5]["status"] = "done"
        stages[6]["status"] = "running"
        current = "报告导出"
        paper = "核对引文与原文位置"
        percent = 94
    if all((out / name).is_file() for name in ("summary.json", "claims.json", "report.html")):
        for row in stages:
            row["status"] = "done"
        current = "报告导出"
        percent = 100
        paper = "已完成"
    missing = out / "missing.json"
    if missing.is_file():
        rows = json.loads(missing.read_text(encoding="utf-8"))
        if isinstance(rows, list):
            failures = [{"paper": str(item.get("paper") or "引用论文"),
                         "reason": "尚未取得全文。",
                         "retryable": True} for item in rows[:20]]
        elif isinstance(rows, dict):
            failures = [{"paper": "引用论文", "reason": f"尚未取得 {len(rows)} 篇全文。", "retryable": True}] if rows else []
    return dict(stage=current, percent=percent, current_paper=paper or current, stages=stages, failures=failures)


def run_job(command, out, scholar, institution, env=None):
    update_job(status="running", stage="启动调查", percent=3, current_paper=scholar,
               scholar=scholar, institution=institution, out=rel(out), error="", failures=[],
               stages=infer_progress(out)["stages"])
    log_path = Path(out).parent / (Path(out).name + ".log")
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=REPO, stdout=log, stderr=subprocess.STDOUT, text=True, env=env)
            while process.poll() is None:
                progress = infer_progress(out)
                update_job(status="running", stage=progress["stage"], percent=progress["percent"],
                           current_paper=progress["current_paper"], stages=progress["stages"],
                           failures=progress["failures"])
                try:
                    process.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    continue
            code = process.returncode
        progress = infer_progress(out)
        if code == 0 and (Path(out) / "claims.json").is_file() and not (Path(out) / "incomplete_cases.json").is_file():
            Handler.run_dir = Path(out).resolve()
            update_job(status="done", percent=100, stage="报告导出", current_paper="已完成", error="",
                       stages=progress["stages"], failures=progress["failures"])
            return
        raw = log_path.read_text(encoding="utf-8", errors="replace")
        stages = re.findall(r"^ERROR stage=([a-z-]+)$", raw, re.M)
        stage = stages[-1] if stages else ""
        message = {
            "credentials": "模型连接需要重新验证。请打开连接设置。",
            "grobid": "全文解析服务未连接。请启动 GROBID 后重试。",
            "offline-pack": "缺少调查所需的离线材料。",
            "resume": "上次调查无法继续，请重新开始。",
        }.get(stage, "调查中断，请重试。若问题持续，请联系项目维护者。")
        if (Path(out) / "incomplete_cases.json").is_file():
            message = "部分模型或检索请求未完成。检查服务连接后重试，已完成的判断将保留。"
        update_job(status="failed", stage="调查中断", percent=progress["percent"],
                   current_paper=progress["current_paper"], error=message, stages=progress["stages"],
                   failures=[{"paper": scholar, "reason": message, "retryable": True}, *progress["failures"]])
    except Exception:
        update_job(status="failed", stage="调查中断", error="调查服务暂不可用，请稍后重试。",
                   failures=[{"paper": scholar, "reason": "调查服务暂不可用，请稍后重试。", "retryable": True}])


class Handler(SimpleHTTPRequestHandler):
    run_dir = None
    last_request = None
    last_out = None
    last_package = None

    def translate_path(self, path):
        parsed = urlparse(path)
        rel_path = unquote(parsed.path.lstrip("/")) or "index.html"
        if rel_path.startswith("run/") and self.run_dir:
            target = (self.run_dir / rel_path[4:]).resolve()
            if target.is_relative_to(self.run_dir.resolve()) and target.is_file():
                return str(target)
        target = (DASH / rel_path).resolve()
        if target.is_relative_to(DASH.resolve()):
            return str(target)
        return str(DASH / "index.html")

    def _send(self, code, payload, content_type="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 8192:
            raise ValueError("request too large")
        if length <= 0:
            return {}
        result = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(result, dict):
            raise ValueError("expected object")
        return result

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/readiness":
            self._send(200, CONNECTIONS.readiness())
            return
        if parsed.path == "/api/status":
            snapshot = job_snapshot()
            if snapshot["status"] == "running" and snapshot.get("out"):
                snapshot.update(infer_progress(REPO / snapshot["out"]))
            self._send(200, snapshot)
            return
        if parsed.path == "/run/dashboard.json":
            if not self.run_dir or not (self.run_dir / "claims.json").is_file():
                self._send(404, {"error": "no run"})
                return
            self._send(200, map_run(self.run_dir))
            return
        return SimpleHTTPRequestHandler.do_GET(self)

    def do_POST(self):
        # A browser page on a different origin must not alter local credentials or start jobs.
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + self.headers.get("Host", ""):
            self._send(403, {"error": "请从本机调查页面操作。"})
            return
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/investigate", "/api/retry", "/api/connection", "/api/disconnect"):
            self._send(404, {"error": "unknown api"})
            return
        try:
            payload = (Handler.last_request or {}) if parsed.path == "/api/retry" else self._read_json()
        except (ValueError, UnicodeError):
            self._send(400, {"error": "请求内容无效，请刷新页面后重试。"})
            return
        if job_snapshot()["status"] == "running":
            self._send(409, {"error": "已有调查在运行", "job": job_snapshot()})
            return
        if parsed.path == "/api/disconnect":
            CONNECTIONS.reset()
            self._send(200, {"credentials": CONNECTIONS.snapshot()})
            return
        if parsed.path == "/api/connection":
            try:
                result = CONNECTIONS.verify(payload.get("provider"), payload.get("key", ""))
            except ValueError:
                self._send(400, {"error": "请选择有效的模型提供方。"})
                return
            self._send(200 if result["status"] == "verified" else 422, result)
            return
        scholar = str(payload.get("scholar") or "").strip()
        institution = str(payload.get("institution") or "").strip()
        homepage = str(payload.get("homepage") or "").strip()
        if not scholar or not institution:
            self._send(400, {"error": "需要学者姓名和机构"})
            return
        if not find_spec(scholar, institution) and not homepage:
            self._send(400, {"error": "首次调查该学者，请填写公开个人主页。"})
            return
        if homepage and urlparse(homepage).scheme not in ("http", "https"):
            self._send(400, {"error": "个人主页应为 http 或 https 网址。"})
            return
        readiness = CONNECTIONS.readiness()
        if not readiness["ready"]:
            self._send(428, {"error": "请先完成模型连接与运行环境检查。", "action": "configure", "readiness": readiness})
            return
        try:
            env = CONNECTIONS.environment()
        except ValueError:
            self._send(428, {"error": "连接验证已过期，请重新验证。", "action": "configure"})
            return
        current = job_snapshot()
        if current["status"] == "running":
            self._send(409, {"error": "已有调查在运行", "job": current})
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:6]
        out = REPO / "D/runs" / ("dashboard_" + stamp)
        package = REPO / "D/runs" / ("dashboard_b_" + stamp)
        command = [PYTHON, "-B", str(ROOT / "oneclick.py"), "name",
                   "--scholar", scholar, "--institution", institution,
                   "--package", str(package), "--out", str(out)]
        if payload.get("fresh_discovery") is True:
            command.append("--fresh-discovery")
        if homepage:
            command.extend(["--homepage", homepage])
        if payload.get("english_name"):
            command.extend(["--english-name", str(payload["english_name"])])
        if parsed.path == "/api/retry" and Handler.last_out and (Handler.last_out / "settings.json").is_file():
            out, package = Handler.last_out, Handler.last_package
            command = [PYTHON, "-B", str(ROOT / "oneclick.py"), "resume", "--package", str(package),
                       "--out", str(out), "--cache", str(out / "cache"), "--mode", "online", "--repair-pages"]
        # A failed setup can leave partial files before settings exist. Keep that attempt
        # for diagnosis and let the normal name entry create a fresh output directory.
        thread = threading.Thread(target=run_job, args=(command, out, scholar, institution, env), daemon=True)
        with JOB_LOCK:
            if JOB["status"] == "running":
                self._send(409, {"error": "已有调查在运行"})
                return
            # Retain only non-secret fields for retries.
            Handler.last_request = dict(scholar=scholar, institution=institution, homepage=homepage,
                                        fresh_discovery=payload.get("fresh_discovery") is True,
                                        english_name=str(payload.get("english_name") or ""))
            Handler.last_out, Handler.last_package = out, package
            JOB.update(status="running", stage="排队", percent=1, scholar=scholar, institution=institution,
                       out=rel(out), error="", current_paper=scholar, failures=[])
        thread.start()
        self._send(202, job_snapshot())

    def log_message(self, format, *args):
        return


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--run", type=Path, help="Optional local investigation directory with claims.json")
    args = parser.parse_args()
    Handler.run_dir = args.run.resolve() if args.run else None
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print("Dashboard http://127.0.0.1:%s/" % args.port, flush=True)
    if Handler.run_dir:
        print("Run data", Handler.run_dir, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
