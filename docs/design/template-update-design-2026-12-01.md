# Taking template changes into a copy: design (2026-12-01)

**Status.** A reviewed design. Nothing in it is built. It takes borrows DR1 and DR7 from the
[devroot read](../landscape/devroot-read-2026-12-01.md). A review on 2026-12-01 (CEO, design, developer experience and
engineering, each with two independent reviewers) changed its direction, and the owner accepted the changes at the
final gate. This version replaces the first draft; the first draft's mechanisms are listed under "Superseded".

**The problem.** The owner makes a Home Repo from this template, and `setup-repo` makes it the owner's own. After that,
the template keeps changing: a new rule, a fixed script, a new check. A copy has no way to take those changes.
`update-skills.py` refreshes the copied skills only. Today an owner who wants a template fix copies it by hand.

## Decisions at the gate

- **Separate, don't mark.** Every value the owner sets moves out of template files into files the owner owns. Each
  template file is then either untouched by the owner or deliberately taken over. An update can replace a template
  file the owner never changed and stop at one the owner did. Markers inside shared files are dropped.
- **Prove the need first.** The updater is built only after a pilot shows a recurring need (see "The pilot"). Until
  then, the work is: the bugs the review found in shipped scripts (fixed on 2026-12-01), this spec, and a check of how
  GitHub's "Use this template" copies a repository.
- **Every conflict stops.** The updater never picks a side. A changed template file that the owner also changed stops
  the run and names the file.

## Where each owner value lives

Today `setup-repo` writes the owner's values into files the template also changes. Each value gets one owner file.

| Value | Today | Destination (owner-owned) | Read by |
|---|---|---|---|
| What this repo is; the fixed vocabulary | `AGENTS.md` | `CONTEXT.md` | agents, named in plain text by `AGENTS.md` |
| Pointers to other repos | `AGENTS.md` "Other Repos" | `repos/*.md` | `check-pointers.py` (already reads it) |
| The current deploy | `AGENTS.md` "Deployment and protection" | `DEPLOY-LEDGER.md` only | the deploy skill |
| Changes to the rules | `AGENTS.md` sections | `OWNER-RULES.md` | agents, named in plain text by `AGENTS.md` |
| Extra doc folders | `TYPES` in `scripts/build-hub.py`; the folder table in `AGENTS.md` | `site/types.json` | `build-hub.py` |
| Copied skills the owner removed | `VENDORED` in `scripts/update-skills.py` | `skip` lines in `.template-version` | `update-skills.py` |
| Which hooks run | `.claude/settings.json`, `.codex/hooks.json` | `site/hooks.json` (default: all on) | the hook script itself |
| Deploy settings | the top of `scripts/deploy.sh` | `site/deploy.env` | `deploy.sh`, from `HEAD` |

After the move, `AGENTS.md`, the scripts, the hooks and the harness settings are wholly template-owned. `AGENTS.md`
names `CONTEXT.md` and `OWNER-RULES.md` in plain text, because Codex reads only `AGENTS.md` and has no imports. A rule
in `OWNER-RULES.md` cites the template rule it changes by a stable id that each template rule carries after its bold
lead, such as `[rule:capture-1]`.

Two worked examples belong in the build: an owner who turns one hook off in `site/hooks.json` keeps that choice when a
template fix changes the hook script; an owner who removed the deck skills keeps them removed when the template bumps
`VENDORED`.

## The version file

`.template-version` sits at the root:

```
repo https://github.com/raymondfeng/home-repo-template.git
commit <40-character sha>
skip projects/
skip .agents/skills/ppt-master/
```

Only the updater writes the `repo` and `commit` lines. The owner may add or remove `skip` lines. A `skip` value is an
exact path from the root; a trailing `/` makes it a folder; no globs. A `skip` line is also how an owner takes over a
template file on purpose ("adopt mine"). Removing a `skip` line does not restore the skipped files; `--from <sha>`
re-takes everything from a chosen commit.

A copy with no version file finds its base in one of two ways. A clone or a fork shares the template's history, so the
base is `git merge-base`. A copy made with "Use this template" shares no history, but its first commit has the
template's tree, so the base is the newest template commit with that tree. Check 1 below tests that claim.

## The engine

`scripts/update-template.py`, standard-library Python and git, like the other checks.

1. Fetch the template's default branch (`git ls-remote --symref`), in full when there is no `commit` line, with
   `--filter=blob:none` otherwise. Pin the two commits as `refs/template-update/base` and `refs/template-update/newest`.
2. List the template-owned files that changed between base and newest, less every `skip` path.
3. For each, compare the copy's file with the base version. Unchanged: take the newest version. Changed: a blocker. A
   file the template deleted and the owner changed: a blocker. A file the template added where the copy has a file or
   a folder in the way: a blocker. Each blocker names the path and its remedies (keep yours with a `skip` line; take
   the template's by reverting your change; move the file in the way).
4. Write the result to a staging worktree under `git rev-parse --git-path template-update/worktree`, never to the
   checkout. The owner reviews the diff there. No script from the template runs before the owner approves: not the
   updater, not a generator, not a hook.
5. On approval, run the template's generators in the staging worktree, bring exactly the approved paths and the
   generated files into the checkout's index, refuse if any other path is staged, and write the `commit` line last.
   The owner commits.

The updater never commits. A lock file allows one run per checkout. Each step is journaled before it changes anything,
so `--abort` can always put the checkout back.

**Inputs it does not trust.** `repo` must be an `https://` URL; every git call puts `--` before it. `--from` and
`--to` must resolve to commits, and the target must descend from the base. `skip` paths must be relative, without
`..`. Every git network call runs with `GIT_TERMINAL_PROMPT=0` and a timeout, so it can never stop at a password
prompt.

## Exit codes

Every run ends with one line `STATE: <label>` on stdout. Diagnostics go to stderr.

| Label | Code | Meaning |
|---|---|---|
| `current`, `staged`, `nothing-to-take` | 0 | Nothing to do, or the update is staged and waits for the owner's commit |
| `behind`, `drift` | 1 | For `--check`: the template is ahead |
| `usage`, `no-base` | 2 | A bad command line, or no base could be found (`--from <sha>`) |
| `blocked` | 3 | A changed file the template also changed; nothing was written |
| `rebuild-failed` | 5 | A generator failed in the staging worktree; `--abort` or fix and retry |
| `pending` | 6 | An earlier run waits for review or `--abort` |
| `fetch-failed` | 7 | Network, a redirect, or a base the template no longer has |
| `bad-version-file` | 8 | `.template-version` has a line the updater cannot read |
| `not-forward` | 9 | The target is not a descendant of the base |
| `internal-error` | 70 | A crash; the trace is under `git rev-parse --git-path template-update.trace` |

The recovery text for each code lives in `update-template.py --help`, which is template-owned. `docs/` is owner-owned
and never reaches a copy.

## Before the updater is built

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

What this changes, for the owner to decide: the gate dropped the three-way merge (gate decision uc1a). On this copy, a
per-file three-way merge that stops on any conflict did the work the block engine could not. A next revision should
weigh that engine, with a per-file base, against finishing the owner-value moves first.

## Deferred

- The updater itself, `.template-version`, and the moves in "Where each owner value lives": until the pilot.
- Support for copies made before the updater (a bootstrap that runs the updater from the template): until such a copy
  exists. When it is built, the owner reads the fetched script before it runs.
- A scheduled check that tells an owner the template is ahead.
- Shipping the template's skills and hooks as a plugin instead of as files.

## Alternatives weighed

- **Copier or cruft.** Both record the template commit and update with a three-way merge. They lost because they add
  a pip dependency and a Jinja layer to a template whose checks need only Python's standard library. Copier's best
  idea, that an owner's answers are recorded values rather than edited text, is the "Separate, don't mark" decision.
- **A three-way merge of the whole template delta** (devroot's `update-devroot`, or `git apply --3way`). It lost once
  owner values left template files: with nothing of the owner's inside a template file, replacing an unchanged file is
  simpler and has no merge state to recover.
- **Doing nothing.** An owner ports fixes by hand. This stays the default until the pilot shows a recurring need.

## Superseded

The first draft of this design, and the review's amendments to it, specified mechanisms that the gate decisions
replaced. They are listed so that a later reader does not rebuild them by mistake.

- Markers around template regions of `AGENTS.md` (`template:begin` / `template:end`), a drift report over them, and a
  check that the template never edits text outside them (`--owner-regions`, with a commit-trailer exemption).
- A three-way `git apply` of the template delta into the checkout, with a pending file recording a planned and an
  applied stage, the checkout's HEAD at planning time (`start_head`), and a separate `--finish` step.
- Owner rule changes, deck and video opt-outs, and doc folder rows kept inside `AGENTS.md`.
- `README.md` and `site/manifest.json` as files shared by owner and template.

## The review

The review ran with gstack's `/autoplan` on 2026-12-01: four phases, a Claude reviewer and a Codex reviewer in each,
and an owner gate. It found four bugs in scripts shipped the same day: `update-skills.py --help` and mistyped options
fetched and rewrote every copied skill; a bare `--ref` crashed; a skill file that was not UTF-8 passed the
hidden-character scan unread; and `check-pointers.py` took a folder inside a repository for a checkout. All four were
fixed the same day, each with a selftest case that fails on the old code.
