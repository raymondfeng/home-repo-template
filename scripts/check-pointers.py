#!/usr/bin/env python3
"""Check the "Other Repos" pointers against the checkouts they name, and print one table of where each repo stands.

A pointer is one list line under "## Other Repos" in AGENTS.md, or any list line in repos/*.md:

    - `name` (`what it is`): `../path`. Clone from `remote` if missing. Uses `other`, `third`. A hint.

    python3 -I scripts/check-pointers.py              # AGENTS.md and repos/*.md
    python3 -I scripts/check-pointers.py --selftest   # prove each failure is caught, on throwaway repos
    python3 -I scripts/check-pointers.py --workspace  # also write home.code-workspace: one editor window for every repo

A pointer fails when its path exists and is not a git checkout, when the checkout's origin is not the remote the
pointer names, or when "Uses" names a repo that has no pointer. A path that does not exist is "not cloned": that is
allowed, because the pointer says where to clone from. Branch, dirty files, commits ahead and commits behind are
printed, never failed. "ahead" counts the commits on HEAD that no branch of origin holds: work that is not pushed.
"behind" counts against origin's default branch. Both are as of the last fetch: this script does not fetch.
A pointer that names no remote shows "no remote": its origin is not checked.
A line whose name holds a `<placeholder>` is skipped. Run from the repo root. Exits 1 on any failure.

A pointer's path counts as a checkout only when it is the root of a git work tree: `git rev-parse --show-toplevel`
run there returns the same real path. A folder inside another checkout (this repo's `scripts/`, say) is not one.

--workspace writes home.code-workspace, which VS Code and Cursor open as one window: this repo first, then each pointer
whose path is a checkout, in the order of the pointers. It is written only when every pointer check passes; otherwise
the file is left as it was. The file is generated and ignored by git; never edit it."""
import glob, json, os, re, subprocess, sys, tempfile

WORKSPACE = "home.code-workspace"

TICK = re.compile(r"`([^`]+)`")
USES = re.compile(r"\bUses ((?:`[^`]+`(?:, | and |,? and )?)+)")
REMOTE = re.compile(r"Clone from `([^`]+)`")


def pointers(text, whole_file):
    """Each pointer as (name, path, remote, uses). In AGENTS.md only the "Other Repos" section counts."""
    out, on = [], whole_file
    for line in text.splitlines():
        if line.startswith("## "):
            on = whole_file or line.strip() == "## Other Repos"
        m = re.match(r"- `([^`]+)`", line)
        if not (on and m):
            continue
        ticks = TICK.findall(line)
        path = next((t for t in ticks[1:] if t.startswith(("../", "./", "/", "~"))), None)
        if path is None:
            continue  # a list line that names no path is a rule, not a pointer
        remote = REMOTE.search(line)
        uses = USES.search(line)
        out.append((m.group(1), path, remote.group(1) if remote else None, TICK.findall(uses.group(1)) if uses else []))
    return out


def git(path, *args):
    r = subprocess.run(["git", "-C", path, *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def same_remote(a, b):
    """git@host:owner/repo.git and https://host/owner/repo name the same remote."""
    def key(u):
        u = re.sub(r"\.git$", "", u.strip().rstrip("/"))
        return re.sub(r"^(?:\w+://)?(?:[^@/]+@)?", "", u).replace(":", "/").lower()
    return key(a) == key(b)


def is_checkout(path):
    """True when path is the root of a git work tree (a linked worktree counts; a folder inside one or a bare repo does not)."""
    top = git(path, "rev-parse", "--show-toplevel")
    same = lambda p: os.path.normcase(os.path.realpath(p))
    return bool(top) and same(top) == same(path)


def check(found, root):
    """Rows for the table, and the list of failures."""
    names = {p[0] for p in found}
    rows, bad = [], []
    for name, path, remote, uses in found:
        if "<" in name:
            rows.append((name, "placeholder", "", "", "", ""))
            continue
        for u in uses:
            if u not in names:
                bad.append(f"{name}: Uses `{u}`, which has no pointer")
        full = os.path.normpath(os.path.join(root, os.path.expanduser(path)))
        if not os.path.exists(full):
            rows.append((name, "not cloned", "", "", "", ""))
            continue
        if not is_checkout(full):
            bad.append(f"{name}: {path} exists and is not a git checkout (or is a folder inside one)")
            rows.append((name, "NOT A REPO", "", "", "", ""))
            continue
        state = "ok" if remote else "no remote"  # nothing to compare: visible, not a failure
        origin = git(full, "remote", "get-url", "origin")
        if remote and "<" not in remote and not (origin and same_remote(origin, remote)):
            bad.append(f"{name}: the pointer names {remote}, the checkout's origin is {origin}")
            state = "WRONG REMOTE"
        head = git(full, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "origin/main"
        behind = git(full, "rev-list", "--count", f"HEAD..{head}")
        ahead = git(full, "rev-list", "--count", "HEAD", "--not", "--remotes=origin")
        dirty = git(full, "status", "--porcelain") or ""
        rows.append((name, state, git(full, "branch", "--show-current") or "(detached)",
                     str(len(dirty.splitlines())), ahead if ahead is not None else "?",
                     behind if behind is not None else "?"))
    return rows, bad


def workspace(found, root):
    """The text of the editor workspace: this repo, then each pointer whose path is a git checkout."""
    folders = [{"name": os.path.basename(os.path.abspath(root)), "path": "."}]
    for name, path, _, _ in found:
        full = os.path.normpath(os.path.join(root, os.path.expanduser(path)))
        if "<" in name or not os.path.exists(full) or not is_checkout(full):
            continue
        folders.append({"name": name, "path": os.path.expanduser(path)})
    return json.dumps({"folders": folders}, indent=2) + "\n"


def report(rows, bad):
    head = ("repo", "state", "branch", "dirty", "ahead", "behind")
    width = [max(len(r[i]) for r in [head] + rows) for i in range(6)]
    for r in [head] + rows:
        print("  ".join(c.ljust(w) for c, w in zip(r, width)).rstrip())
    for b in bad:
        print("FAIL: " + b)
    real = [r for r in rows if r[1] != "placeholder"]
    print(f"{len(real)} pointers, {len(bad)} failures" if real else "no pointers yet: run the setup-repo skill")
    return not bad


def selftest():
    """Each case is one AGENTS.md over throwaway repos, and the failure text it must produce (None: no failure)."""
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(tmp, "home")
        os.mkdir(home)
        for name in ("lib", "app"):
            p = os.path.join(tmp, name)
            subprocess.run(["git", "init", "-q", p], check=True)
            subprocess.run(["git", "-C", p, "remote", "add", "origin", f"git@example.com:acme/{name}.git"], check=True)
        os.mkdir(os.path.join(tmp, "plain"))
        cases = [
            ("- `lib` (`a library`): `../lib`. Clone from `https://example.com/acme/lib` if missing.", None),
            ("- `lib` (`a library`): `../lib`. Clone from `git@example.com:acme/other.git` if missing.", "origin is"),
            ("- `app` (`an app`): `../app`. Uses `lib` and `ghost`.\n- `lib` (`a library`): `../lib`.", "`ghost`"),
            ("- `app` (`an app`): `../app`. Uses `lib`.\n- `lib` (`a library`): `../lib`.", None),
            ("- `gone` (`not here yet`): `../gone`. Clone from `git@example.com:acme/gone.git` if missing.", None),
            ("- `plain` (`a folder`): `../plain`.", "not a git checkout"),
            ("- `<product>` (`<what it is>`): `../<product>`. Clone from `<git remote>` if missing.", None),
        ]
        wrong = 0
        for body, want in cases:
            text = "# AGENTS.md\n\n## Other Repos\n\n" + body + "\n\n## Next\n\n- `not` a pointer: `../plain`.\n"
            _, bad = check(pointers(text, False), home)
            ok = (not bad) if want is None else any(want in b for b in bad)
            if not ok:
                wrong += 1
                print(f"selftest wrong: wanted {want!r}, got {bad!r}, for: {body}")
        # repos/<area>.md: every list line with a path is a pointer, under any heading
        area = "# Area\n\n## Libraries\n\n- `lib` (`a library`): `../lib`. Clone from `git@example.com:acme/other.git` if missing.\n"
        rows, bad = check(pointers(area, True), home)
        if not any("origin is" in b for b in bad):
            wrong += 1
            print(f"selftest wrong: an area file's pointer was not checked: {bad!r}")
        rows, bad = check(pointers("## Other Repos\n\n- `lib` (`a library`): `../lib`.\n", False), home)
        if bad or rows[0][1] != "no remote":
            wrong += 1
            print(f"selftest wrong: a pointer with no remote must show 'no remote': {rows!r} {bad!r}")
        # ahead and behind: a clone with one pushed commit, one commit that is not pushed, and one it has not merged
        def run(*a):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True,
                           capture_output=True)
        up, work, other = (os.path.join(tmp, n) for n in ("up.git", "work", "other"))
        run("init", "-q", "--bare", "-b", "main", up)
        run("clone", "-q", up, work)
        run("-C", work, "commit", "-q", "--allow-empty", "-m", "pushed")
        run("-C", work, "push", "-q", "origin", "HEAD:main")
        run("clone", "-q", up, other)
        run("-C", other, "commit", "-q", "--allow-empty", "-m", "theirs")
        run("-C", other, "push", "-q", "origin", "HEAD:main")
        run("-C", work, "fetch", "-q", "origin")
        run("-C", work, "commit", "-q", "--allow-empty", "-m", "not pushed")
        rows, bad = check(pointers("## Other Repos\n\n- `work` (`a clone`): `../work`.\n", False), home)
        if bad or rows[0][4:] != ("1", "1"):
            wrong += 1
            print(f"selftest wrong: wanted ahead 1 and behind 1, got {rows!r} {bad!r}")
        # the workspace: a checkout is in it; a path not cloned, a plain folder and a placeholder are not
        listed = ("- `lib` (`a library`): `../lib`.\n- `gone` (`not here yet`): `../gone`.\n"
                  "- `plain` (`a folder`): `../plain`.\n- `<product>` (`<what it is>`): `../<product>`.\n")
        folders = json.loads(workspace(pointers("## Other Repos\n\n" + listed, False), home))["folders"]
        if [f["path"] for f in folders] != [".", "../lib"]:
            wrong += 1
            print(f"selftest wrong: the workspace must hold this repo and ../lib only, got {folders!r}")
        # checkout roots: a folder inside a repo, a linked worktree and its subfolder, a symlink to a repo, a bare repo
        os.mkdir(os.path.join(tmp, "lib", "sub"))
        run("-C", work, "worktree", "add", "-q", "--detach", os.path.join(tmp, "wt"))
        os.mkdir(os.path.join(tmp, "wt", "inner"))
        os.symlink(os.path.join(tmp, "lib"), os.path.join(tmp, "liblink"))
        run("init", "-q", "--bare", os.path.join(tmp, "bare.git"))
        roots = (("lib/sub", False), ("wt", True), ("wt/inner", False), ("liblink", True), ("bare.git", False))
        for rel, want in roots:
            if is_checkout(os.path.join(tmp, rel)) != want:
                wrong += 1
                print(f"selftest wrong: {rel} should {'' if want else 'not '}count as a checkout")
        rows, bad = check(pointers("## Other Repos\n\n- `sub` (`a folder in lib`): `../lib/sub`.\n", False), home)
        if not any("not a git checkout" in b for b in bad):
            wrong += 1
            print(f"selftest wrong: a pointer to a folder inside a repo must fail: {bad!r}")
        # a failed pointer check leaves an existing workspace file byte for byte
        sentinel = os.path.join(tmp, "sentinel.code-workspace")
        with open(sentinel, "w") as f:
            f.write("keep me")
        line = write_workspace([], ["x: failed"], home, sentinel)
        if open(sentinel).read() != "keep me" or "not written (1 pointer failures" not in line:
            wrong += 1
            print(f"selftest wrong: a failed check must not touch the workspace file: {line!r}")
        print(f"selftest: {len(cases) + 4 + len(roots) + 2} cases, {wrong} wrong")
        return not wrong


def main():
    if "--selftest" in sys.argv:
        return selftest()
    found = pointers(open("AGENTS.md", encoding="utf-8").read(), False)
    for f in sorted(glob.glob("repos/*.md")):
        found += pointers(open(f, encoding="utf-8").read(), True)
    rows, bad = check(found, ".")
    ok = report(rows, bad)
    if "--workspace" in sys.argv:
        print(write_workspace(found, bad, ".", WORKSPACE))
    return ok


def write_workspace(found, bad, root, path):
    """Write the workspace only when no pointer check failed; return the line to print."""
    if bad:
        return f"{os.path.basename(path)}: not written ({len(bad)} pointer failures above)"
    text = workspace(found, root)
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    return f"{os.path.basename(path)}: {'unchanged' if old == text else 'written'}, {len(json.loads(text)['folders'])} folders"


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
