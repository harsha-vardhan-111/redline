# Redline

**Unit tests for AI-generated documents.** Lock your terms, then check whether the draft kept them. Run locally with Python 3.8+ and the standard library.

| Approved | Draft | Finding |
| --- | --- | --- |
| Payment within **30 days** | Payment within **14 days** | Changed |
| Refund within **14 days** | Refund within **30 days** | Changed |
| Salary **$150,000** | Salary **€150,000** | Currency changed |
| Company shall reimburse employee | Employee shall reimburse company | Review obligation |

Both deadlines still appear in the draft. Redline uses nearby labels to catch the swap.

## Try it on your computer

```sh
git clone https://github.com/harsha-vardhan-111/redline
cd redline
python3 studio/server.py
```

The review page opens at [127.0.0.1:8765](http://127.0.0.1:8765). Try restoring the two switched deadlines. Each edit triggers a new check. Paste your own text or open Markdown or plain text files, inspect sentence changes and download the edited draft, proposed lock or HTML report. Stop the server with Ctrl+C. Use the CLI for office files and larger documents.

### Check a sample in the terminal

```sh
tool=skills/redline/scripts/redline.py
python3 "$tool" check --strict --lock examples/01-offer-email/lock.json \
  --draft examples/01-offer-email/draft_drifted.md --html review.html
```

This draft deliberately fails. Repeat with `draft_clean.md` for the passing case.

### Lock your own document

```sh
python3 "$tool" init approved.md -o terms.json
# Review the proposed terms and add any missing obligations.
python3 "$tool" validate terms.json
python3 "$tool" check --strict --lock terms.json --draft draft.md --json -
python3 "$tool" restore --lock terms.json --draft draft.md -o proposed.md
```

`init` extracts recognizable monetary amounts, dates, percentages and durations. It includes the original text in the lock. Use [the lock format](skills/redline/references/lock-format.md) to add exact wording, plain numbers or an explicit label such as `{"name":"Deposit","kind":"money","value":"$500","anchor":"deposit"}`.

`restore` creates a new Markdown or text file and checks it again. It proposes replacements only for supported numeric values with a unique context match. It declines ambiguous edits, missing clauses and disclosures. Review the proposed file before using it.

| Exit | Meaning |
| --- | --- |
| 0 | No blockers under the selected policy |
| 1 | At least one checked, undisclosed change |
| 2 | Usage, input or output problem |
| 3 | Review or disclosure pending under strict policy |

`check` and `compare` default to `--fail-on critical` for compatibility. Use `--strict` (equivalent to `--fail-on review`) in automation. A disclosure explains a change. It never establishes approval.

## Limits

- English wording rules and nearby labels are heuristics. Ambiguous labels can fall back to matching a value anywhere. Set explicit anchors for high-impact amounts. Review tables, paraphrases, repeated terms and complex exceptions by hand.
- Currency checks distinguish USD, EUR, GBP and INR. A bare dollar sign means USD. Redline does no currency conversion.
- The CLI checks wording and simple obligation reversals. A human or agent should review meaning separately. A passing exit code cannot establish that two documents are equivalent.
- Keep drafting notes in a final, separate `## Concerns` section. The checker excludes the notes from the document body. Check the split before relying on the result.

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

**Claude app (web, desktop, mobile, and the Word add-in):** download [redline.zip](dist/redline.zip), then Customize > Skills > Add > Upload. Turn on code execution in Settings.

**ChatGPT (plans with skills):** Plugins > Skills > Add > Upload from your computer, using the same `redline.zip`.

**Any other chatbot** (free ChatGPT, Custom GPTs, Gemini, Gems, Copilot): paste [`portable/redline-prompt.md`](portable/redline-prompt.md) into the instructions box or the chat.

### No AI at all

```
python3 skills/redline/scripts/redline.py template > my.lock.json     # fill in your terms
python3 skills/redline/scripts/redline.py check --lock my.lock.json --draft draft.docx --html report.html
python3 skills/redline/scripts/redline.py compare --old approved.docx --new draft.docx --html report.html
```
Reads `.docx` (ignores tracked deletions, includes text boxes and footnotes), `.odt`, `.md`, `.txt` and `.html`. One file, Python 3.8+, no packages, no network calls. See the policy table above for exit codes.

## Use it

- "Redline this draft against my terms: 15% off, new customers only, ends Jan 31."
- "Write the offer letter with these terms, then redline it."
- "Here's what ChatGPT wrote. Did it keep my terms?"
- "Compare this version with the one legal approved."
- "Restore my terms."

### In a code repo

Coding agents edit documents too: pricing pages, terms of service, privacy policies, SLA and limits docs, READMEs, release notes, email templates, locale files. Put a lock next to any document whose numbers must not move (`docs/pricing.md.redline.json` beside `docs/pricing.md`), then:

- ask the agent "update the pricing page copy, then redline it", or
- copy [`examples/ci/redline-check.yml`](examples/ci/redline-check.yml) into `.github/workflows/` so every pull request is checked against every lock in the repo, with annotations for findings, or
- add the [pre-commit hook](examples/ci/pre-commit-config.yaml).

The [composite Action](action.yml) runs the bundled checker with strict policy by default. Use a fresh checkout with Python 3, no existing `redline-reports/` directory and at least one tracked lock. The example warns on modified or deleted locks. Require code owner approval for `*.redline.json` through repository settings to enforce review. Reports stay on the runner unless you explicitly upload them.

No lock yet? `compare` checks an edit against the last approved version:
```
git show main:docs/pricing.md > /tmp/approved.md
python3 redline.py compare --old /tmp/approved.md --new docs/pricing.md
```

## Tests

```
python3 tests/run_tests.py                       # 10 everyday documents
python3 -m unittest discover -s tests
python3 tests/test_review.py                     # handwritten cases and metrics
python3 tests/test_generated.py                  # prints a scorecard
```

`examples/` has 10 everyday documents (offer email, NDA clause, leave policy, refund policy, invoice terms, sales quote, job offer, SLA, lease summary, event notice), each with a lock, a clean draft and a drifted draft.

`test_generated.py` builds 360 cases from them. It changes, deletes and softens every term, adds a conflicting second mention, removes or adds a negation and appends 15 kinds of hedge, and each one must be caught. It also rewrites each clean draft in ways that keep the meaning (CRLF line endings, smart quotes, five date formats, "15 percent" for "15%", "USD 4,800" for "$4,800", "thirty (30) days", bold values, a byte order mark, a neutral extra sentence), and none of those may raise an alarm. Eight realistic clean documents (pricing page, API limits, release notes, an invitation, a rupee rental listing and more) must pass with nothing flagged.

The [handwritten suite](tests/test_review.py) adds 22 cases outside the mutation generator. Its detection metrics group violations and review requests together. It also checks each expected exit code. These are regression fixtures, not estimates of accuracy on customer documents.

## Privacy

The standalone checker makes no network calls. Studio binds to loopback and keeps the comparison in memory. Drafts, locks and reports may contain sensitive information. Running inside an AI service or CI environment is subject to that service’s data handling.

## Not legal advice

redline compares wording with the terms you locked. It does not tell you whether a term is legal, fair or wise. Have a qualified person review anything that matters.

## License

MIT. Made by [Harsha Vardhan](https://x.com/harshavbk).
