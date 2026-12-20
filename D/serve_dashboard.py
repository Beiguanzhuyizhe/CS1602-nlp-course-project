"""Serve the offline dashboard, mapped run files, and a local investigation job."""
import argparse
import json
import os
import subprocess
import sys
import threading
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from dashboard_map import map_run
from paths import REPO, rel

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
    if (out / "selection.json").is_file():
        stages[0]["status"] = "done"
        stages[1]["status"] = "done"
        current = "代表作筛选"
        percent = 25
        spec = json.loads((out / "selection.json").read_text(encoding="utf-8")).get("spec") or {}
        paper = spec.get("scholar_name") or ""
    if (out / "b_final_verified_path.json").is_file() or (out / "page_verified").exists():
        stages[2]["status"] = "done"
        stages[3]["status"] = "done"
        current = "引用定位"
        percent = 50
    cases = list((out / "cases").glob("*.json")) if (out / "cases").is_dir() else []
    if cases:
        stages[4]["status"] = "running"
        current = "语境判断"
        percent = min(85, 50 + len(cases))
        paper = cases[-1].stem
    if (out / "people.json").is_file():
        stages[4]["status"] = "done"
        stages[5]["status"] = "done"
        current = "身份核验"
        percent = 90
    if (out / "summary.json").is_file() and (out / "claims.json").is_file():
        for row in stages:
            row["status"] = "done"
        current = "报告导出"
        percent = 100
        paper = "已完成"
    missing = out / "missing.json"
    if missing.is_file():
        rows = json.loads(missing.read_text(encoding="utf-8"))
        if isinstance(rows, list):
            failures = [{"paper": str(item.get("paper") or item.get("id") or item),
                         "reason": str(item.get("reason") or item.get("status") or "全文获取失败"),
                         "retryable": True} for item in rows[:20]]
        elif isinstance(rows, dict):
            failures = [{"paper": key, "reason": str(value), "retryable": True} for key, value in list(rows.items())[:20]]
    return dict(stage=current, percent=percent, current_paper=paper or current, stages=stages, failures=failures)


def run_job(command, out, scholar, institution):
    update_job(status="running", stage="启动调查", percent=3, current_paper=scholar,
               scholar=scholar, institution=institution, out=rel(out), error="", failures=[],
               stages=infer_progress(out)["stages"])
    log_path = Path(out).parent / (Path(out).name + ".log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(command, cwd=REPO, stdout=log, stderr=subprocess.STDOUT, text=True)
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
        if code == 0 and (Path(out) / "claims.json").is_file():
            Handler.run_dir = Path(out).resolve()
            update_job(status="done", percent=100, stage="报告导出", current_paper="已完成", error="",
                       stages=progress["stages"], failures=progress["failures"])
            return
        text = log_path.read_text(encoding="utf-8", errors="replace")
        marker = text.rfind("ERROR stage=")
        detail = text[marker:] if marker >= 0 else text[-800:]
        update_job(status="failed", stage="调查失败", percent=progress["percent"],
                   current_paper=progress["current_paper"], error=detail or ("exit " + str(code)),
                   stages=progress["stages"],
                   failures=progress["failures"] or [{"paper": scholar, "reason": detail or "调查失败", "retryable": True}])
    except Exception as exc:
        update_job(status="failed", stage="调查失败", error=str(exc),
                   failures=[{"paper": scholar, "reason": str(exc), "retryable": True}])


class Handler(SimpleHTTPRequestHandler):
    run_dir = None
    last_request = None

    def translate_path(self, path):
        parsed = urlparse(path)
        rel_path = unquote(parsed.path.lstrip("/")) or "index.html"
        if rel_path.startswith("run/") and self.run_dir:
            target = (self.run_dir / rel_path[4:]).resolve()
            if str(target).startswith(str(self.run_dir.resolve())) and target.is_file():
                return str(target)
        target = (DASH / rel_path).resolve()
        if str(target).startswith(str(DASH.resolve())):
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
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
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
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/investigate", "/api/retry"):
            self._send(404, {"error": "unknown api"})
            return
        payload = self._read_json() if parsed.path == "/api/investigate" else (Handler.last_request or {})
        if parsed.path == "/api/investigate":
            Handler.last_request = payload
        scholar = str(payload.get("scholar") or "").strip()
        institution = str(payload.get("institution") or "").strip()
        homepage = str(payload.get("homepage") or "").strip()
        if not scholar or not institution:
            self._send(400, {"error": "需要学者姓名和机构"})
            return
        current = job_snapshot()
        if current["status"] == "running":
            self._send(409, {"error": "已有调查在运行", "job": current})
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        out = REPO / "D/runs" / ("dashboard_" + stamp)
        package = REPO / "D/runs" / ("dashboard_b_" + stamp)
        command = [PYTHON, "-B", str(ROOT / "oneclick.py"), "name",
                   "--scholar", scholar, "--institution", institution,
                   "--package", str(package), "--out", str(out)]
        if homepage:
            command.extend(["--homepage", homepage])
        if payload.get("english_name"):
            command.extend(["--english-name", str(payload["english_name"])])
        thread = threading.Thread(target=run_job, args=(command, out, scholar, institution), daemon=True)
        update_job(status="running", stage="排队", percent=1, scholar=scholar, institution=institution,
                   out=rel(out), error="", current_paper=scholar)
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
