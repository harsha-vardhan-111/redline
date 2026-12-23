"""Exercise the vendor CLIs against an isolated loopback Responses/Messages fixture.

Only synthetic data. The server supplies two fixed replies, never a tool call. A second
request containing Redline's reason proves the actual client ran its installed hook.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_data(self, payload, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.send_data(b'{"object":"list","data":[]}')

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        path = self.path.split("?")[0]
        if path.endswith("/count_tokens"):
            return self.send_data(b'{"input_tokens":20}')
        if not path.endswith(("/responses", "/messages")):
            return self.send_data(b"{}")
        if self.headers.get("Content-Encoding") == "zstd":
            import zstandard
            data = zstandard.ZstdDecompressor().decompress(data, max_output_size=20000000)
        payload = json.loads(data)
        # Only the fixture prompt counts. Ignore CLI background classification requests.
        if "redline-fixture-42" in str(payload) or "Redline:" in str(payload):
            self.server.calls.append("Redline:" in str(payload) and "unresolved finding" in str(payload))
        if len(self.server.calls) > 2:
            return self.send_error(400, "Exceeded the one-retry limit")
        if path.endswith("/responses"):
            events = codex_events(len(self.server.calls))
        else:
            events = claude_events(payload["model"])
            if not payload.get("stream"):
                obj = events[0]["message"]
                obj.update(content=[{"type": "text", "text": "Done."}], stop_reason="end_turn")
                return self.send_data(json.dumps(obj).encode())
        stream = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        self.send_data(stream.encode(), "text/event-stream")


def codex_events(index):
    resp = {"id": f"resp_{index}", "object": "response", "status": "in_progress", "output": []}
    item = {"id": f"msg_{index}", "type": "message", "role": "assistant",
            "status": "completed", "content": [{"type": "output_text", "text": "Done.", "annotations": []}]}
    return [{"type": "response.created", "response": resp},
            {"type": "response.output_item.added", "output_index": 0,
             "item": dict(item, content=[], status="in_progress")},
            {"type": "response.output_text.delta", "item_id": item["id"],
             "output_index": 0, "content_index": 0, "delta": "Done."},
            {"type": "response.output_item.done", "output_index": 0, "item": item},
            {"type": "response.completed", "response": dict(resp, status="completed", output=[item])}]


def claude_events(model):
    return [{"type": "message_start", "message": {
                "id": "msg_fixture", "type": "message", "role": "assistant", "model": model,
                "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 20, "output_tokens": 0}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Done."}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
             "usage": {"output_tokens": 2}},
            {"type": "message_stop"}]


def run(client, root, server):
    project = root / "project with spaces"
    project.mkdir()
    home = root / "home"
    home.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), LANG="C.UTF-8", CI="true",
               CODEX_HOME=str(home / ".codex"), CLAUDE_CONFIG_DIR=str(home / ".claude"),
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
    def command(*args):
        subprocess.run(args, cwd=project, env=env, check=True, timeout=30)
    command(client, "--version")
    command("git", "init", "-q")
    page = project / "pricing.md"
    page.write_text("Price $29.")
    command(sys.executable, str(ROOT / "install.py"), "--project", ".", "--hooks",
            "--agent", "codex" if client == "codex" else "claude-code", "--protect", page.name)
    command("git", "add", "pricing.md", "pricing.md.redline.json")
    command("git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test", "commit", "-qm", "baseline")
    url = f"http://127.0.0.1:{server.server_port}"
    prompt = "redline-fixture-42. Reply with Done. Use no tools."
    if client == "codex":
        config = home / ".codex"
        config.mkdir(exist_ok=True)
        (config / "config.toml").write_text(
            'model_provider = "fixture"\nmodel = "gpt-5"\n[model_providers.fixture]\n'
            'name = "fixture"\nwire_api = "responses"\nsupports_websockets = false\n'
            f'base_url = "{url}/v1"\n[projects."{project}"]\ntrust_level = "trusted"\n')
        # One-shot hook trust only in this fresh fixture with our own known installer.
        args = ["codex", "exec", "--ephemeral", "--sandbox", "read-only",
                "--dangerously-bypass-hook-trust", prompt]
    else:
        env.update(ANTHROPIC_BASE_URL=url, ANTHROPIC_API_KEY="test-fixture-only")
        args = ["claude", "-p", "--no-session-persistence", "--strict-mcp-config",
                "--setting-sources", "project,local", "--tools", "", "--", prompt]
    for text, expected in [("Price $39.", [False, True]), ("Price $29.", [False])]:
        server.calls = []
        page.write_text(text)
        proc = subprocess.run(args, cwd=project, env=env, text=True, capture_output=True, timeout=65)
        print(client, "observed continuation flags", server.calls, flush=True)
        if proc.returncode or server.calls != expected:
            raise AssertionError((proc.returncode, proc.stdout[-1000:], proc.stderr[-2500:]))
        assert page.read_text() == text


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            run(sys.argv[1], Path(folder), http)
        finally:
            http.shutdown()
