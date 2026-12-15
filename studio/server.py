"""Local review UI. Run python3 studio/server.py from a source checkout."""
import argparse
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "skills/redline/scripts"))
import redline as engine


def review(data):
    if not isinstance(data, dict):
        raise ValueError("Expected two documents")
    old, new = data.get("old"), data.get("new")
    for doc in (old, new):
        if not isinstance(doc, str) or not doc.strip() or len(doc) > 50000:
            raise ValueError("Each document needs 1 to 50,000 characters.")
    if sum(len(engine.find_kind(k, old)) for k in ("money", "duration", "percent", "date")) > 100:
        raise ValueError("Use the CLI for more than 100 values.")
    lock = engine.auto_lock(engine.split_concerns(old)[0])
    report = engine.compare(old, new)
    return {"lock": lock, "report": engine.json_report(report), "code": engine.decision(report),
            "edits": engine.replacements(report, new), "html": engine.html_report(report)}


class Handler(BaseHTTPRequestHandler):
    def send(self, payload, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                 "/style.css": ("style.css", "text/css")}
        if self.path not in files or self.headers.get("Host") != self.server.address:
            return self.send_error(404)
        name, mime = files[self.path]
        self.send((HERE / name).read_bytes(), mime)

    def do_POST(self):
        if (self.path != "/review" or self.headers.get("Host") != self.server.address
                or self.headers.get("Origin") != "http://" + self.server.address
                or self.headers.get_content_type() != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 500000:
                raise ValueError("Request too large")
            result = review(json.loads(self.rfile.read(size)))
            self.send(json.dumps(result, default=str).encode(), "application/json")
        except (ValueError, engine.RedlineError, RecursionError) as e:
            self.send(json.dumps({"error": str(e)}).encode(), "application/json", 400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with HTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.address = f"127.0.0.1:{server.server_port}"
        url = "http://" + server.address
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        server.serve_forever()
