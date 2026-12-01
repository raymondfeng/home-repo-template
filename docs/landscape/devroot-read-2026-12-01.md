# devroot: read (2026-12-01)

**Provenance.** I read `https://devroot.sh/` (the HTML, and its text made with a parser), `https://devroot.sh/llms.txt`,
and these files of `huntie/setup-devroot` at `0891376961fc362d7957c6577d22214065ca29f8`: `README.md`, `INSTALL.md`,
`devroot-template-latest/AGENTS.md`, `devroot-template-latest/README.md`, `skills/setup-vault/SKILL.md`, its
`templates/COMMITTING_POLICY.md`, and `skills/update-devroot/SKILL.md`. In a second pass on the same day I read
every skill in `huntie/skills` at `a993cfcc485d0d8246f271288f4d51d10378a144`, and the template's
`.claude/settings.json` and `.gitignore`. I read these scripts in full: `install.sh`, `update-devroot`, `setup-vault`,
and `help`, `setup`, `pull`, `sync-skills` and `sync-workspace` from `devroot-template-latest/scripts/`. Of the other
five scripts there I read the header comment only, and for `checkout` also its `--help` and the comment on each
function. I did not read `huntie/skills-pstack-vendored`. All of it is archived in
[`docs/assets/devroot-2026-12-01/`](../assets/devroot-2026-12-01/SNAPSHOT.txt).
The absence claims about this repo come from reading `.agents/skills/setup-repo/SKILL.md`, `README.md`, `AGENTS.md`,
`.claude/settings.json`, `.codex/hooks.json` and `scripts/update-skills.py`, and from a grep of `scripts/`.

**The answer.** devroot is the same idea as this Home Repo, built for a single developer: *"a personal, private
megarepo that holds every checkout, skill and plan, so an agent session started at its root can work across all of
them."* It differs in four ways. Checkouts sit inside the root, under `projects/`. Memory sits in a second private repo,
`vault/`. Each vault write is pushed at once. A copy of the template can pull later template changes. The last of these
is something this repo lacks, and it is the borrow most worth taking.

## What devroot is

- **One root.** *"Every repo is a folder under one root. Start a session there and a single task can span them all."*
  A repo is added with a script: *"A repo the task needs and"* `projects/` *"lacks is added with"* `scripts/checkout`,
  *"never plain"* `git clone`.
- **A memory overlay.** The vault is a separate private repo. The README says it keeps memory *"in an overlay outside
  each repo. This is less invasive for shared projects"*. It is written only through `/plan` and `/reflect`:
  *"Writes go through /reflect and /plan, never in passing."* And *"writing nothing is the default."*
- **Live sync by git.** *"Every vault write is committed and pushed at once"*. The policy file adds: *"Never rewrite
  history here."*
- **Installed by an agent.** The install guide is written to the agent: *"This guide is for a coding agent."* The
  script has a dry run, and the guide says to run it first: *"Run it with"* `--dry-run`*", the path and"* `--user`*",
  and report what it will do."*
- **An exit code for a human.** *"Exit 3 means something needs a human."*
- **Template updates.** The install records its commit in `.devroot-version`. `/update-devroot` *"brings the template
  files up to that directory's latest commit as one commit"*, *"merging the template's changes three-way with the
  user's own edits so those survive."*
- **One editor window.** *"Open devroot.code-workspace in VS Code or Cursor: one window across every checkout."* The
  file is generated: *"never edit by hand"*.
- **No worktrees by default.** *"Never create or work in a"* `git worktree` *"unless the user or the prompt that
  started the session explicitly asks"*. This repo says the opposite for product work: one worktree per feature.
- **A machine-readable site.** The site serves `llms.txt`, which lists the install guide and the docs as raw Markdown
  links.

## The scripts

All are bash. Each one has a header comment, a `--help`, and the same exit codes. The first is `help`, the index. In it, *"Each summary in the SCRIPTS table is read live"* from the first line of
each script's header comment, so the index cannot drift from the scripts.

- **`update-devroot`** is the template update. It fetches the template at the recorded commit and at the latest one,
  commits them one after the other in a temporary repo, and cherry-picks that delta with no commit. That is a
  three-way merge: a local edit elsewhere in a changed file survives, and *"only an overlapping edit conflicts."* A
  conflict exits 3, and *"git reset --hard HEAD undoes the run."* With no version file, it takes the last template
  commit before the date of the devroot's first commit.
- **`setup-vault`** never rewrites a vault. It compares the text between two markers in `vault/README.md` with the
  template, and reports a difference as drift. *"An existing vault is never rewritten"*. Text outside the markers is
  the user's.
- **`checkout`** finds a checkout by its remotes, not by a list: *"The remotes are the identity"*, and no list
  records which folder holds which repo. Before it changes a branch, it parks uncommitted work as a "WIP" commit, so
  that nothing is lost.
- **`pull`** does the same parking, then rebases the default branch. It refuses to park in the middle of a rebase:
  *"Parking uncommitted work mid-rebase commits the conflict markers."*
- **`sync-workspace`** writes the editor workspace from the checkouts on disk. Its output is sorted with `LC_ALL=C`,
  so it *"keeps the result identical on every machine."*
- **`sync-skills`** links `skills/` into the two agent folders. A real folder there is a third-party skill and is left
  alone. A name clash exits 3.
- **`setup`** asks before it touches the home folder: *"Installing dev touches the home directory"*, so
  `setup` asks first, and skips the step when there is no terminal.
- **`gh-upload`**, **`pr-info`** and **`sl-stack-submit`** serve the pull request flow. `gh-upload` refuses to fall
  back to a public upload: *"When the endpoint fails, the script stops rather than fall back."*
- **The session hook.** The template's `.claude/settings.json` has one `SessionStart` hook. It pulls the vault and
  prints `vault/USER.md` and `vault/index.md` into the session.

`pull` and `setup` run `scripts/sync-project-skills` when it exists, and `pull` runs `scripts/commit-cloud`. Neither
file is in `devroot-template-latest/scripts/` at this commit, so both calls do nothing in a fresh devroot.

## The skills in `huntie/skills`

Thirteen skills. Four of them write or read the vault, one reviews third-party skills, and the rest are the pull
request flow and two rules for code.

- **`plan`** writes a numbered plan and stops: *"You own the plan, not the code: do not implement, and stop once it is
  written and presented."* It answers questions by running code, not by asking: *"Settle open questions by running,
  not asking."* It names the source it was adapted from: *"adapted-from:
  https://github.com/cursor/plugins/tree/main/pstack/skills/figure-it-out"*.
- **`reflect`** files lessons, and expects to file none: *"Filing nothing is the expected outcome of most runs, and
  the summary says so. One-offs are not learnings."* Each candidate must pass a list of tests, and the first is *"State
  it as one sentence naming the future task it changes. No such sentence, no note."* It shows the candidates as one
  list to tick, and writes only what was ticked.
- **`recall`** builds a brief from the vault, git and GitHub, and trusts the live state over the notes: *"A plan or note
  is history; git and GitHub are current truth."* Each thread opens with one tag from a fixed set, such as
  `[open PR #N]` or `[shelved]`.
- **`handoff`** writes a file for a session on another machine. It lists what did not travel, under **Not pushed**,
  and does not push it. The folder's README tells agents to stay out: *"Do not read this folder unless the user asks
  you to."*
- **`review-3p-skill`** reviews a third-party skill before it is committed: *"Committing one commits prose that will
  steer future sessions, so review it like code from a stranger."* It checks dependencies, layout and content, and it
  searches for invisible characters with a `perl` one-liner. It ends with one of three verdicts: Commit, Fix first,
  Reject.
- **`autopilot`** commits each unit of work once its checks pass, without asking. It has three rungs (`commit`,
  `push`, `submit`), and each rung includes the ones below it.
- **`commit-msg`**, **`test-plan`**, **`submit`**, **`submit-stack`** and **`land-stack`** are the pull request flow.
  `submit` moves the commit body into the PR, and from then on *"the PR description holds the message body and is its
  source of truth"*.
- **`trace-flow`** adds tagged log lines and fixes nothing. **`principle-minimal-comments`** says code carries no
  comments by default.

## Where it differs from this repo

| Question | devroot | This Home Repo |
|---|---|---|
| Where do other repos live? | Inside the root, in `projects/` (gitignored) | Beside it, at `../<repo>`, named by a pointer line |
| Where does memory live? | A second private repo, `vault/` | `docs/` in this repo |
| When is memory pushed? | At once, after every write | Only when the owner says so |
| What is a write held to? | The bar in `vault/README.md` (not read) | Capture discipline: an archive, checked quotes |
| How does a copy get template changes? | `/update-devroot`, a three-way merge | No way for the repo itself. `update-skills.py` covers copied skills only |
| Is there a site? | No | A hub on a Cloudflare Worker |

## Borrows

| ID | What devroot does | What we would take | Where it goes | Cost |
|---|---|---|---|---|
| DR1 | Records the template commit in `.devroot-version`; `update-devroot` commits the template at both commits in a temporary repo and cherry-picks the delta, a three-way merge | A `.template-version` file written by `setup-repo`, and a script that merges the template's changes since then the same way | `scripts/` and `setup-repo` | A day. Every line where `setup-repo` filled a placeholder can conflict; DR7 narrows that |
| DR2 | Generates `devroot.code-workspace` from the checkouts | `check-pointers.py --workspace` writes one editor workspace from the pointer lines | `scripts/check-pointers.py` | Two hours |
| DR3 | Serves `llms.txt` with raw Markdown links | `build-hub.py` writes an `llms.txt` of the docs | `scripts/build-hub.py` | Two hours; it must stay behind Access like the rest |
| DR4 | *"Exit 3 means something needs a human."* | One exit code for "the owner must act", separate from a failed check | `AGENTS.md` and the scripts | An hour, and a pass over every script |
| DR5 | Memory written only through named skills, with nothing written as the default | A sentence in `capture-sync`: when a session holds nothing worth a record, write nothing | `.agents/skills/capture-sync/` | Ten minutes |
| DR6 | `review-3p-skill` searches a new skill for invisible characters | `update-skills.py` refuses a copied skill that holds a zero-width or bidirectional control character, and names the file and line | `scripts/update-skills.py` | An hour, with a selftest on a planted character |
| DR7 | `setup-vault` compares only the text between two markers with the template, and leaves the rest to the user | Markers around the template-owned parts of `AGENTS.md`, so DR1 merges those parts and leaves the owner's sections alone | `AGENTS.md` and DR1's script | Two hours, after DR1 |
| DR8 | A `SessionStart` hook prints the vault index into each session | A `SessionStart` hook that prints the `check-pointers.py` table, so a session starts knowing which repos are behind or hold unpushed work | `.claude/settings.json` and `.codex/hooks.json` | An hour; the script does not fetch, so it stays fast |
| DR9 | `reflect` drops a candidate that cannot be stated as one sentence naming the future task it changes | The same first test in `capture-sync`, before a statement becomes canon | `.agents/skills/capture-sync/` | Ten minutes; it goes with DR5 |

Not borrowed: checkouts inside the root (our pointers already say where each repo is and check it), a push after
every write (a push is the owner's call here), the no-worktree rule (our worktrees are for product feature work), the
WIP parking commit (it commits work the owner has not seen), and the pull request skills (they belong in the product
repos, not here).

## Options

- (a) Write DR1 and DR7 as one design under `docs/design/` first, because together they change how every copy of this
  template is kept up. Take DR6 now, because it closes a gap in how copied skills reach the agent. Take DR2, DR5 and
  DR9 now; all three are small. Recommended.
- (b) Take DR1 to DR9 as one plan under `docs/plans/`.
- (c) Take nothing more; keep this read as the record.
