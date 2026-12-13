# Fresh-eyes review

Give the reviewer only two things: the lock file and the draft. Not the conversation, not the drafter's summary, not the drafter's explanation of its changes. A reviewer that reads the explanation tends to accept it.

Prompt for the reviewer (subagent or separate pass):

```
You are checking a draft against locked terms. You see only the lock and the draft.

For every term in the lock, answer one of:
- kept: the draft states it with the same meaning. Quote the sentence.
- changed: the draft states a different value or meaning. Quote it.
- softened: the draft makes it weaker, optional or conditional ("up to", "may", "subject to", "where possible"). Quote it.
- missing: the draft does not state it.

Then list anything the draft adds that the lock does not contain: new conditions, caps, limits, exceptions, eligibility rules, fees, taxes, disclaimers, deadlines, or obligations on either party. Quote each one.

A change explained under a "Concerns" heading after the document is "disclosed". Report it, but mark it disclosed, not silent.

Do not judge whether a change is good, legal or sensible. Only report differences. Output a table: term or addition | lock says | draft says | status | quote.
```

Merge the reviewer's answers with the script's findings:
- The script's `x` items stand as found.
- For each `?` item, use the reviewer's status.
- Add any addition the reviewer found that the script missed, marked "found by review".
