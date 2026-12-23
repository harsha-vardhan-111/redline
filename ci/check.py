"""Run the shipped checker on tracked documents. No draft content in log messages."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/redline/scripts"))
import redline as engine

SUFFIX = ".redline.json"


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf-8").split("\0")


def annotate(path, text, line=1, level="error"):
    safe = path.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    safe = safe.replace(":", "%3A").replace(",", "%2C")
    print(f"::{level} file={safe},line={line}::{text}")


def main():
    policy = os.environ.get("REDLINE_POLICY", "review")
    base = os.environ.get("REDLINE_BASE")
    if policy not in ("critical", "review"):
        return 2
    failed = False
    changes = os.environ.get("REDLINE_LOCK_CHANGES", "block")
    if changes not in ("block", "warn"):
        return 2
    if base:
        if not re.fullmatch("[a-f0-9]{40}", base):
            return 2
        for path in git("diff", "--no-renames", "--name-only", "--diff-filter=MDT", "-z", base,
                        "HEAD", "--", "*" + SUFFIX):
            if path:
                failed |= changes == "block"
                annotate(path, "Approved lock changed or removed. Review the baseline separately.",
                         level="error" if changes == "block" else "warning")
    locks = sorted(p for p in git("ls-files", "-z", "--", "*" + SUFFIX) if p)
    if not locks:
        print("::error::No tracked .redline.json locks found")
        return 2
    output = Path("redline-reports")
    if output.exists() or output.is_symlink():
        print("::error::The report directory must be absent before running the action")
        return 2
    output.mkdir()
    for lock in locks:
        doc = lock[:-len(SUFFIX)]
        try:
            if not all(Path(p).is_file() and not Path(p).is_symlink() for p in (lock, doc)):
                raise ValueError("Missing document or unsupported link")
            report = engine.check(engine._load_lock(lock), engine.read_text(doc))
            failed |= bool(engine.decision(report, policy))
            name = hashlib.sha256(doc.encode()).hexdigest()[:16]
            (output / (name + ".html")).write_text(engine.html_report(report), encoding="utf-8")
            for f in report["findings"]:
                if f["status"] == "kept":
                    continue
                line = 1
                if f["span"] and doc.lower().endswith((".md", ".txt")):
                    line += report["body"].count("\n", 0, f["span"][0])
                critical = f["confidence"] == "checked" and not f["disclosed"]
                level = "error" if critical or policy == "review" else "warning"
                label = "disclosed" if f["disclosed"] else f["status"]
                annotate(doc, f"Redline {label} ({f['kind']}). See {name}.html", line, level)
        except (engine.RedlineError, OSError, ValueError):
            annotate(lock, "Cannot check this lock and document. Run redline check locally for details.")
            failed = True
    print(f"Checked {len(locks)} document(s).")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
