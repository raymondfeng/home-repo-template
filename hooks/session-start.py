#!/usr/bin/env python3
"""SessionStart hook, for Claude Code and for Codex: open each session knowing where the repos stand.

It prints, into the agent's context:
  - the table of scripts/check-pointers.py: each repo this one points at, its branch, its uncommitted files, and its
    commits not pushed and behind (as of the last fetch: nothing is fetched for it);
  - a line when the template has commits this copy has not taken. It asks the template with `git ls-remote` at most
    once a day and keeps the answer under `git rev-parse --git-path template-update.peek`; a copy with no
    .template-version gets no line;
  - a line when a template update is staged and waits for --apply, --continue or --abort;
  - a line, once, when it turns on the repo's pre-commit checks: a checkout with no `core.hooksPath` gets
    `hooks/git`, so that a commit runs `scripts/check.py --staged`. A hooks path that is already set is kept.

It never stops a session. Any failure (no network, a private template, a slow repo) prints nothing for that part, and
the hook always exits 0. Wired in .claude/settings.json and .codex/hooks.json with the matcher "startup".

    python3 -I hooks/session-start.py              # what a session sees
    python3 -I hooks/session-start.py --selftest   # prove each case on throwaway repos"""
import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAY = 24 * 3600
SHA = re.compile(r"[0-9a-f]{40}")


def git(root, *args, timeout=10):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout, env=env)
    return r.stdout.strip() if r.returncode == 0 else None


def pointers(root):
    """The check-pointers table, or nothing."""
    script = root / "scripts" / "check-pointers.py"
    if not script.exists():
        return []
    r = subprocess.run([sys.executable, "-I", str(script)], cwd=root, capture_output=True, text=True, timeout=20)
    return r.stdout.rstrip("\n").splitlines()


def recorded(root):
    """(repo, commit) from .template-version, or None."""
    p = root / ".template-version"
    if not p.exists():
        return None
    repo = commit = None
    for line in p.read_text().splitlines():
        if line.startswith("repo "):
            repo = line[5:].strip()
        elif line.startswith("commit "):
            commit = line[7:].strip()
    ok = repo and (repo.startswith("https://") or (os.path.isabs(repo) and os.path.isdir(repo)))
    return (repo, commit) if ok and commit and SHA.fullmatch(commit) else None


def template_head(root, repo, now):
    """The template's default-branch commit: from the day's cache, else from `git ls-remote` (5 seconds at most)."""
    cache = Path(git(root, "rev-parse", "--git-path", "template-update.peek") or "")
    if not cache.is_absolute():
        cache = root / cache
    try:
        c = json.loads(cache.read_text())
        if c.get("repo") == repo and now - c.get("checked", 0) < DAY and SHA.fullmatch(c.get("head", "")):
            return c["head"]
    except (OSError, ValueError):
        pass
    out = git(root, "ls-remote", "--", repo, "HEAD", timeout=5)
    head = out.split()[0] if out else None
    if head and SHA.fullmatch(head):
        try:
            cache.write_text(json.dumps({"repo": repo, "head": head, "checked": now}))
        except OSError:
            pass
        return head
    return None


def template_lines(root, now):
    out = []
    state = git(root, "rev-parse", "--git-path", "template-update/state.json")
    if state and (Path(state) if Path(state).is_absolute() else root / state).exists():
        out.append("A template update is staged and waits: read it, then run "
                   "`python3 -I scripts/update-template.py --apply` (or --continue, or --abort).")
    rec = recorded(root)
    if rec:
        repo, commit = rec
        head = template_head(root, repo, now)
        if head and head != commit:
            out.append(f"The template has commits this copy has not taken (it is at {head[:12]}; this copy took "
                       f"{commit[:12]}). See them with `python3 -I scripts/update-template.py --check`; take them by "
                       "running it without --check.")
    return out


def git_hooks(root):
    """Turn on the repo's pre-commit checks in a checkout that has no hooks path yet, and say so once."""
    if not (root / "hooks" / "git" / "pre-commit").is_file() or git(root, "config", "--get", "core.hooksPath"):
        return []
    if git(root, "config", "core.hooksPath", "hooks/git") is None:
        return []
    return ["Turned on this repo's pre-commit checks (`git config core.hooksPath hooks/git`): a commit now runs "
            "`python3 -I scripts/check.py --staged`."]


def status(root, now=None):
    now = time.time() if now is None else now
    lines = []
    for part in (lambda: pointers(root), lambda: template_lines(root, now), lambda: git_hooks(root)):
        try:
            lines += part()
        except Exception:
            pass
    return ["Where the repos stand (hooks/session-start.py):", *lines] if lines else []


def selftest():
    wrong, cases = 0, 0
    tmp = Path(tempfile.mkdtemp(prefix="session start "))
    env = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@x",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@x")
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update(env)

    def check(name, got, want):
        nonlocal wrong, cases
        cases += 1
        if got != want:
            wrong += 1
            print(f"selftest wrong: {name}: wanted {want!r}, got {got!r}")

    def repo(name):
        d = tmp / name
        d.mkdir()
        git(d, "init", "-q", "-b", "main")
        (d / "f").write_text(name)
        git(d, "add", "f")
        git(d, "commit", "-q", "-m", "c")
        return d

    try:
        t, c = repo("template"), repo("copy")
        head = git(t, "rev-parse", "HEAD")
        ahead = lambda lines: any("has commits this copy has not taken" in l for l in lines)
        check("no version file: no template line", ahead(status(c, 1000)), False)
        (c / ".template-version").write_text(f"repo {t}\ncommit {head}\n")
        check("current: no template line", status(c, 1000), [])
        (t / "f").write_text("new")
        git(t, "commit", "-qam", "new")
        check("cached for a day: still current", status(c, 1000 + 3600), [])
        check("after a day: ahead", ahead(status(c, 1000 + DAY + 1)), True)
        (c / ".template-version").write_text(f"repo {tmp / 'missing'}\ncommit {head}\n")
        check("unreachable template: nothing, no error", status(c, 1000 + 3 * DAY), [])
        (c / ".template-version").write_text(f"repo -x\ncommit {head}\n")
        check("a repo value that is not a URL or a path: ignored", status(c, 1000 + 4 * DAY), [])
        state = c / ".git" / "template-update"
        state.mkdir()
        (state / "state.json").write_text("{}")
        check("a staged update is named", any("is staged and waits" in l for l in status(c, 1000)), True)
        shutil.rmtree(state)
        (c / "scripts").mkdir()
        (c / "scripts" / "check-pointers.py").write_text("print('repo  state\\nlib   ok')\n")
        got = status(c, 1000)
        check("the pointer table comes first", got[:3], ["Where the repos stand (hooks/session-start.py):",
                                                           "repo  state", "lib   ok"])
        (c / "scripts" / "check-pointers.py").write_text("raise SystemExit(1)\n")
        check("a failing pointer check prints nothing", status(c, 1000), [])
        (c / "scripts" / "check-pointers.py").unlink()
        (c / "hooks" / "git").mkdir(parents=True)
        (c / "hooks" / "git" / "pre-commit").write_text("#!/bin/sh\n")
        check("a checkout with no hooks path gets the repo's", any("pre-commit checks" in l for l in status(c, 1000)), True)
        check("and it is set", git(c, "config", "--get", "core.hooksPath"), "hooks/git")
        check("the second session says nothing", status(c, 1000), [])
        git(c, "config", "core.hooksPath", ".husky")
        check("a hooks path the owner set is kept", (status(c, 1000), git(c, "config", "--get", "core.hooksPath")), ([], ".husky"))
        r = subprocess.run([sys.executable, "-I", __file__], cwd=c, capture_output=True, text=True)
        check("the hook exits 0", r.returncode, 0)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest: {cases} cases, {wrong} wrong")
    return wrong == 0


def main():
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(0 if selftest() else 1)
    if sys.argv[1:]:
        print("usage: python3 -I hooks/session-start.py [--selftest]", file=sys.stderr)
        sys.exit(2)
    try:
        lines = status(ROOT)
    except Exception:
        lines = []
    if lines:
        print("\n".join(lines))
    sys.exit(0)


if __name__ == "__main__":
    main()
