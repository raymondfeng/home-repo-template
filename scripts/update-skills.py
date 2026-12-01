#!/usr/bin/env python3
"""Refresh the skills that this repo copies from outside, each from its upstream repo at one commit.

    python3 -I scripts/update-skills.py            # fetch the newest upstream commit and rewrite each copy
    python3 -I scripts/update-skills.py --check    # exit 1 if a copy is behind upstream; change nothing
    python3 -I scripts/update-skills.py --ref SHA  # copy from this commit instead of the newest one
    python3 -I scripts/update-skills.py NAME ...   # only these skills, by folder name (with any option above)
    python3 -I scripts/update-skills.py --scan     # search every skill in .agents/skills/ for hidden characters; offline
    python3 -I scripts/update-skills.py --selftest # prove the search finds a planted character and passes an emoji
    python3 -I scripts/update-skills.py --help     # this text; nothing is fetched or written

A copied skill is a set of instructions that the agent follows, so an update is a change to read, not to trust. This
script never commits. After it runs: read `git diff`, then commit the folder by its path. Each copy keeps the
upstream licence file beside it, and SOURCE.md records the commit it came from.

A copy that holds a character which can hide text from a reader is refused, and nothing of that skill is written. The
characters are the zero-width ones, the bidirectional controls and the byte order mark (U+200B to U+200F, U+202A to
U+202E, U+2060 to U+2064, U+2066 to U+2069, U+FEFF). Two uses are allowed: a byte order mark at the start of a file,
and a zero-width joiner between two emoji, which is how an emoji such as a person at a laptop is written.
A file that is not UTF-8 is refused too, unless its extension names a binary format (BINARY below): a scan cannot
read hidden text in bytes it cannot decode.

The whole command line is checked before anything is fetched or written. An unknown option, `--ref` without a
value, or two modes at once (`--scan --check`) is a usage error, exit 2.

The script reads the upstream archive in memory and writes only regular files from the one folder it names. A
symlink in the archive is followed only when its target is inside the same archive. It needs Python 3 and network
access to github.com, and nothing else."""
import contextlib, io, json, pathlib, posixpath, re, sys, tarfile, unicodedata, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
# name: the folder under .agents/skills/ · repo: owner/name on GitHub · path: the skill's folder in that repo ·
# licence: the licence file at the root of that repo, copied beside the skill, or None when the skill's folder holds
# its own · only: copy just these files and folders of the
# skill (a trimmed copy), or leave it out to copy the whole folder · fetch: "files" reads the skill file by file,
# for a repo whose whole archive is too large to download (the default reads one archive of the repo)
VENDORED = [
    dict(name="browser-harness", repo="browser-use/browser-harness", path="skills/browser-harness", licence="LICENSE",
         holder="Browser Use", spdx="MIT",
         note="The skill tells the agent how to use the `browser-harness` command. It does not install the command. Install it\n"
              "once for your user, following `references/install.md` in this folder, and check with `command -v browser-harness`."),
    dict(name="ppt-master", repo="hugohe3/ppt-master", path="skills/ppt-master", licence=None,
         holder="Hugo He", spdx="MIT",
         only=["SKILL.md", "LICENSE", "SPONSORS.md", "SPONSORS_CN.md", "requirements.txt", "scripts/", "workflows/", "templates/scaffolds/"],
         note="This is a trimmed copy: `SKILL.md`, `scripts/`, `workflows/`, `requirements.txt`, and the licence and sponsor files,\n"
              "which the skill's own integrity check requires and which must stay. It covers editing the slides\n"
              "of an existing deck project and exporting it to `.pptx`. It leaves out upstream's `templates/` and `references/`\n"
              "(about 100 MB of layouts, icons and style guides), which are needed to generate a new deck from a document and\n"
              "for any slide that uses an icon. For those, install the full skill for your user (`npx skills add hugohe3/ppt-master`).\n"
              "The export needs `pip install python-pptx`."),
] + [
    dict(name=n, repo="heygen-com/hyperframes", path="skills/" + n, licence="LICENSE", holder="HeyGen", spdx="Apache-2.0", fetch="files",
         note="One of four HyperFrames skills copied here: `hyperframes` (read it first), `hyperframes-cli`, `hyperframes-registry` and\n"
              "`media-use`. They tell the agent how to make a video as HTML and render it with the `hyperframes` command, which\n"
              "runs through `npx hyperframes` and needs Node, Chrome and `ffmpeg`. Use them through the `make-video` skill.")
    for n in ("hyperframes", "hyperframes-cli", "hyperframes-registry", "media-use")
]


HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")


BINARY = (".woff2", ".woff", ".ttf", ".otf", ".mp3", ".wav", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
          ".pdf", ".mp4", ".webm", ".zip")


def emoji(c):
    return unicodedata.category(c) in ("So", "Sk") or c == "\ufe0f"


def hidden(data, path="x.txt"):
    """Each (line, what) of a character that can hide text, in a file's bytes. A file that is not UTF-8 is one hit,
    `(1, "not UTF-8")`, unless its path ends with a binary extension."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [] if path.lower().endswith(BINARY) else [(1, "not UTF-8")]
    out = []
    for m in HIDDEN.finditer(text):
        i, c = m.start(), m.group()
        if c == "\ufeff" and i == 0:
            continue
        if c == "\u200d" and 0 < i < len(text) - 1 and emoji(text[i - 1]) and emoji(text[i + 1]):
            continue
        out.append((text.count("\n", 0, i) + 1, f"U+{ord(c):04X}"))
    return out


def scan():
    """Search every file of every skill in .agents/skills/. True when none holds a hidden character."""
    base = ROOT / ".agents" / "skills"
    hits = [f"{p.relative_to(ROOT).as_posix()}:{line} {cp}" for p in sorted(base.rglob("*"))
            if p.is_file() and not p.is_symlink() for line, cp in hidden(p.read_bytes(), p.name)]
    for h in hits:
        print("HIDDEN: " + h)
    print(f"scanned {sum(1 for p in base.rglob('*') if p.is_file())} files, {len(hits)} hidden characters")
    return not hits


def selftest():
    """Each case is some bytes and whether the search must find a hidden character in them."""
    cases = [
        ("plain text".encode(), False),
        ("a\u200bb".encode(), True),                      # zero-width space between letters
        ("run \u202ecod.exe".encode(), True),              # right-to-left override
        ("\ufeffstarts with a byte order mark".encode(), False),
        ("x\ufeffy".encode(), True),                      # byte order mark inside the text
        ("\U0001f469\U0001f3fd\u200d\U0001f4bb".encode(), False),  # a person at a laptop: a joiner between emoji
        ("a\u200db".encode(), True),                      # a joiner between letters
        ("line one\nline \u2066two".encode(), True),      # bidirectional isolate, on line 2
    ]
    wrong = 0
    for data, want in cases:
        got = hidden(data)
        if bool(got) != want:
            wrong += 1
            print(f"selftest wrong: wanted {'a hit' if want else 'no hit'}, got {got!r}, for {data!r}")
    # the same undecodable bytes: refused as an instruction file, accepted as a binary asset
    bad = b"\xff\xfe" + "a\u202eb".encode()
    for name, want in (("x.mjs", True), ("x.md", True), ("x.png", False), ("font.WOFF2", False)):
        if bool(hidden(bad, name)) != want:
            wrong += 1
            print(f"selftest wrong: undecodable {name} should {'fail' if want else 'pass'}")
    # through the entry point: each command line exits before any fetch (get() is replaced by a recorder)
    calls, real_get, real_argv = [], globals()["get"], sys.argv
    globals()["get"] = lambda url: calls.append(url) or (_ for _ in ()).throw(RuntimeError("fetch in selftest"))
    for argv, code in ((["--help"], 0), (["-h"], 0), (["--bogus"], 2), (["--ref"], 2), (["--ref", "--check"], 2),
                       (["--scan", "--typo"], 2), (["--scan", "--check"], 2), (["--selftest", "--ref", "HEAD"], 2),
                       (["no-such-skill"], 2)):
        sys.argv = ["update-skills.py", *argv]
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                main()
            got = None
        except SystemExit as e:
            got = e.code if isinstance(e.code, int) else 2
        if got != code or calls:
            wrong += 1
            print(f"selftest wrong: {argv} should exit {code} with no fetch, got {got}, fetches {len(calls)}")
    if parse(["--ref=abc", "--check", "browser-harness"]) != {"mode": "update", "check": True, "ref": "abc", "names": ["browser-harness"]}:
        wrong += 1
        print("selftest wrong: --ref=abc --check browser-harness parsed wrongly")
    globals()["get"], sys.argv = real_get, real_argv
    if hidden("line one\nline \u2066two".encode()) != [(2, "U+2066")]:
        wrong += 1
        print("selftest wrong: the line number or the code point of a hit is wrong")
    print(f"selftest: {len(cases) + 4 + 9 + 1 + 1} cases, {wrong} wrong")
    return not wrong


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "update-skills", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def commit(repo, ref):
    d = json.loads(get(f"https://api.github.com/repos/{repo}/commits/{ref}"))
    return d["sha"], d["commit"]["committer"]["date"][:10]


def archive(repo, sha):
    """{path inside the repo: member} and a reader that follows a symlink only inside the archive."""
    tar = tarfile.open(fileobj=io.BytesIO(get(f"https://codeload.github.com/{repo}/tar.gz/{sha}")), mode="r:gz")
    members = {}
    for m in tar.getmembers():
        parts = m.name.split("/", 1)
        if len(parts) == 2:
            members[parts[1]] = m

    def read(path, depth=0):
        m = members.get(path)
        if m is None or depth > 5:
            sys.exit(f"{repo}@{sha[:8]}: {path} is missing, or a link chain is too long")
        if m.issym():
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), m.linkname))
            if target.startswith("..") or posixpath.isabs(m.linkname):
                sys.exit(f"{repo}@{sha[:8]}: {path} links outside the archive ({m.linkname}); not copied")
            return read(target, depth + 1)
        if not m.isfile():
            sys.exit(f"{repo}@{sha[:8]}: {path} is not a regular file")
        return tar.extractfile(m).read()

    return members, read


class Entry:
    """One file of a repo's tree, with the two questions the copy asks of an archive member."""
    def __init__(self, mode):
        self.mode = mode

    def isfile(self):
        return self.mode in ("100644", "100755")

    def issym(self):
        return self.mode == "120000"


def tree(repo, sha):
    """The same pair as archive(), read file by file: the tree from the API, each file from raw.githubusercontent.com."""
    d = json.loads(get(f"https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1"))
    if d.get("truncated"):
        sys.exit(f"{repo}@{sha[:8]}: the file list is too long for one request")
    members = {e["path"]: Entry(e["mode"]) for e in d["tree"] if e["type"] == "blob"}

    def read(path, depth=0):
        m = members.get(path)
        if m is None or depth > 5:
            sys.exit(f"{repo}@{sha[:8]}: {path} is missing, or a link chain is too long")
        data = get(f"https://raw.githubusercontent.com/{repo}/{sha}/{urllib.request.quote(path)}")
        if m.issym():
            link = data.decode("utf-8")
            target = posixpath.normpath(posixpath.join(posixpath.dirname(path), link))
            if target.startswith("..") or posixpath.isabs(link):
                sys.exit(f"{repo}@{sha[:8]}: {path} links outside the repo ({link}); not copied")
            return read(target, depth + 1)
        return data

    return members, read


def source_md(v, sha, date):
    return f"""# Where this skill comes from

The files in this folder, except this one, are copied byte for byte from
[{v["repo"]}](https://github.com/{v["repo"]}): {"part of " if v.get("only") else ""}the folder `{v["path"]}/`{" and the file `" + v["licence"] + "`" if v["licence"] else ""},
at commit `{sha}` ({date}). The licence is {v["spdx"]}, copyright {v["holder"]}; `LICENSE` here is
theirs and covers this folder only. Do not edit the copied files: an update replaces them.

{v["note"]}

To update the copy, run `python3 -I scripts/update-skills.py`, read `git diff`, and commit this folder by its path.
`python3 -I scripts/update-skills.py --check` says whether the copy is behind upstream. This file is written by that
script.
"""


def pinned(dest):
    f = dest / "SOURCE.md"
    m = re.search(r"at commit `([0-9a-f]{40})`", f.read_text(encoding="utf-8")) if f.exists() else None
    return m.group(1) if m else None


def usage(message=None):
    """Print the help (exit 0) or a usage error (exit 2). Nothing has been fetched or written when this runs."""
    if message is None:
        print(__doc__)
        sys.exit(0)
    print(f"update-skills: {message}; run with --help for usage", file=sys.stderr)
    sys.exit(2)


def parse(args):
    """The whole command line, checked before any fetch: {"mode", "check", "ref", "names"}."""
    mode, check, ref, names, i = "update", False, None, [], 0
    modes = {"--selftest": "selftest", "--scan": "scan"}
    while i < len(args):
        a = args[i]
        if a in ("--help", "-h"):
            usage()
        elif a in modes:
            if mode != "update":
                usage(f"{a} cannot be combined with --{mode}")
            mode = modes[a]
        elif a == "--check":
            check = True
        elif a == "--ref" or a.startswith("--ref="):
            if a == "--ref":
                i += 1
                if i == len(args) or args[i].startswith("-"):
                    usage("--ref needs a commit or branch")
                ref = args[i]
            else:
                ref = a[len("--ref="):]
                if not ref:
                    usage("--ref needs a commit or branch")
        elif a.startswith("-"):
            usage(f"unknown option {a}")
        else:
            names.append(a)
        i += 1
    if mode != "update" and (check or names or ref is not None):
        usage(f"--{mode} takes no other options")
    unknown = [n for n in names if n not in [v["name"] for v in VENDORED]]
    if unknown:
        usage("no copied skill named " + ", ".join(unknown))
    return {"mode": mode, "check": check, "ref": ref or "HEAD", "names": names}


def main():
    opts = parse(sys.argv[1:])
    if opts["mode"] == "selftest":
        sys.exit(0 if selftest() else 1)
    if opts["mode"] == "scan":
        sys.exit(0 if scan() else 1)
    check, ref, names = opts["check"], opts["ref"], opts["names"]
    behind = 0
    for v in VENDORED:
        if names and v["name"] not in names:
            continue
        dest = ROOT / ".agents" / "skills" / v["name"]
        sha, date = commit(v["repo"], ref)
        have = pinned(dest)
        if check:
            state = "current" if have == sha else f"behind: pinned {have[:8] if have else 'nothing'}, upstream {sha[:8]} ({date})"
            behind += have != sha
            print(f"{v['name']}: {state}")
            continue
        members, read = (tree if v.get("fetch") == "files" else archive)(v["repo"], sha)
        prefix = v["path"].rstrip("/") + "/"
        only = v.get("only")
        keep = lambda rel: not only or any(rel == o or (o.endswith("/") and rel.startswith(o)) for o in only)
        skip = lambda rel: "__pycache__/" in rel or rel.endswith((".pyc", ".DS_Store"))
        want = {p[len(prefix):]: read(p) for p, m in members.items()
                if p.startswith(prefix) and (m.isfile() or m.issym()) and keep(p[len(prefix):]) and not skip(p[len(prefix):])}
        if "SKILL.md" not in want:
            sys.exit(f"{v['repo']}@{sha[:8]}: no SKILL.md under {v['path']}/")
        if v["licence"]:
            want[v["licence"]] = read(v["licence"])
        want["SOURCE.md"] = source_md(v, sha, date).encode("utf-8")
        hits = [f"{rel}:{line} {cp}" for rel, b in sorted(want.items()) for line, cp in hidden(b, rel)]
        if hits:
            sys.exit(f"{v['name']}: {v['repo']}@{sha[:8]} holds characters that can hide text; nothing of it was "
                     "written. Read each line before you copy this commit:\n  " + "\n  ".join(hits))
        old = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()} if dest.exists() else set()
        changed = sorted(r for r, b in want.items() if not (dest / r).exists() or (dest / r).read_bytes() != b)
        for rel in sorted(old - set(want)):
            (dest / rel).unlink()
        for rel, data in want.items():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_bytes(data)
        removed = sorted(old - set(want))
        print(f"{v['name']}: {v['repo']}@{sha[:8]} ({date}), {len(want)} files; "
              + (f"changed: {', '.join(changed)}" if changed else "nothing changed")
              + (f"; removed: {', '.join(removed)}" if removed else ""))
    if check:
        sys.exit(1 if behind else 0)
    print("Read `git diff` before you commit: a skill is instructions that the agent follows.")


if __name__ == "__main__":
    main()
