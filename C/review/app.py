"""Local-only human review. No model API, SDK, or credentials are used here."""
import argparse
import hashlib
import json
import os
import secrets
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

LABELS = {"positive", "negative", "neutral", "insufficient"}
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def model_label(row):
    # Support and sentiment are different dimensions. Do not turn an uncertain
    # neutral-looking response into a supported neutral judgment.
    if row["support_status"] != "supported":
        return "insufficient"
    return row["sentiment"] if row["sentiment"] in LABELS | {"mixed"} else "insufficient"


class Dataset:
    def __init__(self, repo, run):
        raw = (run / "evidence_review_final.json").read_bytes()
        self.fingerprint = hashlib.sha256(raw).hexdigest()
        package = (repo / read_json(run / "b_final_verified_path.json")["path"]).resolve()
        if not package.is_relative_to(repo.resolve()):
            raise ValueError("B package escapes repository")
        self.v2 = any("impact" in x for x in json.loads(raw))
        self.package = package
        contexts = {x["context_id"]: x for x in read_rows(package / "raw/contexts.jsonl")}
        docs = {x["document_id"]: x for x in read_rows(package / "raw/documents.jsonl")}
        queue = read_rows(HERE / "citation_attribution_queue.jsonl")
        queue_by_id = {x["context_id"]: x for x in queue}
        repairs=package/"verification/page_links.json"
        if self.v2 and repairs.exists():
            for fix in read_json(repairs):
                if set(fix["old"]) & queue_by_id.keys():
                    queue_by_id.update({cid:{"context_id":cid} for cid in fix["new"]})
        # Representative titles come from the packaged A handoff.
        handoff = read_json(package / "assets/a_handoff.json")
        targets = {x["work_id"]: x["title"] for x in handoff["representatives"]}
        self.items, self.documents = {}, {}
        profiles = {}
        for rep in handoff["representatives"]:
            aid=rep.get("external_ids",{}).get("arxiv","")
            if aid and Path(aid).name==aid and (run/(aid+".json")).is_file():
                profiles[rep["work_id"]]=read_json(run/(aid+".json")).get("items",[])
        for row in json.loads(raw):
            cid = row["context_ids"][0]
            ctx = contexts[cid]
            doc = docs[ctx["document_id"]]
            path = (package / doc["file_path"]).resolve()
            if not path.is_relative_to(package):
                raise ValueError("Unsafe document path")
            self.documents[cid] = (path, doc["media_type"])
            self.items[cid] = {
                "id": cid, "evidence_id": row["evidence_id"], "candidate_id": row["candidate_id"],
                "paper": row["paper"], "target": targets.get(row["target_work_id"], row["target_work_id"]),
                "quote": ctx["quote"], "marker": ctx["callout"]["marker"],
                "bibliography": ctx["bibliography_entry"]["raw_text"], "location": ctx["location"],
                "source_url": doc["source_url"], "is_pdf": doc["media_type"] == "application/pdf",
                "sample": cid in queue_by_id, "model_label": model_label(row),
                "profile": profiles.get(row["target_work_id"],[]),
                "genre":row.get("metadata",{}).get("genre","unknown"),
                "tables":row.get("metadata",{}).get("table_rows",[]),
                "model": {key: row.get(key) for key in (
                    "support_status", "sentiment", "usage_labels", "rationale", "limitations",
                    "source_quotes", "attribution","impact","sufficiency")},
            }
        # Put the fixed blind queue first, then the rest of the current evidence.
        self.order = [cid for cid in queue_by_id if cid in self.items]
        self.order += [cid for cid in self.items if cid not in self.order]


class Store:
    def __init__(self, path, dataset):
        self.path, self.dataset = path, dataset
        self.lock = threading.Lock()
        self.records = {}
        if path.exists():
            for row in read_rows(path):
                self.records[(row["dataset_sha256"], row["reviewer"], row["context_id"])] = row

    def for_reviewer(self, reviewer):
        with self.lock:
            return {cid: dict(row) for (sha, name, cid), row in self.records.items()
                    if sha == self.dataset.fingerprint and name == reviewer}

    def save(self, body):
        cid, label = body.get("id"), body.get("label")
        reviewer, note = body.get("reviewer", ""), body.get("note", "")
        v2=getattr(self.dataset,"v2",False)
        if v2:
            uses,impact=body.get("usage"),body.get("impact")
            if (not isinstance(uses,list) or not uses or not all(isinstance(v,str) for v in uses)
                or set(uses)-{"method_adoption","method_extension","resource_reuse","background","result_comparison","other","unknown"}
                or ("unknown" in uses and len(uses)>1) or impact not in ("confirmed","not_observed","unknown")):
                raise ValueError("请完成用途和正向影响判断")
        if cid not in self.dataset.items or label not in (LABELS | {"mixed"} if v2 else LABELS):
            raise ValueError("Unknown context or label")
        if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 40:
            raise ValueError("Reviewer must contain 1–40 characters")
        if not isinstance(note, str) or len(note) > 6000:
            raise ValueError("Note too long")
        reviewer = reviewer.strip()
        with self.lock:
            key = (self.dataset.fingerprint, reviewer, cid)
            previous = self.records.get(key)
            item = self.dataset.items[cid]
            row = {
                "dataset_sha256": self.dataset.fingerprint, "reviewer": reviewer,
                "context_id": cid, "candidate_id": item["candidate_id"], "evidence_id": item["evidence_id"],
                "human_label": label, "initial_label": previous["initial_label"] if previous else label,
                "initial_blind": previous["initial_blind"] if previous else not bool(body.get("peeked")),
                "model_label": item["model_label"], "note": note,
                "revision": previous["revision"] + 1 if previous else 1,
                "reviewed_at": datetime.now(timezone.utc).isoformat(),
            }
            if v2:
                row.update(schema=2,usage=sorted(set(uses)),impact=impact,
                           initial_usage=previous["initial_usage"] if previous else sorted(set(uses)),
                           initial_impact=previous["initial_impact"] if previous else impact,
                           model_usage=item["model"]["usage_labels"],model_impact=item["model"]["impact"])
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", newline="") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            self.records[key] = row
            return row


def handler(dataset, store, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, data, status=200, mime="application/json; charset=utf-8"):
            raw = json.dumps(data, ensure_ascii=False).encode() if isinstance(data, (dict, list)) else data
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(raw)

        def local_host(self):
            return self.headers.get("Host") in {
                f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

        def do_GET(self):
            if not self.local_host():
                return self.reply({"error": "Local access only"}, 403)
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if url.path == "/":
                return self.reply((HERE / ("v2.html" if dataset.v2 else "index.html")).read_bytes(), mime="text/html; charset=utf-8")
            if url.path == "/api/data":
                return self.reply({"queues":getattr(dataset,"queues",{}),"items": [dataset.items[cid] for cid in dataset.order],
                                   "fingerprint": dataset.fingerprint, "token": token,
                                   "save_path": str(store.path)})
            if url.path == "/api/annotations":
                return self.reply(store.for_reviewer(query.get("reviewer", ["我"])[0]))
            if url.path == "/api/page":
                cid=query.get("id",[""])[0]
                if cid not in dataset.documents or dataset.documents[cid][1]!="application/pdf":
                    return self.reply({"error":"No PDF"},404)
                import pymupdf
                try:
                    with pymupdf.open(dataset.documents[cid][0]) as pdf:
                        number=int(query.get("page",["1"])[0])
                        if not 1<=number<=len(pdf):
                            raise ValueError
                        page=pdf[number-1]
                        marker=dataset.items[cid]["marker"]
                        if marker and not marker.isdigit():
                            for rect in page.search_for(marker)[:10]:
                                page.add_highlight_annot(rect)
                        scale=min(2,1800/max(page.rect.width,page.rect.height))
                        return self.reply(page.get_pixmap(matrix=pymupdf.Matrix(scale,scale)).tobytes("png"),mime="image/png")
                except (ValueError,RuntimeError):
                    return self.reply({"error":"无法读取此页"},404)
            if url.path == "/api/document":
                cid = query.get("id", [""])[0]
                if cid not in dataset.documents:
                    return self.reply({"error": "Unknown document"}, 404)
                path, mime = dataset.documents[cid]
                return self.reply(path.read_bytes(), mime="application/pdf" if mime == "application/pdf" else "text/plain; charset=utf-8")
            return self.reply({"error": "Not found"}, 404)

        def do_POST(self):
            if not self.local_host() or not secrets.compare_digest(self.headers.get("X-Review-Token", ""), token):
                return self.reply({"error": "Invalid local session"}, 403)
            route = urlsplit(self.path).path
            if route not in {"/api/annotations", "/api/export"}:
                return self.reply({"error": "Not found"}, 404)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 20000:
                    raise ValueError("Invalid request size")
                body = json.loads(self.rfile.read(length))
                if route == "/api/export":
                    reviewer = body.get("reviewer", "我")
                    records = list(store.for_reviewer(reviewer).values())
                    path = store.path.parent / (("export-v2-" if dataset.v2 else "export-") + hashlib.sha256(reviewer.encode()).hexdigest()[:10] + ".json")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
                    return self.reply({"path": str(path), "count": len(records)})
                self.reply(store.save(body))
            except (ValueError, TypeError, AttributeError) as error:
                self.reply({"error": str(error)}, 400)
            except OSError:
                self.reply({"error": "保存失败，请检查本地输出目录权限。"}, 500)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=REPO / "C/runs/bc_attribution_full_20261211")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    dataset = Dataset(REPO, args.run)
    if args.out is None:
        args.out=REPO/"C/runs/manual_review"/("annotations-v2.jsonl" if dataset.v2 else "annotations.jsonl")
    store = Store(args.out, dataset)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(dataset, store, secrets.token_urlsafe(32)))
    print(f"Review ready: http://127.0.0.1:{server.server_port} ({len(dataset.items)} contexts)", flush=True)
    print(f"Annotations: {args.out}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
