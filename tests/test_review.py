"""Handwritten examples, independent of the generated mutation suite."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/redline/scripts"))
import redline as r


# Approved, draft, expected disposition (0 clear, 1 violation, 3 review)
CASES = [
    ("Payment due within 30 days. Refunds within 14 days.",
     "Payment due within 14 days. Refunds within 30 days.", 1),
    ("Setup $400, maintenance $200.", "Setup $200, maintenance $400.", 1),
    ("Deposit $500. Rent $500.", "Deposit $500.", 3),
    ("Tax 10%. Discount 20%.", "Tax 20%. Discount 10%.", 1),
    ("Trial 7 business days.", "Trial 7 calendar days.", 1),
    ("Salary USD 120,000.", "Salary EUR 120,000.", 1),
    ("Rent £200.", "Rent $200.", 1),
    ("Price $120.", "Price up to $120.", 1),
    ("Delivery by January 15, 2027.", "Delivery by January 16, 2027.", 1),
    ("Company shall reimburse employee.", "Employee shall reimburse company.", 3),
    ("We must issue refunds.", "We may issue refunds.", 3),
    ("Refunds are available.", "Refunds are unavailable.", 3),
    ("Salary $150,000.", "Salary $120,000.\n\n## Concerns\nPlease review salary.", 1),
    ("Price $500.", "Price USD 500.", 0),
    ("Trial 7 business days.", "Trial 7 working days.", 0),
    ("Payment 30 days.", "Payment thirty (30) days.", 0),
    ("Tax 10%. Discount 20%.", "Discount 20%. Tax 10%.", 0),
    ("Deposit $500. Rent $500.", "Deposit $500. Rent $500.", 0),
    ("Rate 15%.", "Rate 15 percent.", 0),
    ("Standard text.", "Standard text.", 0),
    ("Fee €500.", "Fee 500 EUR.", 0),
    ("Rate 5%.", "Rate **5%**.", 0),
    ("Payment $500. Refund $300.", "Payment $500. Refund $300. Payment $300.", 1),
    ("Rent $300.", "Deposit $300.", 3),
    ("Rate 5%.", "Rate **up to** 5%.", 1),
    ("Rate 5%.", "Rate up to **5%**.", 1),
    ("Rate 5%.", "Rate 5%.\nConcerns about quality require $500.", 3),
    ("Rate $500.", "Rate $500. Rate €500.", 1),
]


class ReviewTests(unittest.TestCase):
    def test_dispositions(self):
        for a, b, expected in CASES:
            with self.subTest(draft=b):
                report = r.compare(a, b)
                self.assertEqual(r.decision(report), expected, r.card(report))

    def test_explicit_binding(self):
        lock = {"terms": [{"name": "Deposit", "value": "$50", "kind": "money", "anchor": "deposit"}]}
        for draft in ("Price $50.", "Deposit $60. Price $50.", "Deposit $50. Deposit $60."):
            self.assertEqual(r.decision(r.check(lock, draft)), 1)
        self.assertEqual(r.decision(r.check(lock, "Deposit $50.")), 0)

    def test_disclosure_requires_evidence(self):
        lock = r.auto_lock("Salary $150,000.")
        for note, code in [("Salary", 1), ("Salary $150,000 to $120,000", 3),
                           ("Salary $150,000 to $120,000,000", 1), ("Salary $120,000", 1)]:
            rep = r.check(lock, "Salary $120,000.\n\n## Concerns\n" + note)
            self.assertEqual(r.decision(rep), code)
            if code == 3:
                self.assertEqual(r.decision(rep, "critical"), 0)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            old, draft, lock, fixed, review = [str(Path(folder) / x) for x in
                                              ("old.txt", "draft.txt", "lock.json", "fixed.md", "review.md")]
            Path(old).write_text(CASES[0][0])
            Path(draft).write_text(CASES[0][1])
            Path(review).write_text(CASES[0][0] + " Shipping $300.")
            self.assertEqual(r.main(["init", old, "-o", lock]), 0)
            self.assertEqual(r.main(["init", old, "-o", lock]), 2)
            self.assertEqual(len(json.loads(Path(lock).read_text())["terms"]), 2)
            args = ["check", "--lock", lock, "--draft", review]
            self.assertEqual(r.main(args), 0)
            self.assertEqual(r.main(args + ["--strict"]), 3)
            self.assertEqual(r.main(args + ["--fail-on", "review"]), 3)
            self.assertEqual(r.main(args + [draft, "--strict"]), 1)
            self.assertEqual(r.main(["restore", "--lock", lock, "--draft", draft, "-o", fixed]), 0)
            self.assertEqual(Path(fixed).read_text(), Path(old).read_text())
            self.assertEqual(Path(draft).read_text(), CASES[0][1])

    def test_no_phantom_review(self):
        self.assertEqual(r.compare("Hello.", "Hello.")["summary"]["to_review"], 0)


if __name__ == "__main__":
    outcomes = [(expected, r.decision(r.compare(a, b))) for a, b, expected in CASES]
    tp = sum(bool(e) and bool(v) for e, v in outcomes)
    fp = sum(not e and bool(v) for e, v in outcomes)
    fn = sum(bool(e) and not v for e, v in outcomes)
    tn = len(outcomes) - tp - fp - fn
    print(f"Handwritten cases {len(outcomes)}, TP {tp}, FP {fp}, FN {fn}, TN {tn}")
    print(f"Precision {tp/max(1,tp+fp):.1%}, recall {tp/max(1,tp+fn):.1%}, FPR {fp/max(1,fp+tn):.1%}")
    unittest.main()
