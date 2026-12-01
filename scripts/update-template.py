#!/usr/bin/env python3
"""Take the template's newer changes into this copy: each changed file is merged on its own, and any conflict stops.

    python3 -I scripts/update-template.py              # stage an update in a staging worktree; the checkout is untouched
    python3 -I scripts/update-template.py --check      # exit 1 if the template is ahead of this copy; changes nothing
    python3 -I scripts/update-template.py --show PATH  # the template's change and your change to one file, apart
    python3 -I scripts/update-template.py --continue   # after you resolved the blocked files in the staging worktree
    python3 -I scripts/update-template.py --keep PATH  # resolve one blocked file by keeping your version
    python3 -I scripts/update-template.py --apply      # bring the reviewed update into the checkout's index
    python3 -I scripts/update-template.py --abort      # drop the staged update; the checkout is as it was
    python3 -I scripts/update-template.py --selftest   # prove each case on throwaway repos
    options: --repo URL (the template, the first time), --from SHA (the template commit this copy started from)

Run it from the root of the copy. A copy made before this script existed runs the template's copy of it from there:
`python3 -I <template checkout>/scripts/update-template.py`. Read docs/design/template-update-design-2026-12-01.md
in the template for why it works this way.

How a file is taken. The template-owned files are every file the template has, except the owner's: docs/,
reports/, projects/, video/, CONTEXT.md, DEPLOY-LEDGER.md, repos/, site/manifest.json, scripts/quote-reads.json, a
copied skill (a folder under .agents/skills/ with a SOURCE.md: update-skills.py owns it), the generated hub files, and
each `skip` path in .template-version. For each one the template changed since its base:
  - your file equals the template's newest version: nothing to do;
  - your file equals its base: the newest version is taken;
  - otherwise the two changes are merged with `git merge-file`. A clean merge is listed for you to read. A conflict, a
    binary file or a link that both sides changed, a file the template deleted that you changed, a new template file
    where you have a different one, or a character that can hide text: each is blocked, and the run stops.
A file's base is the newest template version of it, since the last update, whose exact content appears in this copy's
history of that file; otherwise the template commit of the last update. A `base PATH SHA` line overrides it.

Nothing is written to the checkout before --apply. The update is staged in a worktree under
`git rev-parse --git-path template-update/worktree`; read it there with `git -C <that path> diff --cached`. No script
from the template runs: the hub files are rebuilt by you after --apply, with your uncommitted docs included.
--apply stages exactly the update's paths in the checkout's index and refuses if anything else is staged. This script
never commits: read `git diff --cached`, then commit.

.template-version, at the root, is written by --apply:
    repo https://github.com/raymondfeng/home-repo-template.git
    commit <40-character sha>
    skip <path>             # yours: keep your version of a template file; a trailing / is a folder; no globs
    base <path> <sha>       # yours, rarely: the template version a hand-copied file came from

Every run ends with one line `STATE: <label>`. Exit codes: 0 current, staged or applied; 1 behind (--check); 2 usage or
no-base; 3 blocked; 4 moved (a path of the update changed in the checkout since it was staged, or the index holds
other staged changes); 6 pending (an update is staged: --apply, --continue or --abort); 7 fetch-failed; 8 bad-version-file; 9 not-forward
(the template's history no longer holds the last update's commit); 70 internal-error, with the trace under
`git rev-parse --git-path template-update.trace`."""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile, traceback
from pathlib import Path

TEMPLATE = "https://github.com/raymondfeng/home-repo-template.git"
VERSION = ".template-version"
OWNER = ("docs/", "reports/", "projects/", "video/", "repos/", "CONTEXT.md", "DEPLOY-LEDGER.md", "site/manifest.json",
         "scripts/quote-reads.json", VERSION)
GENERATED = ("index.html", "docs.html", "changelog.html", "404.html", "search-index.json")
SHA = re.compile(r"[0-9a-f]{40}")
CODES = {"current": 0, "staged": 0, "applied": 0, "behind": 1, "usage": 2, "no-base": 2, "blocked": 3, "moved": 4,
         "pending": 6, "fetch-failed": 7, "bad-version-file": 8, "not-forward": 9,
         "internal-error": 70}
FORMAT = 1  # of the saved state; a run refuses a state of another format
MARKER = re.compile(rb"^(<{7} |>{7} |={7}$)", re.M)


class Stop(Exception):
    """End the run with a state label and a message for stderr."""
    def __init__(self, label, message=""):
        super().__init__(message)
        self.label, self.message = label, message


def git(*args, cwd=".", ok=(0,), data=None, text=True, timeout=None):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", LC_ALL="C", GIT_LITERAL_PATHSPECS="1")
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, input=data, text=text, env=env, timeout=timeout)
    if r.returncode not in ok:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip() if text else r.stderr.decode(errors='replace')}")
    return r.stdout if not text else r.stdout.rstrip("\n")


def names(*args, cwd="."):
    """The NUL-separated paths a git command prints with -z."""
    return [n.decode() for n in git(*args, cwd=cwd, text=False).split(b"\0") if n]


def blob_sha(data):
    import hashlib
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def on_disk(root, path):
    """(mode, bytes) of a path in a work tree, or None."""
    f = Path(root) / path
    if f.is_symlink():
        return ("120000", os.readlink(f).encode())
    if f.is_file():
        return ("100755" if os.access(f, os.X_OK) else "100644", f.read_bytes())
    return None


def git_path(name):
    return Path(git("rev-parse", "--git-path", name)).resolve()


def tree(rev):
    """{path: (mode, sha)} of every file in a commit."""
    out = {}
    for rec in git("ls-tree", "-r", "-z", "--full-tree", rev, text=False).split(b"\0"):
        if rec:
            meta, path = rec.split(b"\t", 1)
            mode, _, sha = meta.decode().split()
            out[path.decode()] = (mode, sha)
    return out


def blob(sha):
    return git("cat-file", "blob", sha, text=False)


def safe_path(p):
    return bool(p) and not p.startswith(("/", "-")) and ".." not in p.split("/") and "\\" not in p


# ---- the version file

def read_version(root):
    """{"repo", "commit", "skip": [...], "base": {path: sha}} from .template-version, or None if there is none."""
    path = Path(root) / VERSION
    if not path.exists():
        return None
    v = {"repo": None, "commit": None, "skip": [], "base": {}}
    for n, line in enumerate(path.read_text().splitlines(), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        key = words[0]
        if key == "repo" and v["repo"] is None:
            v["repo"] = line.strip()[4:].strip()
        elif key == "commit" and len(words) == 2 and v[key] is None:
            v[key] = words[1]
        elif key == "skip" and len(words) == 2 and safe_path(words[1]):
            v["skip"].append(words[1])
        elif key == "base" and len(words) == 3 and safe_path(words[1]) and SHA.fullmatch(words[2]):
            v["base"][words[1]] = words[2]
        else:
            raise Stop("bad-version-file", f"{VERSION}:{n}: cannot read {line!r}")
    if v["commit"] is not None and not SHA.fullmatch(v["commit"]):
        raise Stop("bad-version-file", f"{VERSION}: commit must be a 40-character sha")
    if v["repo"] is not None and not good_repo(v["repo"]):
        raise Stop("bad-version-file", f"{VERSION}: repo must be an https:// URL or an absolute path")
    return v


def write_version(path, repo, commit, v):
    lines = [f"repo {repo}", f"commit {commit}"]
    lines += [f"skip {s}" for s in (v or {}).get("skip", [])]
    path.write_text("\n".join(lines) + "\n")


def good_repo(repo):
    return repo.startswith("https://") or (os.path.isabs(repo) and os.path.isdir(repo))


# ---- which files, and from which base

def owned(path, skips, vendored):
    if path.startswith(OWNER) or path in GENERATED:
        return False
    if any(path == s or (s.endswith("/") and path.startswith(s)) for s in skips):
        return False
    return not any(path.startswith(d) for d in vendored)


def vendored(*trees):
    """The folders of copied skills: .agents/skills/<name>/ holding a SOURCE.md, in any of the trees."""
    out = set()
    for t in trees:
        for p in t:
            parts = p.split("/")
            if len(parts) == 4 and parts[:2] == [".agents", "skills"] and parts[3] == "SOURCE.md":
                out.add("/".join(parts[:3]) + "/")
    return tuple(out)


def start_commit(newest, given):
    """The template commit this copy last took: --from, else a shared history, else the commit whose tree is the tree of
    this copy's first commit ("Use this template" copies the tree and not the history)."""
    if given:
        return given
    base = git("merge-base", "HEAD", newest, ok=(0, 1))
    if base:
        return base
    roots = git("rev-list", "--max-parents=0", "HEAD").split()
    trees = {git("rev-parse", f"{r}^{{tree}}") for r in roots}
    for line in git("log", "--format=%H %T", newest).splitlines():
        sha, t = line.split()
        if t in trees:
            return sha
    raise Stop("no-base", "no template commit has the tree of this copy's first commit, and the histories share no "
               "commit. Name the template commit this copy started from: --from <sha>")


def file_base(path, start, newest, copy_entries):
    """The template commit a copy's file last came from: walk this copy's versions of `path` from the newest (its
    history on HEAD only, so an unmerged branch never counts), and take the first one, by mode and content, that a
    template commit after `start` has; the newest such commit. None found: `start`."""
    out = git("log", "--format=C %H", "--raw", "--no-abbrev", "--no-renames", f"{start}..{newest}", "--", path)
    where, commit = {}, None
    for line in out.splitlines():
        if line.startswith("C "):
            commit = line[2:]
        elif line.startswith(":"):
            f = line.split("\t", 1)[0].split()
            where.setdefault((f[1], f[3]), commit)
    return next((where[e] for e in copy_entries if e in where), start)


def copy_history(path, now):
    """This copy's versions of a path as (mode, sha), newest first, starting with HEAD's."""
    out = git("log", "--format=", "--raw", "--no-abbrev", "--no-renames", "HEAD", "--", path)
    seen = [now] if now else []
    for line in out.splitlines():
        if line.startswith(":"):
            f = line.split("\t", 1)[0].split()
            if (f[1], f[3]) not in seen and f[3] != "0" * 40:
                seen.append((f[1], f[3]))
    return seen


# ---- one file

def binary(*datas):
    return any(b"\0" in d[:8000] for d in datas if d is not None)


def merge_mode(mine, base, new):
    if mine == base:
        return new
    if new == base or mine == new:
        return mine
    return None


def decide(path, mine, base, new, scan):
    """What happens to one file: (kind, final or None, reason). An entry is (mode, sha) or None. kind is one of same,
    take, add, remove, merged, blocked. final is (mode, bytes)."""
    if mine == new:
        return "same", None, ""
    if any(e and e[0] == "160000" for e in (mine, base, new)):
        return "blocked", None, "a submodule: take it by hand"
    if new is None:
        return ("remove", None, "") if mine == base else ("blocked", None, "the template deleted it and you changed it")
    if mine is None:
        if base is None:
            return "add", (new[0], blob(new[1])), ""
        return "blocked", None, "you deleted it and the template changed it; add `skip " + path + "` to keep it deleted"
    if mine == base:
        return "take", (new[0], blob(new[1])), ""
    if base is None:
        return "blocked", None, "the template added this file and yours is different"
    kinds = {e[0] for e in (mine, base, new)}
    if "120000" in kinds:
        return "blocked", None, "a link or a submodule that both sides changed"
    mode = merge_mode(mine[0], base[0], new[0])
    datas = [blob(e[1]) for e in (mine, base, new)]
    if mode is None:
        return "blocked", None, f"both sides changed the mode ({mine[0]} and {new[0]})"
    if datas[0] == datas[2]:
        return "merged", (mode, datas[2]), ""
    if binary(*datas):
        return "blocked", None, "a binary file that both sides changed"
    merged, conflicts = merge_file(*datas)
    if conflicts:
        return "blocked", (mode, merged), f"{conflicts} conflicting region(s): both sides changed the same lines"
    if merged == datas[0] and mode == mine[0]:
        return "same", None, ""  # the template's change is in your file already
    return "merged", (mode, merged), ""


def merge_file(mine, base, new):
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for name, data in (("mine", mine), ("base", base), ("new", new)):
            (Path(tmp) / name).write_bytes(data)
            names.append(str(Path(tmp) / name))
        r = subprocess.run(["git", "merge-file", "-p", "-L", "yours", "-L", "base", "-L", "template", *names],
                           capture_output=True)
        if r.returncode < 0 or r.returncode > 127:
            raise RuntimeError(f"git merge-file failed: {r.stderr.decode(errors='replace')}")
        return r.stdout, r.returncode


def hidden_scan():
    """update-skills.py's hidden-character scan, or None when that script is not beside this one."""
    p = Path(__file__).resolve().parent / "update-skills.py"
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location("update_skills", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "hidden", None)


def link_on_the_way(root, path):
    """The first folder of a path that is a link in that work tree, or None."""
    return next((str(d) for d in reversed(list(Path(path).parents)[:-1]) if (Path(root) / d).is_symlink()), None)


def write_entry(root, path, final):
    """Write (mode, bytes) at path under root, or delete it when final is None."""
    target = Path(root) / path
    link = link_on_the_way(root, path)
    if link:
        raise RuntimeError(f"refusing to write {path}: {link} is a link")
    if target.is_symlink() or target.is_file():
        target.unlink()
    if final is None:
        parent = target.parent
        while parent != Path(root) and parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    mode, data = final
    if mode == "120000":
        os.symlink(data.decode(), target)
    else:
        target.write_bytes(data)
        target.chmod(0o755 if mode == "100755" else 0o644)


# ---- the runs

def state_dir():
    return git_path("template-update")


def load_state():
    p = state_dir() / "state.json"
    if not p.exists():
        return None
    state = json.loads(p.read_text())
    if state.get("format") != FORMAT:
        raise Stop("pending", f"an update was staged by another version of this script; drop it with --abort, or "
                   f"finish it with the version that staged it")
    return state


def save_state(state):
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=1))
    tmp.replace(d / "state.json")


def me():
    p = Path(__file__).resolve()
    try:
        return "python3 -I " + str(p.relative_to(Path.cwd().resolve()))
    except ValueError:
        return f"python3 -I {p}"


def fetch(repo):
    try:
        head = git("ls-remote", "--symref", "--", repo, "HEAD", timeout=120)
        m = re.search(r"^ref: (refs/heads/\S+)\tHEAD", head, re.M)
        if not m:
            raise Stop("fetch-failed", f"{repo} names no default branch")
        git("fetch", "--quiet", "--no-tags", "--", repo, f"+{m.group(1)}:refs/template-update/newest", timeout=600)
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        raise Stop("fetch-failed", f"cannot fetch {repo}: {e}")
    return git("rev-parse", "refs/template-update/newest")


def plan(args):
    if load_state():
        raise Stop("pending", f"an update is staged. Finish it with {me()} --apply, or --continue, or --abort")
    v = read_version(".")
    repo = args.get("repo") or (v or {}).get("repo") or TEMPLATE
    if not good_repo(repo):
        raise Stop("usage", "--repo must be an https:// URL or an absolute path to a template checkout")
    newest = fetch(repo)
    recorded = (v or {}).get("commit")
    if recorded and not args.get("from"):
        r = subprocess.run(["git", "merge-base", "--is-ancestor", recorded, newest], capture_output=True)
        if r.returncode != 0:
            raise Stop("not-forward", f"the template's history no longer holds {recorded[:12]}, the commit of the last "
                       "update. Name the commit to start from: --from <sha>")
    start = args.get("from") or recorded or start_commit(newest, None)
    if args.get("from") and git("cat-file", "-t", start, ok=(0, 128)) != "commit":
        raise Stop("usage", f"--from {start}: not a commit of the template")
    if args.get("check"):
        git("update-ref", "-d", "refs/template-update/newest", ok=(0, 1))
        if start == newest:
            raise Stop("current", "this copy has the template's newest commit")
        n = git("rev-list", "--count", f"{start}..{newest}")
        raise Stop("behind", f"the template is {n} commit(s) ahead ({start[:12]}..{newest[:12]})")
    mine_t, start_t, new_t = tree("HEAD"), tree(start), tree(newest)
    skips = (v or {}).get("skip", [])
    vend = vendored(mine_t, start_t, new_t)
    touched = set(names("log", "--format=", "--name-only", "-z", "--no-renames", f"{start}..{newest}"))
    paths = sorted(p for p in set(start_t) | set(new_t) if owned(p, skips, vend)
                   and (start_t.get(p) != new_t.get(p) or (p in touched and mine_t.get(p) != new_t.get(p))))
    mine_dirs = {str(d) for p in mine_t for d in list(Path(p).parents)[:-1]}
    scan = hidden_scan()
    if scan is None:
        print("warning: update-skills.py is not beside this script, so the update is not scanned for characters that "
              "can hide text", file=sys.stderr)
    results, bases = [], {}
    for p in paths:
        b = (v or {}).get("base", {}).get(p) or file_base(p, start, newest, copy_history(p, mine_t.get(p)))
        base_e = tree_entry(b, p, start_t if b == start else None)
        kind, final, reason = decide(p, mine_t.get(p), base_e, new_t.get(p), scan)
        if kind == "same":
            continue
        way = next((str(d) for d in list(Path(p).parents)[:-1] if str(d) in mine_t), None)
        if kind in ("add", "take", "merged") and way:
            kind, final, reason = "blocked", None, f"your {way} is a file or a link where the template has a folder"
        elif kind in ("add", "take", "merged") and p in mine_dirs:
            kind, final, reason = "blocked", None, "you have a folder where the template has a file"
        if final and kind != "blocked" and scan and final[0] != "120000":
            hits = scan(final[1], p)
            if hits:
                kind, reason = "blocked", "holds a character that can hide text: " + ", ".join(
                    f"line {h[0]} {h[-1]}" for h in hits[:5])
        bases[p] = b
        results.append({"path": p, "kind": kind, "reason": reason, "final": final,
                        "choice": kind == "blocked" and final is None})
    if not results and start == newest and v:
        git("update-ref", "-d", "refs/template-update/newest", ok=(0, 1))
        raise Stop("current", "this copy has the template's newest commit")
    wt = state_dir() / "worktree"
    git("worktree", "add", "--quiet", "--detach", str(wt), "HEAD")
    try:
        for r in results:
            if r["final"] is not None or r["kind"] == "remove":
                write_entry(wt, r["path"], r["final"])
        done = [r["path"] for r in results if r["kind"] != "blocked"]
        if done:
            git("add", "-A", "-f", "--", *done, cwd=wt)
    except Exception:
        git("worktree", "remove", "--force", str(wt), ok=(0, 128))
        raise
    state = {"format": FORMAT, "repo": repo, "start": start, "newest": newest, "head": git("rev-parse", "HEAD"),
             "phase": "staged", "worktree": str(wt), "bases": bases,
             "results": [{k: r[k] for k in ("path", "kind", "reason", "choice")} for r in results]}
    save_state(state)
    summary(state)
    if any(r["kind"] == "blocked" for r in results):
        raise Stop("blocked", "")
    raise Stop("staged", "")


def tree_entry(commit, path, cached):
    if cached is not None:
        return cached.get(path)
    out = git("ls-tree", "-z", "--full-tree", commit, "--", path, text=False)
    if not out:
        return None
    meta, _ = out.rstrip(b"\0").split(b"\t", 1)
    mode, kind, sha = meta.decode().split()
    return None if kind == "tree" else (mode, sha)  # a folder at that path is not a file


def summary(state):
    wt, groups = state["worktree"], {}
    for r in state["results"]:
        groups.setdefault(r["kind"], []).append(r)
    n = git("rev-list", "--count", f"{state['start']}..{state['newest']}")
    print(f"template {state['repo']} {state['start'][:12]}..{state['newest'][:12]} ({n} commits)")
    titles = [("take", "taken: you never changed these"), ("add", "added by the template"),
              ("remove", "deleted by the template"), ("merged", f"merged: read each one ({me()} --show PATH)"),
              ("blocked", f"blocked: resolve each in the staging worktree, then {me()} --continue")]
    for kind, title in titles:
        rows = groups.get(kind, [])
        if rows:
            print(f"{title} ({len(rows)})")
            for r in rows:
                print(f"  {r['path']}" + (f": {r['reason']}" if r["reason"] else ""))
    if not state["results"]:
        print("no template-owned file changed; the update records the new commit only")
    print(f"staging worktree: {wt}")
    if any(r["kind"] == "blocked" for r in state["results"]):
        print("  resolve there with an editor, not an agent session: the worktree holds the template's hooks and agent")
        print("  settings, which run in an agent session before you have approved them")
    print(f"read it:  git -C {wt} diff --cached")
    print(f"then:     {me()} --apply    (or --abort)")


def cont(args):
    state = need_state("staged")
    wt, left = Path(state["worktree"]), []
    scan = hidden_scan()
    for r in state["results"]:
        if r["kind"] != "blocked":
            continue
        f = wt / r["path"]
        data = f.read_bytes() if f.is_file() and not f.is_symlink() else None
        head, now = tree_entry("HEAD", r["path"], None), on_disk(wt, r["path"])
        if r.get("choice") and (now and (now[0], blob_sha(now[1]))) == head:
            left.append(f"{r['path']}: {r['reason']}. Choose: edit or delete it in the staging worktree, or keep "
                        f"yours with {me()} --keep {r['path']}")
        elif data is not None and MARKER.search(data):
            left.append(f"{r['path']}: conflict markers remain")
        elif data is not None and scan and scan(data, r["path"]):
            left.append(f"{r['path']}: still holds a character that can hide text")
        else:
            if now is not None or head is not None or names("ls-files", "-z", "--", r["path"], cwd=wt):
                git("add", "-A", "-f", "--", r["path"], cwd=wt)
            r["kind"], r["reason"] = "resolved", ""
    save_state(state)
    if left:
        print("\n".join(left))
        raise Stop("blocked", "")
    print(f"every blocked file is resolved. Read: git -C {wt} diff --cached, then {me()} --apply")
    raise Stop("staged", "")


def keep(args):
    """Resolve one blocked file with this copy's own version of it."""
    state = need_state("staged")
    wt, p = Path(state["worktree"]), args["keep"]
    r = next((r for r in state["results"] if r["path"] == p and r["kind"] == "blocked"), None)
    if r is None:
        raise Stop("usage", f"{p} is not a blocked file of the staged update")
    head = tree_entry("HEAD", p, None)
    if head is not None or not link_on_the_way(wt, p):
        write_entry(wt, p, None if head is None else (head[0], blob(head[1])))
    if head is not None or names("ls-files", "-z", "--", p, cwd=wt):
        git("add", "-A", "-f", "--", p, cwd=wt)
    r["kind"], r["reason"] = "kept", "yours, kept"
    save_state(state)
    print(f"{p}: yours is kept. Run {me()} --continue when every blocked file is resolved")
    raise Stop("blocked" if any(x["kind"] == "blocked" for x in state["results"]) else "staged", "")


def need_state(phase):
    state = load_state()
    if not state:
        raise Stop("usage", f"no update is staged. Run {me()} first")
    if state["phase"] != phase:
        raise Stop("pending", f"the update is {state['phase']}; run {me()} --abort to drop it")
    return state


def apply(args):
    state = need_state("staged")
    if any(r["kind"] == "blocked" for r in state["results"]):
        raise Stop("blocked", f"resolve the blocked files, then {me()} --continue")
    wt = Path(state["worktree"])
    paths = [r["path"] for r in state["results"]]
    touch = paths + [VERSION]
    if names("diff", "--cached", "--name-only", "-z"):
        raise Stop("moved", "the checkout's index already has staged changes; commit or unstage them first, so the "
                   "update's commit holds only the update")
    unreviewed = (names("diff", "--name-only", "-z", "--", *paths, cwd=wt)
                  + names("ls-files", "--others", "-z", "--", *paths, cwd=wt)) if paths else []
    if unreviewed:
        raise Stop("moved", "the staging worktree has changes that are not in its index, so you have not read them in "
                   f"`git -C {wt} diff --cached`. Stage them there with `git add`, read the diff, and --apply again")
    moved = names("diff", "--name-only", "-z", state["head"], "HEAD", "--", *touch)
    dirty = names("status", "--porcelain", "-z", "--ignored", "--untracked-files=all", "--", *touch)
    if moved or dirty:
        raise Stop("moved", "these paths changed in the checkout since the update was staged, or an ignored file is "
                   "in the way; run --abort and stage it again:\n  " + "\n  ".join(moved + dirty))
    finals = {p: None for p in paths}
    for rec in git("ls-files", "-s", "-z", "--", *paths, cwd=wt, text=False).split(b"\0") if paths else []:
        if rec:
            meta, path = rec.split(b"\t", 1)
            mode, sha, _ = meta.decode().split()
            finals[path.decode()] = (mode, blob(sha))
    scan = hidden_scan()
    hits = [p for p, f in finals.items() if scan and f and f[0] != "120000" and scan(f[1], p)]
    if hits:
        raise Stop("blocked", "characters that can hide text in: " + ", ".join(hits))
    v = read_version(".")
    write_version(wt / VERSION, state["repo"], state["newest"], v)
    finals[VERSION] = ("100644", (wt / VERSION).read_bytes())
    state["phase"] = "applying"
    state["applying"] = {p: None if f is None else blob_sha(f[1]) for p, f in finals.items()}
    save_state(state)
    for i, (p, f) in enumerate(finals.items()):
        if _FAIL_AFTER is not None and i == _FAIL_AFTER:
            raise RuntimeError("selftest: stop in the middle of --apply")
        if f is None and link_on_the_way(".", p):
            continue  # nothing to remove: the path runs through a link of yours
        write_entry(".", p, f)
    head = tree("HEAD")
    present = [p for p in finals if not link_on_the_way(".", p) and (os.path.lexists(p) or p in head)]
    if present:
        git("add", "-A", "-f", "--", *present)
    staged = set(names("diff", "--cached", "--name-only", "-z", "--no-renames"))
    extra = staged - set(finals)
    if extra:
        raise Stop("internal-error", f"paths staged that the update does not name: {sorted(extra)}")
    git("worktree", "remove", "--force", str(wt))
    shutil.rmtree(state_dir(), ignore_errors=True)
    git("update-ref", "-d", "refs/template-update/newest", ok=(0, 1))
    print(f"staged in this checkout ({len(staged)} paths). Read `git diff --cached`. Then rebuild the hub, which the "
          "update may have changed, and commit:")
    print("  python3 -I scripts/build-hub.py && git add " + " ".join(GENERATED))
    print(f"  git commit -m \"Take template changes {state['start'][:12]}..{state['newest'][:12]}\"")
    raise Stop("applied", "")


_FAIL_AFTER = None  # the selftest sets it to stop --apply part way


def abort(args):
    state = load_state()
    if not state:
        raise Stop("current", "no update is staged")
    if state["phase"] == "applying":
        head, kept, index = tree("HEAD"), [], set(names("ls-files", "-z"))
        for p, written in state["applying"].items():
            if link_on_the_way(".", p):
                continue  # --apply wrote nothing there: write_entry refuses a path through a link
            now = on_disk(".", p)
            if (None if now is None else blob_sha(now[1])) != written:
                kept.append(p)
                continue
            if p in head:
                git("checkout", "HEAD", "--", p)
            else:
                if p in index:
                    git("rm", "--cached", "--quiet", "--", p)
                write_entry(".", p, None)
        if kept:
            print("changed since --apply stopped, so left as they are: " + ", ".join(kept))
    if Path(state["worktree"]).exists():
        git("worktree", "remove", "--force", state["worktree"])
    git("worktree", "prune")
    shutil.rmtree(state_dir(), ignore_errors=True)
    git("update-ref", "-d", "refs/template-update/newest", ok=(0, 1))
    print("the staged update is dropped; the checkout is as it was")
    raise Stop("current", "")


def show(args):
    state = load_state()
    if not state:
        raise Stop("usage", f"no update is staged. Run {me()} first")
    p = args["show"]
    b = state["bases"].get(p)
    if b is None:
        raise Stop("usage", f"{p} is not part of the staged update")
    print(f"=== the template's change to {p} ({b[:12]}..{state['newest'][:12]})")
    print(git("diff", f"{b}:{p}" if tree_entry(b, p, None) else "/dev/null",
              f"{state['newest']}:{p}" if tree_entry(state["newest"], p, None) else "/dev/null", ok=(0, 1, 128)))
    print(f"=== your change to {p} (template {b[:12]} to your HEAD)")
    print(git("diff", f"{b}:{p}", f"HEAD:{p}", ok=(0, 1, 128)))
    raise Stop("staged", "")


# ---- the command line

def usage(message=None):
    if message:
        print(message, file=sys.stderr)
    print(__doc__.split("\n\n")[1], file=sys.stderr if message else sys.stdout)
    raise Stop("usage" if message else "current", "")


def parse(argv):
    modes = {"--check", "--show", "--keep", "--continue", "--apply", "--abort", "--selftest"}
    args, i = {}, 0
    while i < len(argv):
        a = argv[i]
        if a in ("--help", "-h"):
            usage()
        key, _, val = a.partition("=")
        if key in ("--repo", "--from", "--show", "--keep"):
            if not val:
                i += 1
                if i >= len(argv) or argv[i].startswith("-"):
                    usage(f"{key} needs a value")
                val = argv[i]
            args[key[2:]] = val
        elif a in modes:
            args[a[2:]] = True
        else:
            usage(f"unknown option {a}")
        i += 1
    chosen = [m for m in modes if m[2:] in args]
    if len(chosen) > 1:
        usage("choose one of " + ", ".join(sorted(chosen)))
    if "from" in args and not SHA.fullmatch(args["from"]):
        usage("--from needs a 40-character sha")
    for k in ("show", "keep"):
        if k in args and not safe_path(args[k]):
            usage(f"--{k} needs a path from the root")
    return args


def run(argv):
    """Run once. Returns the state label; prints `STATE: <label>`."""
    label = "internal-error"
    lock = None
    try:
        args = parse(argv)
        if args.get("selftest"):
            label = "current" if selftest() else "internal-error"
            return label
        top = git("rev-parse", "--show-toplevel", ok=(0, 128))
        if not top or Path(top).resolve() != Path.cwd().resolve():
            raise Stop("usage", "run this from the root of the copy")
        if Path.cwd().resolve().parts[-2:] == ("template-update", "worktree"):
            common = Path(git("rev-parse", "--git-common-dir")).resolve()
            raise Stop("usage", f"this is the staging worktree; run the updater from the copy's root, {common.parent}")
        lock = git_path("template-update.lock")
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            lock = None
            raise Stop("pending", f"another run holds {git_path('template-update.lock')}; if none is running, delete it")
        action = next((f for k, f in (("continue", cont), ("apply", apply), ("abort", abort), ("show", show),
                                               ("keep", keep))
                       if k in args), plan)
        action(args)
    except Stop as s:
        label = s.label
        if s.message:
            print(s.message, file=sys.stderr if CODES[label] else sys.stdout)
    except Exception:
        try:
            trace = git_path("template-update.trace")
            trace.write_text(traceback.format_exc())
            print(f"internal error; the trace is in {trace}", file=sys.stderr)
        except Exception:
            traceback.print_exc()
    finally:
        if lock:
            Path(lock).unlink(missing_ok=True)
    print(f"STATE: {label}")
    return label


# ---- the selftest

def selftest():
    """Each case on throwaway repos: a template, and a copy made the way "Use this template" makes one."""
    wrong, cases = 0, 0
    here = os.getcwd()
    env_keys = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                "GIT_COMMITTER_EMAIL")
    saved = {k: os.environ.get(k) for k in env_keys}
    os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                      GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    tmp = tempfile.mkdtemp(prefix="update template ")  # a space in every path
    out = []

    def check(name, got, want):
        nonlocal wrong, cases
        cases += 1
        if got != want:
            wrong += 1
            print(f"selftest wrong: {name}: wanted {want!r}, got {got!r}")
            if out:
                print("    last run printed: " + out[-1].strip().replace("\n", "\n    ")[-600:])
            trace = Path(".git/template-update.trace")
            if trace.exists():
                print("    " + "\n    ".join(l for l in trace.read_text().strip().splitlines()[-9:] if "/Library/" not in l))

    def put(root, files):
        for p, data in files.items():
            write_entry(root, p, None if data is None else
                        (data[0], data[1]) if isinstance(data, tuple) else ("100644", data.encode()))

    def commit(root, files, msg="c"):
        put(root, files)
        git("add", "-A", cwd=root)
        git("commit", "--quiet", "--allow-empty", "-m", msg, cwd=root)
        return git("rev-parse", "HEAD", cwd=root)

    def quiet(argv):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            label = run(argv)
        out.append(buf.getvalue())
        return label

    def new_pair(name, files):
        t, c = Path(tmp) / f"{name}-t", Path(tmp) / f"{name}-c"
        for d in (t, c):
            d.mkdir()
            git("init", "--quiet", "-b", "main", cwd=d)
        commit(t, files)
        commit(c, files, "Initial commit")
        return t, c

    lines = "".join(f"line {i}\n" for i in range(1, 21))
    base_files = {"AGENTS.md": lines, "scripts/a.py": "print(1)\n", "scripts/gone.py": "x\n", "docs/d.md": "doc\n",
                  "README.md": "readme\n", "CONTEXT.md": "ctx\n", "scripts/c.md": lines,
                  "scripts/build-hub.py": ("100644", b"open('index.html','w').write('hub\\n')\n")}
    try:
        # 1. A clean update: a merge, a take, an add, a removal; docs/ and CONTEXT.md never move; checkout untouched.
        t, c = new_pair("clean", base_files)
        os.chdir(c)
        commit(c, {"AGENTS.md": lines.replace("line 2\n", "line 2 mine\n"), "CONTEXT.md": "my ctx\n",
                   "docs/d.md": "my doc\n",
                   "scripts/c.md": lines.replace("line 3\n", "line 3 t\n").replace("line 15\n", "line 15 mine\n")})
        new = commit(t, {"AGENTS.md": lines.replace("line 19\n", "line 19 template\n"), "scripts/a.py": "print(2)\n",
                         "scripts/new.py": "n\n", "scripts/gone.py": None, "docs/d.md": "template doc\n",
                         "CONTEXT.md": "template ctx\n", "scripts/c.md": lines.replace("line 3\n", "line 3 t\n")})
        before = git("status", "--porcelain")
        check("clean: --check behind", quiet(["--check", "--repo", str(t)]), "behind")
        check("clean: stage", quiet(["--repo", str(t)]), "staged")
        check("clean: checkout untouched", (git("status", "--porcelain"), Path("scripts/a.py").read_text()),
              (before, "print(1)\n"))
        st = load_state()
        check("clean: kinds", sorted((r["path"], r["kind"]) for r in st["results"]),
              [("AGENTS.md", "merged"), ("scripts/a.py", "take"), ("scripts/gone.py", "remove"),
               ("scripts/new.py", "add")])
        check("clean: second run is pending", quiet(["--repo", str(t)]), "pending")
        check("clean: show", (quiet(["--show", "AGENTS.md"]), "line 19 template" in out[-1] and "line 2 mine" in out[-1]),
              ("staged", True))
        check("clean: apply", quiet(["--apply"]), "applied")
        staged = sorted(git("diff", "--cached", "--name-only").split("\n"))
        check("clean: index", staged, sorted([VERSION, "AGENTS.md", "scripts/a.py", "scripts/gone.py",
                                              "scripts/new.py"]))
        check("clean: merged text", ("line 2 mine" in Path("AGENTS.md").read_text(),
                                     "line 19 template" in Path("AGENTS.md").read_text()), (True, True))
        check("clean: owner files", (Path("CONTEXT.md").read_text(), Path("docs/d.md").read_text()),
              ("my ctx\n", "my doc\n"))
        check("clean: version", Path(VERSION).read_text(), f"repo {t}\ncommit {new}\n")
        git("commit", "--quiet", "-m", "take")
        check("clean: --check current", quiet(["--check"]), "current")
        check("clean: no state left", (load_state(), git("worktree", "list").count("\n")), (None, 0))

        # 2. A conflict blocks; markers stay in the staging worktree; --continue waits for the fix.
        t, c = new_pair("conflict", base_files)
        os.chdir(c)
        commit(c, {"AGENTS.md": lines.replace("line 5\n", "line 5 mine\n")})
        commit(t, {"AGENTS.md": lines.replace("line 5\n", "line 5 theirs\n"), "scripts/a.py": "print(3)\n"})
        check("conflict: blocked", quiet(["--repo", str(t)]), "blocked")
        wt = Path(load_state()["worktree"])
        check("conflict: markers in staging only", (b"<<<<<<< yours" in (wt / "AGENTS.md").read_bytes(),
                                                    "<<<<<<<" in Path("AGENTS.md").read_text()), (True, False))
        check("conflict: apply refused", quiet(["--apply"]), "blocked")
        check("conflict: continue before fix", quiet(["--continue"]), "blocked")
        os.chdir(wt)
        check("conflict: run from the staging worktree", (quiet(["--continue"]), "copy's root" in out[-1]),
              ("usage", True))
        os.chdir(c)
        (wt / "AGENTS.md").write_text(lines.replace("line 5\n", "line 5 both\n"))
        check("conflict: continue after fix", quiet(["--continue"]), "staged")
        check("conflict: apply", quiet(["--apply"]), "applied")
        check("conflict: resolution taken", "line 5 both" in Path("AGENTS.md").read_text(), True)
        git("commit", "--quiet", "-m", "take")

        # 3. --abort leaves nothing behind.
        t, c = new_pair("abort", base_files)
        os.chdir(c)
        commit(t, {"scripts/a.py": "print(4)\n"})
        quiet(["--repo", str(t)])
        check("abort", quiet(["--abort"]), "current")
        check("abort: clean", (git("status", "--porcelain"), load_state(), git("worktree", "list").count("\n"),
                               Path("scripts/a.py").read_text()), ("", None, 0, "print(1)\n"))

        # 4. A hand-copied file: its base is the template version it was copied from, so the merge is clean.
        t, c = new_pair("handport", base_files)
        os.chdir(c)
        v2 = lines.replace("line 10\n", "line 10 v2\n")
        commit(t, {"AGENTS.md": v2})
        commit(c, {"AGENTS.md": v2})                                         # copied by hand, exactly
        commit(c, {"AGENTS.md": v2.replace("line 20\n", "line 20 mine\n")})
        commit(t, {"AGENTS.md": v2.replace("line 10 v2\n", "line 10 v3\n")})
        check("handport: clean merge", quiet(["--repo", str(t)]), "staged")
        quiet(["--abort"])

        # 5. Binary, link, deletion, an added file in the way, a mode change, a skip line, a hidden character.
        files = dict(base_files, **{"bin.dat": ("100644", b"\0a"), "link": ("120000", b"AGENTS.md"),
                                    "scripts/run.sh": "echo\n", "kept.md": "k\n", "scripts/del.py": "d\n"})
        t, c = new_pair("kinds", files)
        os.chdir(c)
        commit(c, {"bin.dat": ("100644", b"\0mine"), "link": ("120000", b"README.md"), "scripts/del.py": "d mine\n",
                   "scripts/same.py": "s\n", "scripts/other.py": "mine\n", "kept.md": "my k\n",
                   VERSION: f"repo {t}\nskip kept.md\n"})
        commit(t, {"bin.dat": ("100644", b"\0theirs"), "link": ("120000", b"CONTEXT.md"), "scripts/del.py": None,
                   "scripts/same.py": "s\n", "scripts/other.py": "theirs\n", "kept.md": "template k\n",
                   "scripts/run.sh": ("100755", b"echo\n"), "scripts/a.py": "print('\u202e')\n"})
        quiet([])
        got = {r["path"]: r["kind"] for r in load_state()["results"]}
        check("kinds", got, {"bin.dat": "blocked", "link": "blocked", "scripts/del.py": "blocked",
                             "scripts/other.py": "blocked", "scripts/run.sh": "take", "scripts/a.py": "blocked"})
        check("kinds: mode taken", os.access(Path(load_state()["worktree"]) / "scripts/run.sh", os.X_OK), True)
        quiet(["--abort"])

        # 6. A path that changes in the checkout after staging stops --apply; so does a staged unrelated path.
        t, c = new_pair("moved", base_files)
        os.chdir(c)
        commit(t, {"scripts/a.py": "print(5)\n"})
        quiet(["--repo", str(t)])
        Path("scripts/a.py").write_text("print('edit')\n")
        check("moved: dirty path", quiet(["--apply"]), "moved")
        git("checkout", "--", "scripts/a.py")
        Path("other.txt").write_text("o\n")
        git("add", "other.txt")
        check("moved: other staged path", quiet(["--apply"]), "moved")
        git("reset", "--quiet", "other.txt")
        os.unlink("other.txt")
        check("moved: then apply", quiet(["--apply"]), "applied")
        git("reset", "--quiet", "--hard")

        # 8. The version file, the template's history, the command line.
        t, c = new_pair("errors", base_files)
        os.chdir(c)
        Path(VERSION).write_text("repo x\n")
        check("bad version file", quiet([]), "bad-version-file")
        Path(VERSION).write_text(f"repo {t}\ncommit {'0' * 40}\n")
        check("not forward", quiet([]), "not-forward")
        os.unlink(VERSION)
        check("current after nothing changed", quiet(["--check", "--repo", str(t)]), "current")
        for argv, want in ((["--bogus"], "usage"), (["--apply", "--abort"], "usage"), (["--repo"], "usage"),
                           (["--from", "abc"], "usage"), (["--help"], "current"), (["--repo", "ftp://x"], "usage"),
                           (["--show", "../x"], "usage")):
            check(f"argv {argv}", quiet(argv), want)
        check("--check leaves no ref", git("for-each-ref", "refs/template-update"), "")

        # 10. The second review's cases (Codex, 2026-12-01).
        global _FAIL_AFTER
        outside = Path(tmp) / "outside"
        outside.mkdir()
        t, c = new_pair("review", dict(base_files, **{"bin.dat": ("100644", b"\0a"), "f.md": "A\n",
                                                     "tool/main.py": "m\n"}))
        os.chdir(c)
        os.symlink(outside, "tools")
        Path(".gitignore").write_text("local.ini\n")
        Path("local.ini").write_text("mine\n")
        commit(c, {"bin.dat": ("100644", b"\0mine")})
        commit(t, {"f.md": "B\n"})
        commit(c, {"f.md": "B\n"})                                          # copied by hand
        commit(t, {"f.md": "A\n", "tools/config": "x\n", "bin.dat": ("100644", b"\0theirs"),
                   "scripts/caf\u00e9 [x].py": "u\n", "tool/main.py": None, "tool": "now a file\n"})
        sub = git("rev-parse", "HEAD", cwd=t)
        git("update-index", "--add", "--cacheinfo", f"160000,{sub},sub", cwd=t)
        git("commit", "--quiet", "-m", "submodule", cwd=t)
        Path(t, "local.ini").write_text("template\n")
        git("add", "-f", "local.ini", cwd=t)
        git("commit", "--quiet", "-m", "ini", cwd=t)
        check("review: stage", quiet(["--repo", str(t)]), "blocked")
        got = {r["path"]: r["kind"] for r in load_state()["results"]}
        check("review: kinds", got, {"f.md": "take", "tools/config": "blocked", "bin.dat": "blocked", "sub": "blocked",
                                     "scripts/caf\u00e9 [x].py": "add", "tool/main.py": "remove", "tool": "blocked",
                                     "local.ini": "add"})
        check("review: nothing written through a link", list(outside.iterdir()), [])
        check("review: no markers means a choice", quiet(["--continue"]), "blocked")
        for p in ("bin.dat", "tools/config", "sub", "tool"):
            quiet(["--keep", p])
        check("review: kept", quiet(["--continue"]), "staged")
        wt = Path(load_state()["worktree"])
        (wt / "f.md").write_text("edited after review\n")
        check("review: unreviewed edit refused", (quiet(["--apply"]), "not in its index" in out[-1]), ("moved", True))
        git("checkout", "--", "f.md", cwd=wt)
        check("review: ignored file in the way", quiet(["--apply"]), "moved")
        check("review: ignored file untouched", Path("local.ini").read_text(), "mine\n")
        os.unlink("local.ini")
        _FAIL_AFTER = 2
        quiet(["--apply"])
        _FAIL_AFTER = None
        check("review: stopped part way", load_state()["phase"], "applying")
        Path("f.md").write_text("an edit after the stop\n")
        check("review: abort", quiet(["--abort"]), "current")
        check("review: abort keeps a later edit", Path("f.md").read_text(), "an edit after the stop\n")
        git("checkout", "--", "f.md")
        check("review: abort restores the rest", (git("status", "--porcelain", "--untracked-files=all"),
                                                  git("diff", "--cached", "--name-only")), ("", ""))
        quiet(["--repo", str(t)])
        for p in ("bin.dat", "tools/config", "sub", "tool", "local.ini"):
            quiet(["--keep", p])
        quiet(["--continue"])
        Path("scripts/caf\u00e9 x.py").write_text("an untracked file a glob would match\n")
        check("review: unicode path applied", (quiet(["--apply"]),
                                               "scripts/caf\u00e9 [x].py" in names("diff", "--cached", "--name-only", "-z")),
              ("applied", True))
        git("commit", "--quiet", "-m", "take")
        check("review: repo path with a space read back", quiet(["--check"]), "current")

        # 9. A copy whose first commit matches no template tree needs --from.
        t, c = new_pair("nobase", base_files)
        os.chdir(c)
        commit(t, {"scripts/a.py": "print(6)\n"})
        git("commit", "--quiet", "--amend", "-m", "x", "--allow-empty", cwd=c)
        Path(tmp, "nobase-c", "AGENTS.md").write_text("rewritten\n")
        git("add", "-A", cwd=c)
        git("commit", "--quiet", "--amend", "-m", "Initial commit", cwd=c)
        check("no base", quiet(["--repo", str(t)]), "no-base")
    finally:
        os.chdir(here)
        for k, val in saved.items():
            if val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = val
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest: {cases} cases, {wrong} wrong")
    return wrong == 0


if __name__ == "__main__":
    sys.exit(CODES[run(sys.argv[1:])])
