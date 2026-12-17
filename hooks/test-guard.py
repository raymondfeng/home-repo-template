#!/usr/bin/env python3
"""Cases for guard.py: python3 -I hooks/test-guard.py (exit 1 on any wrong verdict).

Each case is (verdict, tool input, cwd). The verdict is "deny", "ask" or None. Command words that this repo's own
hooks would act on are built by concatenation, so that the hooks do not refuse the command that edits or runs this
file. The other repos of the cases are made up and need not exist: the sample rules below name them, so the cases run
the same in every copy of this repo, whatever its AGENTS.md says."""
import importlib.util, pathlib, sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
spec = importlib.util.spec_from_file_location("guard", HERE / "guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
SAMPLE = """- `product` (the product; private): `../product`. Clone from `git@github.com:acme/product.git` if missing.
- `plugin` (the plugin; public): `../plugin`. Clone from `git@github.com:acme/plugin.git` if missing.
- `sandbox` (a test app; private): `../sandbox`.

Repos that reach production: `product`, `service`, `acme.github.io`.
"""
guard.rules = lambda: SAMPLE
guard.in_progress = lambda: False   # the cases do not depend on a merge that another session is in the middle of

R, W, O = str(ROOT), str(ROOT / ".worktrees" / "x"), str(ROOT.parent / "product")
G, K, GH, GEM = "g" + "it", "k" + "ill", "g" + "h", "gemini" + "-api"
BASH = [
    # staging everything, in the shared checkout only
    ("deny", f"{G} add -A", R), ("deny", f"{G} add --all", R), ("deny", f"{G} add .", R),
    ("deny", f"{G} add -A && {G} commit -m x", R), ("deny", f"{G} commit -am 'x'", R), ("deny", f"{G} commit -a -m x", R),
    ("deny", f"{G} commit --all -m x", R), ("deny", f"cd {R} && {G} add -A", O), ("deny", f"{G} -C {R} add -A", O),
    ("deny", f"{G} add docs/x.md && {G} add .", R), ("deny", f"cd docs && {G} add .", R),
    (None, f"{G} add docs/x.md scripts/y.py", R), (None, f"{G} add -A", W), (None, f"{G} add -A", O),
    (None, f"cd ../product && {G} add -A", R), (None, f"{G} -C ../product add -A", R),
    (None, f"{G} commit -m 'never {G} add -A here' -- docs/a.md", R), (None, f"{G} commit --amend --only -m x", R),
    # a commit that names no paths takes the whole shared index
    ("deny", f"{G} commit -m x", R), ("deny", f"{G} commit --amend -m x", R), ("deny", f"{G} add docs/a.md && {G} commit -m 'a -- b'", R),
    ("deny", f"{G} commit -q -m \"two\nlines -- here\"", R), ("deny", f"cd {R} && {G} commit -m x", O),
    (None, f"{G} commit -m x", W), (None, f"{G} commit -m x", O), (None, f"{G} -C ../product commit -m x", R),
    (None, f"{G} commit -q -m \"two\nlines\" -- docs/a.md scripts/b.py", R), (None, f"{G} commit -m x --only docs/a.md", R),
    (None, f"{G} commit --dry-run", R), (None, f"{G} log --grep 'commit' -3", R), (None, f"{G} commit -F - -- docs/a.md <<'EOF'\nmsg\nEOF", R),
    (None, f"{G} add ./docs/x.md", R), (None, f"{G} add .gitignore", R), (None, f"{G} add -p docs/x.md", R),
    (None, f"grep -rn '{G} add -A' .agents", R), (None, f"{G} commit -m x -- docs/a.md", R),
    (None, f"{G} commit --author 'A <a@x>' -m x -- docs/a.md", R), (None, f'{G} commit -m "explain the -a flag" -- docs/a.md', R),
    (None, f'{G} commit -m "it\'s . and -A" -- docs/a.md', R), ("deny", f'{G} commit -m "x" -a', R),
    # stopping a process by pattern
    ("deny", f"p{K} -f http.server", R), ("deny", f"{K}all node", R), ("deny", f"{K} $(pgrep -f http.server)", R),
    ("deny", f"{K} -9 `lsof -ti :8080`", R), ("deny", f"lsof -ti :8080 | xargs {K}", R), ("deny", f"sleep 1; p{K} node", R),
    (None, f"{K} 12345", R), (None, f"{K} $(cat run/server.pid)", R), (None, f"{K} \"$PID\"", R),
    (None, f"echo 'never p{K} a server'", R), (None, "pgrep -f http.server", R),
    # a force-push and a history rewrite
    ("ask", f"{G} push --force", R), ("ask", f"{G} push -f origin main", R), ("ask", f"{G} push --force-with-lease origin x", O),
    ("ask", f"{G} push origin +main", O), ("ask", f"{G} filter-branch --tree-filter x", O), ("ask", f"cd x && {G} push -uf origin b", O),
    (None, f"{G} push", R), (None, f"{G} push -u origin feature", O), (None, f"{G} push origin main", R),
    (None, f"{G} commit -m 'no force-push: {G} push --force is the owner call' -- docs/a.md", R), (None, f"{G} push --follow-tags", R),
    # what other people are asked to read
    ("ask", f"{GH} issue create --title x --body y", O), ("ask", f"{GH} issue comment 12 --body y", O),
    ("ask", f"{GH} pr create --title x --body y", O), ("ask", f"{GH} pr ready 3105", O), ("ask", f"{GH} pr comment 3105 --body x", O),
    ("ask", f"{GH} pr review 3105 --approve", O), (None, f"{GH} label create map", R), (None, f"{GH} label create my-feature -R acme/product", R),
    ("ask", f"{GH} label delete my-feature", O), ("ask", f"{GH} label edit my-feature --name x", O), ("ask", f"cd ../product && {GH} issue close 9", R),
    ("ask", f"{GH} release create v1", O), ("ask", f"FOO=1 {GH} issue create --title x", O),
    (None, f"{GH} pr create --draft --title x --body y", O), ("ask", f'{GH} pr create --title x --body "not a --draft yet"', O),
    (None, f'{G} push origin main -o "ci.skip -f"', R), (None, f"{GH} pr create -d --fill", O), (None, f"{GH} pr view 3105 --json state", O),
    (None, f"{GH} issue list --state open", O), (None, f"{GH} pr edit 3105 --body-file b.md", O), (None, f"{GH} pr checks 3105", O),
    (None, f"OWNER_OK=1 {GH} issue create --title x --body y", O), (None, f"OWNER_OK=1 {GH} pr ready 3105", O),
    (None, f"cd ../product && OWNER_OK=1 {GH} pr comment 1 --body x", R), (None, f"{GH} api repos/x/y/pulls/1", O),
    (None, f"echo '{GH} issue create' >> notes.md", R), (None, f"{GH} pr diff 3105", O),
    # a report on a pull request's Artifacts tab: free in a private repo, never deleted without the owner
    (None, f"{GH} pr-artifact publish 3581 report.md", O), (None, f"{GH} pr-artifact publish https://github.com/acme/product/pull/3581 --name x --body-file r.md", R),
    (None, f"{GH} pr-artifact list 3581", O), (None, f"{GH} pr-artifact view 3581 1", O), ("ask", f"{GH} pr-artifact delete 3581 1 --yes", O),
    (None, f"OWNER_OK=1 {GH} pr-artifact delete 3581 1 --yes", O), (None, f"echo '{GH} pr-artifact delete 1 1' >> notes.md", R),
    # a merge in a repo that reaches production waits for a human's approval
    ("ask", f"{GH} pr merge 3105 --squash", O), ("ask", f"{GH} pr merge 3105 --squash --admin", O + "/.worktrees/x"),
    ("ask", f"{GH} pr merge 7 -R acme/service", R), ("ask", f"{GH} pr merge https://github.com/acme/product/pull/9", R),
    ("ask", f"cd ../product && {GH} pr merge 9 --squash", R), ("ask", f"{GH} pr merge 2 --repo ACME/ACME.github.io", R),
    (None, f"OWNER_OK=1 {GH} pr merge 3105 --squash", O), (None, f"{GH} pr merge 15 --squash", str(ROOT.parent / "sandbox")),
    (None, f"{GH} pr merge 15 -R acme/sandbox", R), (None, f"{GH} pr merge 40", R), (None, f"{GH} pr view 3105", O),
    # a file sent outside the company
    ("ask", f"{GEM} analyze AGENTS.md --prompt summarize", R), ("ask", f"{GEM} files upload scripts/check.py", R),
    ("ask", f"{GEM} generate --file=AGENTS.md 'x'", R), ("ask", f"{GEM} analyze @AGENTS.md", R),
    (None, f"{GEM} analyze AGENTS.md --dry-run", R), (None, f"{GEM} generate 'write a haiku'", R), (None, f"{GEM} models list", R),
    (None, f"{GEM} analyze --help", R), (None, f"{GEM} analyze https://example.com/a.pdf --prompt x", R),
    (None, f"{GEM} analyze /etc/hosts --prompt x", R),
]
WRITE = [
    ("deny", "Edit", "index.html"), ("deny", "Write", "docs.html"), ("deny", "Edit", "search-index.json"),
    ("deny", "Write", str(ROOT / "docs/diagrams/home-repo-dark.svg")), ("deny", "Edit", "changelog.html"),
    ("deny", "Write", "docs/notes.md"), ("deny", "Write", "docs/landscape/acme-2026-01-31.md"),
    ("deny", "Write", "docs/misc/acme-read-2026-01-31.md"), ("deny", "Write", "docs/assets/acme/page.html"),
    (None, "Write", "docs/landscape/acme-read-2026-01-31.md"), (None, "Write", "docs/assets/acme-2026-01-31/SNAPSHOT.txt"),
    (None, "Edit", "docs/README.md"), (None, "Write", "reports/acme.html"), (None, "Edit", "AGENTS.md"),
    (None, "Write", "/tmp/index.html"), (None, "Edit", "hub.js"), (None, "Write", "projects/reports/acme/acme.archify.md"),
    (None, "Write", "site/manifest.json"),
]
COPIED = sorted(p.parent.name for p in (ROOT / ".agents/skills").glob("*/SOURCE.md"))
OWN = sorted(p.parent.name for p in (ROOT / ".agents/skills").glob("*/SKILL.md") if p.parent.name not in COPIED)
if COPIED:
    WRITE += [("deny", "Edit", f".agents/skills/{COPIED[0]}/SKILL.md"), ("deny", "Write", f".agents/skills/{COPIED[0]}/new.md")]
for v in sorted(p.parent.name for p in (ROOT / "vendor").glob("*/SOURCE.md")):
    WRITE += [("deny", "Edit", f"vendor/{v}/SOURCE.md"), ("deny", "Write", f"vendor/{v}/scripts/new.py"), (None, "Write", "vendor/new-folder/x.py")]
if OWN:
    WRITE += [(None, "Edit", f".agents/skills/{OWN[0]}/SKILL.md")]

bad = 0
for want, cmd, cwd in BASH:
    got = guard.judge_bash(cmd, cwd)[0]
    if got != want:
        bad += 1
        print(f"WRONG: {got}, want {want}: {cmd}  (in {cwd})")
for want, tool, path in WRITE:
    got = guard.judge_write(tool, path, R)[0]
    if got != want:
        bad += 1
        print(f"WRONG: {got}, want {want}: {tool} {path}")
P = ROOT.parent / "plugin"
for name, got, want in (("public repos", guard.public_repos(), [P.resolve()]), ("production repos", guard.prod_repos(), ["product", "service", "acme.github.io"]),
                        ("no public repo", guard.public_repos("# Rules\n"), []), ("no production repo", guard.prod_repos("# Rules\n"), [])):
    if got != want:
        bad += 1
        print(f"WRONG: {name}: {got}, want {want}")
PUBLIC = [("ask", f"{G} push", str(P)), ("ask", f"{G} push -u origin fix/x", str(P)), ("ask", f"cd {P} && {G} push", R),
          ("ask", f"{GH} pr create --draft --title x", str(P)), ("ask", f"{GH} pr merge 4", str(P)), ("ask", f"{GH} label create x", str(P)),
          ("ask", f"OWNER_OK=1 {GH} issue create --title x", str(P)), ("ask", f"{GH} pr create --draft -R acme/{P.name}", O),
          ("ask", f"{GH} pr-artifact publish 4 report.md", str(P)), ("ask", f"OWNER_OK=1 {GH} pr-artifact publish 4 report.md", str(P)),
          ("ask", f"{GH} pr-artifact publish 4 -R acme/{P.name} report.md", O),
          ("ask", f"{GH} pr-artifact publish https://github.com/acme/{P.name}/pull/4 report.md", O),
          (None, f"{GH} pr-artifact publish https://github.com/acme/product/pull/4 report.md", str(P)),
          (None, f"{GH} pr-artifact list 4", str(P)), (None, f"{G} status", str(P)), (None, f"{G} commit -m x -- README.md", str(P)), (None, f"{GH} pr view 4", str(P))]
for want, cmd, cwd in PUBLIC:
    got = guard.judge_bash(cmd, cwd)[0]
    if got != want:
        bad += 1
        print(f"WRONG: {got}, want {want}: {cmd}  (in {cwd})")

# The hook's own output: exit 2 with a reason for a refusal; for "ask", JSON under Claude Code and exit 2 elsewhere.
import json, os, subprocess
def run(payload, claude):
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    if claude:
        env["CLAUDE_PROJECT_DIR"] = R
    return subprocess.run([sys.executable, "-I", str(HERE / "guard.py")], input=json.dumps(payload), text=True, capture_output=True, env=env)
SHAPES = 0
def expect(name, ok):
    global bad, SHAPES
    SHAPES += 1
    if not ok:
        bad += 1
        print(f"WRONG: {name}")
r = run({"tool_name": "Bash", "tool_input": {"command": f"{G} add -A"}, "cwd": R}, True)
expect("a refusal exits 2 with a reason", r.returncode == 2 and "explicit path" in r.stderr)
r = run({"tool_name": "Bash", "tool_input": {"command": f"{GH} issue create --title x"}, "cwd": O}, True)
out = json.loads(r.stdout) if r.stdout.strip() else {}
expect("under Claude Code an ask is JSON, exit 0", r.returncode == 0 and out.get("hookSpecificOutput", {}).get("permissionDecision") == "ask")
r = run({"tool_name": "Bash", "tool_input": {"command": f"{GH} issue create --title x"}, "cwd": O}, False)
expect("elsewhere an ask is a refusal", r.returncode == 2 and "ask the owner" in r.stderr)
r = run({"tool_name": "Write", "tool_input": {"file_path": "index.html", "content": "x"}, "cwd": R}, True)
expect("a write to a generated file is refused", r.returncode == 2 and "build-hub.py" in r.stderr)
for payload in ({"tool_input": {"command": ["ls", "-la"]}}, {"tool_input": {"command": None}}, {"tool_input": "x"}, {},
                {"tool_name": "Read", "tool_input": {"file_path": "index.html"}, "cwd": R} if False else {"tool_input": {}}):
    expect(f"passes: {payload}", run(payload, True).returncode == 0)
r = subprocess.run([sys.executable, "-I", str(HERE / "guard.py")], input="not json", text=True, capture_output=True)
expect("input that is not JSON passes", r.returncode == 0)

print(f"{len(BASH) + len(PUBLIC)} commands, {len(WRITE)} writes, {SHAPES} output shapes checked, {bad} wrong")
sys.exit(1 if bad else 0)
