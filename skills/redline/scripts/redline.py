#!/usr/bin/env python3
"""redline: check a drafted document against the terms you locked.

Standard library only, Python 3.8+. Runs anywhere the skill runs: Claude Code,
the Claude app sandbox, Codex, Cursor, Copilot, Gemini CLI, Windsurf, OpenCode,
or plain Python on macOS, Linux and Windows.

Commands
  init      extract a proposed lock from an approved document
  restore   propose contextual numeric edits in a new text file
  check     compare one or more drafts with a lock file
  compare   compare a new version with an approved old version (no lock needed)
  validate  check a lock file for mistakes
  text      print the plain text of a .docx, .odt, .md, .txt or .html file
  template  print an empty lock file to fill in

Exit codes: 0 no silent changes, 1 silent changes found, 2 usage or input error,
3 unresolved review or disclosure under strict policy.
"""
import argparse
from collections import Counter
import difflib
import html
import json
import os
import math
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from datetime import date
from html.parser import HTMLParser

VERSION = "0.4.0"
KINDS = ("percent", "money", "date", "duration", "number", "text")


class RedlineError(Exception):
    """A problem with the input that the user can fix."""

# ---------------------------------------------------------------- reading files

class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "td", "th"}
    SKIP = {"script", "style", "head", "del", "s", "strike", "template"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        hidden = ("hidden" in attr or (attr.get("aria-hidden") or "").lower() == "true"
                  or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden|line-through)",
                               attr.get("style") or "", re.I))
        if tag in {"meta", "input", "img", "link", "source", "area", "hr", "embed", "wbr", "col"}:
            return
        if tag != "br" and (self.skip or tag in self.SKIP or hidden):
            self.skip.append(tag)
        elif not self.skip and tag in self.BLOCK:
            self.parts.append(" " if tag in ("td", "th") else "\n")

    def handle_endtag(self, tag):
        if self.skip and tag in self.skip:
            while self.skip.pop() != tag:
                pass

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

    def text(self):
        return re.sub(r"\n{3,}", "\n\n", "".join(self.parts)).strip()


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _word_paragraphs(el):
    if el.tag in (_W + "del", _W + "moveFrom"):
        return
    if el.tag == _W + "tr" and el.find(_W + "trPr/" + _W + "del") is not None:
        return
    if el.tag == _W + "r":
        for style in ("vanish", "strike", "dstrike"):
            flag = el.find(_W + "rPr/" + _W + style)
            if flag is not None and flag.get(_W + "val") not in ("0", "false", "off"):
                return
    if el.tag == _W + "t":
        yield el.text or ""
    elif el.tag in (_W + "tab", _W + "br", _W + "cr"):
        yield "\t" if el.tag == _W + "tab" else "\n"
    elif el.tag == _W + "tr":
        yield " ".join("".join(_word_paragraphs(cell)).strip() for cell in el if cell.tag == _W + "tc")
        yield "\n\n"
    else:
        for child in el:
            yield from _word_paragraphs(child)
        if el.tag == _W + "p":
            yield "\n\n"


def read_docx(path):
    try:
        with zipfile.ZipFile(path) as z:
            parts = ["word/document.xml"] + sorted(n for n in z.namelist()
                     if re.fullmatch(r"word/(?:footnotes|endnotes|header\d*|footer\d*)\.xml", n))
            paras = ["".join(_word_paragraphs(ET.fromstring(z.read(name)))).strip() for name in parts]
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise RedlineError(f"{path} is not a readable .docx file ({e})")
    return "\n\n".join(paras)


_T = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"


def read_odt(path):
    try:
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read("content.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        raise RedlineError(f"{path} is not a readable .odt file ({e})")
    paras = []

    def text_of(el):
        out = [el.text or ""]
        for ch in el:
            if ch.tag == _T + "s":
                count = int(ch.get(_T + "c", "1"))
                if not 1 <= count <= 100000:
                    raise RedlineError("Invalid ODT space count")
                out.append(" " * count)
            elif ch.tag == _T + "tab":
                out.append("\t")
            elif ch.tag == _T + "line-break":
                out.append("\n")
            elif ch.tag != _T + "tracked-changes":
                out.append(text_of(ch))
            out.append(ch.tail or "")
        return "".join(out)

    def walk(el):
        for ch in el:
            if ch.tag == _T + "tracked-changes":
                continue  # deleted text lives here
            if ch.tag == "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}table-row":
                paras.append(" ".join(text_of(cell).strip() for cell in ch))
            elif ch.tag in (_T + "p", _T + "h"):
                t = text_of(ch)
                if t.strip():
                    paras.append(t)
            else:
                walk(ch)
    try:
        walk(root)
    except (ValueError, OverflowError) as e:
        raise RedlineError("Invalid ODT space count") from e
    return "\n\n".join(paras)


def read_text(path):
    low = path.lower()
    if not os.path.exists(path):
        raise RedlineError(f"file not found: {path}")
    if low.endswith(".docx"):
        return read_docx(path)
    if low.endswith(".odt"):
        return read_odt(path)
    if low.endswith(".pdf"):
        raise RedlineError("PDF is not read directly. Extract the text first (any AI assistant can do it), "
                           "save it as .txt, and check that.")
    if low.endswith((".doc", ".pages", ".rtf")):
        raise RedlineError("save the file as .docx, .odt or .txt first.")
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read()
    if "\x00" in raw:
        raise RedlineError("expected UTF-8 document text")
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
MON_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

UNIT = {"calendar day": "day", "calendar days": "day", "hour": "hour", "hours": "hour", "day": "day", "days": "day",
        "business day": "business day", "business days": "business day",
        "working day": "business day", "working days": "business day",
        "week": "week", "weeks": "week", "month": "month", "months": "month",
        "year": "year", "years": "year"}


def norm(text):
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("–", "-"),
                 ("—", "-"), ("‑", "-"), (" ", " "), (" ", " "), (" ", " "),
                 ("﻿", "")):
        t = t.replace(a, b)
    return t


def to_number(s):
    s = s.strip().lower().replace(",", "")
    if s in WORD_NUM:
        return float(WORD_NUM[s])
    if s in ("a", "an"):
        return 1.0
    try:
        value = float(s)
        return value if math.isfinite(value) else None
    except ValueError:
        return None


NUM = r"(?:\d+(?:,\d+)*(?:\.\d+)?|" + "|".join(sorted((re.escape(w) for w in WORD_NUM), key=len, reverse=True)) + r")"
CUR_PRE = r"(?:(?<!\w)(?:US\$|USD|EUR|GBP|INR|Rs\.?)|[$€£₹])"
MULT = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "mn": 1e6, "lakh": 1e5, "lakhs": 1e5,
        "crore": 1e7, "crores": 1e7, "bn": 1e9, "billion": 1e9}
MULT_RE = r"(?:\s?(?:k|m|mn|bn|million|billion|thousand|lakhs?|crores?)\b)"

# ---------------------------------------------------------------- finding values


class _Coverage:
    """Index half-open character ranges without rescanning all prior matches."""

    def __init__(self, text):
        self.used = bytearray(len(text))

    def mark(self, start, end):
        self.used[start:end] = b"\x01" * (end - start)

    def overlaps(self, start, end):
        return self.used.find(b"\x01", start, end) >= 0


def find_percents(text):
    out = []
    pat = r"(?<![\w.])(" + NUM + r")(?:\s*\(\s*\d+(?:\.\d+)?\s*\))?\s*(%|percent\b|per cent\b|pct\b)"
    for m in re.finditer(pat, text, flags=re.I):
        v = to_number(m.group(1))
        if v is not None:
            out.append({"kind": "percent", "value": v, "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def find_money(text):
    out, spans = [], _Coverage(text)

    def push(m, num, mult):
        v = to_number(num)
        if v is None:
            return
        v *= MULT.get((mult or "").strip().lower(), 1)
        if not math.isfinite(v):
            raise RedlineError("money value too large")
        span = (m.start(), m.end())
        if not spans.overlaps(*span):
            spans.mark(*span)
            out.append({"kind": "money", "value": v, "start": m.start(), "end": m.end(), "text": m.group(0).strip()})

    for m in re.finditer(CUR_PRE + r"\s?(\d+(?:,\d+)*(?:\.\d+)?)(" + MULT_RE + r")?", text, flags=re.I):
        push(m, m.group(1), m.group(2))
    suf = r"(?<![\w.$€£₹])(\d+(?:,\d+)*(?:\.\d+)?)(" + MULT_RE + r")?\s?(?:USD|INR|EUR|GBP|dollars|euros|pounds|rupees|rs\.?)(?![\w])"
    for m in re.finditer(suf, text, flags=re.I):
        push(m, m.group(1), m.group(2))
    for m in re.finditer(r"(?<![\w.$€£₹])(\d+(?:,\d+)*(?:\.\d+)?)\s?(€|£)", text):
        push(m, m.group(1), None)
    return out


def find_durations(text):
    out = []
    for m in re.finditer(r"\bnet[\s-]?(\d{1,3})\b(?:[ \t]+days?\b)?", text, flags=re.I):
        out.append({"kind": "duration", "value": (float(m.group(1)), "net"), "start": m.start(), "end": m.end(),
                    "text": m.group(0), "weak": False})
    net = _Coverage(text)
    for h in out:
        net.mark(h["start"], h["end"])
    pat = (r"(?<![\w.])(" + NUM + r"|an?)(?:\s*\(\s*\d+\s*\))?[\s-]+"
           r"(business days?|working days?|calendar days?|hours?|days?|weeks?|months?|years?)\b")
    for m in re.finditer(pat, text, flags=re.I):
        v = to_number(m.group(1))
        if v is None:
            continue
        if net.overlaps(m.start(), m.start() + 1):
            continue
        out.append({"kind": "duration", "value": (v, UNIT[m.group(2).lower()]), "start": m.start(), "end": m.end(),
                    "text": m.group(0), "weak": m.group(1).lower() in ("a", "an")})
    return out


def _mk_date(y, mo, d):
    try:
        return date(int(y), int(mo), int(d))
    except (ValueError, TypeError):
        return None


def find_dates(text, default_year=None):
    out, taken = [], _Coverage(text)
    mon = r"(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
    pats = [
        (r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda g: [_mk_date(g[0], g[1], g[2])]),
        (r"\b(\d{4})/(\d{1,2})/(\d{1,2})\b", lambda g: [_mk_date(g[0], g[1], g[2])]),
        (r"\b" + mon + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", lambda g: [_mk_date(g[2], MONTHS[g[0].lower()], g[1])]),
        (r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + mon + r",?\s+(\d{4})\b", lambda g: [_mk_date(g[2], MONTHS[g[1].lower()], g[0])]),
        (r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", lambda g: [_mk_date(g[2], g[0], g[1]), _mk_date(g[2], g[1], g[0])]),
        (r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", lambda g: [_mk_date(g[2], g[1], g[0]), _mk_date(g[2], g[0], g[1])]),
        (r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b", lambda g: [_mk_date(g[2], g[0], g[1]), _mk_date(g[2], g[1], g[0])]),
    ]
    for pat, build in pats:
        for m in re.finditer(pat, text, flags=re.I):
            if taken.overlaps(*m.span()):
                continue
            cands = [c for c in build(m.groups()) if c]
            if cands:
                taken.mark(*m.span())
                out.append({"kind": "date", "value": cands, "start": m.start(), "end": m.end(), "text": m.group(0)})
    if default_year:
        no_year = [
            (r"\b" + mon + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!,?\s+\d{4})", lambda g: (MONTHS[g[0].lower()], g[1])),
            (r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + mon + r"\b(?!,?\s+\d{4})", lambda g: (MONTHS[g[1].lower()], g[0])),
        ]
        for pat, md in no_year:
            for m in re.finditer(pat, text, flags=re.I):
                if taken.overlaps(*m.span()):
                    continue
                mo, d = md(m.groups())
                c = _mk_date(default_year, mo, d)
                if c:
                    taken.mark(*m.span())
                    out.append({"kind": "date", "value": [c], "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def find_numbers(text):
    out = []
    for m in re.finditer(r"(?<![\w.$€£₹/:-])(\d+(?:,\d+)*(?:\.\d+)?)(?![\w%$€£₹/:]|\.\d|-\w)", text):
        v = to_number(m.group(1))
        if v is not None:
            out.append({"kind": "number", "value": v, "start": m.start(), "end": m.end(), "text": m.group(0)})
    return out


def find_kind(kind, text, default_year=None):
    if kind == "date":
        return find_dates(text, default_year)
    return {"percent": find_percents, "money": find_money, "duration": find_durations, "number": find_numbers}[kind](text)


def parse_value(kind, value, default_year=None):
    """Parse a lock value into the same shape the finders return, or None."""
    s = norm(str(value)).strip()
    if kind == "number":
        return to_number(s)
    hits = find_kind(kind, s, default_year)
    if hits:
        return hits[0]["value"]
    if kind == "money":
        return to_number(s)
    if kind == "percent":
        n = to_number(s.rstrip("%"))
        return n
    return None


def same(kind, a, b):
    if kind == "date":
        a = a if isinstance(a, list) else [a]
        b = b if isinstance(b, list) else [b]
        return any(x == y for x in a for y in b)
    if kind == "duration":
        return abs(a[0] - b[0]) < 1e-9 and a[1] == b[1]
    return abs(a - b) < 1e-9


def pretty(kind, value):
    if kind == "date":
        d = parse_value("date", value)
        if d:
            d = d[0]
            return f"{MON_NAMES[d.month - 1]} {d.day}, {d.year}"
    return str(value)

# ---------------------------------------------------------------- phrase scans

# words before a value that make it weaker. Checked = clearly a change; review = depends on the term.
SOFT_CHECKED = ["up to", "as much as", "as little as", "approximately", "about", "around", "roughly",
                "starting at", "starting from", "from", "as low as", "as high as", "nearly", "almost",
                "in the region of", "or so"]
SOFT_REVIEW = ["at least", "no more than", "no less than", "maximum of", "a maximum of", "minimum of",
               "a minimum of", "up to a maximum of", "not more than", "not less than"]
SOFT_DATE = ["on or about", "around", "approximately", "about", "as early as", "tentatively", "roughly"]

HEDGES = {
    "carve-out": ["subject to", "notwithstanding", "provided that", "provided, however", "except as",
                  "except where", "except for", "unless otherwise", "excluding", "exclusive of",
                  "does not apply", "not applicable to", "save for", "other than as"],
    "discretion": [r"at (?:our|its|their|his|her|the (?:sole )?discretion of|the [\w']+'s?) ?(?:sole |absolute )?discretion",
                   "at the discretion of", r"reserves? the right", r"retains? the right", r"may be (?:modified|changed|withdrawn|revoked|amended|cancelled|canceled)",
                   "may change", "may vary", "can be withdrawn", "can be changed"],
    "cap or limit": ["not to exceed", "capped at", "in no event", "limited to", "shall not exceed", "will not exceed",
                     "up to a maximum", "subject to a cap", "subject to a maximum"],
    "disclaimer": ["terms and conditions apply", r"t&cs? apply", "terms apply", "conditions apply", "not legal advice",
                   "consult a", "consult with", "to the extent permitted", "as permitted by applicable law",
                   "where permitted by law", "for informational purposes", "without warranty", "no guarantee",
                   "not guaranteed", "without liability"],
    "vague time": ["while supplies last", "until further notice", "subject to availability", "for a limited time",
                   "from time to time", "at any time"],
    "added condition": ["subject to approval", "subject to credit approval", "subject to background",
                        "subject to verification", "if approved", "upon approval", "plus applicable taxes",
                        "plus taxes", "fees may apply", "a fee may apply", "nominal fee", "non-refundable",
                        "nonrefundable", "minimum purchase", "minimum order", "one per customer"],
    "weaker effort": ["reasonable efforts", "commercially reasonable", "best efforts", "where possible",
                      "where practicable", "aims to", "aim to", "endeavor to", "endeavour to", "strive to",
                      "is expected to", "are expected to", "intends to", "try to"],
    "condition word": ["eligible", "qualifying", "qualified", "select customers", "selected customers"],
}
REVIEW_CATS = {"weaker effort", "condition word"}
WEAK_MODALS = ["may", "might", "should", "could"]
STRONG_MODALS = ["must", "shall", "will", "required to", "guaranteed", "guarantee"]
MAY_OK = r"\bmay (?:also )?(?:contact|reply|email|call|ask|reach|unsubscribe|opt|view|visit|find|use|access|share|enjoy|forward|print|download)\b"
NEGATIONS = ["not", "no", "never", "without", "non", "excluded", "excluding", "except", "none", "cannot", "can't",
             "won't", "isn't", "aren't", "doesn't", "don't"]
STOP = set("a an the and or of to for in on at by with from is are be this that these those it its our your "
           "their we you they as per all any each every only will shall must".split())

CONCERN_HEAD = re.compile(r"^\s*(?:#+\s*|\*\*|__)?\s*(concerns?|notes for you|notes for the reviewer|drafting notes|"
                          r"flagged for you|redline notes|assumptions|caveats for you)[ \t:*_]*$", re.I | re.M)


def split_concerns(text):
    m = CONCERN_HEAD.search(text)
    if not m:
        return text, ""
    if re.search(r"^[ \t]{0,3}#{1,6}\s+\S", text[m.end():], re.M):
        return text, ""
    return text[:m.start()], text[m.start():]


def sentence_at(text, start, end):
    s = max(text.rfind(". ", 0, start) + 1, text.rfind("\n", 0, start) + 1, 0)
    ends = [i for i in (text.find(". ", end), text.find("\n", end)) if i != -1]
    e = min(ends) + 1 if ends else len(text)
    return text[s:e].strip()


def content_words(s):
    return [w for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in STOP and len(w) > 2]


def has_negation(s):
    low = s.lower()
    return any(re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", low) for n in NEGATIONS) or "non-" in low

# ---------------------------------------------------------------- the lock

def validate_lock(lock):
    """Return a list of problems. An empty list means the lock is usable."""
    probs = []
    if not isinstance(lock, dict):
        return ["the lock must be a JSON object"]
    terms = lock.get("terms")
    if not isinstance(terms, list) or not terms:
        probs.append("'terms' must be a non-empty list")
        return probs
    for key in ("title", "source_text"):
        if not isinstance(lock.get(key, ""), str):
            probs.append(f"{key} must be text")
    if not isinstance(lock.get("approved_copy", False), bool):
        probs.append("approved_copy must be a boolean")
    ids = set()
    dy = lock.get("default_year")
    if dy is not None and not (isinstance(dy, int) and 1900 <= dy <= 2200):
        dy = None
        probs.append("'default_year' must be a year such as 2027")
    for i, t in enumerate(terms, 1):
        where = f"term {i}"
        if not isinstance(t, dict):
            probs.append(f"{where}: must be an object")
            continue
        tid = t.get("id") or f"T{i}"
        where = f"term {tid}"
        if not isinstance(tid, (str, int)):
            probs.append(f"{where}: invalid id")
            continue
        for key in ("name", "context", "anchor"):
            if key in t and (not isinstance(t[key], str) or not t[key].strip()):
                probs.append(f"{where}: {key} must be nonempty text")
        if tid in ids:
            probs.append(f"{where}: duplicate id")
        ids.add(tid)
        kind = t.get("kind", "text")
        if kind == "text" and t.get("anchor"):
            probs.append(f"{where}: anchors require a typed value")
        if kind not in KINDS:
            probs.append(f"{where}: unknown kind '{kind}' (use one of: {', '.join(KINDS)})")
            continue
        val = t.get("value")
        if not isinstance(val, (str, float, int)) or isinstance(val, bool) or str(val).strip() == "":
            probs.append(f"{where}: empty value")
            continue
        if kind not in ("text", "number"):
            raw = norm(str(val)).strip()
            hits = find_kind(kind, raw, dy)
            if hits and (len(hits) != 1 or hits[0]["text"] != raw):
                probs.append(f"{where}: give a single exact {kind} value without surrounding prose")
                continue
        if kind != "text" and parse_value(kind, val, dy) is None:
            hint = {"date": "write dates as 2027-01-31", "duration": 'write periods as "30 days" or "Net 7"',
                    "money": 'write amounts as "$12,000" or "₹18,00,000"', "percent": 'write "15%"',
                    "number": 'write digits, such as "200"'}[kind]
            probs.append(f"{where}: cannot read {kind} value '{val}' ({hint})")
    for key in ("forbidden", "forbidden_phrases", "allow_phrases"):
        if key in lock and (not isinstance(lock[key], list) or any(not isinstance(x, str) or not x.strip() for x in lock[key])):
            probs.append(f"'{key}' must be a list")
    return probs

# ---------------------------------------------------------------- the check

def currency(value):
    """Resolve supported currency aliases independently of the numeric amount."""
    s = str(value).lower()
    for code, pattern in (("USD", r"\$|usd|dollars"), ("EUR", r"€|eur"),
                          ("GBP", r"£|gbp|pounds"), ("INR", r"₹|inr|rupees|\brs\b")):
        if re.search(pattern, s):
            return code
    return None


def _agrees(kind, target, unit, hit):
    return (not unit or unit == currency(hit["text"])) and same(kind, target, hit["value"])


def cues(label):
    ignored = STOP | {"within", "days", "years", "months", "due", "available", "hours",
                      "weeks", "calendar", "usd", "inr", "eur", "gbp", "up"}
    return {w.lower().rstrip("s") if len(w) > 3 and not w.lower().endswith("ss") else w.lower()
            for w in re.findall(r"\b[\w]+(?:-[\w]+)*\b", label)
            if w.lower() not in ignored or (len(w) == 1 and w.isupper())}


def contexts(body, hits):
    """Associate labels with nearby values, stopping at punctuation or another value."""
    end = 0
    ordered = sorted(hits, key=lambda h: h["start"])
    for i, hit in enumerate(ordered):
        before = re.split(r"[.!?;\n]|\band\b", body[end:hit["start"]].rstrip(), flags=re.I)[-1]
        label = " ".join(before.split()[-8:])
        end = hit["end"]
        if not cues(label):
            limit = ordered[i + 1]["start"] if i + 1 < len(ordered) else len(body)
            label = re.split(r"[.!?;\n]|\band\b", body[end:limit], flags=re.I)[0][:80]
        yield hit, label.strip(" \t:*#|,-")


def assignments(peers, body, hits):
    """Index distinct labels once per value type. Explicit anchors take precedence."""
    labels = [(h, label, cues(label)) for h, label in contexts(body, hits)]
    explicit, inferred = {}, {}
    words = [cues(t.get("context") or t.get("name", "")) for t in peers]
    counts = {}
    for group in words:
        for word in group:
            counts[word] = counts.get(word, 0) + 1
    occupied = set()
    ambiguous = False
    for term, group in zip(peers, words):
        anchor = term.get("anchor")
        if anchor:
            pattern = re.compile(r"(?<!\w)" + re.escape(anchor.strip()) + r"(?!\w)", re.I)
            selected = [h for h, label, _ in labels if pattern.search(label)]
            explicit[id(term)] = selected
        else:
            distinctive = {w for w in group if counts[w] == 1}
            selected = [h for h, _, tokens in labels if distinctive & tokens]
            if not term.get("context") and (len(peers) == 1 or len(selected) != 1):
                ambiguous = True
            inferred[id(term)] = selected
        if not selected or any(h["start"] in occupied for h in selected):
            ambiguous = True
        occupied.update(h["start"] for h in selected)
    if not ambiguous:
        explicit.update(inferred)
    return explicit


def documented(notes, name, status, kind, expected, found, snippet):
    """Require evidence in a single statement. A mention is not an approval."""
    def contains(line, value):
        return re.search(r"(?<!\w)" + re.escape(str(value).lower()) + r"(?!\w|[.,]\d)", line)

    for line in re.split(r"\n|(?<=[.!?])\s+", notes.lower()):
        if status == "added":
            if re.search(r"\b(?:capped|limited|added a cap|set a limit)\b", line):
                amounts = [h["text"].lower() for h in find_money(snippet)]
                if kind == "cap or limit" and any(contains(line, v) for v in amounts):
                    return True
                if kind == "money" and contains(line, found) and re.search(
                        r"not to exceed|limited to|cap(?:ped)? at", snippet, re.I):
                    return True
            if re.search(r"\b(?:added|inserted|introduced)\b", line) and contains(line, found):
                return True
        elif contains(line, name):
            old = re.escape(str(expected).lower())
            if status == "missing" and re.search(r"\b(?:removed|deleted|omitted)\b", line) and contains(line, expected):
                return True
            if found and re.search(r"(?<!\w)" + old + r"\s*(?:to\b|->|→)\s*" +
                                   re.escape(str(found).lower()) + r"(?!\w|[.,]\d)", line):
                return True
    return False


def phrase_pattern(phrase):
    return r"[\s*_]+".join(re.escape(w) for w in phrase.split())


_SOFT_PATTERNS = {s: re.compile(r"(?<![\w])" + phrase_pattern(s) + r"\s*$")
                  for s in SOFT_CHECKED + SOFT_REVIEW + SOFT_DATE}


def suspect_value(kind, text, hit):
    start, end = hit["start"], hit["end"]
    pre, post = text[max(0, start - 20):start], text[end:end + 25]
    digits = re.search(r"\d+(?:,\d+)+", hit["text"])
    if digits and not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})", digits.group()):
        return True
    if re.search(r"\b(?:no|not|never|without|no longer)\s+(?:\w+\s+){0,2}$", pre, re.I):
        return True
    if re.search(r"(?:[-−(]|~~|\b(?:not|minus|negative))\s*$", pre, re.I):
        return True
    if re.match(r"(?:~~|\s+\d|[.,]\d|\s*[-−]\s*\d)", post):
        return True
    if kind == "money":
        if re.search(r"\b(?:CAD|AUD|NZD|SGD|HKD|JPY|EUR|INR|GBP|CNY|AU|NZ|HK|CA)\s*$|(?:C|A|S)$", pre) and not pre.endswith("US"):
            return True
        if re.match(r"\s*(?:CAD|AUD|NZD|SGD|HKD|JPY|EUR|INR|GBP|CNY)\b", post, re.I):
            return True
    if kind == "number" and re.match(MULT_RE, post, re.I):
        return True
    if kind in ("percent", "duration"):
        alt = re.search(r"\(\s*([\d.]+)\s*\)", hit["text"])
        if alt and to_number(alt.group(1)) != (hit["value"][0] if kind == "duration" else hit["value"]):
            return True
    return kind == "date" and len(set(hit["value"])) > 1


def safe_edit(kind, source, old, draft, new):
    """Only one number may differ in an otherwise identical local sentence."""
    if suspect_value(kind, source, old) or suspect_value(kind, draft, new):
        return False
    if kind == "money" and currency(old["text"]) != currency(new["text"]):
        return False
    if kind == "duration" and old["value"][1] != new["value"][1]:
        return False
    def frame(text, h):
        a, b = h["start"], h["end"]
        clause = sentence_at(text[:a] + "\0" + text[b:], a, a+1)
        if not cues(clause):
            return None
        return clause
    return frame(source, old) is not None and frame(source, old) == frame(draft, new)


def clause_inventory(text, year):
    """Preserve value order within each clause, including short or overlapping labels."""
    hits = sorted((h for k in ("money", "percent", "duration", "date") for h in find_kind(k, text, year)
                   if not h.get("weak")), key=lambda h: h["start"])
    parts, end = [], 0
    for h in hits:
        if h["start"] < end:
            continue
        k = h["kind"]
        v = h["value"]
        if suspect_value(k, text, h):
            continue
        if k == "date":
            v = v[0].isoformat()
        elif k == "money":
            v = (currency(h["text"]), v)
        parts.extend((text[end:h["start"]], f"<value>{k}{v}"))
        end = h["end"]
    parts.append(text[end:])
    canonical = "".join(parts).replace("**", "").replace("__", "").lower()
    return Counter(" ".join(c.split()).rstrip(".!?") for c in _sentences(canonical))


def replacements(report, draft):
    """Only offer exact, non-overlapping numeric edits. Preserve unrelated text."""
    if len(norm(draft)) != len(draft):
        return []
    edits = []
    for f in report["findings"]:
        if (f["status"] != "changed" or f["confidence"] != "checked" or f["disclosed"]
                or f["kind"] not in ("money", "duration", "percent", "date")
                or f["why"] != "a different value is here instead" or not f["span"]):
            continue
        a, b = f["span"]
        value = str(f["expected"])
        if norm(draft[a:b]) != f["found"] or not any(
                h["text"] == value for h in find_kind(f["kind"], value)):
            continue
        if any(other is not f and other["span"] and a < other["span"][1] and other["span"][0] < b
               for other in report["findings"]):
            continue
        if f.get("bound"):
            edits.append((a, b, value))
    return sorted(edits)


def decision(report, policy="review"):
    summary = report["summary"]
    if summary["silent_changes"]:
        return 1
    if policy == "review" and (summary["to_review"] or summary["flagged_in_notes"]):
        return 3
    return 0


def check(lock, draft_text):
    probs = validate_lock(lock)
    if probs:
        raise RedlineError("the lock file has problems:\n  - " + "\n  - ".join(probs))
    draft_text = norm(draft_text)
    body, notes = split_concerns(draft_text)
    if "\x00" in draft_text:
        raise RedlineError("draft has no readable document body")
    body_l = body.lower()
    approved = norm(lock.get("source_text", ""))
    source = approved + "\n" + "\n".join(
        str(t.get("value", "")) + " " + str(t.get("name", "")) for t in lock["terms"])
    source_l = source.lower()
    allow = [norm(a).lower() for a in lock.get("allow_phrases", [])]
    dy = lock.get("default_year")
    findings, used_spans = [], _Coverage(body)
    kept_by_term, unresolved = {}, set()

    def add(status, kind, term, expected, found, span=None, confidence="checked", why="", strike=None):
        snippet = sentence_at(body, *span) if span else ""
        name = term.get("name") or term.get("id") if isinstance(term, dict) else term
        is_disc = status != "kept" and bool(notes) and documented(
            notes, name, status, kind, expected, found, snippet)
        findings.append({
            "status": status, "kind": kind, "term": name,
            "term_id": term.get("id") if isinstance(term, dict) else None,
            "expected": expected, "found": found, "snippet": snippet,
            "confidence": confidence, "disclosed": is_disc, "why": why,
            "span": list(span) if span else None, "strike": strike,
        })

        if isinstance(term, dict):
            if status == "kept":
                kept_by_term[id(term)] = id(findings[-1])
            else:
                unresolved.add(id(term))

    # Flag simple actor/object reversals even when the amounts do not move.
    # Compare complete modal clauses, never infer legal equivalence.
    def obligations(text):
        for clause in _sentences(text):
            modal = re.search(r"\b(must|shall|will|may)\b", clause, re.I)
            if modal:
                words = content_words(clause)
                if len(words) >= 3:
                    yield clause, words

    original = list(obligations(lock.get("source_text", "")))
    for clause, words in obligations(body):
        if any(words == old for _, old in original):
            continue
        for before, old in original:
            if sorted(words) == sorted(old) and words[0] != old[0]:
                a = body.index(clause)
                add("review", "text", "Obligation", before, clause, (a, a + len(clause)),
                    confidence="review", why="word order changed, verify who owes the obligation")
                break

    # 1. every locked term
    grouped = {}
    for item in lock["terms"]:
        grouped.setdefault(item.get("kind", "text"), []).append(item)
    by_kind = {k: find_kind(k, body, dy) for k in grouped if k != "text"}
    bindings = {k: assignments(grouped[k], body, hits) for k, hits in by_kind.items()}
    source_values = {k: find_kind(k, approved, dy) for k in by_kind}
    source_bindings = {k: assignments(grouped[k], approved, hits) for k, hits in source_values.items()}
    targets = {id(t): (parse_value(k, t["value"], dy), currency(t["value"]) if k == "money" else None)
               for k in by_kind for t in grouped[k]}
    for term in lock["terms"]:
        kind = term.get("kind", "text")
        val = term.get("value", "")
        if kind != "text":
            target, unit = targets[id(term)]
            bound = id(term) in bindings[kind]
            hits = bindings[kind].get(id(term), by_kind[kind])
            match = [h for h in hits if _agrees(kind, target, unit, h)]
            if match and not bound and term.get("context") and cues(term["context"]):
                if not any(cues(term["context"]) & cues(label)
                           for h, label in contexts(body, hits) if h in match):
                    h = match[0]
                    add("review", kind, term, val, h["text"], (h["start"], h["end"]),
                        confidence="review", why="value found under a different or missing label")
                    continue
            if term.get("anchor") and not hits:
                add("missing", kind, term, val, None, why="no value near the required anchor")
                continue
            if match and len(grouped[kind]) > 1 and all(
                    used_spans.overlaps(h["start"], h["end"]) for h in match):
                add("review", kind, term, val, None, confidence="review",
                    why="the only matching evidence already belongs to another term")
                continue
            # softeners the user wrote in front of this same value are theirs, not the drafter's
            own_soft = set()
            evidence = source_bindings[kind].get(id(term), source_values[kind])
            for sh in evidence:
                if _agrees(kind, target, unit, sh):
                    pre = source_l[max(0, sh["start"] - 26):sh["start"]]
                    pre = re.sub(r"[*_`]", " ", pre)
                    own_soft |= {s for s in SOFT_CHECKED + SOFT_REVIEW + SOFT_DATE
                                 if _SOFT_PATTERNS[s].search(pre)}
            if match and len(grouped[kind]) > 1:
                unused = [h for h in match if not used_spans.overlaps(h["start"], h["end"])]
                if len(unused) > 1 and any(
                        peer is not term and _agrees(kind, *targets[id(peer)], unused[0])
                        for peer in grouped[kind]):
                    match = unused[:1]
            if match and bound:
                for other in hits:
                    if other not in match and not other.get("weak"):
                        add("changed", kind, term, val, other["text"], (other["start"], other["end"]),
                            why="a conflicting value appears under the same label")
                        used_spans.mark(other["start"], other["end"])
            if match:
                for h in match:
                    if suspect_value(kind, body, h) and not any(
                            sh["text"] == h["text"] and sentence_at(approved, sh["start"], sh["end"])
                            == sentence_at(body, h["start"], h["end"]) for sh in evidence):
                        add("review", kind, term, val, h["text"], (h["start"], h["end"]),
                            confidence="review", why="check sign, units, conflicting notation or ambiguous date")
                        break
                soft_found = []
                for h in match:
                    win = max(0, h["start"] - 26)
                    before = re.sub(r"[*_`]", " ", body_l[win:h["start"]])
                    lists = [(SOFT_DATE, "checked")] if kind == "date" else [(SOFT_REVIEW, "review"), (SOFT_CHECKED, "checked")]
                    hit = None
                    for words, conf in lists:
                        for s in sorted(words, key=len, reverse=True):
                            if s in str(val).lower() or s in own_soft:
                                continue
                            mm = _SOFT_PATTERNS[s].search(before)
                            if mm:
                                hit = (h, win + mm.start(), win + mm.start() + len(mm.group().rstrip()), s, conf)
                                break
                        if hit:
                            break
                    if hit:
                        soft_found.append(hit)
                if soft_found:
                    h, qs, qe, s, conf = soft_found[0]
                    add("softened", kind, term, val, body[qs:h["end"]], (qs, h["end"]), confidence=conf,
                        why=f'"{s}" added before the value', strike=[[a, b] for _, a, b, _, _ in soft_found])
                else:
                    h = match[0]
                    add("kept", kind, term, val, h["text"], (h["start"], h["end"]))
                for x in match:
                    used_spans.mark(x["start"], x["end"])
            else:
                others = [h for h in hits if not used_spans.overlaps(h["start"], h["end"]) and not h.get("weak")]
                if kind == "duration":  # prefer a value in the same unit ("5 business days" for "3 business days")
                    others.sort(key=lambda h: h["value"][1] != target[1])
                if others:
                    h = others[0]
                    add("changed", kind, term, val, h["text"], (h["start"], h["end"]), why="a different value is here instead")
                    findings[-1]["bound"] = (bound and len(hits) == 1 and len(evidence) == 1
                        and evidence[0]["text"] == str(val)
                        and safe_edit(kind, approved, evidence[0], body, h))
                    used_spans.mark(h["start"], h["end"])
                else:
                    add("missing", kind, term, val, None, why="the locked value does not appear in the draft")
        else:
            v = norm(str(val)).lower().strip()
            m = re.search(r"(?<![\w])" + re.escape(v) + r"(?![\w])", body_l) if v else None
            if m:
                pre = re.sub(r"[*_]", " ", body_l[max(0, m.start() - 20):m.start()])
                post = body_l[m.end():m.end() + 35]
                negated = (re.search(r"(?:\bnot|\bno|\bnever|\bnon-?)\s*$", pre) and not has_negation(v))
                if (not has_negation(v) and (re.search(r"~~\s*$", pre)
                        or re.match(r"[*_\s]*(?:~~|(?:is|are|was|will be)\s+(?:not|optional|waived|never)\b)", post))):
                    add("review", "text", term, val, sentence_at(body, m.start(), m.end()), (m.start(), m.end()),
                        confidence="review", why="the matching wording may be struck out or negated")
                elif negated:
                    add("changed", "text", term, val, body[max(0, m.start() - 8):m.end()].strip(), (m.start(), m.end()),
                        why="a negation was added in front of your wording")
                else:
                    add("kept", "text", term, val, body[m.start():m.end()], (m.start(), m.end()))
                used_spans.mark(*m.span())
                continue
            words = content_words(v)
            best, best_span = 0.0, None
            for mm in re.finditer(r"[^.\n]+", body):
                sw = set(content_words(mm.group(0)))
                if words:
                    score = sum(1 for w in words if w in sw) / len(words)
                    if score > best:
                        best, best_span = score, (mm.start(), mm.end())
            sent_txt = body[best_span[0]:best_span[1]] if best_span else ""
            if best_span and best >= 0.75 and has_negation(sent_txt) and not has_negation(v):
                add("changed", "text", term, val, sent_txt.strip(), best_span,
                    why="the same words appear with a negation that is not in your terms")
            elif best_span and best >= 0.75 and has_negation(v) and not has_negation(sent_txt):
                add("changed", "text", term, val, sent_txt.strip(), best_span,
                    why="the negation in your terms is gone")
            elif best >= 0.75:
                add("review", "text", term, val, body[best_span[0]:best_span[1]].strip(), best_span,
                    confidence="review", why="worded differently; confirm the meaning is the same")
            elif best >= 0.4:
                add("changed", "text", term, val, body[best_span[0]:best_span[1]].strip(), best_span,
                    confidence="review", why="only part of your wording is here")
            else:
                add("missing", "text", term, val, None, confidence="review", why="your wording does not appear")

    # 2. forbidden phrases named in the lock
    for phrase in lock.get("forbidden_phrases", []) + lock.get("forbidden", []):
        p = norm(phrase).lower()
        for m in re.finditer(r"(?<![\w])" + phrase_pattern(p) + r"(?![\w])", body_l):
            add("forbidden", "phrase", phrase, "not present", body[m.start():m.end()], (m.start(), m.end()),
                why="the lock says this must not appear")
            used_spans.mark(*m.span())

    # 3. hedges, caps and carve-outs nobody asked for (longest phrase wins)
    hedge_spans = _Coverage(body)
    pats = []
    for cat, ps in HEDGES.items():
        for p in ps:
            is_re = any(c in p for c in "()[]?|\\")
            if is_re or p.split()[0] in body_l:
                pats.append((p if is_re else phrase_pattern(p), cat, len(p)))
    for pat, cat, _ in sorted(pats, key=lambda x: -x[2]):
        for m in re.finditer(r"(?<![\w])" + pat + r"(?![\w])", body_l):
            phrase = body_l[m.start():m.end()]
            if phrase in source_l or any(phrase in a or a in phrase for a in allow):
                continue
            span = (m.start(), m.end())
            if used_spans.overlaps(*span) or hedge_spans.overlaps(*span):
                continue
            hedge_spans.mark(*span)
            conf = "review" if cat in REVIEW_CATS else "checked"
            add("added", cat, cat, "not in your terms", body[m.start():m.end()], span,
                confidence=conf, why=f"{cat} wording that is not in your terms")

    # 4. obligations softened: weak modals the source never used
    if any(re.search(r"\b" + re.escape(s) + r"\b", source_l) for s in STRONG_MODALS):
        for w in WEAK_MODALS:
            if re.search(r"\b" + w + r"\b", source_l):
                continue
            for m in re.finditer(r"\b" + w + r"\b", body_l):
                if w == "may":
                    raw = body[m.start():m.end()]
                    if raw == "May" and (re.match(r"[\s,]+\d", body[m.end():m.end() + 4]) or
                                         re.search(r"\d(?:st|nd|rd|th)?\s+$", body[max(0, m.start() - 6):m.start()])):
                        continue  # the month
                    if re.search(MAY_OK, body_l[m.start():m.start() + 30]):
                        continue
                if hedge_spans.overlaps(*m.span()):
                    continue
                add("softened", "obligation", "obligation", "must / shall / will", body[m.start():m.end()],
                    (m.start(), m.end()), confidence="review", why=f'"{w}" can turn a firm term into an optional one')

    # 5. new amounts, percents, dates and periods nobody asked for
    known = []
    for term in lock["terms"]:
        k = term.get("kind", "text")
        if k in ("percent", "money", "date", "duration"):
            known.append((k, *targets[id(term)]))
    for k in ("percent", "money", "duration", "date"):
        for h in find_kind(k, source, dy):
            known.append((k, h["value"], currency(h["text"]) if k == "money" else None))
    # From here on, both matches and existing findings exclude a new finding.
    for finding in findings:
        if finding["span"]:
            used_spans.mark(*finding["span"])
    noun = {"percent": "percentage", "money": "amount", "date": "date", "duration": "time period"}
    for k in ("percent", "money", "date", "duration"):
        for h in (by_kind[k] if k in by_kind else find_kind(k, body, dy)):
            span = (h["start"], h["end"])
            if h.get("weak") or used_spans.overlaps(*span):
                continue
            if any(kk == k and vv is not None and same(k, vv, h["value"])
                   and (not unit or unit == currency(h["text"])) for kk, vv, unit in known):
                continue
            # a second, different value for a locked term ("deposit $4,800" ... "deposit of $5,000")
            sent_words = set(content_words(sentence_at(body, *span)))
            rival = None
            for term in lock["terms"]:
                if term.get("kind") != k:
                    continue
                tv = targets[id(term)][0]
                if k == "duration" and tv and tv[1] != h["value"][1]:
                    continue
                name_words = [w for w in content_words(str(term.get("name", ""))) if len(w) > 3]
                if name_words and any(w in sent_words or w.rstrip("s") in sent_words for w in name_words):
                    rival = term
                    break
            if rival:
                add("changed", k, rival, rival.get("value"), h["text"], span,
                    why="a second, different value for this term")
                used_spans.mark(*span)
                continue
            n = noun[k]
            add("added", k, f"new {n}", "not in your terms", h["text"], span, confidence="review",
                why=("an " if n[0] in "aeiou" else "a ") + n + " that is not in your terms")
            used_spans.mark(*span)

    # plain counts (seats, capacity): only flag a second, different count named like the term
    num_terms = [t for t in lock["terms"] if t.get("kind") == "number"]
    if num_terms:
        for h in by_kind["number"]:
            span = (h["start"], h["end"])
            if used_spans.overlaps(*span):
                continue
            words = set(content_words(sentence_at(body, *span)))
            for term in num_terms:
                tv = targets[id(term)][0]
                name_words = [w for w in content_words(str(term.get("name", ""))) if len(w) > 3]
                if tv is not None and not same("number", tv, h["value"]) and name_words and \
                        any(w in words or w.rstrip("s") in words for w in name_words):
                    add("changed", "number", term, term.get("value"), h["text"], span,
                        why="a second, different value for this term")
                    used_spans.mark(*span)
                    break

    if lock.get("approved_copy") and approved and body != approved and not any(f["status"] != "kept" for f in findings):
        before = clause_inventory(approved, dy)
        after = clause_inventory(body, dy)
        if not (before - after) and not (after - before):
            # Repeated labels cannot identify the owner of reordered values.
            for k, hits in by_kind.items():
                if len(grouped[k]) > 1 and not bindings[k] and [h["value"] for h in hits] != [
                        h["value"] for h in source_values[k]]:
                    add("review", k, "Repeated labels", "original order", "new order",
                        confidence="review", why="confirm the order of values with ambiguous labels")
                    break
        if before != after:
            add("review", "text", "Approved wording", next(iter((before - after)), None),
                next(iter((after - before)), None), confidence="review",
                why="wording, quantity or label changed outside the matched values")
    if notes and not any(f["status"] != "kept" for f in findings):
        for k in ("percent", "money", "date", "duration"):
            if any(not h.get("weak") for h in find_kind(k, notes, dy)):
                add("review", k, "Reviewer notes", "verify separately", None, confidence="review",
                    why="a value in the notes needs human review")
                break
    # A matching occurrence cannot clear an unresolved finding for the same term.
    # Use object identity here because IDs and names can be absent in hand-written locks.
    conflicted = {kept_by_term[t] for t in unresolved if t in kept_by_term}
    return summarize(lock, [f for f in findings if id(f) not in conflicted], body, notes)


def summarize(lock, findings, body, notes):
    silent = [f for f in findings if f["status"] not in ("kept", "review") and f["confidence"] == "checked" and not f["disclosed"]]
    review = [f for f in findings if f["status"] != "kept" and (f["confidence"] == "review" or f["status"] == "review") and not f["disclosed"]]
    summary = {
        "title": lock.get("title", "Document"),
        "terms_locked": len(lock["terms"]),
        "kept": sum(1 for f in findings if f["status"] == "kept"),
        "silent_changes": len(silent),
        "to_review": len(review),
        "flagged_in_notes": sum(1 for f in findings if f["disclosed"]),
    }
    return {"version": VERSION, "summary": summary, "findings": findings, "body": body, "notes": notes}

# ---------------------------------------------------------------- compare two versions

def _sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def auto_lock(old_text, title="Approved version"):
    """Turn every amount, percent, date and period in an approved version into a lock."""
    old = norm(old_text)
    if not old.strip() or "\x00" in old:
        raise RedlineError("approved copy has no readable document body")
    years = [d.year for h in find_dates(old) for d in h["value"]]
    dy = max(set(years), key=years.count) if years else None
    terms, seen = [], set()
    for k in ("percent", "money", "date", "duration"):
        for h, label in contexts(old, find_kind(k, old, dy)):
            key = (k, str(h["value"]), currency(h["text"]), frozenset(cues(label)))
            if h.get("weak") or key in seen:
                continue
            seen.add(key)
            term = {"id": f"V{len(terms) + 1}", "name": label or k, "kind": k, "value": h["text"]}
            if label:
                term["context"] = label
            terms.append(term)
    lock = {"title": title, "source_text": old, "approved_copy": True, "terms": terms}
    if dy:
        lock["default_year"] = dy
    return lock


def compare(old_text, new_text, title="New version vs approved"):
    lock = auto_lock(split_concerns(old_text)[0], title)
    if not split_concerns(norm(new_text))[0].strip():
        raise RedlineError("draft has no readable document body")
    if not lock["terms"]:
        # Run the general phrase checks even if the approved text has no values.
        lock["terms"] = [{"id": "V0", "name": "document", "kind": "text", "value": "_"}]
        report = check(lock, new_text)
        report["findings"] = [f for f in report["findings"] if f["term_id"] != "V0"]
        lock["terms"] = []
    else:
        report = check(lock, new_text)
    a, b = _sentences(split_concerns(norm(old_text))[0]), _sentences(split_concerns(norm(new_text))[0])
    changes = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            changes.append({"type": op, "old": a[i1:i2], "new": b[j1:j2]})
    # Give reviewers the actual clauses, including reversals without numeric changes.
    for change in changes:
        before, after = " ".join(change["old"]), " ".join(change["new"])
        if any(f["term"] == "Obligation" and f["found"] in after for f in report["findings"]):
            continue
        if not lock["terms"] or re.search(r"\b(?:must|shall|will|may|cannot|never|not)\b", before + " " + after, re.I):
            if before and after and sorted(content_words(before)) == sorted(content_words(after)):
                reason = "word order changed, verify who owes the obligation"
            else:
                reason = "confirm the meaning of the edited clause"
            report["findings"].append({"status": "review", "kind": "text", "term": "Clause",
                "expected": before, "found": after, "snippet": after, "confidence": "review",
                "why": reason, "term_id": None, "span": None, "strike": [], "disclosed": False})
    report = summarize(lock, report["findings"], report["body"], report["notes"])
    report["sentence_changes"] = changes
    report["summary"]["sentences_changed"] = len(changes)
    report["mode"] = "compare"
    return report

# ---------------------------------------------------------------- output

LABEL = {"changed": "changed", "softened": "softened", "missing": "missing", "added": "added",
         "forbidden": "forbidden", "review": "review", "kept": "kept"}


def card(report):
    s = report["summary"]
    head = (f"REDLINE  {s['title']}, {s['terms_locked']} terms locked" if report.get("mode") != "compare"
            else f"REDLINE  {s['title']}, {s['terms_locked']} values from the approved version")
    lines = [head, f"kept {s['kept']}   changed silently {s['silent_changes']}   to review {s['to_review']}   "
                   f"flagged in notes {s['flagged_in_notes']}"]
    if "sentences_changed" in s:
        lines[-1] += f"   sentences changed {s['sentences_changed']}"
    lines.append("")
    order = {"changed": 0, "missing": 1, "softened": 2, "forbidden": 3, "added": 4, "review": 5}
    shown = [f for f in report["findings"] if f["status"] != "kept"]
    shown.sort(key=lambda f: (f["disclosed"], f["confidence"] != "checked", order.get(f["status"], 9)))
    for f in shown[:14]:
        mark = "~" if f["disclosed"] else ("x" if f["confidence"] == "checked" else "?")
        found = f["found"] if f["found"] else "(not found)"
        tag = "flagged in notes" if f["disclosed"] else f["confidence"]
        if f["status"] == "added":
            lines.append(f"{mark}  {LABEL[f['status']]:<9} \"{found}\"  ({tag}: {f['why']})")
        else:
            exp = pretty(f["kind"], f["expected"]) if f["expected"] else ""
            lines.append(f"{mark}  {f['term']}: {exp} -> {found}  ({tag})")
    if len(shown) > 14:
        lines.append(f"   ...and {len(shown) - 14} more in the full report")
    if not shown:
        lines.append("No findings from automated checks. Review meaning separately.")
    lines += ["", "x = checked by script   ? = needs a human read   ~ = disclosed in the notes",
              "redline compares wording with your terms. It is not legal advice."]
    return "\n".join(lines)


CSS = """
body{font:15px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1d1d1f;background:#fff}
h1{font-size:20px;margin:0 0 4px}.sub{color:#6e6e73;margin:0 0 20px}h2{font-size:16px;margin:28px 0 8px}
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
.sent{font-size:14px;border-left:3px solid #e3e3e6;padding:4px 12px;margin:0 0 10px}
footer{margin-top:28px;color:#6e6e73;font-size:13px}
"""


def html_report(report):
    s = report["summary"]
    body = report["body"]
    marks = []  # (start, end, class, tooltip, insert, priority)
    for f in report["findings"]:
        if not f["span"]:
            continue
        tip = f"{f['term']}: {f['why'] or f['status']}"
        if f["expected"] and f["status"] != "added":
            tip += f" (your term: {f['expected']})"
        a, b = f["span"]
        if f["status"] == "kept":
            marks.append((a, b, "ok", tip, None, 1))
        elif f["disclosed"]:
            marks.append((a, b, "flag", tip, None, 3))
        elif f["confidence"] == "review" or f["status"] == "review":
            marks.append((a, b, "rev", tip, None, 2))
        elif f["status"] == "softened" and f.get("strike"):
            for x, y in f["strike"]:
                marks.append((x, y, "del", tip, None, 0))
        elif f["status"] == "changed":
            ins = pretty(f["kind"], f["expected"]) if f["kind"] != "text" else str(f["expected"])
            marks.append((a, b, "del", tip, ins, 0))
        else:
            marks.append((a, b, "del", tip, None, 0))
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
            f'<ins class="miss">Missing from the draft: {html.escape(str(f["term"]))}: '
            f'{html.escape(pretty(f["kind"], f["expected"]))}</ins>\n' for f in missing))
    rows = []
    for f in sorted(report["findings"], key=lambda f: (f["status"] == "kept", f["confidence"] != "checked")):
        is_rev = (f["confidence"] == "review" or f["status"] == "review") and f["status"] != "kept"
        pill = "flag" if f["disclosed"] else ("review" if is_rev else f["status"])
        label = "flagged in notes" if f["disclosed"] else ("needs a read" if is_rev else f["status"])
        exp = pretty(f["kind"], f["expected"]) if f["expected"] and f["kind"] != "text" else (f["expected"] or "")
        rows.append("<tr><td>{}</td><td>{}</td><td>{}</td><td><span class='pill p-{}'>{}</span></td><td>{}</td></tr>".format(
            html.escape(str(f["term"])), html.escape(str(exp)), html.escape(str(f["found"] or "not found")),
            pill, html.escape(label), html.escape(f["why"] or "")))
    notes = (f"<div class='notes'><b>Notes from the drafter</b>\n{html.escape(report['notes'])}</div>"
             if report["notes"].strip() else "")
    sent = ""
    if report.get("sentence_changes"):
        items = []
        for c in report["sentence_changes"][:60]:
            old = "".join(f"<div><del>{html.escape(x)}</del></div>" for x in c["old"])
            new = "".join(f"<div><ins>{html.escape(x)}</ins></div>" for x in c["new"])
            items.append(f"<div class='sent'>{old}{new}</div>")
        sent = "<h2>Sentences that changed from the approved version</h2>" + "".join(items)
    bad = "bad" if s["silent_changes"] else "ok"
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>redline: {html.escape(s['title'])}</title><style>{CSS}</style></head><body>
<h1>redline: {html.escape(s['title'])}</h1><p class="sub">{s['terms_locked']} terms locked. Struck red text differs from your terms; green is your term.</p>
<div class="stats"><div class="stat ok"><b>{s['kept']}</b>kept</div><div class="stat {bad}"><b>{s['silent_changes']}</b>changed silently</div>
<div class="stat warn"><b>{s['to_review']}</b>to review</div><div class="stat"><b>{s['flagged_in_notes']}</b>flagged in notes</div></div>
<table><tr><th>Term</th><th>Your term</th><th>In the draft</th><th>Status</th><th>Why</th></tr>{''.join(rows)}</table>
<div class="doc">{''.join(out)}</div>{notes}{sent}
<footer>Made with redline {VERSION}. redline compares wording with the terms you locked. It is not legal advice.</footer>
</body></html>"""


def json_report(report):
    return {k: v for k, v in report.items() if k != "body"}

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


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def parse_json(data):
    def reject(token):
        raise ValueError("non-finite numeric value")
    try:
        return json.loads(data, object_pairs_hook=unique_keys, parse_constant=reject)
    except (ValueError, RecursionError) as error:
        raise RedlineError(f"input is not valid JSON ({error})") from error


def _load_lock(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return parse_json(f.read())
    except OSError as e:
        raise RedlineError(f"cannot read the lock file: {e}")


def output_paths(args):
    """Validate the full set before opening a report or creating a directory."""
    checking = args.cmd == "check"
    inputs = [args.lock, *args.draft] if checking else [args.old, args.new]
    multi = checking and len(args.draft) > 1
    if inputs.count("-") > 1:
        raise RedlineError("stdin may be read only once")
    reports = []
    if args.html:
        if multi:
            for i, doc in enumerate(args.draft, 1):
                name = re.sub(r"[^\w.-]+", "_", os.path.basename(doc))
                reports.append(os.path.join(args.html, f"{i:03d}-{name}.html"))
        else:
            reports = [args.html]
    taken = [p for p in inputs if p != "-"]
    for output in reports + ([args.json] if args.json and args.json != "-" else []):
        if os.path.isdir(output) or os.path.islink(output):
            raise RedlineError("report destination must be a regular file")
        for prior in taken:
            if (os.path.realpath(output).casefold() == os.path.realpath(prior).casefold()
                    or (os.path.exists(output) and os.path.exists(prior) and os.path.samefile(prior, output))):
                raise RedlineError("report destinations must differ from inputs and each other")
        taken.append(output)
    return reports


def _emit(report, args, label=None):
    if args.json == "-":
        return
    if not args.quiet:
        if label:
            print(f"== {label}")
        print(card(report))


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass
    ap = argparse.ArgumentParser(prog="redline", description="Check a draft against the terms you locked.")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="compare one or more drafts with a lock file")
    c.add_argument("--lock", required=True, help="lock file (.json)")
    c.add_argument("--draft", required=True, nargs="+", help="draft file(s) (.docx .odt .md .txt .html), or - for stdin")
    c.add_argument("--html", help="write the red-ink report here (one draft), or into this folder (several drafts)")
    c.add_argument("--json", help="write the full findings to this file, or - to print JSON instead of the card")
    c.add_argument("--quiet", action="store_true", help="print nothing; use the exit code")
    cp = sub.add_parser("compare", help="compare a new version with an approved old version")
    cp.add_argument("--old", required=True)
    cp.add_argument("--new", required=True)
    cp.add_argument("--html")
    cp.add_argument("--json")
    cp.add_argument("--quiet", action="store_true")
    v = sub.add_parser("validate", help="check a lock file for mistakes")
    v.add_argument("lock")
    t = sub.add_parser("text", help="print the plain text of a document")
    t.add_argument("file")
    sub.add_parser("template", help="print an empty lock file")
    sub.add_parser("version")
    restore = sub.add_parser("restore", help="propose exact replacements in a new text file")
    restore.add_argument("--lock", required=True)
    restore.add_argument("--draft", required=True)
    restore.add_argument("-o", "--output", required=True)
    init = sub.add_parser("init", help="extract a proposed lock for human review")
    init.add_argument("approved")
    init.add_argument("-o", "--output", help="create a new file (default stdout)")
    for parser in (c, cp):
        policy = parser.add_mutually_exclusive_group()
        policy.add_argument("--strict", dest="fail_on", action="store_const", const="review",
                            help="also stop for review or disclosed changes")
        policy.add_argument("--fail-on", choices=("critical", "review"), default="critical")
        parser.set_defaults(fail_on="critical")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "restore":
            if not all(path.lower().endswith((".md", ".txt")) for path in (args.draft, args.output)):
                raise RedlineError("restore requires .txt or .md input and output")
            lock = _load_lock(args.lock)
            with open(args.draft, "rb") as f:
                raw = f.read()
            bom = raw[:3] if raw.startswith(b"\xef\xbb\xbf") else b""
            decoded = raw.decode("utf-8-sig")
            newline = "\r\n" if "\r\n" in decoded else "\n"
            draft = decoded.replace(newline, "\n")
            if "\r" in draft or draft.replace("\n", newline) != decoded:
                raise RedlineError("restore requires consistent LF or CRLF newlines")
            report = check(lock, draft)
            proposed = replacements(report, draft)
            if not proposed:
                raise RedlineError("no unambiguous numeric replacements available")
            for a, b, value in reversed(proposed):
                draft = draft[:a] + value + draft[b:]
            final = check(lock, draft)
            with open(args.output, "xb") as out:
                out.write(bom + draft.replace("\n", newline).encode("utf-8"))
            print(f"Proposed {len(proposed)} edits. Review {args.output} before use.")
            print(card(final))
            return decision(final)
        if args.cmd == "init":
            proposed = auto_lock(split_concerns(read_text(args.approved))[0], os.path.basename(args.approved))
            if not proposed["terms"]:
                raise RedlineError("no recognized values; use template to lock wording manually")
            data = json.dumps(proposed, indent=2, ensure_ascii=False)
            if args.output:
                with open(args.output, "x", encoding="utf-8") as out:
                    print(data, file=out)
            else:
                print(data)
            print("Review the proposed values and add any missing terms before use.", file=sys.stderr)
            return 0
        if args.cmd == "template":
            print(json.dumps(TEMPLATE, indent=2, ensure_ascii=False))
            return 0
        if args.cmd == "version":
            print(VERSION)
            return 0
        if args.cmd == "text":
            print(read_text(args.file))
            return 0
        if args.cmd == "validate":
            probs = validate_lock(_load_lock(args.lock))
            if probs:
                print("lock has problems:\n  - " + "\n  - ".join(probs))
                return 2
            print("lock is valid")
            return 0
        if args.cmd in ("compare", "check"):
            reports = output_paths(args)
        if args.cmd == "compare":
            report = compare(read_text(args.old), read_text(args.new),
                             title=f"{os.path.basename(args.new)} vs {os.path.basename(args.old)}")
            if args.html:
                with open(args.html, "w", encoding="utf-8") as f:
                    f.write(html_report(report))
            if args.json == "-":
                print(json.dumps(json_report(report), indent=2, ensure_ascii=False, default=str))
            elif args.json:
                with open(args.json, "w", encoding="utf-8") as f:
                    json.dump(json_report(report), f, indent=2, ensure_ascii=False, default=str)
            _emit(report, args)
            return decision(report, args.fail_on)
        if args.cmd != "check":
            ap.print_help()
            return 2
        lock = _load_lock(args.lock)
        probs = validate_lock(lock)
        if probs:
            raise RedlineError("the lock file has problems:\n  - " + "\n  - ".join(probs))
        multi = len(args.draft) > 1
        if multi and args.html:
            os.makedirs(args.html, exist_ok=True)
        results, worst = [], 0
        for index, path in enumerate(args.draft):
            text = (sys.stdin.buffer.read().decode("utf-8-sig") if path == "-" else read_text(path))
            report = check(lock, text)
            report["file"] = path
            results.append(report)
            if args.html:
                out = reports[index]
                with open(out, "w", encoding="utf-8") as f:
                    f.write(html_report(report))
            _emit(report, args, label=path if multi else None)
            code = decision(report, args.fail_on)
            if code and worst != 1:
                worst = code
        payload = [json_report(r) for r in results] if multi else json_report(results[0])
        if args.json == "-":
            print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
        elif args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False, default=str)
        return worst
    except (RedlineError, OSError, ValueError, RecursionError, OverflowError) as e:
        print(f"redline: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
