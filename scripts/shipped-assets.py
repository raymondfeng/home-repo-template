#!/usr/bin/env python3
"""Which files under docs/assets/ ship with the site: only the ones that a shipped file names.

docs/assets/ holds the raw captures behind the reads. All of them stay in git, because check-quotes.py reads them.
Most are never opened from a page, and one Worker version has a limit on files. So deploy.sh keeps an archive file
in the dist only if a shipped file holds its exact path.

    python3 -I scripts/shipped-assets.py <root>                  print the archive files that ship, one per line
    python3 -I scripts/shipped-assets.py <root> --cut            remove the others from <root>, and print those
    python3 -I scripts/shipped-assets.py <root> --tops a b ...   read only these top-level names of <root>
    python3 -I scripts/shipped-assets.py <root> --site <url>     also read <url>/docs/assets/... as a path

<root> is the dist, or a checkout whose shipped part is named by --tops.

A reference is any string in a shipped text file that resolves to the exact path of an archive file: a Markdown link
or image, an HTML attribute, a quoted string in a script or a JSON file, or the bare path in prose. The path may be
relative to the file or start at the root. Matching is exact, so a string that only looks like a path adds nothing.
A folder name is not a reference. A reference from a shipped archive page (HTML or SVG) to another archive file
counts. A SNAPSHOT.txt lists every file of its folder as plain text, and a reader cannot follow it: it pulls in
nothing.

A page that builds a path in JavaScript is invisible to this matcher. Name those files or folders in KEEP.
"""
import os
import posixpath
import re
import sys
from urllib.parse import unquote

ASSETS = "docs/assets/"
# Archive files or folders (a trailing slash) that ship without a reference in a file. Give the page that needs each.
KEEP = []
TEXT = re.compile(r"\.(md|markdown|html?|json|js|mjs|svg|css|txt|ya?ml)$", re.I)
LINKED = re.compile(r"\.(html?|svg)$", re.I)   # archive files whose references a reader can follow
PATTERNS = [
    (re.compile(r"\]\(<([^>\n]+)>"), None),                       # [x](<path with spaces>)
    (re.compile(r"\]\(\s*((?:[^()\s]|\([^()\s]*\))+)"), None),    # [x](path), one level of ( ) inside
    (re.compile(r"^\s*\[[^\]\n]+\]:\s*(\S+)", re.M), None),       # [x]: path
    (re.compile(r"`([^`\n]+)`"), lambda s: s.strip().rstrip("/")),
    (re.compile(r'"([^"\n]+)"'), None),
    (re.compile(r"'([^'\n]+)'"), None),
    (re.compile(r"([^\s\"'`<>()\[\]{}|\\^,;]+)"), lambda s: re.sub(r"[.:!?*]+$", "", s) if "/" in s else ""),
]


def candidates(text):
    """Every string in a text that could be a path. Generous on purpose: only an exact match counts."""
    for pattern, clean in PATTERNS:
        for m in pattern.finditer(text):
            s = clean(m.group(1)) if clean else m.group(1)
            if s and len(s) < 600:
                yield s


def resolutions(cand, source, site):
    """The paths that one candidate string could mean, when the file `source` holds it."""
    c = cand.strip()
    if site and c.startswith(site + "/"):
        c = c[len(site):]
    if re.match(r"[a-z][a-z0-9+.-]*:", c, re.I) or c.startswith("//"):
        return set()
    variants = {c, c.split("#")[0], c.split("?")[0], re.split(r"[?#]", c)[0]}
    variants |= {unquote(v) for v in variants}
    forms = set()
    for v in variants:
        if not v:
            continue
        forms.add(posixpath.normpath(v.lstrip("/")))                                      # from the site's root
        if not v.startswith("/"):
            forms.add(posixpath.normpath(posixpath.join(posixpath.dirname(source), v)))   # from the file's folder
    return forms


def walk(root, tops):
    names = tops if tops else sorted(os.listdir(root))
    for top in names:
        path = os.path.join(root, top)
        if os.path.isfile(path):
            yield top
        for folder, _, files in os.walk(path):
            for name in files:
                yield os.path.relpath(os.path.join(folder, name), root).replace(os.sep, "/")


def compute(root, tops=None, site="", keep=KEEP):
    """Return (shipped, dropped): the archive files under root that ship, and the ones that stay out."""
    files = sorted(set(walk(root, tops)))
    assets = {p for p in files if p.startswith(ASSETS)}
    shipped, queue = set(), []

    def ship(path):
        if path in assets and path not in shipped:
            shipped.add(path)
            queue.append(path)

    def scan(source):
        if not (LINKED if source.startswith(ASSETS) else TEXT).search(source):
            return
        with open(os.path.join(root, source), encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        for cand in candidates(text):
            for path in resolutions(cand, source, site):
                ship(path)

    for entry in keep:
        for path in assets:
            if path.startswith(entry) if entry.endswith("/") else path == entry:
                ship(path)
    for path in files:
        if not path.startswith(ASSETS):
            scan(path)
    while queue:   # references out of shipped archive pages
        scan(queue.pop())
    return sorted(shipped), sorted(assets - shipped)


def main(argv):
    if not argv or argv[0].startswith("-"):
        sys.exit("usage: shipped-assets.py <root> [--cut] [--site <url>] [--tops <name> ...]")
    root, rest = argv[0], argv[1:]
    cut = "--cut" in rest
    site = rest[rest.index("--site") + 1].rstrip("/") if "--site" in rest else ""
    tops = rest[rest.index("--tops") + 1:] if "--tops" in rest else None
    if tops is not None:
        tops = [t for t in tops if os.path.exists(os.path.join(root, t))]
    shipped, dropped = compute(root, tops, site)
    if cut:
        for path in dropped:
            os.remove(os.path.join(root, path))
        for folder, _, _ in os.walk(os.path.join(root, ASSETS), topdown=False):
            if not os.listdir(folder):
                os.rmdir(folder)
    sys.stdout.write("".join(p + "\n" for p in (dropped if cut else shipped)))


if __name__ == "__main__":
    main(sys.argv[1:])
