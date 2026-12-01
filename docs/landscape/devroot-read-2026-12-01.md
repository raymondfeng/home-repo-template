# devroot: read (2026-12-01)

**Provenance.** I read `https://devroot.sh/` (the HTML, and its text made with a parser), `https://devroot.sh/llms.txt`,
and these files of `huntie/setup-devroot` at `0891376961fc362d7957c6577d22214065ca29f8`: `README.md`, `INSTALL.md`,
`devroot-template-latest/AGENTS.md`, `devroot-template-latest/README.md`, `skills/setup-vault/SKILL.md`, its
`templates/COMMITTING_POLICY.md`, and `skills/update-devroot/SKILL.md`. I did not read the scripts, nor the skills in
`huntie/skills`. All of it is archived in [`docs/assets/devroot-2026-12-01/`](../assets/devroot-2026-12-01/SNAPSHOT.txt).
The absence claims about this repo come from reading `.agents/skills/setup-repo/SKILL.md`, `README.md`, `AGENTS.md` and
a grep of `scripts/`.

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
| DR1 | Records the template commit in `.devroot-version`; `/update-devroot` merges later template changes three-way | A `.template-version` file written by `setup-repo`, and a script that shows the template diff since then and merges it | `scripts/` and `setup-repo` | A day; the merge must keep the owner's filled placeholders |
| DR2 | Generates `devroot.code-workspace` from the checkouts | `check-pointers.py --workspace` writes one editor workspace from the pointer lines | `scripts/check-pointers.py` | Two hours |
| DR3 | Serves `llms.txt` with raw Markdown links | `build-hub.py` writes an `llms.txt` of the docs | `scripts/build-hub.py` | Two hours; it must stay behind Access like the rest |
| DR4 | *"Exit 3 means something needs a human."* | One exit code for "the owner must act", separate from a failed check | `AGENTS.md` and the scripts | An hour, and a pass over every script |
| DR5 | Memory written only through named skills, with nothing written as the default | A sentence in `capture-sync`: when a session holds nothing worth a record, write nothing | `.agents/skills/capture-sync/` | Ten minutes |

Not borrowed: checkouts inside the root (our pointers already say where each repo is and check it), a push after
every write (a push is the owner's call here), and the no-worktree rule (our worktrees are for product feature work).

## Options

- (a) Take DR1 as a design under `docs/design/` first, because it changes how every copy of this template is kept up.
  Take DR2 and DR5 now; both are small. Recommended.
- (b) Take DR1 to DR5 as one plan under `docs/plans/`.
- (c) Take nothing; keep this read as the record.
