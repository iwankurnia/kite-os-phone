#!/usr/bin/python3
"""A screen recording that ends as with a power cut, twice (two pieces, the second one cut), and what is found of it
afterwards: the real wf-recorder, killed. Prints into fake/cut.txt."""
import glob
import os
import subprocess
import sys
import time

sys.path.insert(0, "/usr/lib/kite/apps")
from kiteapps import screenrec  # noqa: E402

screenrec.SMALL = (720, 20)
folder = screenrec.videos_dir()
target = screenrec.unique_name(folder)
parts = screenrec.parts_dir(target)
os.makedirs(parts)
for n, (seconds, signal) in enumerate(((4, "-INT"), (9, "-KILL")), 1):
    run = subprocess.Popen(screenrec.recorder_command(screenrec.piece_name(parts, n)))
    time.sleep(seconds)
    subprocess.run(["kill", signal, str(run.pid)], check=True)
    run.wait()
for path in [*glob.glob(parts + "/*"), parts]:
    os.utime(path, (1000000000, 1000000000))
sizes = [os.path.getsize(p) for p in sorted(glob.glob(parts + "/*"))]
found = screenrec.rescue(folder)
words = subprocess.run(["gst-discoverer-1.0", *found], capture_output=True, text=True).stdout if found else ""
with open(os.path.join(os.environ["HOME"], "fake", "cut.txt"), "w", encoding="utf-8") as f:
    f.write("%s\n%s\n%s\n" % (sizes, found, words))
