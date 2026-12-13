"""Installer tests: run install.py against a temporary home folder."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import install  # noqa: E402


class Install(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self._old = os.environ.get("HOME"), os.environ.get("USERPROFILE")
        os.environ["HOME"] = os.environ["USERPROFILE"] = self.home

    def tearDown(self):
        for k, v in zip(("HOME", "USERPROFILE"), self._old):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.home, ignore_errors=True)

    def run_install(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = install.main(list(args))
        return code, out.getvalue()

    def skill(self, *parts):
        return os.path.join(self.home, *parts, "redline", "SKILL.md")

    def test_no_agents_found_installs_shared_folders(self):
        code, _ = self.run_install()
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(self.skill(".claude", "skills")))
        self.assertTrue(os.path.isfile(self.skill(".agents", "skills")))

    def test_detects_agents(self):
        os.makedirs(os.path.join(self.home, ".cursor"))
        os.makedirs(os.path.join(self.home, ".config", "goose"))
        self.run_install()
        self.assertTrue(os.path.isfile(self.skill(".cursor", "skills")))
        self.assertTrue(os.path.isfile(self.skill(".config", "goose", "skills")))
        self.assertTrue(os.path.isfile(self.skill(".agents", "skills")))
        self.assertFalse(os.path.exists(self.skill(".roo", "skills")))

    def test_scripts_and_references_copied(self):
        self.run_install("--agent", "copilot")
        base = os.path.join(self.home, ".copilot", "skills", "redline")
        self.assertTrue(os.path.isfile(os.path.join(base, "scripts", "redline.py")))
        self.assertTrue(os.path.isfile(os.path.join(base, "references", "lock-format.md")))
        self.assertFalse(any("__pycache__" in r for r, _, _ in os.walk(base)))

    def test_all_and_uninstall(self):
        self.run_install("--all")
        for ag, (folder, _, _) in install.AGENTS.items():
            self.assertTrue(os.path.isfile(os.path.join(install.expand(folder), "redline", "SKILL.md")), ag)
        self.run_install("--uninstall")
        for folder, _, _ in install.AGENTS.values():
            self.assertFalse(os.path.exists(os.path.join(install.expand(folder), "redline")))

    def test_reinstall_replaces_old_copy(self):
        self.run_install("--agent", "roo")
        stale = os.path.join(self.home, ".roo", "skills", "redline", "stale.txt")
        open(stale, "w").close()
        self.run_install("--agent", "roo")
        self.assertFalse(os.path.exists(stale))

    def test_dry_run_changes_nothing(self):
        code, out = self.run_install("--all", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would install", out)
        self.assertEqual(os.listdir(self.home), [])

    def test_project_mode(self):
        repo = os.path.join(self.home, "repo")
        os.makedirs(repo)
        self.run_install("--project", repo)
        for d in install.PROJECT_DIRS:
            self.assertTrue(os.path.isfile(os.path.join(repo, d, "redline", "SKILL.md")), d)

    def test_uninstall_leaves_other_folders_alone(self):
        other = os.path.join(self.home, ".claude", "skills", "redline")
        os.makedirs(other)
        open(os.path.join(other, "notes.txt"), "w").close()
        self.run_install("--uninstall")
        self.assertTrue(os.path.isfile(os.path.join(other, "notes.txt")))

    def test_list(self):
        code, out = self.run_install("--list")
        self.assertEqual(code, 0)
        for ag in install.AGENTS:
            self.assertIn(ag, out)


if __name__ == "__main__":
    unittest.main()
