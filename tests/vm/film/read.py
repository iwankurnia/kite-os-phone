#!/usr/bin/python3
"""read.py OUTDIR : the film's phases. Runs of pictures of one kind are one line: from, to, how long, what."""
import sys
d = sys.argv[1]; rows = []; t0 = 0
marks = []
for l in open(d + "/film.tsv"):
    l = l.rstrip("\n")
    if l.startswith("t0"): t0 = float(l.split()[1]); continue
    f = l.split("\t")
    if len(f) < 8:
        rows.append((int(f[0]) if f[0].isdigit() else None, "END " + l, "", 0)); continue
    ms, w, h, mean, black, most, diff, name = int(f[0]), f[1], f[2], f[3], float(f[4]), float(f[5]), float(f[6]), f[7]
    lum = sum(int(mean[i:i+2], 16) for i in (0, 2, 4)) / 3
    kind = "BLACK" if black > .9995 else "ONE COLOUR " + mean if most > .995 else "dark with something" if black > .9 else "picture"
    rows.append((ms, "%s %sx%s" % (kind, w, h), name, diff))
try:
    for l in open(d + "/marks"):
        a, b = l.rstrip("\n").split(" ", 1); marks.append((int((float(a) - t0) * 1000), b))
except FileNotFoundError: pass
out = []
i = 0
while i < len(rows):
    j = i
    while j + 1 < len(rows) and rows[j + 1][1] == rows[i][1]: j += 1
    end = rows[j + 1][0] if j + 1 < len(rows) and rows[j + 1][0] is not None else rows[j][0]
    if rows[i][0] is not None:
        out.append((rows[i][0], "%8.2f s  %6.2f s  %-34s %3d pictures  %s" % (rows[i][0] / 1000, ((end or rows[i][0]) - rows[i][0]) / 1000, rows[i][1], j - i + 1, rows[i][2] + (" .. " + rows[j][2] if j > i else ""))))
    i = j + 1
for m in marks: out.append((m[0], "%8.2f s  ------ %s" % (m[0] / 1000, m[1])))
for _, l in sorted(out, key=lambda x: x[0]): print(l)
