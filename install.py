#!/usr/bin/env python3
"""Install the redline skill into the folders your coding agents read skills from.

Works on macOS, Linux and Windows with Python 3.8+. No dependencies.

  python3 install.py                   install for every agent found on this machine
  python3 install.py --agent cursor    one agent (repeat --agent for more)
  python3 install.py --all             every known user folder, found or not
  python3 install.py --project         into this repo's .agents/.claude/.github skill folders
  python3 install.py --hooks --project DIR  enable local Codex and Claude Code Stop hooks only
  python3 install.py --list            show agents, folders and what is installed
  python3 install.py --uninstall       remove redline from every folder it is in
  python3 install.py --dry-run         print what would happen, change nothing
"""
import argparse
import hashlib
import subprocess
import os
import json
from pathlib import Path
import re
import shlex
import tempfile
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


MARKER = ".redline-install.json"


def inventory(folder):
    files = {}
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError("linked file in skill folder")
        if path.parent.name == "__pycache__" and path.suffix == ".pyc":
            continue
        if path.is_file() and path != folder / MARKER:
            files[path.relative_to(folder).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def managed(dest):
    marker = dest / MARKER
    if dest.is_symlink() or marker.is_symlink() or not marker.is_file():
        return None
    try:
        manifest = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("skill") != "redline":
            return None
        return manifest.get("files") == inventory(dest)
    except (OSError, ValueError, RecursionError):
        return None


def copy_skill(dest_root, dry):
    dest = Path(dest_root) / NAME
    if dest.is_symlink() or any(p.is_symlink() for p in list(dest.parents)[:2]):
        raise ValueError(f"Refusing a linked skill destination: {dest}")
    clean = managed(dest) if dest.exists() else True
    if clean is None:
        raise ValueError(f"Unrecognized folder, move it aside before installing: {dest}")
    if dry:
        print(f"  would install: {dest}")
        return str(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        staged = Path(work) / "new"
        shutil.copytree(SRC, staged, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
        (staged / MARKER).write_text(json.dumps({"skill": NAME, "files": inventory(staged)},
                                              sort_keys=True) + "\n", encoding="utf-8")
        prior = None
        if dest.exists():
            prior = Path(tempfile.mkdtemp(prefix=".redline-backup-", dir=dest.parent)) / NAME
            dest.rename(prior)
        try:
            staged.rename(dest)
        except OSError:
            if prior is not None:
                prior.rename(dest)
            raise
        if prior is not None:
            if clean and managed(prior):
                shutil.rmtree(prior.parent)
            else:
                print(f"  saved modified copy: {prior}")
    print(f"  installed: {dest}")
    return str(dest)


def remove_skill(dest_root, dry):
    dest = Path(dest_root) / NAME
    if not dest.exists():
        return False
    if any(p.is_symlink() for p in list(dest.parents)[:2]) or not managed(dest):
        print(f"  skipped (unrecognized or modified skill): {dest}")
        return False
    print(f"  {'would remove' if dry else 'removed'}: {dest}")
    if not dry:
        shutil.rmtree(dest)
    return True


HOOK_CONFIGS = {"codex": ".codex/hooks.json", "claude-code": ".claude/settings.local.json"}


def hook_command():
    """Use a trusted checkout outside the target project, independent of the agent's cwd."""
    script = os.path.realpath(os.path.join(SRC, "scripts", "guard.py"))
    if os.name == "nt":
        # Git Bash and native Windows shells both accept quoted forward-slash paths.
        paths = (sys.executable.replace("\\", "/"), script.replace("\\", "/"))
        if any(re.search(r'[%!$^"`\r\n]', p) for p in paths):
            raise ValueError("use a checkout and Python path without shell expansion characters")
        return '"{}" -I "{}" stop'.format(*paths)
    return shlex.join([sys.executable, "-I", script, "stop"])


def propose_locks(project, files, dry):
    """Create reviewable locks, never stage them or replace existing approvals."""
    sys.path.insert(0, os.path.join(SRC, "scripts"))
    import guard
    root = Path(project).resolve()
    proposals = {}
    for name in dict.fromkeys(files):
        path = root / name
        if Path(name).anchor or ".." in Path(name).parts:
            raise ValueError("--protect takes a path relative to the project root")
        dest = Path(str(path) + guard.SUFFIX)
        for relative in (name, name + guard.SUFFIX):
            ignored = subprocess.run(["git", "check-ignore", "-q", "--", relative], cwd=root, timeout=10)
            if ignored.returncode != 1:
                raise ValueError(f"Cannot protect ignored or invalid Git path: {relative}")
        try:
            text = guard.read_document(name, guard.file_at(root, name, None))
            if dest.exists() or dest.is_symlink():
                if dest.is_symlink() or dest.resolve() != dest or not dest.is_file():
                    raise ValueError("unsafe lock destination")
                guard.redline.check(guard.redline._load_lock(str(dest)), text)
                print(f"Keeping existing lock {dest}")
                continue
            body = guard.redline.split_concerns(text)[0]
            lock = guard.redline.auto_lock(body, path.name)
            if lock["terms"] and guard.redline.validate_lock(lock):
                raise ValueError(f"Cannot create valid terms for {name}")
        except guard.redline.RedlineError as exc:
            raise ValueError(f"Cannot parse document or lock for {name}: {exc}") from exc
        if not lock["terms"]:
            raise ValueError(f"No supported values in {name}. Use the template command to lock wording.")
        proposals[dest] = lock
    if proposals:
        print("Proposed locks include the original text. Review them before committing.")
    for path, lock in proposals.items():
        print(f"{'would create' if dry else 'create'} {path} ({len(lock['terms'])} terms)")
        if not dry:
            with path.open("x", encoding="utf-8") as stream:
                json.dump(lock, stream, indent=2, ensure_ascii=False)
                stream.write("\n")


def configure_hooks(project, agents, uninstall, dry, protect):
    root = Path(project).resolve()
    if not root.is_dir() or not (root / ".git").exists():
        raise ValueError("--project must point to a Git checkout root")
    if set(agents) - HOOK_CONFIGS.keys():
        raise ValueError("--hooks supports codex and claude-code")
    sys.path.insert(0, os.path.join(SRC, "scripts"))
    import redline
    command = hook_command()
    edits = []
    for agent in dict.fromkeys(agents):
        path = root / HOOK_CONFIGS[agent]
        if path.resolve() != path or path.is_symlink():
            raise ValueError(f"refusing a linked config path: {path}")
        original = path.read_bytes() if path.exists() else None
        try:
            config = redline.parse_json(original.decode("utf-8-sig")) if original is not None else {}
        except redline.RedlineError as exc:
            raise ValueError(f"Invalid JSON in {path}") from exc
        if not isinstance(config, dict) or not isinstance(config.get("hooks", {}), dict):
            raise ValueError(f"invalid configuration in {path}")
        hooks = config.setdefault("hooks", {})
        groups = hooks.get("Stop", [])
        if not isinstance(groups, list) or not all(
                isinstance(group, dict) and isinstance(group.get("hooks"), list)
                and all(isinstance(handler, dict) for handler in group["hooks"]) for group in groups):
            raise ValueError(f"unrecognized Stop configuration in {path}")
        group = {"hooks": [{"type": "command", "command": command, "timeout": 30}]}
        if uninstall:
            if group not in groups:
                continue
            groups.remove(group)
            if not groups:
                hooks.pop("Stop")
            if not hooks:
                config.pop("hooks")
        else:
            if any(h.get("command") == command for g in groups for h in g["hooks"]):
                continue
            hooks["Stop"] = groups + [group]
        edits.append((path, original, json.dumps(config, indent=2, ensure_ascii=False) + "\n"))
    if protect:
        propose_locks(project, protect, dry)
    for path, original, data in edits:
        action = "remove" if uninstall else "add"
        print(f"{'would ' if dry else ''}{action} Redline Stop hook in {path}")
        if dry:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            out.write(data.encode("utf-8"))
        try:
            if (path.read_bytes() if path.exists() else None) != original:
                raise ValueError(f"configuration changed during install: {path}")
            if original is not None:
                shutil.copymode(path, temp)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    if not edits:
        print("Hook settings already match.")
    if not uninstall:
        print("Command:", command)
        print("Keep this checkout available. Restart your agent and review its project trust prompts.")


def _main(argv=None):
    ap = argparse.ArgumentParser(description="Install the redline skill for coding agents.")
    ap.add_argument("--agent", action="append", choices=sorted(AGENTS), help="install for this agent only")
    ap.add_argument("--all", action="store_true", help="every known user folder, even for agents not found")
    ap.add_argument("--project", nargs="?", const=".", metavar="DIR",
                    help="install into a repo's .agents/.claude/.github skill folders (default: current folder)")
    ap.add_argument("--list", action="store_true", help="show agents and install status")
    ap.add_argument("--uninstall", action="store_true", help="remove redline")
    ap.add_argument("--dry-run", action="store_true", help="change nothing")
    ap.add_argument("--hooks", action="store_true", help="manage project Stop hooks instead of skills")
    ap.add_argument("--protect", action="append", metavar="FILE", help="with --hooks, propose a lock relative to the target repo")
    a = ap.parse_args(argv)
    if a.protect and (not a.hooks or a.uninstall):
        ap.error("--protect requires --hooks and cannot be combined with --uninstall")
    if a.hooks:
        if not a.project or a.all or a.list:
            ap.error("--hooks requires --project DIR and is incompatible with --all and --list")
        try:
            configure_hooks(a.project, a.agent or list(HOOK_CONFIGS), a.uninstall, a.dry_run, a.protect)
        except (OSError, ValueError, RuntimeError) as error:
            print(f"Redline: {error}", file=sys.stderr)
            return 2
        return 0

    if not os.path.isfile(os.path.join(SRC, "SKILL.md")):
        print(f"error: cannot find {SRC}/SKILL.md; run this from the redline repo", file=sys.stderr)
        return 2

    if a.list:
        print(f"{'agent':<13} {'found':<6} {'installed':<10} folder")
        for ag, (folder, _, _) in AGENTS.items():
            inst = os.path.isfile(os.path.join(expand(folder), NAME, "SKILL.md"))
            print(f"{ag:<13} {'yes' if present(ag) else '-':<6} {'yes' if inst else '-':<10} {folder}")
        return 0

    if a.project and a.agent:
        ap.error("--agent can select project hooks but not project skill folders")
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
        for ag in a.agent or AGENTS:
            folder = AGENTS[ag][0]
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


def main(argv=None):
    try:
        return _main(argv)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Redline: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
