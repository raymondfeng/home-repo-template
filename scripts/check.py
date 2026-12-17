#!/usr/bin/env python3
"""Every check of this repo, from one command. A failed check is a stop: report it with its output.

    python3 -I scripts/check.py            # all of them; exit 1 if any fails
    python3 -I scripts/check.py --staged   # the fast ones over the staged files (hooks/git/pre-commit runs this)
    python3 -I scripts/check.py --ci       # all that need no sibling checkout and no full git history
    python3 -I scripts/check.py --list     # the names, and what each one holds

Add a check here when you add a script with a --selftest or a hook with a test. The list is the suite."""
import json, pathlib, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = [sys.executable, "-I"]
# (name, command, what it holds, where it runs: "all" | "local" (needs the full history or the sibling repos))
CHECKS = [
    ("lint", PY + ["scripts/lint-repo.py"], "where a doc goes, archive snapshots, reads listed, reports, rule files, skills, hook wiring", "all"),
    ("lint selftest", PY + ["scripts/lint-repo.py", "--selftest"], "each lint rule fires on a planted case", "all"),
    ("guard", PY + ["hooks/test-guard.py"], "the stop rules a hook holds: staging, kill by pattern, force-push, outward gh, Gemini files, generated files", "all"),
    ("deploy guard", PY + ["hooks/test-refuse-bare-deploy.py"], "a bare deploy is refused", "all"),
    ("session start", PY + ["hooks/session-start.py", "--selftest"], "the session-start hook", "all"),
    ("quotes selftest", PY + ["scripts/check-quotes.py", "--selftest"], "the quote normalizer", "all"),
    ("quotes", PY + ["scripts/check-quotes.py", "--all"], "every quote in every read is in its archive", "local"),
    ("quotes fail closed", PY + ["scripts/check-quotes.py", "--all", "--plant"], "a planted quote fails the run (exit 1)", "local"),
    ("credscan", PY + ["scripts/credscan.py", "--controls"], "each credential pattern can fire", "all"),
    ("pointers", PY + ["scripts/check-pointers.py", "--selftest"], "the pointer parser", "all"),
    ("update-skills", PY + ["scripts/update-skills.py", "--selftest"], "the hidden-character scan", "all"),
    ("update-template", PY + ["scripts/update-template.py", "--selftest"], "the template merge", "local"),
    ("shipped assets", PY + ["scripts/test-shipped-assets.py"], "which archive files ship", "all"),
    ("hub", PY + ["scripts/build-hub.py", "--check"], "the generated hub files are current (rebuild after the commit that adds a doc)", "local"),
]
EXPECT_FAIL = {"quotes fail closed"}
NEED_READS = {"quotes", "quotes fail closed"}  # with no read in scripts/quote-reads.json there is no quote to check
STAGED = [
    ("lint (staged)", PY + ["scripts/lint-repo.py", "--staged"], "the lint and the credential scan over what this commit adds or changes", "all"),
]


def run(checks):
    failed, skipped = [], 0
    reads = json.loads((ROOT / "scripts/quote-reads.json").read_text())
    for name, cmd, _, _ in checks:
        if name in NEED_READS and not reads:
            print(f"skip  {name:<19}         scripts/quote-reads.json lists no read")
            skipped += 1
            continue
        t = time.time()
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        ok = (r.returncode != 0) if name in EXPECT_FAIL else (r.returncode == 0)
        last = ((r.stdout + r.stderr).strip().splitlines() or [""])[-1][:110]
        print(f"{'ok  ' if ok else 'FAIL'}  {name:<19} {time.time() - t:5.1f}s  {last}")
        if not ok:
            failed.append(name)
            print("\n".join("      " + l for l in (r.stdout + r.stderr).strip().splitlines()[-40:]))
    return failed, skipped


def main():
    args = sys.argv[1:]
    if args == ["--list"]:
        for name, cmd, what, _ in CHECKS + STAGED:
            print(f"{name:<19} {what}\n{'':<19} {' '.join(['python3', '-I'] + cmd[2:])}")
        sys.exit(0)
    if args not in ([], ["--staged"], ["--ci"]):
        print("usage: python3 -I scripts/check.py [--staged | --ci | --list]", file=sys.stderr)
        sys.exit(2)
    checks = STAGED if args == ["--staged"] else [c for c in CHECKS if args != ["--ci"] or c[3] == "all"]
    failed, skipped = run(checks)
    print(f"{len(checks) - len(failed) - skipped} of {len(checks)} checks pass" + (f", {skipped} skipped" if skipped else "") + (f"; failing: {', '.join(failed)}" if failed else ""))
    if failed and args == ["--staged"]:
        print("The commit is refused. Fix the finding; do not loosen the check. A failed check is a stop: report it with its output.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
