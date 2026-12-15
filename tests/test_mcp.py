"""Exercise the actual stdio transport, including initialization and invalid inputs."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

SERVER = Path(__file__).resolve().parents[1] / "skills/redline/scripts/mcp_server.py"


def rpc(i, method, **params):
    msg = {"jsonrpc": "2.0", "method": method, "params": params}
    if i is not None:
        msg["id"] = i
    return json.dumps(msg)


def requests(lines, *args):
    start = [rpc(0, "initialize", protocolVersion="2025-11-25", capabilities={},
                 clientInfo={"name": "test", "version": "1"}), rpc(None, "notifications/initialized")]
    run = subprocess.run([sys.executable, "-I", str(SERVER), *args],
                         input="\n".join(start + lines) + "\n", capture_output=True, check=True,
                         text=True, timeout=20)
    return [json.loads(line) for line in run.stdout.splitlines()]


def payload(reply):
    return json.loads(reply["result"]["content"][0]["text"])


class McpTests(unittest.TestCase):
    def test_tools(self):
        original = "Refund within 14 days. Payment within 30 days."
        changed = "Refund within 30 days. Payment within 14 days."
        hello, tools, proposed, report = requests([
            rpc(1, "tools/list"),
            rpc(2, "tools/call", name="redline_lock", arguments={"approved": original}),
            rpc(3, "tools/call", name="redline_compare", arguments={"approved": original, "draft": changed})])
        self.assertEqual(hello["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(len(tools["result"]["tools"]), 3)
        self.assertEqual(payload(report)["code"], 1)
        self.assertEqual(len(payload(report)["findings"]), 2)
        args = {"lock": payload(proposed)["lock"], "draft": original}
        result = requests([rpc(4, "tools/call", name="redline_check", arguments=args)])[-1]
        self.assertEqual(payload(result)["code"], 0)

    def test_recovery(self):
        _, bad, unknown, extra, invalid, pong = requests([
            "invalid", rpc(1, "tools/call", name="redline_workspace"),
            rpc(2, "tools/call", name="redline_lock", arguments={"approved": "a", "file": "other"}),
            rpc(3, "tools/call", name="redline_check", arguments={"lock": {}, "draft": "a"}),
            rpc(4, "ping")])
        self.assertEqual(bad["error"]["code"], -32700)
        self.assertEqual(unknown["error"]["code"], -32602)
        self.assertTrue(extra["result"]["isError"])
        self.assertTrue(invalid["result"]["isError"])
        self.assertEqual(pong["result"], {})

    def test_workspace(self):
        _, listing, report = requests([
            rpc(1, "tools/list"), rpc(2, "tools/call", name="redline_workspace")],
            "--workspace", str(SERVER.parents[3]))
        self.assertEqual(len(listing["result"]["tools"]), 4)
        self.assertIn("checked", payload(report))
