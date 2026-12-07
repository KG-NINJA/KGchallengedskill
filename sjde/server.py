"""ローカル限定の更新 API。資格情報や設定には HTTP からアクセスできない。"""
import json
import threading
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .__main__ import run
from .engine import read_json, validator, write_json

ORIGIN = "http://127.0.0.1:8766"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "application/javascript"),
         "/style.css": ("style.css", "text/css")}


def serve(config):
    root = Path(__file__).parent
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def deliver(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def json(self, status, result):
            self.deliver(status, json.dumps(result, ensure_ascii=False).encode(), "application/json")

        def do_GET(self):
            if self.headers.get("Host") != "127.0.0.1:8766":
                return self.json(403, {"error": "Use the loopback dashboard URL"})
            if self.path == "/api/status":
                return self.json(200, {"local": True})
            if self.path == "/report.json":
                if not config.output.is_file():
                    return self.json(404, {"error": "No report yet"})
                return self.json(200, read_json(config.output))
            if self.path in FILES:
                file, mime = FILES[self.path]
                return self.deliver(200, (root / file).read_bytes(), mime)
            return self.json(404, {"error": "Not found"})

        def do_POST(self):
            if (self.headers.get("Origin") != ORIGIN or self.headers.get("Host") != "127.0.0.1:8766"
                    or self.headers.get("Content-Type") != "application/json"):
                return self.json(403, {"error": "Same-origin JSON requests only"})
            if self.path not in {"/api/refresh", "/api/evaluate"}:
                return self.json(404, {"error": "Not found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 4096:
                    raise ValueError("Invalid body size")
                url = json.loads(self.rfile.read(length)).get("url") if self.path == "/api/evaluate" else None
                if self.path == "/api/evaluate" and not isinstance(url, str):
                    raise ValueError("URL required")
            except (ValueError, AttributeError):
                return self.json(400, {"error": "Invalid request"})
            if not lock.acquire(blocking=False):
                return self.json(409, {"error": "Discovery already running"})
            try:
                report, jobs = run(Namespace(**{**vars(config), "url": url, "collect_only": False}))
                if url and not jobs:
                    return self.json(404, {"error": "Active listing could not be verified on configured boards",
                                           "source_errors": report["source_errors"]})
                validator("report").validate(report)
                if not url:
                    write_json(config.output, report)
                return self.json(200, report)
            except (OSError, ValueError, TypeError, KeyError, IndexError):
                return self.json(502, {"error": "Discovery failed. Check local model and source configuration"})
            finally:
                lock.release()

    with ThreadingHTTPServer(("127.0.0.1", 8766), Handler) as server:
        print(f"SJDE dashboard running at {ORIGIN}", flush=True)
        server.serve_forever()
