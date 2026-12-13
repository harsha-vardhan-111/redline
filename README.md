# redline

**You gave the AI your terms. Did the draft keep them?**

redline checks a drafted document against the terms you set, and shows every silent change in red: a number or date that moved, a term that went missing, a firm promise made optional, or a condition, cap or disclaimer nobody asked for.

It works on drafts from Claude, ChatGPT, Gemini, or a person. It runs as a skill in Claude, ChatGPT and 10 coding agents (Claude Code, Codex, Cursor, GitHub Copilot, Gemini CLI, Windsurf, OpenCode, Cline, Roo Code, Goose), as a rule in any agent that reads AGENTS.md, as a prompt in any chatbot, as a CI check, and on any computer as a script.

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

### Coding agents

One command, any agent (uses the open [skills](https://github.com/vercel-labs/skills) installer):
```
npx skills add harsha-vardhan-111/redline
```

Or clone and run the installer. It finds the agents on your machine and copies the skill into each one's folder (macOS, Linux, Windows; Python 3.8+):
```
git clone https://github.com/harsha-vardhan-111/redline
python3 redline/install.py            # every agent found
python3 redline/install.py --list     # what is found and installed
python3 redline/install.py --project  # into the current repo, for the whole team
```

| Agent | Folder the installer uses | Other ways |
| --- | --- | --- |
| Claude Code | `~/.claude/skills` | `/plugin marketplace add harsha-vardhan-111/redline` then `/plugin install redline@redline` |
| Codex | `~/.agents/skills` | `$skill-installer` |
| Cursor | `~/.cursor/skills` | also reads `~/.claude/skills` and `.agents/skills` |
| GitHub Copilot (VS Code, CLI) | `~/.copilot/skills` | `gh skill install harsha-vardhan-111/redline redline` |
| Gemini CLI | `~/.gemini/skills` | `/skills reload` after installing |
| Windsurf | `~/.codeium/windsurf/skills` | |
| OpenCode | `~/.config/opencode/skills` | also reads `~/.claude/skills` and `~/.agents/skills` |
| Cline | `~/.agents/skills` | |
| Roo Code | `~/.roo/skills` | |
| Goose | `~/.config/goose/skills` | |
| Aider, Continue, Zed, others | | paste [`portable/AGENTS-snippet.md`](portable/AGENTS-snippet.md) into `AGENTS.md` or your rules file |

`--project` writes `.agents/skills`, `.claude/skills` and `.github/skills` in a repo, so everyone who clones it gets the skill. `--uninstall` removes it everywhere.

### Chat apps

**Claude app (web, desktop, mobile, and the Word add-in):** download `redline.zip` from Releases, then Customize > Skills > Add > Upload. Turn on code execution in Settings.

**ChatGPT (plans with skills):** Plugins > Skills > Add > Upload from your computer, using the same `redline.zip`.

**Any other chatbot** (free ChatGPT, Custom GPTs, Gemini, Gems, Copilot): paste [`portable/redline-prompt.md`](portable/redline-prompt.md) into the instructions box or the chat.

### No AI at all

```
python3 skills/redline/scripts/redline.py template > my.lock.json     # fill in your terms
python3 skills/redline/scripts/redline.py check --lock my.lock.json --draft draft.docx --html report.html
python3 skills/redline/scripts/redline.py compare --old approved.docx --new draft.docx --html report.html
```
Reads `.docx` (ignores tracked deletions, includes text boxes and footnotes), `.odt`, `.md`, `.txt` and `.html`. One file, Python 3.8+, no packages, no network calls. Exit code 0 means every term kept, 1 means silent changes, 2 means a problem with the inputs.

## Use it

- "Redline this draft against my terms: 15% off, new customers only, ends Jan 31."
- "Write the offer letter with these terms, then redline it."
- "Here's what ChatGPT wrote. Did it keep my terms?"
- "Compare this version with the one legal approved."
- "Restore my terms."

### In a code repo

Coding agents edit documents too: pricing pages, terms of service, privacy policies, SLA and limits docs, READMEs, release notes, email templates, locale files. Put a lock next to any document whose numbers must not move (`docs/pricing.md.redline.json` beside `docs/pricing.md`), then:

- ask the agent "update the pricing page copy, then redline it", or
- copy [`examples/ci/redline-check.yml`](examples/ci/redline-check.yml) into `.github/workflows/` so every pull request is checked against every lock in the repo, with the red-ink reports attached, or
- add the [pre-commit hook](examples/ci/pre-commit-config.yaml).

No lock yet? `compare` checks an edit against the last approved version:
```
git show main:docs/pricing.md > /tmp/approved.md
python3 redline.py compare --old /tmp/approved.md --new docs/pricing.md
```

## Tests

```
python3 tests/run_tests.py                       # 10 everyday documents
python3 -m unittest tests.test_unit tests.test_install
python3 tests/test_generated.py                  # prints a scorecard
```

`examples/` has 10 everyday documents (offer email, NDA clause, leave policy, refund policy, invoice terms, sales quote, job offer, SLA, lease summary, event notice), each with a lock, a clean draft and a drifted draft.

`test_generated.py` builds 360 cases from them. It changes, deletes and softens every term, adds a conflicting second mention, removes or adds a negation and appends 15 kinds of hedge, and each one must be caught. It also rewrites each clean draft in ways that keep the meaning (CRLF line endings, smart quotes, five date formats, "15 percent" for "15%", "USD 4,800" for "$4,800", "thirty (30) days", bold values, a byte order mark, a neutral extra sentence), and none of those may raise an alarm. Eight realistic clean documents (pricing page, API limits, release notes, an invitation, a rupee rental listing and more) must pass with nothing flagged.

Current result: 360 of 360, plus 59 unit and installer tests, on Python 3.8, 3.10 and 3.12. CI runs the same suite on Linux, macOS and Windows.

## Privacy

Everything runs where you run it. The script reads two files and writes a report. Nothing is sent anywhere.

## Not legal advice

redline compares wording with the terms you locked. It does not tell you whether a term is legal, fair or wise. Have a qualified person review anything that matters.

## License

MIT. Made by [Harsha Vardhan](https://x.com/harshavbk).
