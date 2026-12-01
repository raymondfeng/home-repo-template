# Taking template changes into a copy: design (2026-12-01)

**Status.** A reviewed design, reopened by the owner on 2026-12-01 after the pilot. Nothing in it is built. It takes
borrows DR1 and DR7 from the [devroot read](../landscape/devroot-read-2026-12-01.md). A review on 2026-12-01 (CEO,
design, developer experience and engineering, each with two independent reviewers) chose an engine that replaces a
file only when the owner never changed it. The pilot on a real copy, recorded below, showed that engine would stop at 9
of the 14 files a real update changed. This version replaces it with a per-file three-way merge that stops on any
conflict. The rejected mechanisms are listed under "Superseded".

**The problem.** The owner makes a Home Repo from this template, and `setup-repo` makes it the owner's own. After that,
the template keeps changing: a new rule, a fixed script, a new check. A copy has no way to take those changes.
`update-skills.py` refreshes the copied skills only. Today an owner who wants a template fix copies it by hand, and
the pilot found that this has already happened twice in two weeks for one copy.

## Decisions

- **Merge each file, and stop on any conflict** (reopened 2026-12-01; it replaces the gate's "Separate, don't mark").
  Each template-owned file is merged from its own base to the template's newest version, onto the copy's version. A
  clean merge is staged for the owner to read. A conflict stops the run and names the file. The updater never picks a
  side.
- **Move an owner value out only when it conflicts in practice.** Moving every owner value into owner files is no
  longer a precondition: a three-way merge keeps an owner's edit that the template did not touch. A value moves out
  when it causes conflicts on real updates. The first one is `scripts/quote-reads.json`, a list of the owner's reads.
- **No markers.** Template regions inside shared files stay dropped, as the gate decided.
- **Build on evidence.** The pilot met the stop rule (two transfers in two weeks). Building the updater is the next
  step, on the owner's word.

## Which files an update touches

A file is template-owned when the template has it, except:

- `docs/`, `reports/` and `projects/`: the owner's corpus. The template's own docs never reach a copy.
- The generated files (`index.html`, `docs.html`, `changelog.html`, `404.html`, `search-index.json`, `docs/diagrams/`):
  the updater regenerates them after the merge.
- Files that hold only the owner's values (the table below), and every `skip` path in `.template-version`.

| Owner value | Where it lives | Status |
|---|---|---|
| The reads that `check-quotes.py --all` checks | `scripts/quote-reads.json` | Move to `site/quote-reads.json`: it conflicted in the pilot |
| What this repo is; the fixed vocabulary | `CONTEXT.md` and the placeholders in `AGENTS.md` | Stays; the merge keeps it |
| Pointers to other repos | `AGENTS.md` "Other Repos", or `repos/*.md` past 20 repos | Stays |
| The current deploy | `DEPLOY-LEDGER.md` and one line in `AGENTS.md` | Stays |
| Copied skills the owner added or removed | `VENDORED` in `scripts/update-skills.py` | Stays; it merged cleanly in the pilot |
| Deploy settings | the top of `scripts/deploy.sh` | Stays; read the merged file, see "Reading a merge" |

## The version file

`.template-version` sits at the root:

```
repo https://github.com/raymondfeng/home-repo-template.git
commit <40-character sha>
base README.md <40-character sha>
skip projects/
skip .agents/skills/ppt-master/
```

Only the updater writes the `repo`, `commit` and `base` lines. `commit` is the template commit of the last update.
A `base` line records a file whose base is not `commit`: a file the owner kept back with a conflict left for later, or
a file merged by hand before the updater. The owner may add or remove `skip` lines. A `skip` value is an exact path
from the root; a trailing `/` makes it a folder; no globs. A `skip` line is how an owner takes over a template file on
purpose. `--from <sha>` re-takes everything from a chosen commit.

**A copy made before the updater** has no version file, so the first run finds each file's base itself. The copy's
commit is the template commit whose tree equals the copy's first commit (check 1 showed this holds for "Use this
template"), or `git merge-base` for a clone or a fork. Then, for each file, the base is the newest template version of
that file whose exact content appears anywhere in the copy's history of the file. A hand port that copied a file
exactly is found this way; one that edited it while copying is not, and the file falls back to the copy's commit. On
the pilot copy this gave 11 of 14 files with no conflict. The first run writes a `base` line for each file whose base
differs from `commit`.

## The engine

`scripts/update-template.py`, standard-library Python and git, like the other checks.

1. Fetch the template's default branch (`git ls-remote --symref`), in full when there is no `commit` line, with
   `--filter=blob:none` otherwise. Pin the two commits as `refs/template-update/base` and `refs/template-update/newest`.
2. List the template-owned files that changed between each file's base and newest.
3. For each file:
   - the copy's file equals newest: nothing to do;
   - the copy's file equals its base: take newest;
   - otherwise: `git merge-file` from base to newest onto the copy's file. A clean merge is listed as merged. A
     conflict is a blocker.
   - A file the template deleted that the owner changed, and a new template file where the copy has something else in
     the way, are blockers too. A new file in the way with the same content is nothing to do.
4. Write the result to a staging worktree under `git rev-parse --git-path template-update/worktree`, never to the
   checkout. A blocker leaves its conflict markers there and the run ends `blocked`. The owner resolves in the staging
   worktree and runs `--continue`, or keeps the copy's file with a `skip` line, or runs `--abort`. No script from the
   template runs before the owner approves: not the updater, not a generator, not a hook.
5. On approval, run the template's generators in the staging worktree, bring exactly the approved paths and the
   generated files into the checkout's index, refuse if any other path is staged, and write `commit` and `base` lines
   last. The owner commits.

The updater never commits. A lock file allows one run per checkout. Each step is journaled before it changes anything,
so `--abort` can always put the checkout back.

**Reading a merge.** A clean merge is not a correct one. In the pilot, `scripts/deploy.sh` and the deploy rules merged
with no conflict onto a copy that deploys to Cloud Run while the template deploys to Cloudflare. The summary lists
three groups: taken (the owner never changed the file), merged (read the diff of each), and blocked. For each merged
file it prints the template's change and the owner's change side by side, so the owner reads two small diffs, not the
whole file.

**Inputs it does not trust.** `repo` must be an `https://` URL; every git call puts `--` before it. `--from` and
`--to` must resolve to commits, and the target must descend from the base. `skip` and `base` paths must be relative,
without `..`. Every git network call runs with `GIT_TERMINAL_PROMPT=0` and a timeout, so it can never stop at a
password prompt.

## Exit codes

Every run ends with one line `STATE: <label>` on stdout. Diagnostics go to stderr.

| Label | Code | Meaning |
|---|---|---|
| `current`, `staged`, `nothing-to-take` | 0 | Nothing to do, or the update is staged and waits for the owner's commit |
| `behind`, `drift` | 1 | For `--check`: the template is ahead |
| `usage`, `no-base` | 2 | A bad command line, or no base could be found (`--from <sha>`) |
| `blocked` | 3 | A conflict or a file in the way; markers are in the staging worktree, nothing is in the checkout |
| `rebuild-failed` | 5 | A generator failed in the staging worktree; `--abort` or fix and retry |
| `pending` | 6 | An earlier run waits for review, `--continue` or `--abort` |
| `fetch-failed` | 7 | Network, a redirect, or a base the template no longer has |
| `bad-version-file` | 8 | `.template-version` has a line the updater cannot read |
| `not-forward` | 9 | The target is not a descendant of the base |
| `internal-error` | 70 | A crash; the trace is under `git rev-parse --git-path template-update.trace` |

The recovery text for each code lives in `update-template.py --help`, which is template-owned. `docs/` is owner-owned
and never reaches a copy.

## The evidence: check 1 and the pilot

**Check 1: the tree match on a real "Use this template" copy.** Create a private repository from the template with
`gh repo create --template`, compare the tree of its first commit with the tree of the template's published default
branch, record both, then delete it. Record the template commit just before and just after the creation; if it moved,
the check is inconclusive. Check first that the GitHub token can delete repositories. This touches the owner's GitHub
account, so it runs only on the owner's word. The template's published branch is `origin/main`; local commits that
are not pushed do not count.

**Check 1 result (2026-12-01): the claim holds.** The template's `main` was `ea0220d` (tree `f1a0c83`) before and after
the creation, so the check is conclusive. The private copy `tree-match-check-20261201` had one commit, `2e4ee08`
"Initial commit", with no parent and tree `f1a0c83`: the same tree, byte for byte, including the `.claude/skills`
link. `git merge-base` between the copy and the template found nothing (exit 1), so a copy made this way cannot use the
clone method. Searching the template's history for tree `f1a0c83` found exactly one commit, `ea0220d`, the right base.
The copy was deleted the same day. One case is untested: a template commit whose tree repeats an earlier one (a
revert), where the search finds several commits; the updater takes the newest.

**The pilot.** Take one real customized copy through one real template fix by hand. Record the copy, the fix, the
manual diff, the time it took, and what was kept, skipped and hard. Build the updater only with evidence that this
happens more than once: a documented earlier transfer, or a concrete next one. If no real customized copy exists by
2027-03-01, the updater stays deferred. A throwaway repository from check 1 never counts as the pilot.

**The pilot result (2026-12-01): the need recurs, and the engine as specified would block most of it.**

- *The copy.* `DeepMorphAI/raymond-home` (private), made with "Use this template" on 2026-11-16, 1,071 commits since.
  Its base, found by tree as check 1 describes, is template commit `41a77e0`.
- *An earlier transfer.* On 2026-11-22 the four template commits `a507f08`, `3ae54ec`, `06a69f1` and `5b26ff1` were
  copied into it by hand about 15 minutes after each landed (its `49fe5bc`, `c66f017`, `14d5f52`, `3a19231`: same
  messages, same author times). With this pilot, that is two transfers in two weeks: the stop rule's evidence is met.
- *The fix.* Template commits `c819b23`, `323ef34`, `3085a73`, `a6990e8` and `ea0220d`, code and rules only, taken on
  branch `template-port-2026-12-01` as commit `79d9ec9`, not merged. Seven files: `update-skills.py`,
  `check-pointers.py`, `.gitignore`, `AGENTS.md`, `README.md`, and the `capture-sync` and `setup-repo` skills.
- *The time.* About two minutes for the agent from the worktree to the commit, after about ten minutes of finding the
  base and the earlier transfer. A person doing it by hand was not timed.
- *Kept.* The copy's six extra copied skills in `VENDORED`, its Cloud Run rows in `README.md`, its own stop rules in
  `AGENTS.md`. *Skipped.* The template's docs and generated hub files, which an update never takes.
- *Checks after the port.* `update-skills.py` selftest 34 cases and a scan of 773 files with 0 hits (the copy's
  extra skills included); `check-pointers.py` selftest 18 cases, and the real run 5 pointers with 0 failures;
  the hub check, the deploy hook test and the credential scan pass.
- *Hard, 1: cherry-picking failed.* Each of the five commits conflicted on `README.md` alone, and the third on six
  files. Merging each file from its base to the template's tip with `git merge-file` worked: five of seven files had no
  conflict, and `README.md` had two, resolved by hand.
- *Hard, 2: one base is not enough.* The 2026-11-22 transfer moved some files to `5b26ff1` and left the rest at
  `41a77e0`. A single `commit` line cannot say that; the merge needed the right base per file.
- *Hard, 3: "replace when unchanged, else block" would have blocked 9 of the 14 changed files.* `update-skills.py`
  differs from its base only by the copy's `VENDORED` entries, an owner value not yet moved out. `AGENTS.md` and
  `README.md` hold owner text that no planned move takes out (the copy's own stop rules, its own script rows), so they
  would block on every update.

The owner reopened the design on this result. A second run on the same copy, with each file's base found from the
copy's history as "The version file" describes, merged 11 of the 14 files with no conflict or found them already
equal. Three conflicted: `AGENTS.md` (1 region), `README.md` (5) and `scripts/quote-reads.json` (1, both sides
appending reads). With the 2026-11-22 port's real base given by hand, `AGENTS.md` had none and `README.md` had 2; that
gap is why the updater records `base` lines.

## Deferred

- Support for copies made before the updater beyond the first run's base search: until such a copy fails it.
- A scheduled check that tells an owner the template is ahead.
- Shipping the template's skills and hooks as a plugin instead of as files.

## Alternatives weighed

- **Replace when unchanged, else block** (the gate's choice, reversed after the pilot). Simplest, with no merge state.
  On the pilot copy it would have stopped at 9 of 14 files, and `AGENTS.md` and `README.md` hold owner text that no
  planned move takes out, so they would stop it on every update.
- **Cherry-picking the template's commits.** In the pilot each of five commits conflicted on `README.md`, and one on
  six files, because a commit carries context lines from files the owner rewrote.
- **Copier or cruft.** Both record the template commit and update with a three-way merge. They lost because they add
  a pip dependency and a Jinja layer to a template whose checks need only Python's standard library. Their one base per
  copy cannot represent a partial hand port.
- **Doing nothing.** An owner ports fixes by hand. The pilot shows that costs a per-file base search each time.

## Superseded

Mechanisms specified earlier and replaced. They are listed so that a later reader does not rebuild them by mistake.

- Markers around template regions of `AGENTS.md` (`template:begin` / `template:end`), a drift report over them, and a
  check that the template never edits text outside them (`--owner-regions`, with a commit-trailer exemption).
- A three-way `git apply` of the whole template delta into the checkout, with a pending file recording a planned and
  an applied stage, the checkout's HEAD at planning time (`start_head`), and a separate `--finish` step. The merge is
  now per file, in a staging worktree.
- The gate's "Separate, don't mark": moving every owner value out of template files before an update can run. It is
  now one move per value that conflicts in practice.
- `site/types.json`, `site/hooks.json`, `site/deploy.env` and owner-rule ids such as `[rule:capture-1]`, which existed
  only to make files wholly template-owned.

## The review

The review ran with gstack's `/autoplan` on 2026-12-01: four phases, a Claude reviewer and a Codex reviewer in each,
and an owner gate. It found four bugs in scripts shipped the same day: `update-skills.py --help` and mistyped options
fetched and rewrote every copied skill; a bare `--ref` crashed; a skill file that was not UTF-8 passed the
hidden-character scan unread; and `check-pointers.py` took a folder inside a repository for a checkout. All four were
fixed the same day, each with a selftest case that fails on the old code.

The same day, the pilot on `raymond-home` reversed the gate's engine choice. The owner reopened the design, and this
version replaces the block engine with the per-file merge. The merge engine has not been through the four-phase review.
