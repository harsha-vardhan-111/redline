#!/usr/bin/env bash
# Install redline for every coding agent found on this Mac or Linux machine.
# Same flags as install.py: --agent NAME, --all, --project, --list, --uninstall, --dry-run
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then
  echo "redline needs Python 3.8 or newer. Install it, then run this again." >&2
  exit 2
fi
exec "$PY" "$HERE/install.py" "$@"
