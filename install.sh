#!/usr/bin/env bash
# Install the redline skill for Claude Code, Codex and Gemini CLI on macOS or Linux.
#   Claude Code:          ~/.claude/skills/redline
#   Codex and Gemini CLI: ~/.agents/skills/redline
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/skills/redline"

for DEST in "$HOME/.claude/skills" "$HOME/.agents/skills"; do
  mkdir -p "$DEST"
  rm -rf "$DEST/redline"
  cp -R "$SRC" "$DEST/redline"
  echo "installed: $DEST/redline"
done

echo
echo "Claude Code: start a new session and ask \"redline this draft against my terms\"."
echo "Codex:       restart Codex; run /skills to see redline."
echo "Gemini CLI:  run /skills reload, then /skills list."
