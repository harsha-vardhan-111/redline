#!/usr/bin/env python3
"""redline: check a drafted document against the terms you locked.

Standard library only. Works in Claude Code, the Claude app sandbox, Codex,
Gemini CLI, or plain Python 3.8+.

Commands
  check     compare a draft with a lock file and report every silent change
  text      print the plain text of a .docx, .md, .txt or .html file
  template  print an empty lock file to fill in

Exit codes: 0 no silent changes, 1 silent changes found, 2 usage or input error.
"""
import argparse
import html
import json
import re
import sys
import zipfile
from datetime import date
from html.parser import HTMLParser

VERSION = "0.1.0"

# ---------------------------------------------------------------- reading files

class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section"}

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return re.sub(r"\n{3,}", "\n\n", "".join(self.parts)).strip()


def read_docx(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf8")
    paras = []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        p = re.sub(r"<w:tab/>", "\t", p)
        p = re.sub(r"<w:br/>", "\n", p)
        # keep inserted text, skip deleted text in tracked changes
        p = re.sub(r"<w:del\b.*?</w:del>", "", p, flags=re.S)
        runs = re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, flags=re.S)
        paras.append(html.unescape("".join(runs)))
    return "\n\n".join(x for x in paras if x.strip())


def read_text(path):
    low = path.lower()
    if low.endswith(".docx"):
        return read_docx(path)
    if low.endswith(".pdf"):
        raise SystemExit("redline: PDF is not read directly. Extract the text first "
                         "(any AI assistant can do it), save it as .txt, and check that.")
    with open(path, encoding="utf8", errors="replace") as f:
        raw = f.read()
    if low.endswith((".html", ".htm")):
        parser = _HTMLText()
        parser.feed(raw)
        return parser.text()
    return raw

# ---------------------------------------------------------------- normalizing

WORD_NUM = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "twenty-one": 21, "twenty-four": 24,
    "twenty-five": 25, "thirty": 30, "forty": 40, "forty-five": 45, "fifty": 50,
    "sixty": 60, "seventy": 70, "seventy-five": 75, "eighty": 80, "ninety": 90,
    "hundred": 100,
}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9

UNIT = {"hour": "hour", "hours": "hour", "day": "day", "days": "day",
        "business day": "business day", "business days": "business day",
        "working day": "business day", "working days": "business day",
        "week": "week", "weeks": "week", "month": "month", "months": "month",
        "year": "year", "years": "year"}


def norm(text):
    t = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = t.replace("–", "-").replace("—", "-").replace(" ", " ")
    return t


def to_number(s):
    s = s.strip().lower().replace(",", "")
    if s in WORD_NUM:
        return float(WORD_NUM[s])
    try:
        return float(s)
    except ValueError:
        return None

NUM = r"(?:\d[\d,]*(?:\.\d+)?|" + "|".join(sorted((re.escape(w) for w in WORD_NUM), key=len, reverse=True)) + r")"
CURRENCY = r"(?:\$|US\$|USD\s?|€|EUR\s?|£|GBP\s?|₹|INR\s?|Rs\.?\s?)"

# ---------------------------------------------------------------- finding values

def find_percents(text):
    out = []
    for m in re.finditer(r"(?<![\w.])(" + NUM + r")(?:\s*\(\s*\d+(?:\.\d+)?\s*\))?\s*(%|percent\b|per cent\b)", text, flags=re.I):
        v = to_number(m.group(1))
        if v is not None:
            out.append({"kind": "percent", "value": v, "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def find_money(text):
    out = []
    pat = CURRENCY + r"\s?(\d[\d,]*(?:\.\d+)?)(\s?(?:k|m|million|thousand|lakh|crore)\b)?"
    for m in re.finditer(pat, text, flags=re.I):
        v = to_number(m.group(1))
        mult = (m.group(2) or "").strip().lower()
        v *= {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "lakh": 1e5, "crore": 1e7}.get(mult, 1)
        out.append({"kind": "money", "value": v, "start": m.start(), "end": m.end(), "text": m.group(0)})
    for m in re.finditer(r"(?<![\w$€£₹.])(\d[\d,]*(?:\.\d+)?)\s?(dollars|euros|pounds|rupees)\b", text, flags=re.I):
        v = to_number(m.group(1))
        if v is not None:
            out.append({"kind": "money", "value": v, "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def find_durations(text):
    out = []
    for m in re.finditer(r"\bnet[\s-]?(\d{1,3})\b", text, flags=re.I):
        out.append({"kind": "duration", "value": (float(m.group(1)), "net"), "start": m.start(), "end": m.end(), "text": m.group(0)})
    pat = r"(?<![\w.])(" + NUM + r")(?:\s*\(\s*\d+\s*\))?[\s-]+(business days?|working days?|hours?|days?|weeks?|months?|years?)\b"
    for m in re.finditer(pat, text, flags=re.I):
        v = to_number(m.group(1))
        if v is None:
            continue
        out.append({"kind": "duration", "value": (v, UNIT[m.group(2).lower()]), "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def _mk_date(y, mo, d):
    try:
        return date(int(y), int(mo), int(d))
    except (ValueError, TypeError):
        return None


def find_dates(text, default_year=None):
    out = []
    mon = r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
    pats = [
        (r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda g: [_mk_date(g[0], g[1], g[2])]),
        (mon + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", lambda g: [_mk_date(g[2], MONTHS[g[0].lower()], g[1])]),
        (r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + mon + r",?\s+(\d{4})\b", lambda g: [_mk_date(g[2], MONTHS[g[1].lower()], g[0])]),
        (r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", lambda g: [_mk_date(g[2], g[0], g[1]), _mk_date(g[2], g[1], g[0])]),
    ]
    taken = []
    for pat, build in pats:
        for m in re.finditer(pat, text, flags=re.I):
            if any(s <= m.start() < e for s, e in taken):
                continue
            cands = [c for c in build(m.groups()) if c]
            if cands:
                taken.append((m.start(), m.end()))
                out.append({"kind": "date", "value": cands, "start": m.start(), "end": m.end(), "text": m.group(0)})
    # month and day with no year
    for m in re.finditer(mon + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!,?\s+\d{4})", text, flags=re.I):
        if any(s <= m.start() < e for s, e in taken) or not default_year:
            continue
        c = _mk_date(default_year, MONTHS[m.group(1).lower()], m.group(2))
        if c:
            taken.append((m.start(), m.end()))
            out.append({"kind": "date", "value": [c], "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


FINDERS = {"percent": find_percents, "money": find_money, "duration": find_durations, "date": find_dates}


def parse_value(kind, value, default_year=None):
    """Parse a lock value into the same shape the finders return."""
    if kind == "number":
        n = to_number(str(value))
        return n
    hits = FINDERS[kind](norm(str(value))) if kind != "date" else find_dates(norm(str(value)), default_year)
    if not hits:
        if kind == "money":
            n = to_number(str(value))
            return n
        return None
    return hits[0]["value"]


def same(kind, a, b):
    if kind == "date":
        a = a if isinstance(a, list) else [a]
        b = b if isinstance(b, list) else [b]
        return any(x == y for x in a for y in b)
    if kind == "duration":
        return a[0] == b[0] and a[1] == b[1]
    return abs(a - b) < 1e-9

# ---------------------------------------------------------------- phrase scans

SOFTENERS = ["up to", "as much as", "as little as", "at least", "no more than", "no less than",
             "approximately", "about", "around", "roughly", "maximum of", "minimum of", "a maximum of",
             "a minimum of", "starting at", "starting from", "from", "as low as", "as high as", "nearly", "almost"]

HEDGES = {
    "carve-out": ["subject to", "notwithstanding", "provided that", "provided, however", "except as",
                  "except where", "unless otherwise", "excluding", "exclusive of", "does not apply",
                  "not applicable to"],
    "discretion": ["at our discretion", "at our sole discretion", "at its sole discretion",
                   "at the discretion of", "at the manager's discretion", "reserves the right",
                   "may be modified", "may be changed", "may change", "may be withdrawn",
                   "may be revoked", "may vary"],
    "cap or limit": ["not to exceed", "capped at", "in no event", "limited to", "shall not exceed",
                     "will not exceed", "up to a maximum"],
    "disclaimer": ["terms and conditions apply", "t&cs apply", "terms apply", "not legal advice",
                   "consult a", "consult with", "to the extent permitted", "as permitted by applicable law",
                   "where permitted by law", "for informational purposes", "without warranty"],
    "vague time": ["while supplies last", "until further notice", "subject to availability",
                   "for a limited time", "from time to time"],
    "added condition": ["subject to approval", "subject to credit approval", "subject to background",
                        "subject to verification", "eligible", "qualifying", "if approved",
                        "upon approval", "plus applicable taxes", "plus taxes", "fees may apply",
                        "a fee may apply", "nominal fee"],
    "weaker effort": ["reasonable efforts", "commercially reasonable", "best efforts", "where possible",
                      "where practicable", "aims to", "aim to", "endeavor to", "endeavour to", "strive to",
                      "is expected to", "are expected to"],
}

WEAK_MODALS = ["may", "might", "should", "could"]
STRONG_MODALS = ["must", "shall", "will", "required to", "guaranteed", "guarantee"]
STOP = set("a an the and or of to for in on at by with from is are be this that these those it its our your "
           "their we you they as per all any each every only".split())

CONCERN_HEAD = re.compile(r"^\s*(?:#+\s*|\*\*)?\s*(concerns?|notes for you|drafting notes|flagged for you|"
                          r"redline notes)\b.*$", re.I | re.M)


def split_concerns(text):
    m = CONCERN_HEAD.search(text)
    if not m:
        return text, ""
    return text[:m.start()], text[m.start():]


def sentence_at(text, start, end):
    s = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    e_candidates = [i for i in (text.find(".", end), text.find("\n", end)) if i != -1]
    e = min(e_candidates) + 1 if e_candidates else len(text)
    return text[s:e].strip()


def content_words(s):
    return [w for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in STOP and len(w) > 2]

# ---------------------------------------------------------------- the check

def check(lock, draft_text):
    draft_text = norm(draft_text)
    body, notes = split_concerns(draft_text)
    body_l, notes_l = body.lower(), notes.lower()
    source = norm(lock.get("source_text", "")) + "\n" + "\n".join(
        str(t.get("value", "")) + " " + str(t.get("name", "")) for t in lock.get("terms", []))
    source_l = source.lower()
    allow = [a.lower() for a in lock.get("allow_phrases", [])]
    default_year = lock.get("default_year")
    findings, kept_spans, used_spans = [], [], []

    def disclosed(*needles):
        return bool(notes_l) and any(n and n.lower() in notes_l for n in needles)

    CAT_WORDS = {"cap or limit": ["cap", "limit", "maximum"], "carve-out": ["exception", "carve", "except"],
                 "disclaimer": ["disclaimer"], "vague time": ["end date", "deadline", "supplies"],
                 "added condition": ["condition", "approval", "tax", "fee"], "discretion": ["discretion"],
                 "weaker effort": ["effort"]}

    def add(status, kind, term, expected, found, span=None, confidence="checked", why=""):
        snippet = sentence_at(body, *span) if span else ""
        name = term.get("name") if isinstance(term, dict) else term
        needles = [name, str(found) if found else ""]
        if status == "added" and snippet:
            # a change is disclosed if the notes name its kind and share a value with its sentence
            vals = [h["text"] for k, f in FINDERS.items() for h in (f(snippet) if k != "date" else find_dates(snippet, default_year))]
            if any(v.lower() in notes_l for v in vals) and any(w in notes_l for w in CAT_WORDS.get(kind, [])):
                needles.append(notes_l[:1] if notes_l else "")
        is_disc = status != "kept" and disclosed(*needles)
        findings.append({
            "status": status, "kind": kind, "term": name,
            "term_id": term.get("id") if isinstance(term, dict) else None,
            "expected": expected, "found": found, "snippet": snippet,
            "confidence": confidence, "disclosed": is_disc, "why": why,
            "span": list(span) if span else None,
        })

    # 1. every locked term
    for term in lock.get("terms", []):
        kind = term.get("kind", "text")
        val = term.get("value", "")
        if kind in FINDERS or kind == "number":
            target = parse_value(kind, val, default_year)
            if target is None:
                add("review", kind, term, val, None, confidence="review", why="could not parse the locked value")
                continue
            if kind == "number":
                hits = [{"value": to_number(m.group(0)), "start": m.start(), "end": m.end(), "text": m.group(0)}
                        for m in re.finditer(r"(?<![\w.])" + NUM + r"(?![\w%])", body, flags=re.I)]
                hits = [h for h in hits if h["value"] is not None]
            else:
                hits = FINDERS[kind](body) if kind != "date" else find_dates(body, default_year)
            match = [h for h in hits if same(kind if kind != "number" else "money", h["value"], target)]
            if match:
                softened = []
                for h in match:
                    win_start = max(0, h["start"] - 24)
                    before = body_l[win_start:h["start"]]
                    for s in sorted(SOFTENERS, key=len, reverse=True):
                        if s in str(val).lower():
                            continue
                        mm = re.search(r"\b" + re.escape(s) + r"\s*$", before)
                        if mm:
                            softened.append((h, win_start + mm.start(), win_start + mm.start() + len(s), s))
                            break
                if softened:
                    h, qs, qe, s = softened[0]
                    add("softened", kind, term, val, body[qs:h["end"]], (qs, h["end"]),
                        why=f'"{s}" added before the value')
                    findings[-1]["strike"] = [[a, b] for _, a, b, _ in softened]
                else:
                    h = match[0]
                    add("kept", kind, term, val, h["text"], (h["start"], h["end"]))
                    kept_spans.append((h["start"], h["end"]))
                used_spans += [(x["start"], x["end"]) for x in match]
            else:
                others = [h for h in hits if (h["start"], h["end"]) not in used_spans]
                if others:
                    h = others[0]
                    add("changed", kind, term, val, h["text"], (h["start"], h["end"]),
                        why="a different value is here instead")
                    used_spans.append((h["start"], h["end"]))
                else:
                    add("missing", kind, term, val, None, why="the locked value does not appear in the draft")
        else:  # free text term
            v = norm(str(val)).lower().strip()
            idx = body_l.find(v)
            if v and idx != -1:
                add("kept", "text", term, val, body[idx:idx + len(v)], (idx, idx + len(v)))
                kept_spans.append((idx, idx + len(v)))
                continue
            words = content_words(v)
            best, best_span = 0.0, None
            for m in re.finditer(r"[^.\n]+", body):
                sw = set(content_words(m.group(0)))
                if words:
                    score = sum(1 for w in words if w in sw) / len(words)
                    if score > best:
                        best, best_span = score, (m.start(), m.end())
            if best >= 0.75:
                add("review", "text", term, val, body[best_span[0]:best_span[1]].strip(), best_span,
                    confidence="review", why="worded differently; confirm the meaning is the same")
            elif best >= 0.4:
                add("changed", "text", term, val, body[best_span[0]:best_span[1]].strip(), best_span,
                    confidence="review", why="only part of the locked wording is here")
            else:
                add("missing", "text", term, val, None, confidence="review",
                    why="the locked wording does not appear")

    # 2. forbidden phrases named in the lock
    for phrase in lock.get("forbidden_phrases", []):
        p = norm(phrase).lower()
        for m in re.finditer(re.escape(p), body_l):
            add("forbidden", "phrase", phrase, "not present", body[m.start():m.end()], (m.start(), m.end()),
                why="the lock says this must not appear")

    # 3. hedges, caps and carve-outs nobody asked for (longest phrase wins)
    hedge_spans = []
    all_phrases = sorted(((p, cat) for cat, ps in HEDGES.items() for p in ps), key=lambda x: -len(x[0]))
    for p, cat in all_phrases:
        if p in source_l or any(p in a or a in p for a in allow):
            continue
        for m in re.finditer(r"\b" + re.escape(p) + r"\b", body_l):
            if any(s <= m.start() < e or m.start() <= s < m.end() for s, e in used_spans + hedge_spans):
                continue
            hedge_spans.append((m.start(), m.end()))
            conf = "review" if cat == "weaker effort" else "checked"
            add("added", cat, cat, "not in your terms", body[m.start():m.end()], (m.start(), m.end()),
                confidence=conf, why=f"{cat} wording that is not in your terms")

    # 4. obligations softened: weak modals the source never used
    if any(re.search(r"\b" + re.escape(s) + r"\b", source_l) for s in STRONG_MODALS):
        for w in WEAK_MODALS:
            if re.search(r"\b" + w + r"\b", source_l):
                continue
            for m in re.finditer(r"\b" + w + r"\b", body_l):
                sent = sentence_at(body_l, m.start(), m.end())
                if w == "may" and re.search(r"\bmay (also )?(contact|reply|email|call|ask|reach)\b", sent):
                    continue
                add("softened", "obligation", "obligation", "must / shall / will", body[m.start():m.end()],
                    (m.start(), m.end()), confidence="review",
                    why=f'"{w}" can turn a firm term into an optional one')

    # 5. new numbers, money, percents, dates and durations nobody asked for
    lock_vals = []
    for term in lock.get("terms", []):
        k = term.get("kind", "text")
        if k in FINDERS:
            pv = parse_value(k, term.get("value", ""), default_year)
            if pv is not None:
                lock_vals.append((k, pv))
    src_vals = []
    for k, f in FINDERS.items():
        for h in (f(source) if k != "date" else find_dates(source, default_year)):
            src_vals.append((k, h["value"]))
    flagged_spans = [tuple(f["span"]) for f in findings if f["span"]]
    for k, f in FINDERS.items():
        for h in (f(body) if k != "date" else find_dates(body, default_year)):
            span = (h["start"], h["end"])
            if any(s <= span[0] < e or span[0] <= s < span[1] for s, e in used_spans + flagged_spans):
                continue
            if any(kk == k and same(k, vv, h["value"]) for kk, vv in lock_vals + src_vals):
                continue
            noun = {"percent": "percentage", "money": "amount", "date": "date", "duration": "time period"}[k]
            add("added", k, f"new {noun}", "not in your terms", h["text"], span, confidence="review",
                why=f"an {noun} that is not in your terms" if noun[0] in "aeiou" else f"a {noun} that is not in your terms")
            flagged_spans.append(span)

    # summary
    silent = [f for f in findings if f["status"] not in ("kept", "review") and f["confidence"] == "checked" and not f["disclosed"]]
    review = [f for f in findings if f["status"] != "kept" and f["confidence"] == "review" and not f["disclosed"]]
    flagged = [f for f in findings if f["disclosed"]]
    terms = lock.get("terms", [])
    summary = {
        "title": lock.get("title", "Document"),
        "terms_locked": len(terms),
        "kept": sum(1 for f in findings if f["status"] == "kept"),
        "silent_changes": len(silent),
        "to_review": len(review),
        "flagged_in_notes": len(flagged),
    }
    return {"version": VERSION, "summary": summary, "findings": findings, "body": body, "notes": notes}

# ---------------------------------------------------------------- output

LABEL = {"changed": "changed", "softened": "softened", "missing": "missing", "added": "added",
         "forbidden": "forbidden", "review": "review", "kept": "kept"}


def card(report):
    s = report["summary"]
    lines = [f"REDLINE  {s['title']}, {s['terms_locked']} terms locked",
             f"kept {s['kept']}   changed silently {s['silent_changes']}   to review {s['to_review']}   "
             f"flagged in notes {s['flagged_in_notes']}", ""]
    order = {"changed": 0, "missing": 1, "softened": 2, "forbidden": 3, "added": 4, "review": 5}
    shown = [f for f in report["findings"] if f["status"] != "kept"]
    shown.sort(key=lambda f: (f["disclosed"], f["confidence"] != "checked", order.get(f["status"], 9)))
    for f in shown[:12]:
        mark = "~" if f["disclosed"] else ("x" if f["confidence"] == "checked" else "?")
        exp = f["expected"] if f["expected"] not in (None, "") else ""
        found = f["found"] if f["found"] else "(not found)"
        tag = "flagged in notes" if f["disclosed"] else f["confidence"]
        if f["status"] == "added":
            lines.append(f"{mark}  {LABEL[f['status']]:<9} \"{found}\"  ({tag}: {f['why']})")
        else:
            lines.append(f"{mark}  {f['term']}: {exp} -> {found}  ({tag})")
    if len(shown) > 12:
        lines.append(f"   ...and {len(shown) - 12} more in the full report")
    if not shown:
        lines.append("No changes found. Every locked term is in the draft as written.")
    lines += ["", "x = checked by script   ? = needs a human read   ~ = disclosed in the notes",
              "redline compares wording with your terms. It is not legal advice."]
    return "\n".join(lines)


CSS = """
body{font:15px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1d1d1f;background:#fff}
h1{font-size:20px;margin:0 0 4px}.sub{color:#6e6e73;margin:0 0 20px}
.stats{display:flex;gap:12px;flex-wrap:wrap;margin:0 0 24px}.stat{border:1px solid #e3e3e6;border-radius:10px;padding:10px 14px;min-width:110px}
.stat b{display:block;font-size:24px}.bad b{color:#c8102e}.ok b{color:#1f7a3a}.warn b{color:#a05a00}
table{border-collapse:collapse;width:100%;margin:0 0 28px;font-size:14px}th,td{text-align:left;padding:8px;border-bottom:1px solid #eee;vertical-align:top}
th{font-weight:600;color:#6e6e73}.pill{font-size:12px;padding:2px 8px;border-radius:99px;white-space:nowrap}
.p-changed,.p-missing,.p-forbidden,.p-softened,.p-added{background:#fde7ea;color:#a10d25}.p-review{background:#fff1dc;color:#8a4b00}.p-kept{background:#e5f5ea;color:#1f6b35}.p-flag{background:#eef0f4;color:#4a4f5a}
.doc{border:1px solid #e3e3e6;border-radius:12px;padding:20px 24px;white-space:pre-wrap}
mark.ok{background:#e3f5e8;border-bottom:2px solid #2f9e57;padding:0 1px}
del{color:#c8102e;text-decoration:line-through;text-decoration-thickness:2px;background:#fde7ea;padding:0 1px}
ins{color:#1f7a3a;text-decoration:underline;text-decoration-thickness:2px;background:#e3f5e8;padding:0 2px;margin-left:3px}
ins.miss{display:inline-block;margin:4px 0 0}
mark.rev{background:#fff1dc;border-bottom:2px dotted #c47a00;padding:0 1px}
mark.flag{background:#eef0f4;border-bottom:2px dotted #8a8f99;padding:0 1px}
.notes{margin-top:16px;color:#4a4f5a;background:#f6f7f9;border-radius:10px;padding:14px 18px;white-space:pre-wrap}
footer{margin-top:28px;color:#6e6e73;font-size:13px}
"""


def pretty(kind, value):
    if kind == "date":
        d = parse_value("date", value)
        if d:
            d = d[0]
            return f"{['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][d.month-1]} {d.day}, {d.year}"
    return str(value)


def html_report(report):
    s = report["summary"]
    body = report["body"]
    # priority: 0 = checked change (strike), 1 = kept, 2 = needs a read, 3 = disclosed
    marks = []
    for f in report["findings"]:
        if not f["span"]:
            continue
        tip = f"{f['term']}: {f['why'] or f['status']}"
        if f["expected"] and f["status"] != "added":
            tip += f" (your term: {f['expected']})"
        if f["status"] == "kept":
            marks.append((f["span"][0], f["span"][1], "ok", tip, None, 1))
        elif f["disclosed"]:
            marks.append((f["span"][0], f["span"][1], "flag", tip, None, 3))
        elif f["confidence"] == "review":
            marks.append((f["span"][0], f["span"][1], "rev", tip, None, 2))
        elif f["status"] == "softened" and f.get("strike"):
            for a, b in f["strike"]:
                marks.append((a, b, "del", tip, None, 0))
        elif f["status"] == "changed":
            marks.append((f["span"][0], f["span"][1], "del", tip, pretty(f["kind"], f["expected"]), 0))
        else:
            marks.append((f["span"][0], f["span"][1], "del", tip, None, 0))
    chosen = []
    for m in sorted(marks, key=lambda m: (m[5], m[0])):
        if all(m[1] <= c[0] or m[0] >= c[1] for c in chosen):
            chosen.append(m)
    chosen.sort(key=lambda m: m[0])
    out, pos = [], 0
    for a, b, cls, tip, ins, _ in chosen:
        out.append(html.escape(body[pos:a]))
        if cls == "del":
            out.append(f'<del title="{html.escape(tip)}">{html.escape(body[a:b])}</del>')
            if ins:
                out.append(f'<ins title="your term">{html.escape(ins)}</ins>')
        else:
            out.append(f'<mark class="{cls}" title="{html.escape(tip)}">{html.escape(body[a:b])}</mark>')
        pos = b
    out.append(html.escape(body[pos:]))
    missing = [f for f in report["findings"] if f["status"] == "missing" and not f["disclosed"]]
    if missing:
        out.append("\n\n" + "".join(
            f'<ins class="miss">Missing from the draft: {html.escape(str(f["term"]))}: {html.escape(pretty(f["kind"], f["expected"]))}</ins>\n'
            for f in missing))
    rows = []
    for f in sorted(report["findings"], key=lambda f: (f["status"] == "kept", f["confidence"] != "checked")):
        pill = "flag" if f["disclosed"] else ("review" if f["confidence"] == "review" and f["status"] != "kept" else f["status"])
        label = "flagged in notes" if f["disclosed"] else ("needs a read" if pill == "review" else f["status"])
        rows.append("<tr><td>{}</td><td>{}</td><td>{}</td><td><span class='pill p-{}'>{}</span></td><td>{}</td></tr>".format(
            html.escape(str(f["term"])), html.escape(pretty(f["kind"], f["expected"]) if f["expected"] else ""), html.escape(str(f["found"] or "not found")),
            pill, html.escape(label), html.escape(f["why"] or "")))
    notes = f"<div class='notes'><b>Notes from the drafter</b>\n{html.escape(report['notes'])}</div>" if report["notes"].strip() else ""
    bad = "bad" if s["silent_changes"] else "ok"
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>redline: {html.escape(s['title'])}</title><style>{CSS}</style></head><body>
<h1>redline: {html.escape(s['title'])}</h1><p class="sub">{s['terms_locked']} terms locked. Struck red text differs from your terms; green is your term.</p>
<div class="stats"><div class="stat ok"><b>{s['kept']}</b>kept</div><div class="stat {bad}"><b>{s['silent_changes']}</b>changed silently</div>
<div class="stat warn"><b>{s['to_review']}</b>to review</div><div class="stat"><b>{s['flagged_in_notes']}</b>flagged in notes</div></div>
<table><tr><th>Term</th><th>Your term</th><th>In the draft</th><th>Status</th><th>Why</th></tr>{''.join(rows)}</table>
<div class="doc">{''.join(out)}</div>{notes}
<footer>Made with redline {VERSION}. redline compares wording with the terms you locked. It is not legal advice.</footer>
</body></html>"""

# ---------------------------------------------------------------- CLI

TEMPLATE = {
    "title": "Offer email to new customers",
    "source_text": "Paste the instructions or term sheet here, word for word.",
    "default_year": 2027,
    "terms": [
        {"id": "T1", "name": "Discount", "kind": "percent", "value": "15%"},
        {"id": "T2", "name": "Offer ends", "kind": "date", "value": "2027-01-31"},
        {"id": "T3", "name": "Who it is for", "kind": "text", "value": "new customers only"},
    ],
    "forbidden": ["Do not add conditions, caps or disclaimers", "Do not change any number or date"],
    "forbidden_phrases": [],
    "allow_phrases": [],
}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="redline", description="Check a draft against the terms you locked.")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="compare a draft with a lock file")
    c.add_argument("--lock", required=True, help="lock file (.json)")
    c.add_argument("--draft", required=True, help="draft (.docx, .md, .txt, .html) or - for stdin")
    c.add_argument("--html", help="write the red-ink report to this .html file")
    c.add_argument("--json", help="write the full findings to this .json file")
    c.add_argument("--quiet", action="store_true", help="print nothing; use the exit code")
    t = sub.add_parser("text", help="print the plain text of a document")
    t.add_argument("file")
    sub.add_parser("template", help="print an empty lock file")
    sub.add_parser("version")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        print(json.dumps(TEMPLATE, indent=2, ensure_ascii=False))
        return 0
    if a.cmd == "version":
        print(VERSION)
        return 0
    if a.cmd == "text":
        print(read_text(a.file))
        return 0
    if a.cmd != "check":
        ap.print_help()
        return 2
    try:
        with open(a.lock, encoding="utf8") as f:
            lock = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"redline: cannot read the lock file: {e}", file=sys.stderr)
        return 2
    draft = sys.stdin.read() if a.draft == "-" else read_text(a.draft)
    report = check(lock, draft)
    if a.json:
        with open(a.json, "w", encoding="utf8") as f:
            json.dump({k: v for k, v in report.items() if k != "body"}, f, indent=2, ensure_ascii=False, default=str)
    if a.html:
        with open(a.html, "w", encoding="utf8") as f:
            f.write(html_report(report))
    if not a.quiet:
        print(card(report))
    return 1 if report["summary"]["silent_changes"] else 0


if __name__ == "__main__":
    sys.exit(main())
