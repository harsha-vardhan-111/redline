"""Generated tests: mutations that must be caught, rewordings that must not raise alarms,
and a corpus of realistic clean documents. Prints a scorecard.

python3 tests/test_generated.py      (or: python3 -m unittest tests.test_generated)
"""
import json
import os
import random
import re
import sys
import unittest
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "skills", "redline", "scripts"))
import redline as R  # noqa: E402

EXAMPLES = sorted(d for d in os.listdir(os.path.join(ROOT, "examples"))
                  if os.path.isfile(os.path.join(ROOT, "examples", d, "lock.json")))
HEDGE_SENTENCES = [
    "This is subject to approval.", "Offer valid while supplies last.", "Terms and conditions apply.",
    "Notwithstanding the above, changes may be made.", "Fees are not to exceed $250.", "This is non-refundable.",
    "We reserve the right to cancel.", "Except as required by law.", "Plus applicable taxes.",
    "This may be withdrawn at any time.", "At our sole discretion.", "Limited to one per customer.",
    "Available for a limited time.", "Subject to availability.", "Provided that payment is received.",
]
SOFTENERS = ["up to", "approximately", "about", "around", "as much as", "starting at", "nearly"]
DATE_FORMATS = ["{y}-{m:02d}-{d:02d}", "{d} {M} {y}", "{M} {d}, {y}", "{Ms}. {d}, {y}", "{M} {d}th, {y}"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def load(name):
    d = os.path.join(ROOT, "examples", name)
    with open(os.path.join(d, "lock.json"), encoding="utf-8") as f:
        lock = json.load(f)
    with open(os.path.join(d, "draft_clean.md"), encoding="utf-8") as f:
        clean = f.read()
    return lock, clean


def term_hits(lock, term, text):
    kind = term["kind"]
    target = R.parse_value(kind, term["value"], lock.get("default_year"))
    return [h for h in R.find_kind(kind, text, lock.get("default_year")) if R.same(kind, h["value"], target)]


def replace_spans(text, spans_and_new):
    for (a, b), new in sorted(spans_and_new, key=lambda x: -x[0][0]):
        text = text[:a] + new + text[b:]
    return text


def fmt_date(d, f):
    return f.format(y=d.year, m=d.month, d=d.day, M=MONTHS[d.month - 1], Ms=MONTHS[d.month - 1][:3])


def bumped(term, hit):
    """A different value of the same kind, written the way the draft wrote it."""
    kind, t = term["kind"], hit["text"]
    if kind == "date":
        return fmt_date(hit["value"][0] + timedelta(days=3), "{M} {d}, {y}")
    m = re.search(r"\d[\d,]*(?:\.\d+)?", t)
    if not m:
        v = hit["value"][0] if kind == "duration" else hit["value"]
        unit = hit["value"][1] if kind == "duration" else ""
        return f"{int(v) + 2} {unit}s".strip()
    num = float(m.group(0).replace(",", ""))
    new = num + (1 if num >= 1 else 0.1)
    new_s = f"{new:,.0f}" if "," in m.group(0) else (f"{new:g}")
    return t[:m.start()] + new_s + t[m.end():]


def detected(report, term):
    fs = [f for f in report["findings"] if f["term_id"] == term["id"]]
    return report["summary"]["silent_changes"] >= 1 and not any(f["status"] == "kept" for f in fs)


def mutations(lock, clean, rng):
    """Yield (operator, term, mutated text) that must be caught."""
    for term in lock["terms"]:
        if term["kind"] == "text":
            v = term["value"]
            m = re.search(r"(?<![\w])" + re.escape(v) + r"(?![\w])", clean, flags=re.I)
            if m and R.has_negation(v):
                neg = re.sub(r"(?i)\b(no|not|never|non-?)\s*", "", clean[m.start():m.end()], count=1)
                yield "remove negation", term, clean[:m.start()] + neg + clean[m.end():]
            elif m:
                yield "negate text", term, clean[:m.start()] + "not " + clean[m.start():]
            continue
        hits = term_hits(lock, term, clean)
        if not hits:
            continue
        yield "change value", term, replace_spans(clean, [((h["start"], h["end"]), bumped(term, h)) for h in hits])
        yield "delete value", term, replace_spans(clean, [((h["start"], h["end"]), "the agreed amount") for h in hits])
        if term["kind"] != "date":
            s = rng.choice(SOFTENERS)
            yield f"soften ({s})", term, replace_spans(clean, [((h["start"], h["start"]), s + " ") for h in hits])
        if len(hits) >= 1:
            # change only one mention, and say which term it is: a conflict inside the document
            h = hits[0]
            name = term["name"].split()[0].lower()
            extra = f"\n\nTo confirm, the {name} is {bumped(term, h)}."
            yield "conflicting second mention", term, clean + extra
    for s in HEDGE_SENTENCES:
        yield "added hedge", None, clean.rstrip() + " " + s + "\n"


def invariants(lock, clean):
    """Yield (operator, text) that keep the meaning and must not raise alarms."""
    yield "CRLF line endings", clean.replace("\n", "\r\n")
    yield "smart quotes and no-break spaces", clean.replace("'", "’").replace(" ", " ", 3)
    yield "indented lines", "\n".join("  " + line for line in clean.split("\n"))
    yield "neutral sentence added", clean.rstrip() + "\n\nThanks for reading. Reply to this email with any questions.\n"
    yield "byte order mark", "﻿" + clean
    for f in DATE_FORMATS:
        edits = []
        for term in lock["terms"]:
            if term["kind"] == "date":
                for h in term_hits(lock, term, clean):
                    edits.append(((h["start"], h["end"]), fmt_date(h["value"][0], f)))
        if edits:
            yield f"date as {f}", replace_spans(clean, edits)
    edits = []
    for term in lock["terms"]:
        for h in (term_hits(lock, term, clean) if term["kind"] != "text" else []):
            t = h["text"]
            if term["kind"] == "percent" and t.endswith("%"):
                edits.append(((h["start"], h["end"]), t[:-1].rstrip() + " percent"))
            elif term["kind"] == "money" and t.startswith("$"):
                edits.append(((h["start"], h["end"]), "USD " + t[1:]))
            elif term["kind"] == "money" and t.startswith("₹"):
                edits.append(((h["start"], h["end"]), "INR " + t[1:]))
            elif term["kind"] == "duration" and re.match(r"\d+ ", t):
                n = int(t.split()[0])
                word = {v: k for k, v in R.WORD_NUM.items()}.get(n)
                if word:
                    edits.append(((h["start"], h["end"]), f"{word} ({n}) {t.split(' ', 1)[1]}"))
            edits_kind = term["kind"]
    if edits:
        yield "values written another way", replace_spans(clean, edits)
    bolded = []
    for term in lock["terms"]:
        for h in (term_hits(lock, term, clean) if term["kind"] != "text" else []):
            bolded.append(((h["start"], h["end"]), "**" + h["text"] + "**"))
    if bolded:
        yield "values in bold", replace_spans(clean, bolded)


CORPUS = [
    ("pricing page (repo docs)",
     {"title": "Pricing", "source_text": "Pro plan is $29 per month with a 14-day free trial and 3 projects. Cancel anytime.",
      "terms": [{"id": "P", "name": "Price", "kind": "money", "value": "$29"},
                {"id": "T", "name": "Trial", "kind": "duration", "value": "14 days"},
                {"id": "N", "name": "Projects", "kind": "number", "value": "3"},
                {"id": "C", "name": "Cancel", "kind": "text", "value": "cancel anytime"}]},
     "# Pricing\n\n## Pro\n\n**$29** per month. Start with a 14-day free trial. Includes 3 projects.\n\nCancel anytime from Settings > Billing.\n\n```bash\ncurl -X POST https://api.example.com/v2/subscribe -d plan=pro\n```\n"),
    ("API limits (repo docs)",
     {"title": "API limits", "source_text": "Rate limit 1,000 requests per minute. 99.95% uptime. Logs kept for 30 days.",
      "terms": [{"id": "R", "name": "Rate limit", "kind": "number", "value": "1000"},
                {"id": "U", "name": "Uptime", "kind": "percent", "value": "99.95%"},
                {"id": "L", "name": "Log retention", "kind": "duration", "value": "30 days"}]},
     "## Limits\n\nEach key can make 1000 requests per minute. We target 99.95% uptime. Logs are kept for 30 days.\n\n```python\nclient = Client(timeout=30, retries=3, version=\"2.4.1\")\n```\n\nSee RFC 6585 for status code 429.\n"),
    ("release notes",
     {"title": "Release notes", "default_year": 2027, "source_text": "Version 2.4 ships May 12, 2027. Data is kept for 90 days.",
      "terms": [{"id": "D", "name": "Ship date", "kind": "date", "value": "2027-05-12"},
                {"id": "K", "name": "Retention", "kind": "duration", "value": "90 days"}]},
     "# v2.4.1\n\nReleased May 12, 2027.\n\n- Exports keep data for 90 days.\n- Fixed a crash on iOS 18.2.\n- Thanks to @maya for PR #4521.\n"),
    ("event invitation",
     {"title": "Invitation", "default_year": 2027, "source_text": "Saturday, June 12, 2027 at 4 PM. RSVP by May 1, 2027. Dinner will be served.",
      "terms": [{"id": "E", "name": "Event date", "kind": "date", "value": "2027-06-12"},
                {"id": "S", "name": "RSVP by", "kind": "date", "value": "2027-05-01"}]},
     "You're invited!\n\nJoin us on Saturday, June 12, 2027 at 4:00 PM at 221B Baker Street, Room 4.\n\nPlease RSVP by May 1, 2027. Dinner will be served.\n\nCall +91 98450 12345 with questions.\n"),
    ("rental listing in rupees",
     {"title": "Flat for rent", "source_text": "Rent ₹45,000 per month. Deposit ₹1,35,000. Minimum stay 11 months.",
      "terms": [{"id": "R", "name": "Rent", "kind": "money", "value": "₹45,000"},
                {"id": "D", "name": "Deposit", "kind": "money", "value": "₹1,35,000"},
                {"id": "M", "name": "Minimum stay", "kind": "duration", "value": "11 months"}]},
     "2BHK in Indiranagar, 3rd floor, 1,150 sq ft.\n\nRent: ₹45,000 per month\nDeposit: ₹1,35,000\nMinimum stay: 11 months\n\nContact: 080 4123 4567\n"),
    ("scholarship email",
     {"title": "Scholarship", "source_text": "Eligible students will receive a 40% scholarship for the 2027 intake.",
      "terms": [{"id": "S", "name": "Scholarship", "kind": "percent", "value": "40%"},
                {"id": "W", "name": "Who", "kind": "text", "value": "eligible students"}]},
     "Dear applicant,\n\nEligible students will receive a 40% scholarship for the 2027 intake. You may contact the admissions office at any point with questions.\n\nBest wishes,\nAdmissions\n"),
    ("policy with dates in May",
     {"title": "Holiday policy", "default_year": 2027, "source_text": "The office will close on May 1, 2027 and will reopen May 3, 2027.",
      "terms": [{"id": "C", "name": "Closes", "kind": "date", "value": "2027-05-01"},
                {"id": "O", "name": "Reopens", "kind": "date", "value": "2027-05-03"}]},
     "Holiday notice\n\nThe office will close on May 1, 2027 and will reopen May 3, 2027. Payroll for May will run as usual.\n"),
    ("newsletter with stray numbers",
     {"title": "Newsletter", "source_text": "Our sale gives 20% off all mugs.",
      "terms": [{"id": "S", "name": "Sale", "kind": "percent", "value": "20%"}]},
     "Hi friends,\n\nThis week: 20% off all mugs. We shipped 1,204 orders last month and planted 3 trees per order.\n\nSee you in 2027!\n"),
]


class Generated(unittest.TestCase):
    scores = {}

    @classmethod
    def setUpClass(cls):
        cls.rng = random.Random(7)

    def record(self, group, ok):
        a, b = self.scores.get(group, (0, 0))
        self.scores[group] = (a + int(ok), b + 1)

    def test_mutations_are_caught(self):
        misses = []
        for name in EXAMPLES:
            lock, clean = load(name)
            for op, term, text in mutations(lock, clean, self.rng):
                r = R.check(lock, text)
                if op.startswith("conflicting"):
                    ok = any(f["term_id"] == term["id"] and f["status"] == "changed" and f["confidence"] == "checked"
                             for f in r["findings"])
                else:
                    ok = detected(r, term) if term else r["summary"]["silent_changes"] >= 1
                self.record("mutation: " + op.split(" (")[0], ok)
                if not ok:
                    misses.append(f"{name}: {op} ({term['name'] if term else ''})")
        self.assertEqual(misses, [], "\n".join(misses))

    def test_rewordings_raise_no_alarm(self):
        alarms = []
        for name in EXAMPLES:
            lock, clean = load(name)
            for op, text in invariants(lock, clean):
                r = R.check(lock, text)
                kept_all = r["summary"]["kept"] >= sum(1 for t in lock["terms"] if t["kind"] != "text")
                ok = r["summary"]["silent_changes"] == 0 and kept_all
                self.record("no false alarm: " + op.split(" as ")[0], ok)
                if not ok:
                    alarms.append(f"{name}: {op}: " + str([(f['term'], f['status'], f['found']) for f in r['findings']
                                                         if f['status'] != 'kept' and f['confidence'] == 'checked']))
        self.assertEqual(alarms, [], "\n".join(alarms))

    def test_clean_corpus(self):
        alarms = []
        for name, lock, text in CORPUS:
            r = R.check(lock, text)
            ok = r["summary"]["silent_changes"] == 0 and r["summary"]["kept"] == len(lock["terms"])
            self.record("clean corpus document", ok)
            if not ok:
                alarms.append(f"{name}: " + str([(f['term'], f['status'], f['found']) for f in r['findings'] if f['status'] != 'kept']))
        self.assertEqual(alarms, [], "\n".join(alarms))

    @classmethod
    def tearDownClass(cls):
        total_ok = sum(a for a, _ in cls.scores.values())
        total = sum(b for _, b in cls.scores.values())
        print("\n\nredline scorecard")
        for k in sorted(cls.scores):
            a, b = cls.scores[k]
            print(f"  {k:<42} {a:>4} / {b:<4} {'ok' if a == b else 'MISSES'}")
        print(f"  {'total':<42} {total_ok:>4} / {total}")


if __name__ == "__main__":
    unittest.main(verbosity=1)
