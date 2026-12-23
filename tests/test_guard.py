"""Exercise real Git indexes, project settings and hook stdin/stdout in temporary repos."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
GUARD = SOURCE / "skills/redline/scripts/guard.py"
INSTALLER = SOURCE / "install.py"


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="redline project ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Redline Test")
        self.git("config", "user.email", "redline@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.doc = self.root / "pricing page.md"
        self.lock = self.root / "pricing page.md.redline.json"
        self.config = self.root / ".codex/hooks.json"
        self.claude = self.root / ".claude/settings.local.json"
        self.doc.write_text("Pro plan $29.\nRefund within 30 days.")
        self.lock.write_text(json.dumps({"terms": [
            {"name": "Pro", "kind": "money", "value": "$29", "anchor": "Pro"},
            {"name": "Refund", "kind": "duration", "value": "30 days"}]}))

    def command(self, *args, code=0, stdin="", cwd=None):
        result = subprocess.run(args, cwd=cwd or self.root, input=stdin, capture_output=True,
                                text=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, code, (result.stdout, result.stderr))
        return result.stdout

    def git(self, *args):
        return self.command("git", *args)

    def commit(self):
        self.git("add", self.doc.name, self.lock.name)
        self.git("-c", "commit.gpgSign=false", "commit", "--no-verify", "-qm", "approve")

    def guard(self, *args, **kw):
        return self.command(sys.executable, "-I", str(GUARD), *args, **kw)

    def stop(self, retry=False):
        return json.loads(self.guard("stop", stdin=json.dumps({
            "hook_event_name": "Stop", "stop_hook_active": retry,
            "session_id": "fixture", "cwd": str(self.root)})))

    def install(self, *args, code=0):
        return self.command(sys.executable, str(INSTALLER), "--hooks", "--project", ".", *args, code=code)

    def test_real_stop_cycle(self):
        self.commit()
        self.assertEqual(self.stop(), {})
        self.doc.write_text("Pro plan $39.\nRefund within 14 days. SECRET")
        first = self.stop()
        self.assertEqual(first["decision"], "block")
        self.assertIn("2 unresolved", first["reason"])
        self.assertNotIn("SECRET", first["reason"])
        self.assertNotIn("$39", first["reason"])
        self.assertIn("systemMessage", self.stop(True))
        self.assertNotIn("decision", self.stop(True))
        self.doc.write_text("Pro plan $29.\nRefund within 30 days. All set.")
        self.assertEqual(self.stop(True), {})
        self.assertEqual(json.loads(self.guard("check", "--json"))["checked"], 1)

    def test_staged_snapshot(self):
        self.git("add", ".")
        self.guard("staged")
        self.commit()
        clean = self.doc.read_text()
        self.doc.write_text("Pro plan $99. Refund within 30 days.")
        self.git("add", ".")
        self.doc.write_text(clean)
        self.guard("check")
        self.guard("staged", code=1)
        self.git("add", ".")
        self.doc.write_text("Pro plan $90.")
        self.guard("staged")
        self.guard("check", code=1)

    def test_changed_lock_cannot_approve_itself(self):
        self.commit()
        self.doc.write_text(self.doc.read_text().replace("29", "99"))
        self.lock.write_text(self.lock.read_text().replace("29", "99"))
        self.git("add", ".")
        report = json.loads(self.guard("check", "--json", code=1))
        self.assertEqual([i["status"] for i in report["issues"]], ["lock-review", "changed"])
        self.assertIn("systemMessage", self.stop())
        self.git("rm", "-f", self.lock.name)
        self.assertIn("lock-review", self.guard("staged", code=1))

    def test_untracked_and_missing(self):
        self.assertIn("lock-review", self.guard("check", code=3))
        self.commit()
        self.doc.unlink()
        self.assertIn("input-error", self.guard("check", code=2))
        self.assertIn("systemMessage", self.stop())

    def test_review_only(self):
        self.commit()
        self.doc.write_text(self.doc.read_text() + " Shipping $10.")
        self.guard("check", code=3)
        self.assertIn("systemMessage", self.stop())

    def test_config_roundtrip(self):
        self.commit()
        self.install("--dry-run")
        self.assertFalse(self.config.exists())
        self.config.parent.mkdir()
        existing = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo first"}]}]}}
        self.config.write_text(json.dumps(existing))
        self.install()
        self.install()
        self.assertEqual(len(json.loads(self.config.read_text())["hooks"]["Stop"]), 2)
        hooks = json.loads(self.claude.read_text())["hooks"]["Stop"]
        self.assertEqual(len(hooks), 1)
        self.doc.write_text("Pro $39.")
        if os.name != "nt":
            response = self.command("sh", "-c", hooks[0]["hooks"][0]["command"], cwd=self.config.parent,
                                    stdin='{"hook_event_name":"Stop","stop_hook_active":false}')
            self.assertEqual(json.loads(response)["decision"], "block")
        self.install("--uninstall")
        self.assertEqual(json.loads(self.config.read_text()), existing)
        self.assertEqual(json.loads(self.claude.read_text()), {})

    def test_one_command_setup(self):
        self.lock.unlink()
        self.install("--protect", self.doc.name, "--dry-run")
        self.assertFalse(self.lock.exists())
        self.install("--protect", self.doc.name)
        self.assertEqual(len(json.loads(self.lock.read_text())["terms"]), 2)
        self.commit()
        self.doc.write_text("Pro plan $99. Refund within 30 days.")
        self.install("--protect", self.doc.name)
        self.assertIn("$29", self.lock.read_text())
        self.assertEqual(self.stop()["decision"], "block")
        self.install("--protect", "../outside.md", code=2)

    def test_invalid_config(self):
        self.claude.parent.mkdir()
        self.claude.write_text("bad json")
        self.install(code=2)
        self.assertFalse(self.config.exists())
        self.assertEqual(self.claude.read_text(), "bad json")
        self.install("--agent", "codex")
        self.assertTrue(self.config.exists())
        self.assertIn("systemMessage", json.loads(self.guard("stop", stdin="invalid")))

    @unittest.skipIf(os.name == "nt", "symlink privileges vary on Windows")
    def test_reject_link(self):
        self.commit()
        self.doc.unlink()
        self.doc.symlink_to(self.lock)
        self.assertIn("input-error", self.guard("check", code=2))
