---
name: redline
description: Check a drafted document against the terms you set. Lists every number, date, condition or caveat the draft changed, added or softened. Use for offers, contracts, policies, emails.
---

# redline

redline compares a draft with the terms the user actually gave, and shows every silent change: a number or date that moved, a term that went missing, a firm term made optional ("must" to "may", "15%" to "up to 15%"), or a condition, cap, carve-out or disclaimer nobody asked for. It works on drafts written by any model or any person.

Use it when the user:
- asks to check, verify, compare or "redline" a draft against their terms, a term sheet, a brief or an earlier approved version;
- asks you to draft a document with exact terms (offer, quote, contract clause, policy, job offer, SLA, notice) and wants it to match;
- pastes a draft from another AI and asks whether it says what they asked for.

## Workflow

### 1. Lock the terms

Write the user's terms into `redline.lock.json` using the format in `references/lock-format.md`.

- Copy every value exactly as the user gave it. One fact per term.
- Put the user's own words, unedited, in `source_text`.
- Add nothing the user did not say. If a value is unclear, ask.
- Show the lock to the user as a short table (term, value) and ask "Is this right?" before checking. Skip the question only if the user said to check right away.

### 2. Draft (only when the user asked you to write the document)

Follow `references/drafting-rules.md`. In short: write the terms literally, and put any concern, suggestion or legal worry in a separate `## Concerns` section after the document. Never change a term inside the document to fix a concern.

### 3. Run the check

Save the draft as a file (`.md`, `.txt`, `.html` or `.docx`; for a PDF or pasted text, save the text as `draft.txt`). Then run the script in this skill's `scripts/` folder:

```
python3 scripts/redline.py check --lock redline.lock.json --draft draft.md --html redline-report.html --json redline-report.json
```

- In Claude Code the folder is `${CLAUDE_SKILL_DIR}`. In the Claude app and ChatGPT the skill folder is in the sandbox, so keep the path relative. In Codex and Gemini CLI use the folder the skill was installed in.
- The script needs only Python 3.8+ and makes no network calls.
- Exit code 1 means silent changes were found; that is a result, not an error.
- If Python cannot run here, do the same checks by hand (every number, date, percent, amount and duration; softening words; added conditions, caps, carve-outs and disclaimers) and tell the user the script did not run.

### 4. Review with fresh eyes

The script checks hard facts. Items it marks `?` (review) need a reading for meaning. Follow `references/reviewer.md`.

- Where the platform can start a subagent (Claude Code, Codex, Gemini CLI), give it only the lock and the draft, never the conversation or the drafter's summary.
- Otherwise, do one separate pass that reads only the lock and the draft.
- Do not ask the drafting model to report its own changes: models under-report their own edits.

### 5. Show the result

1. The card the script printed, in a code block, unchanged.
2. One to three sentences: what changed silently, what to look at, what was disclosed.
3. The path of `redline-report.html` (a red-ink view of the draft).

### 6. Restore my terms (only when the user asks)

Rewrite only the sentences that changed, back to the locked values. Move any real concern into the `## Concerns` section instead of deleting it. Run the check again and show the new card; it must show 0 silent changes.

In the Claude for Word add-in, turn on Track Changes first (or ask the user to), so every restored term shows as a tracked change.

## Rules

- Never remove a concern; move it into Concerns. If a term looks unlawful or risky, say so there. redline makes changes visible; it does not hide them.
- Never say "no changes" unless the check ran and the review pass is done.
- End every result with: "redline compares wording with your terms. It is not legal advice."
- Everything stays local: the script reads files and writes a report, nothing else.
