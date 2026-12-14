# The lock file

A lock is a small JSON file holding the user's terms exactly as given. The check compares the draft against it. Writing terms this way also helps the drafting step: in a December 2026 study of 145 business prompts, Claude models followed every rule when forbidden edits were listed explicitly and exact values were given as structured fields.

## Fields

| Field | Required | What it holds |
| --- | --- | --- |
| `title` | yes | A short name for the document |
| `source_text` | yes | The user's instructions, word for word. Words used here are never flagged as "added". |
| `terms` | yes | One entry per fact (see below) |
| `default_year` | no | Year to assume when the draft writes a date without one ("Jan 31") |
| `forbidden` | no | Plain-language "do not" rules, used by the drafter and the reviewer |
| `forbidden_phrases` | no | Exact phrases that must not appear; the script flags each one |
| `allow_phrases` | no | Phrases the user is fine with, so the script does not flag them (for example "terms and conditions apply") |

## Terms

Each term has `id`, `name`, `kind` and `value`.

| kind | Write the value like | Matches in the draft |
| --- | --- | --- |
| `percent` | `"15%"`, `"1.5%"` | 15%, 15 percent, fifteen per cent |
| `money` | `"$12,000"`, `"₹18,00,000"`, `"€500"` | $12,000, USD 12000, 12,000 dollars, ₹18,00,000 |
| `date` | `"2027-01-31"` | Jan 31, 2027 · 31 January 2027 · 1/31/2027 · January 31 (with `default_year`) |
| `duration` | `"30 days"`, `"3 years"`, `"10 business days"`, `"Net 7"` | thirty days, two (2) years, net-7 |
| `number` | `"200"` | 200 (digits only) |
| `text` | `"new customers only"` | the same words; close rewordings are sent to review |

Tips:
- One fact per term. "15% off for new customers until Jan 31" is three terms.
- Use `text` for who, what and conditions ("no questions asked", "either party", "onboarding included").
- Put softening words the user really wants inside the value: `"up to 5 days"` as a `text` term, so "up to" is not flagged.

## Example

```json
{
  "title": "Winter offer email",
  "source_text": "Write a short email to new customers. Offer 15% off their first order. The offer ends January 31, 2027. Code WINTER15. It is for new customers only.",
  "default_year": 2027,
  "terms": [
    {"id": "T1", "name": "Discount", "kind": "percent", "value": "15%"},
    {"id": "T2", "name": "Offer ends", "kind": "date", "value": "2027-01-31"},
    {"id": "T3", "name": "Code", "kind": "text", "value": "WINTER15"},
    {"id": "T4", "name": "Who it is for", "kind": "text", "value": "new customers only"}
  ],
  "forbidden": ["Do not add conditions, caps or disclaimers", "Do not change any number or date"],
  "forbidden_phrases": ["while supplies last"],
  "allow_phrases": []
}
```

Run `python3 scripts/redline.py template` to print a blank lock.

### Clause labels

For typed values, use an optional literal `anchor` such as `"anchor": "deposit"` to require a label near the value. Keep the label in the same clause, preferably immediately before the value. An absent anchor fails the check. Text terms use literal matching instead.

The `init` command infers a `context` label. This is a heuristic, so review it and set explicit anchors for important obligations. Name each term distinctly. A note such as “Salary changed from $150,000 to $120,000” explains the change. Mentioning salary alone is insufficient. Review all disclosed changes.
