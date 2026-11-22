#!/usr/bin/env python3
"""Cases for shipped-assets.py: python3 -I scripts/test-shipped-assets.py (exit 1 on any wrong verdict).
One case for each kind of reference, and one for each thing that must NOT make a file ship."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

TOOL = str(pathlib.Path(__file__).with_name("shipped-assets.py"))
T = "docs/assets/t"
SHIP = {
    "a-link.png": "a Markdown link",
    "b-image.png": "a Markdown image",
    "c-span.txt": "the full path in a code span",
    "d-attr.png": "an HTML attribute in a report",
    "e-string.mp3": "a quoted string in a script",
    "f g.pdf": "an encoded space and a fragment",
    "page.html": "a link to an archive page",
    "raw.png": "a link out of a shipped archive page",
    "i-origin.png": "a full address on the site",
    "k-angle (1).png": "a Markdown link in angle brackets",
    "l-json.png": "a JSON value",
    "q space.png": "a quoted attribute with a space",
    "SNAPSHOT.txt": "the full path of the inventory",
    "notes.md": "a link to an archive Markdown file",
}
STAY = {
    "h-inventory.html": "named only by a shipped SNAPSHOT.txt, which is plain text",
    "j-foreign.png": "named only by another site's address",
    "n-none.png": "named by nothing",
    "o-from-dropped.png": "named only by an archive page that does not ship",
    "p-dropped.html": "an archive page that nothing names",
    "r-from-md.png": "named only by an archive Markdown file, which md.html never renders",
}
FOLDER_ONLY = "docs/assets/t2/only-the-folder-is-named.png"


def build(root):
    def put(path, text="x"):
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as handle:
            handle.write(text)

    for name in list(SHIP) + list(STAY):
        put(f"{T}/{name}")
    put(FOLDER_ONLY)
    put(f"{T}/page.html", '<img src="raw.png">')
    put(f"{T}/SNAPSHOT.txt", "docs/assets/t/h-inventory.html sha256 00\n")
    put(f"{T}/p-dropped.html", '<img src="o-from-dropped.png">')
    put(f"{T}/notes.md", "![x](r-from-md.png)")
    put("docs/canon/d.md", "\n".join([
        "[a](../assets/t/a-link.png) ![b](../assets/t/b-image.png) and `docs/assets/t/c-span.txt`.",
        "[f](../assets/t/f%20g.pdf#page=2) [page](../assets/t/page.html) `docs/assets/t/SNAPSHOT.txt`",
        "https://docs.example.com/docs/assets/t/i-origin.png and https://other.example/docs/assets/t/j-foreign.png",
        "[k](<../assets/t/k-angle (1).png>) [n](../assets/t/notes.md) The archive folder is `docs/assets/t2/`.",
    ]))
    put("reports/p.html", '<img src="../docs/assets/t/d-attr.png"><img src="../docs/assets/t/q space.png">'
        "<script>const a = new Audio('docs/assets/t/e-string.mp3');</script>")
    put("reports/p.json", json.dumps({"shot": "../docs/assets/t/l-json.png"}))


def run(root, *args):
    out = subprocess.run([sys.executable, "-I", TOOL, root, *args], capture_output=True, text=True, check=True).stdout
    return set(out.splitlines())


bad = 0
with tempfile.TemporaryDirectory() as root:
    build(root)
    got = run(root, "--site", "https://docs.example.com")
    for name, what in SHIP.items():
        if f"{T}/{name}" not in got:
            bad += 1
            print(f"WRONG: stays out, must ship ({what}): {name}")
    for name, what in STAY.items():
        if f"{T}/{name}" in got:
            bad += 1
            print(f"WRONG: ships, must stay out ({what}): {name}")
    if FOLDER_ONLY in got:
        bad += 1
        print("WRONG: a folder name made its file ship")
    if len(got) != len(SHIP):
        bad += 1
        print(f"WRONG: {len(got)} files ship, want {len(SHIP)}: {sorted(got)}")
    # --tops limits what is read: without reports/, the three files that only a report names stay out.
    narrowed = run(root, "--site", "https://docs.example.com", "--tops", "docs", "no-such-folder")
    if len(narrowed) != len(SHIP) - 4:
        bad += 1
        print(f"WRONG: with --tops docs, {len(narrowed)} files ship, want {len(SHIP) - 4}")
    # --cut removes the rest, prints it, and leaves a tree on which the rule gives the same answer.
    cut = run(root, "--site", "https://docs.example.com", "--cut")
    left = {os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(os.path.join(root, "docs/assets")) for f in fs}
    if left != got or len(cut) != len(STAY) + 1 or run(root, "--site", "https://docs.example.com") != got:
        bad += 1
        print(f"WRONG: after --cut, {len(left)} files are left and {len(cut)} were printed")
print(f"{len(SHIP)} must ship, {len(STAY) + 1} must stay out, {bad} wrong")
sys.exit(1 if bad else 0)
