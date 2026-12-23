#!/usr/bin/env python3
"""Run redline on every example: clean drafts must have 0 silent changes,
drifted drafts must catch what expected.json lists."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "skills", "redline", "scripts"))
import redline  # noqa: E402

failures = 0
NAMES = sorted(n for n in os.listdir(os.path.join(ROOT, "examples"))
               if os.path.isfile(os.path.join(ROOT, "examples", n, "lock.json")))
for name in NAMES:
    d = os.path.join(ROOT, "examples", name)
    lock = json.load(open(os.path.join(d, "lock.json"), encoding="utf8"))
    exp = json.load(open(os.path.join(d, "expected.json"), encoding="utf8"))
    clean = redline.check(lock, redline.read_text(os.path.join(d, "draft_clean.md")))
    drift = redline.check(lock, redline.read_text(os.path.join(d, "draft_drifted.md")))
    problems = []
    if redline.decision(clean) != 0 or redline.decision(drift) == 0:
        problems.append("strict mode should clear the clean copy and stop on the drifted draft")
    if clean["summary"]["silent_changes"]:
        problems.append("clean draft: %d silent changes (want 0): %s" % (
            clean["summary"]["silent_changes"],
            [(f["term"], f["found"]) for f in clean["findings"] if f["status"] not in ("kept", "review") and f["confidence"] == "checked"]))
    if clean["summary"]["kept"] < clean["summary"]["terms_locked"]:
        problems.append("clean draft: only %d of %d terms kept" % (clean["summary"]["kept"], clean["summary"]["terms_locked"]))
    hay = " | ".join("%s %s" % (f["term"], f["found"]) for f in drift["findings"] if f["status"] != "kept").lower()
    for c in exp.get("catch", []):
        if c.lower() not in hay:
            problems.append("drifted draft: did not catch %r" % c)
    if drift["summary"]["silent_changes"] < exp.get("min_silent", 0):
        problems.append("drifted draft: %d silent changes, want at least %d" % (drift["summary"]["silent_changes"], exp["min_silent"]))
    if "max_silent" in exp and drift["summary"]["silent_changes"] > exp["max_silent"]:
        problems.append("drifted draft: %d silent changes, want at most %d" % (drift["summary"]["silent_changes"], exp["max_silent"]))
    if drift["summary"]["flagged_in_notes"] < exp.get("min_flagged", 0):
        problems.append("drifted draft: %d flagged in notes, want at least %d" % (drift["summary"]["flagged_in_notes"], exp["min_flagged"]))
    status = "PASS" if not problems else "FAIL"
    s = drift["summary"]
    print("%s  %-22s clean: kept %d/%d, silent %d, review %d | drifted: silent %d, review %d, flagged %d" % (
        status, name, clean["summary"]["kept"], clean["summary"]["terms_locked"], clean["summary"]["silent_changes"],
        clean["summary"]["to_review"], s["silent_changes"], s["to_review"], s["flagged_in_notes"]))
    for p in problems:
        print("      - " + p)
    failures += bool(problems)
print("\n%d of %d examples passed" % (len(NAMES) - failures, len(NAMES)))
sys.exit(1 if failures else 0)
