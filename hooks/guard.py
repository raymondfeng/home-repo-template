#!/usr/bin/env python3
"""PreToolUse hook (Bash, Write, Edit), for Claude Code and for Codex: the stop rules that a check can hold.

A sentence in AGENTS.md is read once and forgotten under load; this runs before every command. It refuses, or asks the owner, and the message says what to do instead.

Refused (exit 2, the reason goes to the agent):
  - `git add -A`, `git add --all`, `git add .` and `git commit -a` in this repo's main checkout: several sessions share
    it, and only explicit paths tell your work from another session's. A worktree is yours, so it passes there.
  - `git commit` with no paths after `--`, in the main checkout: it commits the whole index, and the sessions share
    one index, so it can take files that another session staged.
  - `pkill`, `killall`, and `kill` fed by `pgrep`, `lsof` or `ps`: stop the PID you started, never a pattern.
  - Write or Edit on a generated file (the hub pages, search-index.json, the README diagram): change its source, then
    run its generator.
  - Write or Edit inside a copy from outside (a skill or a vendor/ folder with a SOURCE.md): update it with update-skills.py.
  - Write of a new file under docs/ in the wrong folder or with the wrong name (the rules of scripts/lint-repo.py).

Asked (Claude Code shows the owner a prompt; where nobody can answer, the call is refused with the reason):
  - a force-push, and `git filter-branch` or `git filter-repo`;
  - a push or a GitHub write from the checkout of a public repo (a pointer in AGENTS.md marked "public");
  - `gh pr-artifact` (a report on a pull request's Artifacts tab) that writes to a public repo, and `gh pr-artifact delete`
    anywhere: a deleted artifact cannot be restored. A publish in a private repo passes, as a draft's description does;
  - a GitHub command that other people are asked to read or answer: an issue, a comment, a review, a release, a
    change to a label or its removal, a pull request that is not a draft, `gh pr ready`. A new label in a private repo
    passes. If the owner already asked for exactly this in the session,
    prefix the command with `OWNER_OK=1` and it passes: the prefix is the agent's statement that the owner said yes;
  - `gh pr merge` in a repo that reaches production (a line `Repos that reach production: `a`, `b`.` in AGENTS.md; with no such line, none does): a human
    approves a pull request into `main` first. `OWNER_OK=1` states that a human did, or that the base is not `main`;
  - `gemini-api` given a file of this repo or of a repo it points at: sending a file publishes it outside the company.

Codex reads exit 2 and may not know "ask", so outside Claude Code every "asked" case is refused with the same reason.

It is a guard against an accident by a cooperative agent, not a security boundary: a regex over a shell command can be
bypassed. It shares the quoting rules of refuse-bare-deploy.py, so a command that is only quoted (a commit message, a
grep pattern, a heredoc written to a file) passes. Its cases are hooks/test-guard.py."""
import importlib.util, json, os, pathlib, re, shlex, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


deploy = load(HERE / "refuse-bare-deploy.py", "refuse_bare_deploy")
START = deploy.START
REST = r"[^;&|\n]*"  # the rest of one simple command
GIT = r"git(?:\s+(?:-C\s+\S+|-c\s+\S+|--[\w-]+(?:=\S+)?))*"
ADD_ALL = re.compile(START + GIT + r"\s+add\b" + REST + r"?\s(?:-A|--all|-[a-zA-Z]*A[a-zA-Z]*|\.)(?=\s|$|[;&|)])")
COMMIT = re.compile(START + GIT + r"\s+commit\b")
NAMES_PATHS = re.compile(r"\s(?:--\s+[^\s-]|--only\b|-o\b|--dry-run\b|--help\b|-h\b)")
COMMIT_ALL = re.compile(START + GIT + r"\s+commit\b" + REST + r"?\s(?:--all|-[b-zB-Z]*a[a-zA-Z]*)(?=\s|$|[;&|)])")
KILL = re.compile(START + r"(?:(?:\S*/)?(?:pkill|killall)\b|kill\b" + REST + r"(?:\$\(|`)\s*(?:pgrep|lsof|ps)\b)"
                  r"|\|\s*xargs\b" + REST + r"\bkill\b")
PUSH = re.compile(START + GIT + r"\s+push\b" + REST)
FORCE = re.compile(r"\s(?:--force(?:-with-lease|-if-includes)?(?:=\S+)?|-[a-zA-Z]*f[a-zA-Z]*|\+[\w./-]+(?::\S+)?)(?=\s|$)")
REWRITE = re.compile(START + GIT + r"\s+(?:filter-branch|filter-repo)\b")
GH = re.compile(START + r"(?:\S*/)?gh\s+(issue|pr|release|label)\s+([a-z-]+)\b(" + REST + r")")
OUTWARD = {"issue": {"create", "comment", "close", "reopen", "edit", "delete", "transfer", "pin", "lock"},
           "pr": {"create", "ready", "comment", "review"},
           "release": {"create", "edit", "delete"},
           "label": {"edit", "delete"}}
GH_WRITE = {"pr": {"create", "ready", "comment", "review", "merge", "close", "reopen", "edit"}, "label": {"create"}}
ARTIFACT = re.compile(START + r"(?:\S*/)?gh\s+pr-artifact\s+(publish|edit|delete)\b(" + REST + r")")
GEMINI = re.compile(START + r"(?:\S*/)?gemini-api\b(" + REST + r")")
CD = re.compile(r"(?:^|[;&|(\n]|\bthen\b|\bdo\b)\s*cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)")
OWNER_OK = re.compile(r"(?:^|[\s;&|(])OWNER_OK=1\s")
GENERATED = ("index.html", "docs.html", "changelog.html", "404.html", "search-index.json",
             "docs/diagrams/home-repo-light.svg", "docs/diagrams/home-repo-dark.svg")


def live(pattern, cmd, spans):
    """Each match of `pattern` in `cmd` that the shell would run (not inside a quoted string or a quoted heredoc)."""
    return [m for m in pattern.finditer(cmd) if not any(a <= m.start() and m.end() <= b for a, b in spans)]


def in_progress():
    """True while this checkout is in the middle of a merge, a cherry-pick, a revert or a rebase: that commit names no paths."""
    g = ROOT / ".git"
    return any((g / n).exists() for n in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"))


def mask(cmd, newlines=False):
    """`cmd` with the inside of each quoted string replaced by underscores, at the same offsets: a flag is never inside
    a string, so `git commit -m "the -a flag"` holds no -a. With `newlines`, a line break inside a string goes too."""
    out, i, n = list(cmd), 0, len(cmd)
    while i < n:
        c = cmd[i]
        if c == "\\":
            i += 2
            continue
        if c in "\"'":
            j = i + 1
            while j < n and cmd[j] != c:
                j += 2 if c == '"' and cmd[j] == "\\" else 1
            for k in range(i + 1, min(j, n)):
                if newlines or cmd[k] != "\n":
                    out[k] = "_"
            i = j
        i += 1
    return "".join(out)


def where(cmd, at, cwd, match_text):
    """The folder a git or gh command at offset `at` runs in: `git -C <dir>`, else the last `cd` before it, else cwd."""
    c = re.search(r"\s-C\s+(\"[^\"]+\"|'[^']+'|\S+)", match_text)
    target = c.group(1) if c else None
    base = cwd
    for m in CD.finditer(cmd[:at]):
        base = os.path.join(base, os.path.expanduser(m.group(1).strip("\"'")))
    path = os.path.join(base, os.path.expanduser(target.strip("\"'"))) if target else base
    try:
        return pathlib.Path(path).resolve()
    except OSError:
        return pathlib.Path(path)


def inside(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def shared_checkout(path):
    """True in this repo's main checkout, the one that several sessions share. False in a worktree and in another repo."""
    if not inside(path, ROOT):
        return False
    rel = path.relative_to(ROOT).parts
    return not (rel[:1] == (".worktrees",) or rel[:2] == (".claude", "worktrees"))


def rules():
    try:
        return (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def public_repos(text=None):
    """The checkouts of the repos that AGENTS.md marks public: `- `name` (...; public): `../path`."""
    text, out = rules() if text is None else text, []
    for m in re.finditer(r"^- `[^`]+` \([^\n]*?;\s*public\):\s*`([^`]+)`", text, re.M):
        out.append((ROOT / m.group(1)).resolve())
    return out


def prod_repos(text=None):
    """The names on the AGENTS.md line `Repos that reach production: `a`, `b`.`"""
    m = re.search(r"^Repos that reach production:([^\n]*)", rules() if text is None else text, re.M)
    return re.findall(r"`([^`]+)`", m.group(1)) if m else []


def private_file(token, cwd):
    """True if `token` names an existing file inside this repo or a repo it points at."""
    for cand in {token, token.lstrip("@"), token.split("=", 1)[-1]}:
        if not cand or cand.startswith("-") or "://" in cand:
            continue
        p = pathlib.Path(os.path.expanduser(cand))
        p = p if p.is_absolute() else pathlib.Path(cwd) / p
        try:
            p = p.resolve()
        except OSError:
            continue
        if p.is_file() and inside(p, ROOT.parent):
            return str(p)
    return None


def judge_bash(cmd, cwd):
    """('deny' | 'ask' | None, reason)."""
    spans, flags = deploy.literal_spans(cmd), mask(cmd)
    for pat, what in ((ADD_ALL, "`git add -A`, `git add --all` and `git add .`"), (COMMIT_ALL, "`git commit -a`")):
        for m in live(pat, flags, spans):
            if shared_checkout(where(cmd, m.start(), cwd, cmd[m.start():m.end()])):
                return "deny", (f"Refused: {what} stage every change in the checkout, and several sessions share this one. "
                                "Stage your own files by explicit path: `git add <path> ...`, then `git commit -m ...`.")
    for m in live(COMMIT, flags, spans):
        if shared_checkout(where(cmd, m.start(), cwd, cmd[m.start():m.end()])) and not in_progress() \
           and not NAMES_PATHS.search(mask(cmd, newlines=True)[m.end():]):
            return "deny", ("Refused: a `git commit` that names no paths commits the whole index, and several sessions share "
                            "this index, so it can take another session's staged files. Name your paths: "
                            "`git commit -m ... -- <path> ...` (a new file: `git add <path>` first). To reword the last "
                            "commit and nothing else: `git commit --amend --only -m ...`.")
    if live(KILL, cmd, spans):
        return "deny", ("Refused: this stops processes by name or pattern, and another session may own one of them. "
                        "Start a server on a free port, keep its PID, and stop that PID: `kill <pid>`.")
    public = public_repos()
    for m in live(PUSH, cmd, spans):
        if FORCE.search(flags[m.start():m.end()]):
            return "ask", "A force-push rewrites history that others may hold. It is the owner's decision."
        here = where(cmd, m.start(), cwd, m.group(0))
        if any(inside(here, p) for p in public):
            return "ask", f"{here.name} is a public repo: every write to it is the owner's decision. Write nothing private there."
    if live(REWRITE, cmd, spans):
        return "ask", "A history rewrite is the owner's decision."
    for m in live(GH, cmd, spans):
        noun, verb, rest = m.group(1), m.group(2), m.group(3)
        here = where(cmd, m.start(), cwd, "")
        repo = re.search(r"(?:-R|--repo)[ =](\S+)", rest)
        in_public = any(inside(here, p) or (repo and repo.group(1).strip("\"'").split("/")[-1] == p.name) for p in public)
        if in_public and (verb in OUTWARD.get(noun, ()) or verb in GH_WRITE.get(noun, ())):
            return "ask", "This writes to a public repo: every write to it is the owner's decision. Write nothing private there."
        owner_ok = OWNER_OK.search(cmd[:m.start() + len(m.group(0))])
        if noun == "pr" and verb == "merge" and not owner_ok:
            named = repo.group(1).strip("\"'").split("/")[-1].lower() if repo else None
            prod = next((n for n in prod_repos() if inside(here, ROOT.parent / n) or named == n.lower()
                         or re.search(rf"/{re.escape(n)}/pull/", rest, re.I)), None)
            if prod:
                return "ask", (f"{prod} reaches production: a pull request into its `main` is merged only after a human "
                               "approved it (a review on GitHub, or the owner's word for this pull request in this session). "
                               "An agent's approval does not count. If a human approved it, or its base is not `main`, run "
                               "the command again with `OWNER_OK=1` in front of it.")
        if verb not in OUTWARD.get(noun, ()):
            continue
        if noun == "pr" and verb == "create" and re.search(r"\s(?:--draft|-d)(?=\s|$)", flags[m.start(3):m.end(3)]):
            continue
        if owner_ok:
            continue
        return "ask", (f"`gh {noun} {verb}` is something other people are asked to read or answer, so it waits for the owner. "
                       "This guard lets a draft pull request in a private repo pass (`gh pr create --draft`). If the owner already asked "
                       "for exactly this in this session, run the command again with `OWNER_OK=1` in front of it.")
    for m in live(ARTIFACT, cmd, spans):
        verb, rest = m.group(1), m.group(2)
        # The pull request's URL wins over --repo, and --repo over the checkout, as the extension resolves them.
        named = re.search(r"github\.com/[^/\s]+/([^/\s]+)/pull/", rest) or re.search(r"(?:-R|--repo)[ =][\"']?(?:[^/\s]+/)*([^/\s\"']+)", rest)
        here = where(cmd, m.start(), cwd, "")
        if any(named.group(1).lower() == p.name.lower() if named else inside(here, p) for p in public):
            return "ask", "This writes to a public repo: every write to it is the owner's decision. Write nothing private there."
        if verb == "delete" and not OWNER_OK.search(cmd[:m.end()]):
            return "ask", ("A deleted pull request artifact cannot be restored. To replace its content, publish again under the "
                           "same name. If the owner already asked for exactly this, put `OWNER_OK=1` in front of the command.")
    for m in live(GEMINI, cmd, spans):
        rest = m.group(1)
        if re.search(r"\s(?:--dry-run|--help|-h|--schema)(?=\s|=|$)", rest):
            continue
        try:
            tokens = shlex.split(rest)
        except ValueError:
            tokens = rest.split()
        base = str(where(cmd, m.start(), cwd, ""))
        hit = next((f for f in (private_file(t, base) for t in tokens) if f), None)
        if hit:
            return "ask", (f"This sends {hit} to Gemini, which publishes it outside the company; an uploaded file stays there "
                           "for 48 hours. Ask the owner, unless the owner named this file for this task.")
    return None, ""


def judge_write(tool, path, cwd):
    p = pathlib.Path(os.path.expanduser(path))
    p = p if p.is_absolute() else pathlib.Path(cwd) / p
    try:
        p = p.resolve()
    except OSError:
        return None, ""
    if not inside(p, ROOT):
        return None, ""
    rel = p.relative_to(ROOT).as_posix()
    if rel in GENERATED:
        gen = "scripts/build-readme-diagram.py" if rel.startswith("docs/diagrams/") else "scripts/build-hub.py"
        return "deny", (f"Refused: {rel} is generated. Change its source (a doc, or site/manifest.json), then run "
                        f"`python3 -I {gen}` and commit the files it writes.")
    parts = rel.split("/")
    copy = "/".join(parts[:3]) if parts[:2] == [".agents", "skills"] else "/".join(parts[:2]) if parts[0] == "vendor" else None
    if copy and len(parts) > copy.count("/") + 1 and (ROOT / copy / "SOURCE.md").is_file():
        return "deny", (f"Refused: {copy}/ is a copy from outside and is not edited here. Update it with "
                        f"`python3 -I scripts/update-skills.py {copy.split('/')[-1]}`, then read the diff. "
                        "To change how this repo uses it, change the repo's own script or skill that calls it.")
    if tool == "Write" and parts[0] == "docs" and not p.exists():
        problem = load(ROOT / "scripts/lint-repo.py", "lint_repo").doc_path_problem(rel)
        if problem:
            return "deny", f"Refused: {rel}: {problem}"
    return None, ""


def main():
    try:
        data = json.load(sys.stdin)
        tool, inp = data.get("tool_name") or "Bash", data.get("tool_input") or {}
        cwd = data.get("cwd") or os.getcwd()
    except (ValueError, AttributeError):
        return 0
    if not isinstance(inp, dict):
        return 0
    try:
        if "command" in inp:
            cmd = inp["command"]
            cmd = " ".join(str(c) for c in cmd) if isinstance(cmd, list) else cmd
            verdict, reason = judge_bash(cmd, cwd) if isinstance(cmd, str) else (None, "")
        elif isinstance(inp.get("file_path"), str):
            verdict, reason = judge_write(tool, inp["file_path"], cwd)
        else:
            return 0
    except Exception:  # a guard that crashes must not stop the session
        return 0
    if verdict == "ask" and os.environ.get("CLAUDE_PROJECT_DIR"):
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": reason}}))
        return 0
    if verdict:
        print(reason if verdict == "deny" else "Stop and ask the owner. " + reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
