import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio.server import review


class StudioTests(unittest.TestCase):
    def test_restore_and_recheck(self):
        old = "🧾 Payment due in 30 days. Refunds in 14 days."
        draft = "🧾 Payment due in 14 days. Refunds in 30 days."
        for count in (2, 1):
            data = review({"old": old, "new": draft})
            self.assertEqual(len(data["edits"]), count)
            a, b, value = data["edits"][0]
            draft = draft[:a] + value + draft[b:]
        self.assertEqual(draft, old)
        self.assertEqual(review({"old": old, "new": draft})["code"], 0)

    def test_escaped_report(self):
        result = review({"old": "Salary $500.", "new": "Salary $600. <script>alert(1)</script>"})
        self.assertNotIn("<script>", result["html"])

    def test_bad_input(self):
        for doc in [None, {}, {"old": "", "new": "abc"}, {"old": "a"*50001, "new": "b"}]:
            with self.assertRaises(ValueError):
                review(doc)
