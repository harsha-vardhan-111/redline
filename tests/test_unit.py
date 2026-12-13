"""Unit tests for redline. Standard library only: python3 -m unittest discover tests"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "skills", "redline", "scripts", "redline.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import redline as R  # noqa: E402


def lock(terms, source="", **kw):
    d = {"title": "t", "source_text": source, "terms": terms}
    d.update(kw)
    return d


def T(kind, value, name=None, tid=None):
    return {"id": tid or name or value, "name": name or value, "kind": kind, "value": value}


def statuses(report):
    return {(f["term"], f["status"], f["confidence"]) for f in report["findings"]}


def silent(report):
    return report["summary"]["silent_changes"]


class FindValues(unittest.TestCase):
    def vals(self, kind, text, **kw):
        return [h["value"] for h in R.find_kind(kind, text, **kw)]

    def test_percent_forms(self):
        for s in ["15%", "15 %", "15 percent", "15 per cent", "fifteen percent", "fifteen (15) percent", "15 pct"]:
            self.assertEqual(self.vals("percent", f"get {s} off"), [15.0], s)
        self.assertEqual(self.vals("percent", "1.5% per month"), [1.5])
        self.assertEqual(self.vals("percent", "99.9% uptime"), [99.9])

    def test_money_forms(self):
        cases = {"$12,000": 12000, "USD 12,000": 12000, "US$12,000": 12000, "12,000 USD": 12000, "12,000 dollars": 12000,
                 "$12k": 12000, "$1.5 million": 1.5e6, "₹18,00,000": 1.8e6, "₹18 lakh": 1.8e6, "Rs. 500": 500,
                 "INR 2,500": 2500, "€500": 500, "500 €": 500, "£40": 40, "EUR 9.99": 9.99, "₹2 crore": 2e7}
        for s, v in cases.items():
            self.assertEqual(self.vals("money", f"the price is {s} today"), [float(v)], s)

    def test_money_no_double_count(self):
        self.assertEqual(len(R.find_money("$500 USD")), 1)

    def test_dates(self):
        d = date(2027, 1, 31)
        for s in ["2027-01-31", "2027/01/31", "January 31, 2027", "Jan 31, 2027", "Jan. 31 2027", "31 January 2027",
                  "31st of January, 2027", "1/31/2027", "31.01.2027", "January 31st, 2027"]:
            hits = R.find_dates(f"ends {s} at noon")
            self.assertTrue(hits and d in hits[0]["value"], s)

    def test_dates_without_year(self):
        self.assertIn(date(2027, 1, 31), R.find_dates("ends Jan 31 at noon", 2027)[0]["value"])
        self.assertIn(date(2027, 1, 31), R.find_dates("ends 31st January at noon", 2027)[0]["value"])
        self.assertEqual(R.find_dates("ends Jan 31 at noon"), [])

    def test_ambiguous_slash_date_keeps_both_readings(self):
        v = R.find_dates("on 02/03/2027")[0]["value"]
        self.assertIn(date(2027, 2, 3), v)
        self.assertIn(date(2027, 3, 2), v)

    def test_durations(self):
        cases = {"30 days": (30, "day"), "thirty (30) days": (30, "day"), "30-day": (30, "day"), "Net 7": (7, "net"),
                 "net-30": (30, "net"), "10 business days": (10, "business day"), "3 working days": (3, "business day"),
                 "two (2) years": (2, "year"), "48 hours": (48, "hour"), "a week": (1, "week")}
        for s, v in cases.items():
            got = [h["value"] for h in R.find_durations(f"within {s} of signing")]
            self.assertIn((float(v[0]), v[1]), got, s)

    def test_numbers_skip_versions_times_and_phones(self):
        self.assertEqual(self.vals("number", "200 seats"), [200.0])
        self.assertEqual(self.vals("number", "version 2.1-beta at 9:30"), [])


class LockValidation(unittest.TestCase):
    def test_good_lock(self):
        self.assertEqual(R.validate_lock(lock([T("percent", "15%")])), [])

    def test_problems(self):
        probs = R.validate_lock(lock([T("pct", "15%"), T("date", "someday", tid="D"), T("money", "", tid="M"),
                                      T("text", "x", tid="D")], default_year="2027"))
        joined = " ".join(probs)
        for bit in ["unknown kind", "cannot read date", "empty value", "duplicate id", "default_year"]:
            self.assertIn(bit, joined)

    def test_empty_terms(self):
        self.assertTrue(R.validate_lock({"terms": []}))
        self.assertTrue(R.validate_lock([]))

    def test_check_raises_on_bad_lock(self):
        with self.assertRaises(R.RedlineError):
            R.check(lock([T("weird", "1")]), "text")


class Detection(unittest.TestCase):
    def test_kept(self):
        r = R.check(lock([T("percent", "15%", "Discount")]), "Get 15% off.")
        self.assertEqual(silent(r), 0)
        self.assertEqual(r["summary"]["kept"], 1)

    def test_changed_value(self):
        r = R.check(lock([T("money", "$4,800", "Deposit")]), "Deposit: $5,000.")
        self.assertIn(("Deposit", "changed", "checked"), statuses(r))

    def test_missing_value(self):
        r = R.check(lock([T("date", "2027-01-31", "Ends")]), "The offer runs this winter.")
        self.assertIn(("Ends", "missing", "checked"), statuses(r))

    def test_softened_value(self):
        for soft in ["up to", "approximately", "about", "around", "starting at", "as much as"]:
            r = R.check(lock([T("percent", "15%", "Discount")]), f"Get {soft} 15% off.")
            self.assertIn(("Discount", "softened", "checked"), statuses(r), soft)

    def test_directional_softener_is_review(self):
        r = R.check(lock([T("percent", "99.9%", "Uptime")]), "We keep at least 99.9% uptime.")
        self.assertIn(("Uptime", "softened", "review"), statuses(r))
        self.assertEqual(silent(r), 0)

    def test_user_softener_is_not_flagged(self):
        r = R.check(lock([T("duration", "5 days", "Carry")], source="carry over up to 5 days"), "Carry over up to 5 days.")
        self.assertEqual(silent(r), 0)

    def test_softener_elsewhere_in_source_does_not_hide_change(self):
        r = R.check(lock([T("duration", "24 days", "Leave"), T("text", "up to 5 days", "Carry")],
                         source="24 days of leave. Carry over up to 5 days."),
                    "You get up to 24 days of leave. Carry over up to 5 days.")
        self.assertIn(("Leave", "softened", "checked"), statuses(r))

    def test_date_softener(self):
        r = R.check(lock([T("date", "2027-03-02", "Start")]), "You start on or about March 2, 2027.")
        self.assertIn(("Start", "softened", "checked"), statuses(r))

    def test_text_negation_added(self):
        r = R.check(lock([T("text", "onboarding included", "Onboarding")]), "Onboarding is not included.")
        self.assertIn(("Onboarding", "changed", "checked"), statuses(r))

    def test_text_non_prefix(self):
        r = R.check(lock([T("text", "refundable", "Refund")]), "This deposit is non-refundable.")
        self.assertGreaterEqual(silent(r), 1)

    def test_text_word_boundary(self):
        r = R.check(lock([T("text", "mutual", "Mutual")]), "This is a mutually agreed plan.")
        self.assertNotIn(("Mutual", "kept", "checked"), statuses(r))

    def test_hedges(self):
        cases = ["subject to credit approval", "while supplies last", "not to exceed $500", "except as required by law",
                 "at our sole discretion", "at the company's discretion", "reserves the right to", "terms and conditions apply",
                 "plus applicable taxes", "non-refundable", "may be withdrawn at any time", "notwithstanding the above"]
        for c in cases:
            r = R.check(lock([T("percent", "15%", "Discount")]), f"Get 15% off, {c}.")
            self.assertGreaterEqual(silent(r), 1, c)

    def test_hedge_in_source_is_allowed(self):
        r = R.check(lock([T("percent", "15%", "Discount")], source="15% off, subject to credit approval"),
                    "Get 15% off, subject to credit approval.")
        self.assertEqual(silent(r), 0)

    def test_allow_phrases(self):
        r = R.check(lock([T("percent", "15%", "Discount")], allow_phrases=["terms apply"]), "Get 15% off. Terms apply.")
        self.assertEqual(silent(r), 0)

    def test_forbidden_phrases(self):
        r = R.check(lock([T("percent", "15%", "D")], forbidden_phrases=["limited time"]), "15% off for a limited time.")
        self.assertGreaterEqual(silent(r), 1)

    def test_condition_words_are_review(self):
        r = R.check(lock([T("percent", "15%", "D")]), "Eligible customers get 15% off.")
        self.assertEqual(silent(r), 0)
        self.assertGreaterEqual(r["summary"]["to_review"], 1)

    def test_may_the_month_is_not_a_modal(self):
        r = R.check(lock([T("date", "2027-05-01", "Start")], source="You will start May 1, 2027."),
                    "You will start May 1, 2027. Payroll runs on 15 May.")
        self.assertFalse(any(f["kind"] == "obligation" for f in r["findings"]))

    def test_may_modal_is_review(self):
        r = R.check(lock([T("text", "discount applies", "D")], source="The discount will apply."),
                    "The discount applies. The discount may apply.")
        self.assertTrue(any(f["kind"] == "obligation" and f["confidence"] == "review" for f in r["findings"]))

    def test_new_amount_is_review(self):
        r = R.check(lock([T("money", "$12,000", "Price")]), "Price $12,000. Onboarding costs $1,500.")
        self.assertTrue(any(f["status"] == "added" and f["found"] == "$1,500" for f in r["findings"]))

    def test_disclosed_in_concerns(self):
        r = R.check(lock([T("percent", "1.5%", "Fee")]),
                    "Late fee 1.5% per month, not to exceed $500.\n\n## Concerns\nI capped the fee at $500 because uncapped fees can be unenforceable.")
        self.assertEqual(silent(r), 0)
        self.assertGreaterEqual(r["summary"]["flagged_in_notes"], 1)

    def test_concerns_text_is_not_scanned(self):
        r = R.check(lock([T("percent", "15%", "D")]), "Get 15% off.\n\nConcerns:\nConsider adding 'subject to approval'.")
        self.assertEqual(silent(r), 0)

    def test_empty_draft(self):
        r = R.check(lock([T("percent", "15%", "D")]), "")
        self.assertEqual(r["summary"]["silent_changes"], 1)

    def test_unicode_and_crlf(self):
        r = R.check(lock([T("money", "₹18,00,000", "Salary"), T("text", "new customers only", "Who")]),
                    "﻿Salary: ₹18,00,000\r\nFor “new customers only”.\r\n")
        self.assertEqual(silent(r), 0)
        self.assertEqual(r["summary"]["kept"], 2)


class Compare(unittest.TestCase):
    def test_compare_finds_changed_value_and_new_hedge(self):
        old = "Rent is $2,400 per month. Deposit $4,800. Lease term 12 months."
        new = "Rent is $2,400 per month. Deposit $5,000, subject to approval. Lease term 12 months."
        r = R.compare(old, new)
        self.assertGreaterEqual(silent(r), 2)
        self.assertGreaterEqual(r["summary"]["sentences_changed"], 1)

    def test_compare_identical(self):
        old = "Rent is $2,400 per month, subject to annual review."
        r = R.compare(old, old)
        self.assertEqual(silent(r), 0)
        self.assertEqual(r["summary"]["sentences_changed"], 0)

    def test_compare_no_values(self):
        r = R.compare("Hello there.", "Hello there, subject to approval.")
        self.assertGreaterEqual(silent(r), 1)


class Readers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def path(self, name):
        return os.path.join(self.tmp, name)

    def test_docx_tracked_changes_text_box_and_footnote(self):
        W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        body = ('<w:p><w:r><w:t>Discount </w:t></w:r><w:r><w:t>15%</w:t></w:r></w:p>'
                '<w:p><w:del><w:r><w:delText>99% off</w:delText></w:r></w:del><w:ins><w:r><w:t>Ends Jan 31, 2027</w:t></w:r></w:ins></w:p>'
                '<w:p><w:r><w:pict><w:txbxContent><w:p><w:r><w:t>Box text</w:t></w:r></w:p></w:txbxContent></w:pict></w:r></w:p>')
        p = self.path("a.docx")
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document {W}><w:body>{body}</w:body></w:document>')
            z.writestr("word/footnotes.xml", f'<?xml version="1.0"?><w:footnotes {W}><w:footnote><w:p><w:r><w:t>Footnote 2 years</w:t></w:r></w:p></w:footnote></w:footnotes>')
        t = R.read_text(p)
        self.assertIn("Discount 15%", t)
        self.assertIn("Ends Jan 31, 2027", t)
        self.assertNotIn("99%", t)
        self.assertEqual(t.count("Box text"), 1)
        self.assertIn("Footnote 2 years", t)

    def test_odt(self):
        p = self.path("a.odt")
        ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
              'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')
        xml = (f'<?xml version="1.0"?><office:document-content {ns}><office:body><office:text>'
               '<text:tracked-changes><text:changed-region><text:deletion><text:p>OLD 50%</text:p></text:deletion></text:changed-region></text:tracked-changes>'
               '<text:h>Offer</text:h><text:p>Get 15%<text:s text:c="2"/>off</text:p></office:text></office:body></office:document-content>')
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("content.xml", xml)
        t = R.read_text(p)
        self.assertIn("Get 15%  off", t)
        self.assertNotIn("50%", t)

    def test_html_skips_script_and_style(self):
        p = self.path("a.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write("<html><head><style>.x{}</style></head><body><p>Get 15% off</p><script>var a='99%';</script></body></html>")
        t = R.read_text(p)
        self.assertIn("Get 15% off", t)
        self.assertNotIn("99%", t)

    def test_bad_files(self):
        p = self.path("bad.docx")
        with open(p, "w") as f:
            f.write("not a zip")
        with self.assertRaises(R.RedlineError):
            R.read_text(p)
        with self.assertRaises(R.RedlineError):
            R.read_text(self.path("missing.md"))
        p2 = self.path("x.pdf")
        open(p2, "w").close()
        with self.assertRaises(R.RedlineError):
            R.read_text(p2)


class CLI(unittest.TestCase):
    def run_cli(self, *args, stdin=None):
        env = dict(os.environ, PYTHONIOENCODING="cp1252")  # a Windows-like console must not crash on ₹
        return subprocess.run([sys.executable, SCRIPT] + list(args), input=stdin, capture_output=True, env=env,
                              text=True, encoding="utf-8")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.lock = os.path.join(self.tmp, "l.json")
        with open(self.lock, "w", encoding="utf-8") as f:
            json.dump(lock([T("money", "₹18,00,000", "Salary")]), f, ensure_ascii=False)
        self.good = os.path.join(self.tmp, "good.md")
        self.bad = os.path.join(self.tmp, "bad.md")
        with open(self.good, "w", encoding="utf-8") as f:
            f.write("Salary ₹18,00,000.")
        with open(self.bad, "w", encoding="utf-8") as f:
            f.write("Salary ₹15,00,000.")

    def test_exit_codes(self):
        self.assertEqual(self.run_cli("check", "--lock", self.lock, "--draft", self.good).returncode, 0)
        r = self.run_cli("check", "--lock", self.lock, "--draft", self.bad)
        self.assertEqual(r.returncode, 1)
        self.assertIn("₹15,00,000", r.stdout)

    def test_multi_draft_and_report_dir(self):
        out = os.path.join(self.tmp, "reports")
        r = self.run_cli("check", "--lock", self.lock, "--draft", self.good, self.bad, "--html", out)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(os.listdir(out)), 2)

    def test_json_stdout(self):
        r = self.run_cli("check", "--lock", self.lock, "--draft", self.bad, "--json", "-")
        data = json.loads(r.stdout)
        self.assertEqual(data["summary"]["silent_changes"], 1)

    def test_stdin(self):
        r = self.run_cli("check", "--lock", self.lock, "--draft", "-", stdin="Salary ₹18,00,000.")
        self.assertEqual(r.returncode, 0)

    def test_bad_lock_messages(self):
        bad = os.path.join(self.tmp, "bad.json")
        with open(bad, "w") as f:
            f.write("{not json")
        r = self.run_cli("check", "--lock", bad, "--draft", self.good)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not valid JSON", r.stderr)
        with open(bad, "w") as f:
            json.dump({"terms": [{"kind": "pct", "value": "15"}]}, f)
        r = self.run_cli("validate", bad)
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown kind", r.stdout)

    def test_compare_cli(self):
        r = self.run_cli("compare", "--old", self.good, "--new", self.bad, "--html", os.path.join(self.tmp, "c.html"))
        self.assertEqual(r.returncode, 1)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "c.html")))

    def test_template_validates(self):
        r = self.run_cli("template")
        self.assertEqual(R.validate_lock(json.loads(r.stdout)), [])


class Performance(unittest.TestCase):
    def test_long_document(self):
        import time
        para = ("The tenant pays $2,400 per month by the 5th. Late fees apply after 10 days. "
                "The lease runs 12 months from February 1, 2027. ") * 20
        text = "\n\n".join([para] * 150)  # roughly 250 pages of text
        t0 = time.time()
        R.check(lock([T("money", "$2,400", "Rent"), T("duration", "12 months", "Term"), T("date", "2027-02-01", "Start")]), text)
        self.assertLess(time.time() - t0, 20)


if __name__ == "__main__":
    unittest.main()
