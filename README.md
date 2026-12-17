# home-repo-template

A template for a Home Repo: one repository where every agent session starts. It holds the rules, the shared skills, a
dated document corpus and the pointers to your other repos.

## What a Home Repo is

A project often spans several repositories: a product, a library, a website, a set of documents. An agent that starts
in one of them sees only that one. Each repository then gets its own copy of the rules and the skills, the copies
drift apart, and a decision that crosses two repositories has no place to live.

A Home Repo is the one repository that you start in. It holds what is true across the whole project:

- **The rules.** One `AGENTS.md` that every session loads: how to work, when to stop and ask, which words to use.
- **The pointers.** One line for each other repository: its name, what it is, its local path, its remote, the
  repositories it uses, and a hint such as "read its `AGENTS.md` before you change it".
- **The shared skills.** The method of the project, kept under version control and the same for every person.
- **The record.** Designs, decisions, plans, meeting notes and reads of outside sources, as dated Markdown files.

Each other repository keeps what is true of that repository alone: its code, its build and test commands, its own
`AGENTS.md`, its own skills, its issues and its history. Nothing moves out of it except the copies of shared material.

It is not a monorepo. The code stays where it is. Use a Home Repo when one repository for everything is not possible,
for example when some repositories are public and some are private. Other people call this pattern a meta-repo or a
virtual monorepo.

A Home Repo is as private as the most private repository it points at. A design, a plan or a decision about a private
repository does not go in a public Home Repo. A pointer to a private repository can: it is a name and a path.

A monorepo gives an agent three things: it can read the whole system, it can write one change across every project
that the change affects, and it keeps its context from one piece of work to the next. A Home Repo gives the first
and the third. The pointers let the agent read across repositories, and the record carries the context. It does not
give the second: a change that spans two repositories still lands as two changes, in an order that you choose.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/home-repo-dark.svg">
  <img src="docs/diagrams/home-repo-light.svg" width="960" alt="How a Home Repo works: every session starts in the Home Repo, which holds the rules, the shared skills, the record and the checks. The agent follows a pointer to another repo, writes designs and decisions back, and can publish the record as a site.">
</picture>

1. **Start in the Home Repo.** The agent loads `AGENTS.md`, and with it the rules and the list of other repositories.
2. **Follow a pointer.** When the work needs another repository, the agent opens it at the path the pointer gives, or
   clones it from the remote. It reads that repository's own `AGENTS.md`, and it works in a worktree, one for each
   feature, so that several agents can work in one repository at the same time.
3. **Write the record back.** A design, a plan or a decision about any repository is a dated file under `docs/` here.
   Code in another repository is cited at a pinned revision. An issue is filed in the repository whose code it changes.
4. **Publish, if you want a site.** `scripts/deploy.sh` builds the corpus into a small site and deploys it through a
   set of gates. This step is optional.

This template also carries a working method for the record: every outside source is archived, every quote is checked
against the archive, and every meeting becomes a record with its decisions and its todos.

## What is in it

| Path | What it is |
|---|---|
| `AGENTS.md` | The rules, and the "Other Repos" pointers. Codex loads it at the start of a session |
| `CLAUDE.md` | One line, `@AGENTS.md`, so that Claude Code loads the same file |
| `CONTEXT.md` | The glossary: one fixed term per entry, with the words to avoid |
| `docs/` | The corpus, one folder per question (`docs/README.md`), with a worked example of a read |
| `reports/` | Self-contained HTML pages for readers who do not open the repo |
| `.agents/skills/setup-repo` | Make a fresh copy your own: the repo's purpose, the pointers, the glossary, the site and the deploy settings, in rounds of questions |
| `.agents/skills/check-out` | Read an outside source into an archive, a read doc and a table of borrows |
| `.agents/skills/capture-sync` | Turn a meeting or a chat into a record with rulings, proposals and todos |
| `.agents/skills/share-report` | Build a page from a doc and check it by eye |
| `scripts/check.py` | Runs every check below from one command. `--staged` runs the fast ones over the staged files, and `--list` says what each one holds |
| `scripts/lint-repo.py` | The repo's structure rules as a check: where a doc goes and its name, what a decision doc leaves open for the owner, archives that match their `SNAPSHOT.txt`, reads that are listed, skills and hook wiring, and the size of `AGENTS.md` |
| `hooks/guard.py` | A `PreToolUse` hook with the stop rules a command can show. It refuses `git add -A`, a commit that names no paths, a kill by pattern, and an edit of a generated file or a copied skill. It asks the owner before a force-push, a write to a public repo, and an issue, comment or pull request that other people read. `hooks/test-guard.py` holds its cases |
| `hooks/git/pre-commit` | Runs `check.py --staged`, which includes the credential scan. The session-start hook turns it on (`core.hooksPath`) in a checkout that has no hooks path; by hand: `git config core.hooksPath hooks/git` |
| `scripts/check-quotes.py` | Checks each quote in a doc as a fixed string against its archive. `scripts/quote-reads.json` lists every read |
| `scripts/check-pointers.py` | Checks each pointer in `AGENTS.md` against the checkout it names, and prints one table: the branch, the changed files, and the commits ahead and behind for every repo. `--workspace` also writes `home.code-workspace`, one editor window over this repo and every checkout |
| `scripts/shipped-assets.py` | Decides which archive files under `docs/assets/` ship with the site: only the ones that a shipped file names. The rest stay in git. `scripts/test-shipped-assets.py` holds its cases |
| `scripts/credscan.py` | A scan for credential patterns over the files you are about to commit or publish |
| `.agents/skills/edit-deck` | Change, add or reorder a slide of a deck, export it to `.pptx` and publish it |
| `projects/`, `scripts/build-deck.sh`, `docs/deck/` | The deck pipeline: a deck is a folder of hand-edited SVG slides under `projects/`; the script checks it, exports it and publishes the `.pptx` to `docs/deck/`. One three-slide example is included |
| `.agents/skills/make-video` | Make a video in five gates: brief, storyboard, build, review, publish |
| `video/`, `scripts/build-video.sh`, `docs/video/` | The video pipeline: a video is an HTML project under `video/`; the script checks it, renders it, verifies the file and writes a contact sheet, and publishes the `.mp4` to `docs/video/`. One nine-second example is included |
| `.agents/skills/hyperframes`, `hyperframes-cli`, `hyperframes-registry`, `media-use` | Copies of four HyperFrames skills (Apache-2.0, HeyGen): how to write a video as HTML and render it. About 3.7 MB |
| `.agents/skills/ppt-master` | A trimmed copy of the ppt-master skill (MIT, Hugo He): the scripts that check a deck and export it. About 12 MB |
| `.agents/skills/browser-harness` | A copy of the browser-harness skill (MIT, Browser Use): how the agent controls a real browser. The command itself is installed separately |
| `scripts/update-skills.py` | Refreshes each copied skill from its upstream repo at one commit, and reports when a copy is behind. It refuses a copy that holds a character which can hide text, or a text file that is not UTF-8, and it never commits. `--help` and any mistyped option fetch and write nothing |
| `scripts/update-template.py` | Takes the template's newer changes into a copy: each changed file is merged on its own from its base, in a staging worktree, and any conflict stops the run. `--check` says whether the template is ahead; `--apply` stages the reviewed update in the index. It never commits |
| `.agents/skills/deploy-site` | Deploy the site to a Cloudflare Worker through its gates. `RULES.md` holds the one-time setup and the rule behind each gate |
| `scripts/deploy.sh` | The deploy chain: a dist pinned to HEAD, the gates, the upload with the `cf` CLI to one Worker with static assets, and the Access check. A dry run unless given `--deploy` |
| `scripts/build-hub.py` | The hub generator. It writes `index.html` (counts, start here, what's new), `docs.html` (every doc and report, with type and age filters, a sort and full-text search), `changelog.html` (one row per deploy), `404.html` and `search-index.json` |
| `site/manifest.json` | Optional curation for the hub: the site's title, the "Start here" list, and a one-line note for a doc. A doc with no entry still appears |
| `hub.css`, `hub.js`, `md.html` | The hub's stylesheet and script, written by hand, and a Markdown viewer. To look at the site before a deploy, serve the repo root: `python3 -m http.server --bind 127.0.0.1` |
| `site/_headers`, `site/_redirects` | Headers (archived captures are served inert) and redirects for the Worker's static assets |
| `docs/diagrams/`, `scripts/build-readme-diagram.py` | The diagram above, as a light and a dark SVG, and the script that writes both |
| `DEPLOY-LEDGER.md` | One entry per deploy. The script reads the top entry as its baseline |
| `hooks/refuse-bare-deploy.py` | A `PreToolUse` hook that refuses a bare `cf deploy` and the other commands that change what the site serves, with its test. It covers the `cf` CLI only: if another deploy tool is installed, add its commands to the hook. `.claude/settings.json` wires it for Claude Code, and `.codex/hooks.json` for Codex |
| `hooks/session-start.py` | A `SessionStart` hook that opens each session with the `check-pointers.py` table, a line when the template has commits this copy has not taken (asked at most once a day), and a line when a template update is staged. It also turns on the pre-commit checks, once. It never stops a session: a part that fails prints nothing |

## Set it up

1. Copy this folder beside your other repos (on GitHub: "Use this template"), and clone it.
2. Rebuild the hub, whose pages show your copy's own dates, and commit what it writes. Then run the checks:

   ```bash
   python3 -I scripts/build-hub.py
   git commit -m "Hub: first build" -- index.html docs.html changelog.html 404.html search-index.json
   python3 -I scripts/check.py                         # 14 of 14 checks pass
   ```

3. Start your agent in this folder and say "set up this repo". The `setup-repo` skill asks for what only you can
   decide and does the rest: what the repo is, the pointers to your other repos, the glossary, the site's title, the
   deploy settings, and whether to keep the worked example. It changes nothing outside this folder.
4. Ask the agent to check out a URL. The `check-out` skill runs the chain.
5. To publish the site: do the one-time setup in `.agents/skills/deploy-site/RULES.md`, then say "deploy". The upload
   needs Node 22.23 or later, `npx`, `rsync` and a Cloudflare login (`npx cf@<version> auth login`).

The checks need Python 3.9 or later and nothing else. A scan of the whole repo reports hits in `scripts/credscan.py`
itself: they are its own control samples. Scan the files you add, not the scanner.

## Claude Code and Codex

The template is set up for both, from one copy of everything:

| Part | Claude Code | Codex |
|---|---|---|
| Rules | `CLAUDE.md`, which imports `AGENTS.md` | `AGENTS.md` |
| Skills | `.claude/skills`, a link to `.agents/skills` | `.agents/skills` |
| Deploy hook | `.claude/settings.json` | `.codex/hooks.json` |
| Guard hook | `.claude/settings.json` | `.codex/hooks.json` |
| Session-start hook | `.claude/settings.json` | `.codex/hooks.json` |

Three things to know:

- Codex runs a project hook only after you review and trust it, and it asks again when the hook's definition changes.
  Until then the deploy hook, the guard and the session-start status are off in Codex.
- Codex stops reading project instructions at 32 KiB by default (`project_doc_max_bytes`). Keep `AGENTS.md` under
  that, or move detail into a skill's own files.
- `.claude/skills` is a symbolic link. On Windows, clone with `git config core.symlinks true`, or the link arrives as
  a text file and Claude Code finds no skills.

The Claude Code side is in use. The Codex side follows Codex's documentation for skills, hooks and `AGENTS.md`, and
it has not yet been run in Codex.

## Status of the deploy script

The site deploys as one Cloudflare Worker with static assets, through the `cf` CLI, which is a beta. The script pins a
version of it.

- **Measured on Cloudflare** (2026-11-12, two throwaway Workers, `cf` `1.0.0-beta.31`): the config that the script
  writes, the custom domain, the headers and redirects, the 404 page, the `workers.dev` address staying off, and
  Access on the Worker answering `302` on every path, also across a new version.
- **Run for real here:** the dry run, every gate before the upload, `cf`'s own dry run, and the check that reads back
  the Worker config that `cf` built. The site's own files were also served in a local Worker runtime and
  opened in a browser: the library at `/docs` beside the `docs/` folder, the viewer under its security policy with no
  violation, and the 404 page at a deep path.
- **Run only against stand-ins for `cf` and `curl`:** the script's upload, its check for a newer deployment, and its
  `302` check. The script as a whole has not yet deployed a real site.
- **The archive cut** (`scripts/shipped-assets.py`) was run in the script's dry run here, and its rule was measured
  on a private corpus in a dry run: 564 of 11,645 archive files shipped. A site has not yet been deployed with it.
- **Not measured:** a signed-in session through Access, and a zone other than the one used.

`cf` is the only Cloudflare tool the template runs: the dry run, the upload, the deployments list, the Access
application and the sign-in all go through it, and there is no `package.json`. `cf dev` is not used: it needs a dev
server package installed in the project. To look at the site before a deploy, serve the repo root with Python (see
the table above); that shows the pages, not the headers or the redirects.

An earlier version deployed to Cloudflare Pages. It is the git tag `pages-version`.

## Installed skills, not copied

Seven skills in this repo are specific to its method. They call general skills that you install for your user
and that stay installed. With `npx skills add <source>`:

| Skill | Source | Used for |
|---|---|---|
| `archify` | `tt-a1i/archify` | Architecture, flow and sequence diagrams for `share-report` |
| `architecture-diagram` | `cocoon-ai/architecture-diagram-generator` | Dark-themed system diagrams |
| `ppt-master`, the full skill | `hugohe3/ppt-master` | Generating a new deck from a document, and any slide that uses an icon. The copy in this repo covers editing and export only |

Check each source's licence before you copy a skill into a repo that you share.

Six skills from outside are copied in, because this repo's skills depend on them: `ppt-master`, trimmed to its
scripts; four HyperFrames skills; and `browser-harness`. Each folder has a `SOURCE.md` with its upstream commit. The
first that was copied is `browser-harness`
(`.agents/skills/browser-harness/`, MIT, from [browser-use/browser-harness](https://github.com/browser-use/browser-harness)
at one commit, which `SOURCE.md` there records). The skill tells the agent how to drive your own Chrome over CDP. It
does not install the `browser-harness` command: install that once for your user, following `references/install.md` in
that folder. `check-out` uses it for sources that render in the client, and `share-report` for the visual check.

To update a copied skill:

```bash
python3 -I scripts/update-skills.py --check   # is the copy behind upstream?
python3 -I scripts/update-skills.py           # fetch the newest upstream commit and rewrite the copy
python3 -I scripts/update-skills.py --scan    # search the skills, rules, hooks and scripts for hidden characters
git diff .agents/skills/                      # read it: a skill is instructions that the agent follows
```

The script never commits, so an upstream change reaches your agent only after you have read it. A zero-width
character, a bidirectional control, a variation selector or a Unicode tag character can hide a line from that
reading, so the script refuses a copy that holds one, and writes nothing of it. To copy in another
skill the same way, add one entry to `VENDORED` at the top of the script.

## Left out on purpose

- **Search at a large scale.** The hub's search loads the text of every doc as one file. That is fine for some
  hundreds of docs. Past that, replace `search-index.json` with a real search index.
- **A second site.** A public room for outside readers needs its own Worker, its own deploy script and a build
  step that resolves every `[FILL]` marker.
- **Sound in the example video.** The example is nine seconds of type with no voice or music. A voice needs a
  provider and a key of yours; the `media-use` skill covers it.
- **Deck galleries on the site.** A published deck is listed on the hub as a file to download. Showing its slides as
  pages needs the finalized SVGs in the dist, which the deploy script does not ship.
- **An issue board.** Add one when you need it.

## Licence

MIT. See `LICENSE`. The copied skills keep their own licences and copyrights, in the `LICENSE` file of each folder:
`.agents/skills/browser-harness/` (MIT, Browser Use), `.agents/skills/ppt-master/` (MIT, Hugo He, with the sponsor
files that its own integrity check requires), and the four HyperFrames skills (Apache-2.0, HeyGen).
