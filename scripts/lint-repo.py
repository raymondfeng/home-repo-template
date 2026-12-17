#!/usr/bin/env python3
"""The repo's structure rules, as a check. A rule that a check can hold is held here, not in prose.

    python3 -I scripts/lint-repo.py             # every tracked file; exit 1 on any finding
    python3 -I scripts/lint-repo.py --staged    # only what the next commit adds or changes (the pre-commit hook)
    python3 -I scripts/lint-repo.py --selftest  # prove each rule fires on a planted case and passes a good one

What it holds:
  docs     a doc sits in the folder that answers its question, and its name ends with the folder's type word and a
           date; nothing sits at the top of docs/; an archive folder is <topic>-<date>/ and has a SNAPSHOT.txt whose
           sha256 lines match the files; a figure under docs/diagrams/ has no script and no web font
  open     a decision doc says what is open for the owner, in one line under its title that the hub reads (OPEN_HELP)
  reads    every read under docs/landscape/ is listed in scripts/quote-reads.json, and every path listed there exists
  reports  reports/ holds pages only (a page's source goes in projects/reports/<topic>/), and each page has a <title>
  rules    CLAUDE.md is the one line that imports AGENTS.md; .claude/skills is the link to .agents/skills; AGENTS.md
           stays under its byte budget; each skill has a SKILL.md whose name is its folder; each hook that
           .claude/settings.json wires is wired in .codex/hooks.json too, and the file exists
  copies   (--staged) a commit that changes a copy from outside (a skill, or a folder under vendor/) also changes its SOURCE.md: copies change only through
           scripts/update-skills.py
  secrets  (--staged) the credential scan runs over every file the commit adds or changes

A finding that the owner accepts is listed in scripts/lint-baseline.json, with its reason: a list of
{"finding": "<the text after LINT:>", "why": "..."}. Add to that file only on the owner's word. The doc rules are also used by hooks/guard.py, which refuses a new doc with a wrong
path at the moment it is written."""
import hashlib, importlib.util, json, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATE = r"\d{4}-\d{2}-\d{2}"
SLUG = r"[a-z0-9][a-z0-9.-]*"
# folder: (the question it answers, the type words a filename may end with)
DOC_FOLDERS = {
    "canon": ("What do we claim?", ("claim",)),
    "landscape": ("What did we read about others?", ("read",)),
    "syncs": ("What was said in a meeting or a review?", ("sync", "feedback", "points")),
    "plans": ("What do we build, and in what order?", ("plan",)),
    "design": ("How does a piece of the product work?", ("design",)),
    "decisions": ("What did we decide, and why?", ("decision",)),
}
OTHER_FOLDERS = {"registers", "deck", "video", "assets", "diagrams"}
GENERATED = ("index.html", "docs.html", "changelog.html", "404.html", "search-index.json",
             "docs/diagrams/home-repo-light.svg", "docs/diagrams/home-repo-dark.svg")
AGENTS_BUDGET = 12000  # bytes. AGENTS.md is in every session's context; a rule a check can hold belongs in the check. Lower it as you prune.
FOLDER_TABLE = "\n".join(f"  docs/{k}/  {q}  <topic>-{'|'.join(w)}-<YYYY-MM-DD>.md" for k, (q, w) in DOC_FOLDERS.items())


def doc_path_problem(rel):
    """Why `rel` (a path under the repo, with forward slashes) is a wrong place or name for a file under docs/, or None."""
    parts = rel.split("/")
    if parts[0] != "docs" or rel == "docs/README.md":
        return None
    if len(parts) == 2:
        return f"nothing sits at the top of docs/. A doc goes in the folder that answers its question:\n{FOLDER_TABLE}"
    folder, name = parts[1], parts[-1]
    if folder not in DOC_FOLDERS and folder not in OTHER_FOLDERS:
        return f"docs/{folder}/ is not one of the doc folders:\n{FOLDER_TABLE}"
    if name in (".gitkeep", ".DS_Store"):
        return None
    if folder in DOC_FOLDERS:
        words = DOC_FOLDERS[folder][1]
        if len(parts) != 3:
            return f"docs/{folder}/ holds docs only, with no folder inside it. The raw capture behind a doc goes in docs/assets/<topic>-<date>/"
        if not re.fullmatch(rf"{SLUG}-(?:{'|'.join(words)})-{DATE}\.md", name):
            return (f"a doc in docs/{folder}/ is named <topic>-{'|'.join(words)}-<YYYY-MM-DD>.md, in lower case with "
                    f"hyphens; got {name}")
    elif folder == "registers":
        if len(parts) != 3 or not re.fullmatch(rf"{SLUG}-register\.md", name):
            return f"a register is docs/registers/<topic>-register.md, with no date: it is append-only; got {name}"
    elif folder == "assets":
        if len(parts) < 4:
            return "an archive file goes in a folder, docs/assets/<topic>-<YYYY-MM-DD>/"
        if not re.fullmatch(rf"{SLUG}-{DATE}", parts[2]):
            return f"an archive folder is docs/assets/<topic>-<YYYY-MM-DD>/, in lower case with hyphens; got {parts[2]}"
    elif folder == "diagrams":
        if not name.endswith(".svg"):
            return "docs/diagrams/ holds static SVG figures only"
    return None


def svg_problem(text):
    if re.search(r"<script\b", text, re.I):
        return "a figure under docs/diagrams/ has no script"
    if re.search(r"@font-face|@import|<link\b|url\(\s*['\"]?https?:", text, re.I):
        return "a figure under docs/diagrams/ loads no web font and no outside file"
    return None


OPEN_HELP = ("""a decision doc has one line under its title, before the first `## `, that says what is open for the owner:
  **Open for the owner:** none
  **Open for the owner:** to rule: DM3, merge order of the two drafts
  **Open for the owner:** to rule: DM3; defaults: DM1-DM2, DM4-DM10
`to rule` is a question that waits on the owner's answer. `defaults` are choices an agent made that stand unless the
owner reverses them. When the owner rules, take the item off the line in the same commit that records the ruling.""")


def open_for_owner(text):
    """({"rule": [...], "defaults": [...]}, None) from a decision doc's line, or (None, what is wrong with it)."""
    lines = re.findall(r"(?m)^\*\*Open for the owner:\*\*[ \t]*(.*?)[ \t]*$", re.split(r"(?m)^## ", text, maxsplit=1)[0])
    if len(lines) != 1:
        return None, "has no `**Open for the owner:**` line" if not lines else "has more than one `**Open for the owner:**` line"
    out = {"rule": [], "defaults": []}
    if lines[0] == "none":
        return out, None
    for part in lines[0].split(";"):
        m = re.fullmatch(r"\s*(to rule|defaults):\s*(\S.*?)\s*", part)
        key = m and {"to rule": "rule", "defaults": "defaults"}[m.group(1)]
        items = [i.strip() for i in m.group(2).split(",")] if m else []
        if not m or out[key] or not all(items):
            return None, f"has an `**Open for the owner:**` line that does not parse at {part.strip()!r}"
        out[key] = items
    return out, None


def snapshot_problems(folder, tracked):
    """`folder` is docs/assets/<name>. A sha256 line is `<64 hex>  <path>`; a path that is not in git is skipped."""
    snap = ROOT / folder / "SNAPSHOT.txt"
    if not snap.is_file():
        return [f"{folder}/ has no SNAPSHOT.txt (the URL, the date, the method and the sha256 of each file)"]
    out = []
    for m in re.finditer(r"^([0-9a-f]{64})\s+\*?(\S.*?)\s*$", snap.read_text(encoding="utf-8", errors="replace"), re.M):
        rel = f"{folder}/{m.group(2)}"
        if rel in tracked and (ROOT / rel).is_file():
            if hashlib.sha256((ROOT / rel).read_bytes()).hexdigest() != m.group(1):
                out.append(f"{rel} does not have the sha256 that SNAPSHOT.txt records: a capture stays byte-identical")
    return out


def skill_problems(tracked):
    out = []
    for d in sorted({f.split("/")[2] for f in tracked if f.startswith(".agents/skills/") and f.count("/") >= 3}):
        f = ROOT / ".agents/skills" / d / "SKILL.md"
        if not f.is_file():
            out.append(f".agents/skills/{d}/ has no SKILL.md")
            continue
        head = f.read_text(encoding="utf-8", errors="replace").split("---")
        front = head[1] if len(head) > 2 else ""
        name = re.search(r"^name:\s*['\"]?([^'\"\n]+)", front, re.M)
        if not name or name.group(1).strip() != d:
            out.append(f".agents/skills/{d}/SKILL.md: its `name:` is not {d}")
        if not re.search(r"^description:\s*\S", front, re.M):
            out.append(f".agents/skills/{d}/SKILL.md has no description")
    return out


def hook_files(path):
    try:
        data = json.loads((ROOT / path).read_text())
    except (OSError, ValueError):
        return None
    return {m for ev in data.get("hooks", {}).values() for grp in ev for h in grp.get("hooks", [])
            for m in re.findall(r"(hooks/[\w.-]+\.py)", h.get("command", ""))}


def rules_problems():
    out = []
    c = ROOT / "CLAUDE.md"
    if not c.is_file() or c.read_text().strip() != "@AGENTS.md":
        out.append("CLAUDE.md is one line, `@AGENTS.md`: the rules live in AGENTS.md only")
    link = ROOT / ".claude/skills"
    if not link.is_symlink() or link.readlink().as_posix() != "../.agents/skills":
        out.append(".claude/skills is a symbolic link to ../.agents/skills")
    a = ROOT / "AGENTS.md"
    if a.is_file() and len(a.read_bytes()) > AGENTS_BUDGET:
        out.append(f"AGENTS.md is {len(a.read_bytes())} bytes, over its budget of {AGENTS_BUDGET}. Every session reads all "
                   "of it. Turn a rule into a check (this file, hooks/guard.py) or move detail into a skill, before you "
                   "raise the budget")
    claude, codex = hook_files(".claude/settings.json"), hook_files(".codex/hooks.json")
    if claude is None or codex is None:
        out.append(".claude/settings.json or .codex/hooks.json does not parse")
    else:
        for f in sorted(claude ^ codex):
            out.append(f"{f} is wired for only one of Claude Code (.claude/settings.json) and Codex (.codex/hooks.json)")
        out += [f"{f} is wired as a hook and does not exist" for f in sorted(claude | codex) if not (ROOT / f).is_file()]
    return out


def reads_problems(tracked):
    out = []
    try:
        reads = json.loads((ROOT / "scripts/quote-reads.json").read_text())
    except (OSError, ValueError) as e:
        return [f"scripts/quote-reads.json does not parse: {e}"]
    args = " ".join(r.get("args", "") for r in reads).split()
    named = set(args)
    for f in sorted(tracked):
        if re.fullmatch(rf"docs/landscape/{SLUG}-read-{DATE}\.md", f) and f not in named:
            out.append(f"{f} is not listed in scripts/quote-reads.json, so the quote check does not run over it. Add an entry "
                       "with the arguments that pass: python3 -I scripts/check-quotes.py --doc <read> --archive <folder>")
    for flag, value in zip(args, args[1:]):
        if flag in ("--doc", "--archive", "--source", "--svg") and not (ROOT / value).exists():
            out.append(f"scripts/quote-reads.json names {value}, which does not exist")
    return out


def report_problems(files):
    out = []
    for f in sorted(files):
        if not f.startswith("reports/") or f == "reports/.gitkeep":
            continue
        if not f.endswith(".html"):
            out.append(f"{f}: reports/ ships, and holds pages only. A page's source goes in projects/reports/<topic>/")
            continue
        p = ROOT / f
        if p.is_file() and not re.search(r"<title>\s*\S[^<]*</title>", p.read_text(encoding="utf-8", errors="replace"), re.I):
            out.append(f"{f} has no <title>: the hub lists a page by its title, so give it one that says what it answers")
    return out


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout


def lint(files, tracked, staged=False):
    """`files` are the paths to judge; `tracked` is every path that is, or is about to be, in git."""
    out = []
    for f in sorted(files):
        p = doc_path_problem(f)
        if p:
            out.append(f"{f}: {p}")
        if f.startswith("docs/diagrams/") and f.endswith(".svg") and (ROOT / f).is_file():
            p = svg_problem((ROOT / f).read_text(encoding="utf-8", errors="replace"))
            if p:
                out.append(f"{f}: {p}")
        if f.startswith("docs/decisions/") and f.endswith(".md") and (ROOT / f).is_file():
            p = open_for_owner((ROOT / f).read_text(encoding="utf-8", errors="replace"))[1]
            if p:
                out.append(f"{f} {p}: {OPEN_HELP}")
    folders = {"/".join(f.split("/")[:3]) for f in files if f.startswith("docs/assets/") and f.count("/") >= 3}
    for d in sorted(folders):
        out += snapshot_problems(d, tracked)
    out += reads_problems(tracked) + report_problems(files) + rules_problems() + skill_problems(tracked)
    if staged:
        copied = {f[:-len("/SOURCE.md")] for f in tracked if re.fullmatch(r"(?:\.agents/skills|vendor)/[^/]+/SOURCE\.md", f)}
        for d in sorted(c for c in copied if any(f.startswith(c + "/") for f in files)):
            if f"{d}/SOURCE.md" not in files:
                out.append(f"{d}/ is a copy from outside and is not edited here. Update it with "
                           f"python3 -I scripts/update-skills.py {d.split('/')[-1]}, which rewrites its SOURCE.md")
    return out


def baseline():
    try:
        return {e["finding"] for e in json.loads((ROOT / "scripts/lint-baseline.json").read_text())}
    except OSError:
        return set()


def credscan(files):
    """The credential scan over the files a commit adds or changes. The scanner's own samples are not scanned."""
    files = [f for f in files if f not in ("scripts/credscan.py",) and (ROOT / f).is_file()]
    if not files:
        return []
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as t:
        t.write("\n".join(files) + "\n")
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/credscan.py"), str(ROOT), t.name], capture_output=True, text=True)
    pathlib.Path(t.name).unlink()
    if r.returncode == 0:
        return []
    return ["CREDENTIAL HIT in a file this commit adds or changes. A hit is a stop: name it to the owner and propose "
            "leaving the file out. An allowance is the owner's ruling.\n" + (r.stdout + r.stderr).strip()]


def selftest():
    cases = [
        ("docs/notes.md", True), ("docs/README.md", False), ("docs/misc/x-read-2026-01-31.md", True),
        ("docs/landscape/acme-read-2026-01-31.md", False), ("docs/landscape/acme-2026-01-31.md", True),
        ("docs/landscape/acme-design-2026-01-31.md", True), ("docs/landscape/Acme-read-2026-01-31.md", True),
        ("docs/landscape/acme-read-2026-1-31.md", True), ("docs/landscape/sub/acme-read-2026-01-31.md", True),
        ("docs/decisions/pass-bar-decision-2026-11-24.md", False), ("docs/plans/v1.2-plan-2026-11-24.md", False),
        ("docs/syncs/acme-sync-graphs-2026-11-24.md", True), ("docs/syncs/acme-graphs-sync-2026-11-24.md", False),
        ("docs/syncs/team-feedback-2026-12-01.md", False), ("docs/registers/deferred-register.md", False),
        ("docs/registers/deferred-register-2026-01-01.md", True), ("docs/assets/acme-2026-01-31/page.html", False),
        ("docs/assets/acme/page.html", True), ("docs/assets/page.html", True), ("docs/diagrams/a.svg", False),
        ("docs/diagrams/a.png", True), ("docs/deck/x.pptx", False), ("docs/landscape/.gitkeep", False),
        ("reports/x.html", False), ("AGENTS.md", False),
    ]
    wrong = [f"{rel}: wanted {'a finding' if want else 'no finding'}" for rel, want in cases if bool(doc_path_problem(rel)) != want]
    svg = [("<svg><script>x</script></svg>", True), ("<svg><style>@font-face{}</style></svg>", True),
           ("<svg><image href='a.png'/><text font-family='Arial'>x</text></svg>", False),
           ("<svg><style>@import url(https://fonts.googleapis.com/css)</style></svg>", True)]
    wrong += [f"svg {t[:30]}: wanted {'a finding' if want else 'no finding'}" for t, want in svg if bool(svg_problem(t)) != want]
    line = "# T\n\n**Open for the owner:** "
    opens = [(line + "none\n", ([], [])), (line + "to rule: DM3, merge order\n\nText.", (["DM3", "merge order"], [])),
             (line + "to rule: A1; defaults: A2-A4, A6\n", (["A1"], ["A2-A4", "A6"])), (line + "defaults: A1\n", ([], ["A1"])),
             ("# T\n\nText.\n", None), (line + "\n", None), (line + "A1, A2\n", None), (line + "None\n", None),
             (line + "to rule: A1,\n", None), (line + "to rule: A1; to rule: A2\n", None),
             (line + "none\n\n**Open for the owner:** none\n", None), ("# T\n\n## S\n\n**Open for the owner:** none\n", None)]
    for t, want in opens:
        got = open_for_owner(t)[0]
        if (got and (got["rule"], got["defaults"])) != want:
            wrong.append(f"open line {t[5:60]!r}: wanted {want}, got {got}")
    rep = report_problems(["reports/x.archify.md", "reports/x/diagram.json", "reports/.gitkeep"])
    if len(rep) != 2:
        wrong.append(f"reports: wanted 2 findings for two source files, got {len(rep)}")
    print(f"selftest: {len(cases) + len(svg) + len(opens) + 1} cases, {len(wrong)} wrong")
    for w in wrong:
        print("  wrong:", w)
    return not wrong


def main():
    args = sys.argv[1:]
    if args == ["--selftest"]:
        sys.exit(0 if selftest() else 1)
    if args not in ([], ["--staged"]):
        print("usage: python3 -I scripts/lint-repo.py [--staged | --selftest]", file=sys.stderr)
        sys.exit(2)
    tracked = set(git("ls-files", "-z").split("\0")) - {""}
    if args:
        files = set(git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0")) - {""}
        found = lint(files, tracked | files, staged=True) + credscan(sorted(files))
    else:
        found = lint(tracked, tracked)
    known, found = baseline(), list(dict.fromkeys(found))
    new = [f for f in found if f not in known]
    for f in new:
        print("LINT:", f)
    print(f"lint-repo: {len(new)} finding(s)" + (f", {len(found) - len(new)} in the baseline" if len(found) != len(new) else "")
          + (" in the staged files" if args else ""))
    sys.exit(1 if new else 0)


if __name__ == "__main__":
    main()
