# redline rules for agents without skills

For agents that read a rules file but not skills (Aider, Continue, Zed, Junie, older Cursor or Windsurf setups, or any agent that reads AGENTS.md). Copy `skills/redline/scripts/redline.py` into your repo (for example `tools/redline.py`), then paste the block below into `AGENTS.md`, `CONVENTIONS.md`, `.cursorrules`, `.windsurfrules`, `.continue/rules/redline.md` or your agent's rules file.

---

## Exact terms (redline)

Some documents in this repo state agreed values: prices, limits, dates, percentages, periods, promises. Each one has a lock file next to it named `<file>.redline.json`.

When you edit or generate a document that has a lock file:

1. Keep every locked value exactly as written. Do not round it, reword it into a range, or add "up to", "about", "approximately", "starting at".
2. Do not add conditions, caps, carve-outs or disclaimers the lock does not contain ("subject to", "not to exceed", "except", "terms apply", "while supplies last", "at our discretion").
3. Do not weaken obligations ("must" or "will" to "may" or "should").
4. If you think a locked value is wrong or risky, leave it as is and say so in your reply under "Concerns". Never change it silently.
5. After editing, run:

   ```
   python3 tools/redline.py check --lock <file>.redline.json --draft <file>
   ```

   Exit code 0 means every term was kept. Exit code 1 means a silent change: fix the draft back to the locked values and run it again. Report the final card in your reply.

To check an edit against the last approved version without a lock:

```
git show HEAD:<file> > /tmp/approved && python3 tools/redline.py compare --old /tmp/approved --new <file>
```
