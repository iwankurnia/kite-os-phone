#!/usr/bin/python3
"""Stands in for the phone's shell (the film's puppets, tests/film/puppet.py): Home,
the shades and a lock screen in plain colours. Reads one word a line: lock,
unlock, quit."""
import select
import subprocess
import sys

sys.path.insert(0, "/test/kw/tests/film")
import puppet as P  # noqa: E402

try:
    c = P.Client("/tmp/puppet")
except subprocess.CalledProcessError as e:
    subprocess.run(e.cmd)               # once more, to hear why
    raise
home = P.Layer(c, "home", "background", "home")
home.draw(P.home(360, 740, []))
bar = P.Layer(c, "kite-statusbar", "top", size=(0, 36), anchor=1 | 4 | 8)
bar.draw(P.plain(360, 36, (0, 0, 0), 0), opaque=False)
shades = [P.Layer(c, "shade-" + side, "top", "shade_" + side) for side in ("left", "right")]
for shade in shades:
    shade.draw(P.app(360, 740, (60, 200, 210)))
print("ready", flush=True)
while True:
    c.display.flush()
    ready, _, _ = select.select([sys.stdin, c.display.get_fd()], [], [])
    if sys.stdin in ready:
        word = sys.stdin.readline().strip()
        if word == "lock":
            c.lock(P.app(360, 740, (240, 240, 240)))
        elif word == "unlock":
            c.unlock()
        else:
            break
        print(word, flush=True)
    else:
        c.sync()
