# Taking template changes into a copy: design (2026-12-01)

**Status.** A draft for the owner. Nothing in it is built. It takes borrows DR1 and DR7 from the
[devroot read](../landscape/devroot-read-2026-12-01.md), and leaves three questions open at the end.

**The problem.** The owner makes a Home Repo from this template, and `setup-repo` makes it the owner's own. After
that, the template keeps changing: a new rule, a fixed script, a new check. The copy has no way to take those changes.
`update-skills.py` refreshes the copied skills only. Today an owner who wants a template fix copies it by hand, or does
without.

**Done means.** In a copy made by `setup-repo` and then edited by the owner, one command takes every template change
since the copy's template commit. After it runs:

- each change to a file the owner did not touch is in the copy;
- each owner edit that does not overlap a template change is still in the copy;
- each overlap is a conflict that names its file, and nothing is committed;
- a path the owner deleted, such as the deck pipeline, is still deleted;
- the generated files are rebuilt, not merged;
- `.template-version` names the new template commit.

A selftest over throwaway repos checks each of these six facts.

## How devroot does it

`update-devroot` reads the template commit from `.devroot-version`. It fetches the template at that commit and at the
newest one, commits the two in a temporary repo one after the other, and cherry-picks that one commit onto the copy
with no commit of its own. That is a three-way merge of the whole template delta. A local edit survives unless it
overlaps; a conflict stops the run, and `git reset --hard HEAD` undoes it. The read has the quotes.

Its vault setup adds a second idea. It owns only the text between two markers in `vault/README.md`, compares that
text with its template, and reports a difference as drift. The text outside the markers is the user's.

## The design

### 1. The version file

`setup-repo` writes `.template-version` at the root, in its first step, before it changes anything:

```
repo git@github.com:raymondfeng/home-repo-template.git
commit <40-character sha>
skip projects/
skip video/
```

`repo` and `commit` name where the copy came from. Each `skip` line names a path the owner removed on purpose. Steps 7
and 8 of `setup-repo` add a `skip` line for each path they delete, so a later update does not bring the deck or the
video pipeline back.

A copy made before this file existed has no version file. The script then finds its base in one of two ways:

- **A clone or a fork** shares the template's history. The base is `git merge-base` of the copy and the template.
- **A copy made with "Use this template"** shares no history, but its first commit has the template's tree. The base
  is the template commit whose tree hash equals the tree hash of the copy's first commit. This is exact, unlike
  devroot's match by date.

If neither way finds a base, the script stops and asks for `--from <sha>`.

### 2. What the update touches

Each path in the template falls in one of four classes. The script treats each class one way.

| Class | Paths | What the update does |
|---|---|---|
| Template-owned | `scripts/`, `hooks/`, `md.html`, `hub.css`, `hub.js`, the repo's own skills under `.agents/skills/`, `.codex/`, `.claude/settings.json` | A three-way merge |
| Mixed | `AGENTS.md`, `README.md`, `site/manifest.json` | A three-way merge, with markers (section 3) |
| Owner-owned | `docs/`, `reports/`, `CONTEXT.md`, `DEPLOY-LEDGER.md`, `LICENSE`, every `skip` path | Left alone |
| Owned by another tool | The generated files (`index.html`, `docs.html`, `changelog.html`, `404.html`, `search-index.json`, `docs/diagrams/`); the copied skills, which have a `SOURCE.md` | Left alone, then rebuilt or left to `update-skills.py` |

The constants at the top of `scripts/deploy.sh` are owner values in a template-owned file. A template change to a
line near them would conflict. The fix is to move them out, to `site/deploy.env`, which is owner-owned. That move is
the first step of the build.

### 3. Markers in the mixed files (DR7)

The three-way merge already keeps an owner edit that does not overlap. The markers do two more things. They say which
side wins an overlap, and they let the script report drift without a merge.

`AGENTS.md` gets markers around each part the template owns:

```
<!-- template:begin capture-discipline -->
## Capture discipline
...
<!-- template:end capture-discipline -->
```

Between the markers, the template's text is the rule, and an overlap is resolved toward the template unless the owner
says otherwise. Outside the markers, the text is the owner's: "What this repo is", the pointer lines under "Other
Repos", the vocabulary line under "Guardrails", and the "Current deploy" line.

One `setup-repo` step writes inside a template region today. Step 4 records the owner's change to a stop rule in
"When to keep going and when to stop". That change moves to a new owner section, "Owner's changes to the rules",
outside every marker. A rule there overrides the template's rule of the same name.

`--check` compares each marked region of the copy with the same region in the template at the copy's commit. A
difference is drift: an owner's hand edit inside a template region. The script prints it and changes nothing.

### 4. The merge

The script is `scripts/update-template.py`. It needs Python 3 and git, like the other checks.

1. Refuse to run on a dirty tree. The owner commits first.
2. Read `.template-version`, or find the base (section 1).
3. `git fetch` the template's newest commit on its default branch, and the base commit, into the copy. The fetch adds
   objects only; it creates no branch.
4. Build the delta: `git diff --binary --full-index <base> <newest>`, limited to the template-owned and mixed paths,
   less every `skip` path. `--full-index` writes each blob's full hash, which the three-way apply needs.
5. Apply it with `git apply --3way`. This is the same three-way merge as devroot's cherry-pick, without the
   temporary repo, because the template's objects are now in the copy.
6. On a conflict: list each file, leave the markers in place, and exit 1. `git reset --hard HEAD` undoes the run.
7. Without a conflict: write the newest commit to `.template-version`, run `python3 -I scripts/build-hub.py` and
   `python3 -I scripts/build-readme-diagram.py`, and print the files that changed.

A trial on two throwaway repos, on 2026-12-01, checked steps 3 to 5 and the tree match. The template changed one
line and the copy had filled a placeholder five lines below it. The diff applied cleanly with `git apply --3way`, and
both changes were in the result. The copy's first commit had the same tree hash as the template commit it was made
from.

It never commits, like `update-skills.py`. The owner reads `git diff` and commits by path. A rule change reaches the
agent only after the owner has read it.

The default is a dry run that prints the range and the files the delta touches. `--apply` merges. This matches
`deploy.sh`, which is a dry run unless given `--deploy`.

### 5. The skill

`setup-repo` gets two changes: step 0 writes `.template-version`, and "Later changes" gets a paragraph on taking
template changes. The paragraph says to run the dry run, show the owner the range, run `--apply` on the owner's word,
resolve each conflict with the owner, run the checks of step 14, and commit by path.

## The steps, riskiest first

Each step lands on its own and names its evidence.

- [ ] **The base, for copies that exist today.** Write the two ways to find a base (section 1), with a selftest: a
  clone, a "Use this template" copy, and a copy with neither. Evidence: the selftest output.
- [ ] **The merge on a throwaway copy.** Make a copy at template commit A, run `setup-repo`'s edits by script (fill the
  placeholders, delete `projects/`, edit one rule), then make template commit B that changes that rule, a script and a
  deleted path. Run the merge. Evidence: the selftest checks each of the six facts under "Done means".
- [ ] **Move the deploy constants** to `site/deploy.env`. Evidence: `bash scripts/deploy.sh` dry run prints the same
  last line before and after.
- [ ] **The markers** in `AGENTS.md`, and the owner section for rule changes. Evidence: `--check` reports no drift on
  the template itself, and reports one planted edit inside a region.
- [ ] **`setup-repo`** writes `.template-version` and its `skip` lines. Evidence: a dry run of steps 7 and 8 on a
  scratch copy shows both lines.
- [ ] **The docs.** `README.md` lists the script; `AGENTS.md` names `.template-version` among the files not to edit by
  hand.

## Alternatives weighed

- **devroot's temporary repo.** It fetches two tarballs and needs no shared objects. It lost because `git fetch` puts
  the template's objects in the copy at less cost, and `git apply --3way` then does the same merge.
- **A git remote and `git merge`.** It lost because a "Use this template" copy has no shared history, and a merge of
  unrelated histories conflicts on every file.
- **Markers for the owner's text instead of the template's.** It lost on size. The owner's text is a few lines, but it
  is spread through `AGENTS.md`. The template's sections are fewer and larger, and are easier to mark.
- **No markers at all.** The three-way merge alone keeps a non-overlapping owner edit. It lost because it gives no
  rule for an overlap and no way to see drift before a merge.

## Risks

- **Every filled placeholder is an overlap waiting to happen.** If the template ever edits a placeholder line, every
  copy conflicts there. The markers put those lines in owner regions, and the template must not edit an owner region.
  This lands in the markers step.
- **A template change to a generated file.** The template's own commits rebuild the hub. The delta leaves those files
  out, and the script rebuilds them. This lands in the merge step.
- **A private template.** The fetch then needs the owner's git credentials. This is open question 1.
- **A rule change the owner did not expect.** The script never commits, and the skill shows the diff of `AGENTS.md`
  first.

## Open questions

1. Is the template repo public? If not, a copy fetches it with the owner's credentials, and a copy owned by someone
   else cannot update at all.
2. In a template region, does the template win an overlap by default, or does the owner decide each time? The design
   says the template wins, with the owner's override in "Owner's changes to the rules".
3. Should the deck and video pipelines, when kept, be template-owned? The design says yes, because they are scripts.
   An owner who changed `build-deck.sh` for one deck would then see a conflict.
