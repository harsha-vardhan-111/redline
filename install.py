#!/usr/bin/env python3
"""Install the redline skill into the folders your coding agents read skills from.

Works on macOS, Linux and Windows with Python 3.8+. No dependencies.

  python3 install.py                   install for every agent found on this machine
  python3 install.py --agent cursor    one agent (repeat --agent for more)
  python3 install.py --all             every known user folder, found or not
  python3 install.py --project         into this repo's .agents/.claude/.github skill folders
  python3 install.py --list            show agents, folders and what is installed
  python3 install.py --uninstall       remove redline from every folder it is in
  python3 install.py --dry-run         print what would happen, change nothing
"""
import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "skills", "redline")
NAME = "redline"
HOME = os.path.expanduser("~")

# agent: (user skills folder, folder whose presence means the agent is installed, how to reload)
AGENTS = {
    "claude-code": ("~/.claude/skills", "~/.claude", "start a new session; ask \"redline this draft against my terms\""),
    "codex":       ("~/.agents/skills", "~/.codex", "restart Codex; /skills lists redline"),
    "gemini-cli":  ("~/.gemini/skills", "~/.gemini", "/skills reload, then /skills list"),
    "cursor":      ("~/.cursor/skills", "~/.cursor", "Cursor also reads ~/.claude/skills; reload the window"),
    "copilot":     ("~/.copilot/skills", "~/.copilot", "VS Code: reload window; Copilot CLI: restart"),
    "windsurf":    ("~/.codeium/windsurf/skills", "~/.codeium/windsurf", "reload Windsurf"),
    "opencode":    ("~/.config/opencode/skills", "~/.config/opencode", "restart opencode"),
    "cline":       ("~/.agents/skills", "~/.cline", "Cline reads ~/.agents/skills; reload VS Code"),
    "roo":         ("~/.roo/skills", "~/.roo", "reload VS Code"),
    "goose":       ("~/.config/goose/skills", "~/.config/goose", "restart goose"),
}
PROJECT_DIRS = [".agents/skills", ".claude/skills", ".github/skills"]


def expand(p):
    return os.path.normpath(os.path.expanduser(p))


def present(agent):
    return os.path.isdir(expand(AGENTS[agent][1]))


def copy_skill(dest_root, dry):
    dest = os.path.join(dest_root, NAME)
    if dry:
        print(f"  would install: {dest}")
        return dest
    os.makedirs(dest_root, exist_ok=True)
    if os.path.isdir(dest):
        shutil.rmtree(dest)
    shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    print(f"  installed: {dest}")
    return dest


def remove_skill(dest_root, dry):
    dest = os.path.join(dest_root, NAME)
    if not os.path.isdir(dest):
        return False
    if not os.path.isfile(os.path.join(dest, "SKILL.md")):
        print(f"  skipped (not a skill folder): {dest}")
        return False
    print(f"  {'would remove' if dry else 'removed'}: {dest}")
    if not dry:
        shutil.rmtree(dest)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install the redline skill for coding agents.")
    ap.add_argument("--agent", action="append", choices=sorted(AGENTS), help="install for this agent only")
    ap.add_argument("--all", action="store_true", help="every known user folder, even for agents not found")
    ap.add_argument("--project", nargs="?", const=".", metavar="DIR",
                    help="install into a repo's .agents/.claude/.github skill folders (default: current folder)")
    ap.add_argument("--list", action="store_true", help="show agents and install status")
    ap.add_argument("--uninstall", action="store_true", help="remove redline")
    ap.add_argument("--dry-run", action="store_true", help="change nothing")
    a = ap.parse_args(argv)

    if not os.path.isfile(os.path.join(SRC, "SKILL.md")):
        print(f"error: cannot find {SRC}/SKILL.md; run this from the redline repo", file=sys.stderr)
        return 2

    if a.list:
        print(f"{'agent':<13} {'found':<6} {'installed':<10} folder")
        for ag, (folder, _, _) in AGENTS.items():
            inst = os.path.isfile(os.path.join(expand(folder), NAME, "SKILL.md"))
            print(f"{ag:<13} {'yes' if present(ag) else '-':<6} {'yes' if inst else '-':<10} {folder}")
        return 0

    if a.project:
        roots = [os.path.join(os.path.abspath(a.project), d) for d in PROJECT_DIRS]
        print(f"project: {os.path.abspath(a.project)}")
        for r in roots:
            (remove_skill if a.uninstall else copy_skill)(r, a.dry_run)
        if not a.uninstall:
            print("\nCommit these folders so everyone on the repo gets the skill. Codex, Cursor, Gemini CLI,"
                  "\nCline and OpenCode read .agents/skills; Claude Code reads .claude/skills; Copilot reads .github/skills.")
        return 0

    if a.uninstall:
        seen = set()
        n = 0
        for folder, _, _ in AGENTS.values():
            f = expand(folder)
            if f not in seen:
                seen.add(f)
                n += remove_skill(f, a.dry_run)
        print("nothing to remove" if not n else "done")
        return 0

    if a.agent:
        targets = a.agent
    elif a.all:
        targets = list(AGENTS)
    else:
        targets = [ag for ag in AGENTS if present(ag)]
        if not targets:
            targets = ["claude-code", "codex"]
            print("No agent folders found; installing to ~/.claude/skills and ~/.agents/skills (read by most agents).")
        # ~/.agents/skills is read by Codex, Copilot, Cline, Cursor, OpenCode and Gemini CLI: always include it
        if "codex" not in targets:
            targets.append("codex")

    done = {}
    for ag in targets:
        f = expand(AGENTS[ag][0])
        if f not in done:
            copy_skill(f, a.dry_run)
            done[f] = []
        done[f].append(ag)

    print("\nNext:")
    for ag in targets:
        print(f"  {ag:<12} {AGENTS[ag][2]}")
    print("\nNeeds Python 3.8+ on the machine the agent runs commands on. Try it:"
          f"\n  python3 {os.path.join(expand(AGENTS[targets[0]][0]), NAME, 'scripts', 'redline.py')} version")
    return 0


if __name__ == "__main__":
    sys.exit(main())
