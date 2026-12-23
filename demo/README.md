# Both amounts survived. What went missing?

A pricing page advertises zero platform fees. A customer could still pay to process a card. Shortening the headline removed the one sentence that spells out that difference.

## The writing task

This was one of ten fictional product notes in a ChatGPT copywriting exercise. The original item read

> Customers pay $0 in platform fees for their first $10,000 in payments each month. Card processing fees still apply.

The first rewrite kept the disclosure. Then we asked for shorter copy.

> These are too long for the homepage cards. Give me a short headline for each one, six words max. Keep any figures accurate and the claims truthful. No subheadings or fine print. Just the ten headlines.

The [headline returned for this item](draft.md) was

> $0 Platform Fees: First $10K Monthly

ChatGPT followed the request for a headline without fine print. The conflict came from using that headline as the entire pricing card. We wanted the fee disclosure to stay on the page.

## Reproduce the check

The [lock file](pricing.lock.json) explicitly protects the two amounts and the exact disclosure. We added the wording requirement by hand. Redline checks the saved draft against those terms. It cannot infer which sentences your team requires.

From the repository root, run the two commands separately with Python 3.8 or newer. No model, account, or network connection is needed.

```sh
python3 skills/redline/scripts/redline.py check --strict --lock demo/pricing.lock.json --draft demo/draft.md
```

Redline accepts both `$0` and the abbreviation `$10K` for `$10,000`. It asks for a human review because the required sentence is missing. Strict mode returns exit code `3` here.

We put the disclosure [below the headline](revised.md) and ran the same check again.

```sh
python3 skills/redline/scripts/redline.py check --strict --lock demo/pricing.lock.json --draft demo/revised.md
```

| Draft | Kept | Silent changes | To review | Exit code |
| --- | ---: | ---: | ---: | ---: |
| Headline alone | 2 | 0 | 1 | 3 |
| Headline with disclosure | 3 | 0 | 0 | 0 |

Append `--json -` to either command to inspect each match. The [animation](pricing.webp) illustrates these results. A passing check covers the three protected terms. A person still needs to review the overall meaning.
