"""Regression cases from the independent release checks."""
import contextlib
import io
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/redline/scripts"))
import redline as r


class Release(unittest.TestCase):
    def test_overlapping_and_adjacent_matches(self):
        occupied = r._Coverage("€12345")
        occupied.mark(1, 3)
        occupied.mark(2, 5)
        self.assertFalse(occupied.overlaps(0, 1))
        self.assertFalse(occupied.overlaps(5, 6))
        self.assertTrue(occupied.overlaps(0, 2))
        self.assertTrue(occupied.overlaps(4, 6))
        self.assertEqual([h["text"] for h in r.find_money("$10 USD, $20.")], ["$10", "$20"])
        dates = r.find_dates("January 1st, 2027 and February 2", 2026)
        self.assertEqual([h["text"] for h in dates], ["January 1st, 2027", "February 2"])
        durations = r.find_durations("Net 30 days. 14 days.")
        self.assertEqual([h["text"] for h in durations], ["Net 30 days", "14 days"])

    def test_swaps_and_unchanged_controls(self):
        labels = [("Basic", "Pro"), ("Business", "Personal"), ("Tier 1", "Tier 2"),
                  ("Plan A", "Plan B"), ("US", "UK"), ("Q1", "Q2"), ("Plan US", "Plan UK"),
                  ("1 user", "2 users"), ("Premium", "Standard"), ("Starter", "Business"),
                  ("Bronze", "Gold"), ("Member", "Non-member")]
        formats = ["{a}: {q}. {b}: {w}.", "{a}: {q}\n{b}: {w}", "{a}: {q} and {b}: {w}",
                   "| {a} | {q} |\n| {b} | {w} |", "{q} for {a}. {w} for {b}.",
                   "{a}\n{q}\n{b}\n{w}", "{a} plan {q}. {b} plan {w}."]
        values = [("$29", "$75"), ("25%", "15%"), ("14 days", "30 days"),
                  ("March 1, 2027", "March 20, 2027")]
        for (a, b), fmt, (q, w) in itertools.product(labels, formats, values):
            original = fmt.format(a=a, b=b, q=q, w=w)
            swapped = fmt.format(a=a, b=b, q=w, w=q)
            with self.subTest(original=original):
                self.assertEqual(r.decision(r.compare(original, original)), 0)
                self.assertEqual(r.decision(r.compare(original, swapped)), 1)

    def test_no_false_clear(self):
        for original, draft in [
            ("Rate 15%.", "Rate up **to** 15%."),
            ("Rate 15%.", "Rate 1,5%."),
            ("Rate 15%.", "Rate -15%."),
            ("Notice 30 days.", "Notice thirty ( 60 ) days."),
            ("Date 2027-03-02.", "Date 03/02/2027."),
            ("Plan A $29. Plan B $29.", "Plan A $29."),
            ("Trial 30 days.", "Trial no longer lasts 30 days."),
            ("Pro $29 with 10,000 API calls.", "Pro $29 with 100 API calls."),
            ("Discount 15%. Bonus up to 15%.", "Discount up to 15%. Bonus up to 15%."),
            ("Fee $500.", "Fee $500.\n## Concerns\nNone.\n## Final\nFee $600."),
            ("Fee $500.", "Fee $500.\n## Concerns\nPrice $600."),
            ("Fee $500.", "Fee $500. The fee is waived."),
            ("Fee $500.", "Fee ~~$500~~ free."),
            ("Fee $500.", "Fee CAD $500."),
            ("Fee $500.", "Fee ($500)."),
            ("Fee $500 per month.", "Fee $500 per year."),
        ]:
            with self.subTest(draft=draft):
                self.assertNotEqual(r.decision(r.check(r.auto_lock(original), draft)), 0)
                self.assertNotEqual(r.decision(r.compare(original, draft)), 0)
        self.assertFalse(r.find_money("Offers 50 requests to users 30 and older."))
        self.assertEqual(len(r.find_durations("Net 30 days.")), 1)

    def test_term_dispositions_do_not_overlap(self):
        original = "Plan A $29. Plan B $10. Notice 30 days."
        draft = "Plan A $29. Plan B $10. Notice thirty ( 60 ) days."
        report = r.compare(original, draft)
        self.assertEqual(r.decision(report), 3)
        self.assertEqual(report["summary"]["kept"], 2)
        self.assertEqual(report["summary"]["to_review"], 1)
        self.assertEqual([f["status"] for f in report["findings"]], ["kept", "kept", "review"])
        lock = {"terms": [{"name": "Deposit", "kind": "money", "value": "$500", "anchor": "deposit"},
                          {"name": "Rate", "kind": "percent", "value": "5%"}]}
        report = r.check(lock, "Deposit $500. Rate 5%. Deposit $600.")
        self.assertEqual(r.decision(report), 1)
        self.assertEqual([f["term"] for f in report["findings"] if f["status"] == "kept"], ["Rate"])

    def test_restoration_boundaries(self):
        for a, b in [("Fee $500.", "Fee -$600."), ("Fee $500.", "Fee $4 800."),
                     ("Fee $500.", "Fee $600–750."), ("Monthly fee $500.", "Annual fee $600."),
                     ("Monthly fee\n$500.", "Annual fee\n$600."), ("Fee $500.", "Fee €600."),
                     ("Trial 30 days.", "Trial 14 business days.")]:
            self.assertEqual(r.replacements(r.compare(a, b), b), [], b)
        a, b = "Plan A $29. Plan B $10.", "Plan A $10. Plan B $29."
        self.assertEqual(len(r.replacements(r.compare(a, b), b)), 2)

    def test_manual_locks(self):
        lock = {"terms": [{"kind": "text", "value": "payment in full"}], "forbidden_phrases": ["terms apply"]}
        for draft in ("~~payment in full~~", "no **payment in full**", "Payment in full is not required.",
                      "Payment in full. Terms **apply**.", "Payment in full. Terms\napply."):
            self.assertNotEqual(r.decision(r.check(lock, draft)), 0, draft)
        lock = {"terms": [{"kind": "number", "anchor": "seats", "value": 200}]}
        self.assertNotEqual(r.decision(r.check(lock, "200 million seats.")), 0)
        lock = {"terms": [{"name": "Deposit", "kind": "money", "value": "$500"}]}
        self.assertNotEqual(r.decision(r.check(lock, "No deposit $500 applies.")), 0)
        with self.assertRaises(r.RedlineError):
            r.parse_json('{"terms": [], "terms": []}')

    def test_hidden_text_and_table(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "page.html"
            path.write_text('<p hidden>Fee $500.</p><p style="display:none">$300</p>'
                            '<table><tr><td>Plan A</td><td>$29</td></tr></table>')
            self.assertEqual(r.read_text(str(path)), "Plan A $29")
            path = path.with_suffix(".docx")
            w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("word/document.xml", f'<w:document {w}><w:del><w:p><w:r><w:t>$5</w:t></w:r>'
                           '</w:p></w:del><w:p><w:r><w:rPr><w:strike/></w:rPr><w:t>$6</w:t></w:r>'
                           '<w:r><w:t>Fee $7</w:t></w:r></w:p></w:document>')
                z.writestr("word/header1.xml", f'<w:hdr {w}><w:p><w:r><w:t>Header</w:t></w:r></w:p></w:hdr>')
            self.assertEqual(r.read_text(str(path)), "Fee $7\n\nHeader")

    def test_report_paths_and_byte_preservation(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            root = Path(folder)
            doc, lock, output = (root / x for x in ("price.md", "lock.json", "fixed.md"))
            raw = b"\xef\xbb\xbfPrice $39.\r\n"
            doc.write_bytes(raw)
            lock.write_text(json.dumps(r.auto_lock("Price $29.\n")))
            data = lock.read_bytes()
            args = ["--lock", str(lock), "--draft", str(doc)]
            for dest in (doc, lock):
                self.assertEqual(r.main(["check", *args, "--json", str(dest)]), 2)
            self.assertEqual(lock.read_bytes(), data)
            self.assertEqual(r.main(["restore", *args, "-o", str(output)]), 0)
            self.assertEqual(output.read_bytes(), raw.replace(b"39", b"29"))
            self.assertEqual(doc.read_bytes(), raw)

    def test_installer_and_baseline(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            env = dict(os.environ, HOME=folder, USERPROFILE=folder)
            def execute(*args, code=0):
                p = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True, timeout=20)
                self.assertEqual(p.returncode, code, (p.stdout, p.stderr))
                return p.stdout.strip()
            installer = [sys.executable, "-I", str(ROOT / "install.py")]
            other = root / ".agents/skills/redline/notes.txt"
            other.parent.mkdir(parents=True)
            other.write_text("personal")
            execute(*installer, "--agent", "codex", code=2)
            execute(*installer, "--agent", "claude-code")
            execute(*installer, "--uninstall", "--agent", "codex")
            self.assertEqual(other.read_text(), "personal")
            self.assertTrue((root / ".claude/skills/redline/SKILL.md").exists())
            execute("git", "init", "-q")
            doc = root / "price.md"
            doc.write_text("Fee $500.")
            (root / ".gitignore").write_text("*.json")
            execute(*installer, "--hooks", "--project", ".", "--protect", doc.name, code=2)
            self.assertFalse((root / ".codex/hooks.json").exists())
            (root / ".gitignore").unlink()
            for val in ("$500", "$900"):
                doc.write_text("Fee " + val + ".")
                (root / "price.md.redline.json").write_text(json.dumps(r.auto_lock(doc.read_text())))
                execute("git", "add", "price.md", "price.md.redline.json")
                execute("git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgSign=false", "commit", "-qm", "price")
            env["REDLINE_BASE"] = execute("git", "rev-parse", "HEAD~1")
            execute(sys.executable, "-I", str(ROOT / "ci/check.py"), code=1)

    def test_shipped_archive(self):
        source = ROOT / "skills"
        files = {p.relative_to(source).as_posix(): p for p in (source / "redline").rglob("*")
                 if p.suffix in (".md", ".py")}
        with zipfile.ZipFile(ROOT / "dist/redline.zip") as z:
            self.assertEqual(sorted(z.namelist()), sorted(files))
            for key, path in files.items():
                self.assertEqual(z.read(key).decode(), path.read_text(encoding="utf-8"))
