# Redline

**Automatic checks for the terms AI agents edit.** Protect a document once. When Codex or Claude Code tries to finish a turn, Redline checks the edited document against its approved values and can request one correction pass. Free, MIT-licensed, local Python 3.8+ and Git. No Redline account or API key.

[![A six-word ChatGPT headline keeps both dollar amounts. Redline flags the missing card processing fee disclosure for review. Restoring it passes all three checks.](demo/pricing.webp)](demo/)

**[Run the pricing example](demo/)** · The prompt asked for a headline without fine print. The page still needed a disclosure. Redline checked the two amounts and the sentence we explicitly marked as required.

## Enable automatic checks

Run these commands from your project root. Replace `docs/pricing.md` with an approved document in your Git checkout. Keep the Redline checkout separate and available.

```sh
git clone https://github.com/harsha-vardhan-111/redline.git ../redline
python3 ../redline/install.py --hooks --project . --protect docs/pricing.md --dry-run
python3 ../redline/install.py --hooks --project . --protect docs/pricing.md
```

1. Inspect the proposed `docs/pricing.md.redline.json`. It contains the source text. Check the extracted values and add any missing wording or anchors. Commit the reviewed lock alongside the approved document. Existing locks are preserved.
2. Restart your agent and review its project trust and hook prompts. In Codex, open `/hooks` to review and trust the command. The command above sets up both agents. Add `--agent codex` or `--agent claude-code` to select one. Repeat `--protect` for additional documents.
3. Ask the agent to edit a protected document. Redline runs when the agent tries to finish. To check the current changes yourself, run `python3 ../redline/skills/redline/scripts/guard.py check`. Add `--all` to scan unchanged pairs, or `--json` for machine-readable findings.

### What happens at the end of a turn?

| Result | Hook behavior |
| --- | --- |
| No findings or no protected changes | Finish normally |
| Confirmed silent change | Ask the agent to correct its own unintended edits once |
| Uncertain wording or disclosed change | Show a review message |
| Lock changed, input unreadable or retry exhausted | Show a warning and leave the decision to the user |

The hook is read-only. The agent decides how to respond. Its continuation receives counts and line numbers, without raw document instructions. Redline never stages files or approves a lock automatically. Treat a hook as feedback, not a merge restriction. Use required CI checks for enforcement.

**Scope.** Checks cover changed documents with adjacent locks in the current working tree relative to Git HEAD, including pre-existing edits. Changes already committed before the agent stops need a staged or CI check. The hook does not inspect chat answers, reconstruct arbitrary user instructions or validate application behavior. Only local clients supporting Stop hooks can run this workflow.

The installer merges a command into `.codex/hooks.json` and `.claude/settings.local.json`. It uses absolute paths on your machine. Keep these entries local. Remove them with `python3 ../redline/install.py --hooks --project . --uninstall` from the same Python environment before moving Redline. Uninstall keeps locks, other hooks and skills. See the [Codex](https://developers.openai.com/codex/hooks/) and [Claude Code](https://code.claude.com/docs/en/hooks) hook references for host settings.

### Optional MCP connector

Register the following local stdio server with an MCP client. Replace the example path with the absolute path to your Redline checkout. Clients with other config formats can use the same command and arguments.

```json
{
  "mcpServers": {
    "redline": {
      "command": "python3",
      "args": ["-I", "/absolute/path/redline/skills/redline/scripts/mcp_server.py"]
    }
  }
}
```

The default tools accept inline text. `redline_lock` proposes terms, `redline_compare` compares two versions and `redline_check` checks an explicit lock. Add `"--workspace", "/absolute/path/to/project"` to the args array to enable `redline_workspace` for that checkout. The client cannot supply file paths to these tools. The connector runs on request. Automatic invocation uses the Stop hook above. Data returned to a hosted agent is subject to that agent's privacy policies.

### Optional Git pre-commit check

Use the [pre-commit framework](https://pre-commit.com/) with this repository's `redline` hook. Pin `rev` to a reviewed commit containing `.pre-commit-hooks.yaml`.

```yaml
repos:
  - repo: https://github.com/harsha-vardhan-111/redline
    rev: bf4cad8f1f6e6327cd06f284c5dbb0d6c678fb29
    hooks:
      - id: redline
```

Run `pre-commit install` in your project. This checks the staged document bytes, even if your working copy differs. A new lock must match the staged file. Changes to committed locks require review and cause a nonzero result. Coordinate intentional lock updates with the owner and your team's approval process. The same manual check is available through `guard.py staged`.

## Example

| Approved | Draft | Finding |
| --- | --- | --- |
| Payment within **30 days** | Payment within **14 days** | Changed |
| Refund within **14 days** | Refund within **30 days** | Changed |
| Salary **$150,000** | Salary **€150,000** | Currency changed |
| Company shall reimburse employee | Employee shall reimburse company | Review obligation |

Both deadlines still appear in the draft. Redline uses nearby labels to catch the swap.

## Try the optional local review page

```sh
cd ../redline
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

`init` extracts recognizable monetary amounts, dates, percentages and durations. It includes the original text in the lock. Generated locks set `approved_copy` to true, so edits outside the matched values also prompt review. Rephrasing can trigger this check. Use a curated lock without that flag when wording is flexible. Use [the lock format](skills/redline/references/lock-format.md) to add exact wording, plain numbers or an explicit label such as `{"name":"Deposit","kind":"money","value":"$500","anchor":"deposit"}`.

`restore` creates a new Markdown or text file and checks it again. It proposes replacements only for supported numeric values with matching sentence context in the source, compatible units and unique labels. It declines ambiguous edits, missing clauses and disclosures. Review the proposed file before using it.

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

## Install the skill separately

A skill teaches agents the review workflow. Skill installation alone does not enable hooks.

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

`--project` writes `.agents/skills`, `.claude/skills` and `.github/skills` in a repo, so everyone who clones it gets the skill. Use `--uninstall --agent codex` for one agent or `--uninstall` for all managed user copies. Some agents share a folder. The installer declines unrelated or unmarked folders, including older installations. Move those aside before upgrading. It backs up modified managed copies on reinstall and leaves them alone on uninstall.

### Chat apps

Chat apps need an explicit request for each review. The automated Git workflow above runs in supported coding clients.

- **With an import option for custom skills**, use [redline.zip](dist/redline.zip) in the skill importer. Enable Python execution if the host requires it. File support varies by client and plan.
- **With a Python sandbox**, attach [redline.py](skills/redline/scripts/redline.py) if supported and ask the assistant to run `compare --strict` on the two supplied documents. Ask for the actual tool output. An ordinary attachment does not install a skill.
- **For a text-only chat** in Gemini, Claude, ChatGPT or another assistant, paste the [portable prompt](portable/redline-prompt.md) with your approved terms and draft. Expect a manual comparison. Double-check important changes with the local CLI.

### No AI at all

```
python3 skills/redline/scripts/redline.py template > my.lock.json     # fill in your terms
python3 skills/redline/scripts/redline.py check --lock my.lock.json --draft draft.docx --html report.html
python3 skills/redline/scripts/redline.py compare --old approved.docx --new draft.docx --html report.html
```
Reads `.docx` (including headers, footers and notes), `.odt`, `.md`, `.txt` and `.html`. It extracts text without rendering layouts or resolving every style or tracked change. Check the extracted text with `redline.py text FILE`. PDFs require a separate text extraction step. Screenshots and video are outside the checker’s scope. One file, Python 3.8+, no packages, no network calls. See the policy table above for exit codes.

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

The [composite Action](action.yml) runs the bundled checker with strict policy by default. Use a fresh checkout with Python 3, no existing `redline-reports/` directory and at least one tracked lock. With `base-sha`, the Action blocks modified or deleted locks by default. Use `lock-changes: warn` only for an independently approved migration. Without a base commit, the Action can only evaluate the current locks. Require code owner approval for `*.redline.json` through repository settings to enforce review. Reports stay on the runner unless you explicitly upload them.

No lock yet? `compare` checks an edit against the last approved version:
```
git show main:docs/pricing.md > /tmp/approved.md
python3 ../redline/skills/redline/scripts/redline.py compare --strict --old /tmp/approved.md --new docs/pricing.md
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

The [handwritten suite](tests/test_review.py) adds 28 cases outside the mutation generator. Its detection metrics group violations and review requests together. It also checks each expected exit code. These are regression fixtures, not estimates of accuracy on customer documents.

[Release regressions](tests/test_release.py) include 336 label swaps and 336 unchanged controls, plus restoration, installer, report paths, lock changes and ZIP consistency. [Agent fixtures](tests/agent_clients.py) run the real coding clients against fixed replies on loopback. A changed document must cause exactly one continuation containing Redline’s reason. A clean one must cause none. This tests the hooks without a paid model or a user account. It cannot predict whether a model will fix an error.

## Privacy

The standalone checker makes no network calls. Studio binds to loopback and keeps the comparison in memory. Drafts, locks and reports may contain sensitive information. Running inside an AI service or CI environment is subject to that service’s data handling.

## Not legal advice

redline compares wording with the terms you locked. It does not tell you whether a term is legal, fair or wise. Have a qualified person review anything that matters.

## License

MIT. Made by [Harsha Vardhan](https://x.com/harshavbk).
