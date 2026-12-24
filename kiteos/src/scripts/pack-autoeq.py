#!/usr/bin/python3
"""Pack AutoEq's headphone corrections into one small file for kite-shell.

AutoEq (github.com/jaakkopasanen/AutoEq, MIT licence, Jaakko Pasanen) has a
parametric correction for thousands of headphones, often from several
measurers. This keeps one correction per model, from the most trusted
measurer that has it, and writes

    packages/kite-shell/usr/share/kite/audio/headphones.tsv.gz
    packages/kite-shell/usr/share/kite/audio/headphones.LICENSE

One line per model, tab-separated:
    name  form  source  preamp  filters
where form is over-ear / in-ear / earbud, preamp is in dB and filters is
"TYPE FREQ GAIN Q" joined by commas (TYPE PK, LSC or HSC).

Getting the data without the 4 GB repository (only the text files):
    git clone --depth 1 --filter=blob:none --no-checkout \\
        https://github.com/jaakkopasanen/AutoEq.git autoeq
    cd autoeq
    git sparse-checkout set --no-cone '/results/**/*ParametricEQ.txt' \\
        /results/INDEX.md /LICENSE
    git checkout master
Then: scripts/pack-autoeq.py <path to autoeq>
"""
import gzip
import os
import re
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "packages", "kite-shell", "usr", "share", "kite", "audio")

# Most trusted first (AutoEq's own preference: measurement rigs that match
# the target best), then everyone else in alphabetical order.
TRUSTED = ("oratory1990", "crinacle", "Rtings", "Innerfidelity", "Headphone.com Legacy")

LINE = re.compile(r"^- \[(?P<name>.+?)\]\(\./(?P<path>[^)]+?)\) by (?P<source>.+?)(?: on .+)?$")
FILTER = re.compile(r"Filter \d+: ON (PK|LSC|HSC) Fc ([\d.]+) Hz Gain (-?[\d.]+) dB Q ([\d.]+)")
PREAMP = re.compile(r"Preamp: (-?[\d.]+) dB")


def rank(source):
    return (TRUSTED.index(source), "") if source in TRUSTED else (len(TRUSTED), source.casefold())


def form_of(path):
    folder = path.lower()
    if "earbud" in folder:
        return "earbud"
    if "in-ear" in folder:
        return "in-ear"
    return "over-ear"


def parse_eq(text):
    m = PREAMP.search(text)
    filters = ["%s %g %g %g" % (t, float(f), float(g), float(q)) for t, f, g, q in FILTER.findall(text)]
    return (float(m.group(1)) if m else 0.0), filters


def entries(root):
    """(name, form, source, folder) for every line of results/INDEX.md."""
    with open(os.path.join(root, "results", "INDEX.md"), encoding="utf-8") as f:
        for line in f:
            m = LINE.match(line.strip())
            if m:
                path = urllib.parse.unquote(m.group("path"))
                source = path.split("/")[0]
                yield m.group("name"), form_of(path), source, os.path.join(root, "results", path)


def pack(root):
    best = {}
    for name, form, source, folder in entries(root):
        key = name.casefold()
        if key in best and rank(best[key][2]) <= rank(source):
            continue
        eq = os.path.join(folder, os.path.basename(folder) + " ParametricEQ.txt")
        try:
            with open(eq, encoding="utf-8") as f:
                preamp, filters = parse_eq(f.read())
        except OSError:
            continue
        if filters:
            best[key] = (name, form, source, preamp, filters)
    rows = sorted(best.values(), key=lambda r: r[0].casefold())
    text = "".join("%s\t%s\t%s\t%g\t%s\n" % (n, fm, s, p, ",".join(fl)) for n, fm, s, p, fl in rows)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "headphones.tsv.gz"), "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as z:   # same bytes every run
            z.write(text.encode("utf-8"))
    with open(os.path.join(root, "LICENSE"), encoding="utf-8") as f:
        licence = f.read()
    with open(os.path.join(OUT, "headphones.LICENSE"), "w", encoding="utf-8") as f:
        f.write("headphones.tsv.gz: headphone corrections from AutoEq\n"
                "(https://github.com/jaakkopasanen/AutoEq), packed by scripts/pack-autoeq.py.\n\n" + licence)
    return len(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    print("%d headphones packed" % pack(sys.argv[1]))
