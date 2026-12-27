#!/usr/bin/python3
"""A screen recording that ends as with a power cut: two pieces, the second one cut, and what is found of it afterwards.
The real wf-recorder, killed, while a film plays (it takes a picture when the screen changes). Prints into fake/cut.txt."""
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
said = []
for n, (seconds, stop) in enumerate(((3, "terminate"), (9, "kill")), 1):
    said.append(open("%s/said-%d" % (os.environ["HOME"], n), "w+"))
    run = subprocess.Popen(screenrec.guarded(screenrec.piped(screenrec.recorder_command(screenrec.piece_name(parts, n)))), stdout=said[-1], stderr=said[-1])
    grown = []
    for _second in range(seconds):
        time.sleep(1)
        grown.append(os.path.getsize(screenrec.piece_name(parts, n)) if os.path.exists(screenrec.piece_name(parts, n)) else -1)
    said[-1].write(str(grown))
    getattr(run, stop)()
    try:
        run.wait(5)
    except subprocess.TimeoutExpired:           # it waits for the next picture
        run.kill()
        run.wait()
    screenrec.settled(screenrec.piece_name(parts, n))
for path in [*glob.glob(parts + "/*"), parts]:
    os.utime(path, (1000000000, 1000000000))
sizes = [os.path.getsize(p) for p in sorted(glob.glob(parts + "/*"))]
found = screenrec.rescue(folder)


def seconds(path):
    """How long PATH plays; what is in it goes through a demuxer, nothing is decoded."""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    pipe = Gst.parse_launch('filesrc location="%s" ! qtdemux ! h264parse ! fakesink' % path)
    pipe.set_state(Gst.State.PAUSED)
    pipe.get_state(10 * Gst.SECOND)
    ok, length = pipe.query_duration(Gst.Format.TIME)
    pipe.set_state(Gst.State.NULL)
    return length / Gst.SECOND if ok else 0


with open(os.path.join(os.environ["HOME"], "fake", "cut.txt"), "w", encoding="utf-8") as f:
    f.write("%s\n%s\n%s\n" % (sizes, found, " ".join("plays %d s" % seconds(p) for p in found)))
    for one in said:
        one.seek(0)
        f.write(one.read()[-300:])
