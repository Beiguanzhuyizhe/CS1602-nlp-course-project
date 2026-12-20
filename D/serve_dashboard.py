"""Serve the offline dashboard and optional local run files. No CDN."""
import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent
DASH = ROOT / "dashboard"


class Handler(SimpleHTTPRequestHandler):
    run_dir = None

    def translate_path(self, path):
        parsed = urlparse(path)
        rel = unquote(parsed.path.lstrip("/")) or "index.html"
        if rel.startswith("run/") and self.run_dir:
            target = (self.run_dir / rel[4:]).resolve()
            if str(target).startswith(str(self.run_dir.resolve())) and target.is_file():
                return str(target)
        target = (DASH / rel).resolve()
        if str(target).startswith(str(DASH.resolve())):
            return str(target)
        return str(DASH / "index.html")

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
