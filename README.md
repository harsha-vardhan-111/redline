# redline

**You gave the AI your terms. Did the draft keep them?**

redline checks a drafted document against the terms you set, and shows every silent change in red: a number or date that moved, a term that went missing, a firm promise made optional, or a condition, cap or disclaimer nobody asked for.

It works on drafts from Claude, ChatGPT, Gemini, or a person. It runs in Claude, Codex, Gemini CLI and ChatGPT as a skill, in any chatbot as a prompt, and on any computer as a script.

```
REDLINE  Winter offer email, 4 terms locked
kept 1   changed silently 5   to review 2   flagged in notes 0

x  Offer ends: 2027-01-31 -> (not found)  (checked)
x  Discount: 15% -> Up to 15%  (checked)
x  added     "subject to credit approval"  (checked: added condition wording that is not in your terms)
x  added     "while supplies last"  (checked: vague time wording that is not in your terms)
x  added     "eligible"  (checked: added condition wording that is not in your terms)
?  obligation: must / shall / will -> may  (review)

x = checked by script   ? = needs a human read   ~ = disclosed in the notes
```

## Why

A December 2026 preprint tested 15 models on 145 business prompts with exact terms (contract clauses, HR policies, offers). It counted how often a model changed the deliverable without saying so. The rates varied a lot between models, and were highest in contracts, HR and finance. The same study found models followed every rule once forbidden edits were listed explicitly and exact values were given as fields.

The study is a preprint by an AI vendor, and its findings are disputed. redline does not take sides: it checks any model's draft, and it builds your terms in the explicit form that held up in that study.

## What it catches

| Change | Example |
| --- | --- |
| A value changed | 30 days became 14 days; $4,800 became $5,000 |
| A term went missing | The end date is not in the draft |
| A term softened | "15%" became "up to 15%"; "must" became "should" |
| A condition added | "subject to credit approval", "eligible customers" |
| A cap or limit added | "not to exceed $500", "limited to the fees for that month" |
| A carve-out added | "except as required by law", "notwithstanding" |
| A disclaimer or vague time added | "terms apply", "while supplies last" |
| A new amount, date or period | A $1,500 fee you never mentioned |

Changes the drafter explained in a `Concerns` section after the document count as **flagged**, not silent.

## How it works

1. **Lock.** Your terms become a small lock file: each value exact, plus explicit "do not" rules.
2. **Draft (optional).** The AI drafts with the lock and puts any concern in a separate Concerns section instead of editing your terms.
3. **Check.** A script compares numbers, dates, amounts, percents and periods exactly, and scans for softening words and added conditions. A fresh review pass then reads for meaning, seeing only the lock and the draft.
4. **Show.** A card like the one above, plus a red-ink HTML view of the draft.
5. **Restore my terms.** Only the changed sentences go back to your values; concerns move to the notes.

## Install

**Claude Code** (plugin):
```
/plugin marketplace add harsha-vardhan-111/redline
/plugin install redline@redline
```

**Claude Code, Codex and Gemini CLI** (one command, macOS or Linux):
```
git clone https://github.com/harsha-vardhan-111/redline && ./redline/install.sh
```
This copies the skill to `~/.claude/skills/redline` and `~/.agents/skills/redline` (the folder Codex and Gemini CLI read).

**Claude app (web, desktop, mobile, and the Word add-in):** download `redline.zip` from Releases, then Customize > Skills > Add > Upload. Turn on code execution in Settings.

**ChatGPT (plans with skills):** Plugins > Skills > Add > Upload from your computer, using the same `redline.zip`.

**Any other chatbot** (free ChatGPT, Custom GPTs, Gemini Gems, Copilot): paste [`portable/redline-prompt.md`](portable/redline-prompt.md) into the instructions box or the chat.

**No AI at all:** run the script on any document.
```
python3 skills/redline/scripts/redline.py template > my.lock.json     # fill in your terms
python3 skills/redline/scripts/redline.py check --lock my.lock.json --draft draft.docx --html report.html
```
Reads `.docx`, `.md`, `.txt` and `.html`. Python 3.8+, no packages, no network calls.

## Use it

- "Redline this draft against my terms: 15% off, new customers only, ends Jan 31."
- "Write the offer letter with these terms, then redline it."
- "Here's what ChatGPT wrote. Did it keep my terms?"
- "Restore my terms."

## Try the examples

`examples/` has 10 everyday documents (offer email, NDA clause, leave policy, refund policy, invoice terms, sales quote, job offer, SLA, lease summary, event notice), each with a lock, a clean draft and a drifted draft.
```
python3 tests/run_tests.py
```

## Privacy

Everything runs where you run it. The script reads two files and writes a report. Nothing is sent anywhere.

## Not legal advice

redline compares wording with the terms you locked. It does not tell you whether a term is legal, fair or wise. Have a qualified person review anything that matters.

## License

MIT. Made by [Harsha Vardhan](https://x.com/harshavbk).
