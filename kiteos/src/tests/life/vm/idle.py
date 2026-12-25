#!/usr/bin/python3
"""A program that keeps the screen on, and one that says whether that counts:

    idle.py window NAME     a window with an idle inhibitor (a video)
    idle.py watch           writes "idle" or "back" to /tmp/life/idle: nobody has
                            touched anything for a second, and nobody keeps it on"""
import importlib
import os
import subprocess
import sys

sys.path.insert(0, "/test/kw/tests/film")
import puppet as P  # noqa: E402

what = sys.argv[1]
folder = "/tmp/puppet-idle-" + what
c = P.Client(folder)
XML = "/usr/share/wayland-protocols/"
subprocess.run([sys.executable, "-m", "pywayland.scanner", "-i", "/usr/share/wayland/wayland.xml",
                XML + "unstable/idle-inhibit/idle-inhibit-unstable-v1.xml", XML + "staging/ext-idle-notify/ext-idle-notify-v1.xml",
                "-o", folder + "/proto"], check=True, stderr=subprocess.DEVNULL)
if what == "window":
    inhibit = importlib.import_module("proto.idle_inhibit_unstable_v1").ZwpIdleInhibitManagerV1
    window = P.Window(c, sys.argv[2])
    window.draw(P.app(360, 740, (180, 60, 200)))
    keeps = c._bind(inhibit, 1).create_inhibitor(window.surface)
else:
    notifier = c._bind(importlib.import_module("proto.ext_idle_notify_v1").ExtIdleNotifierV1, 1)

    def say(word):
        with open("/tmp/life/idle.new", "w") as f:
            f.write(word)
        os.replace("/tmp/life/idle.new", "/tmp/life/idle")
    say("back")
    note = notifier.get_idle_notification(1000, c.seat)
    note.dispatcher["idled"] = lambda _n: say("idle")
    note.dispatcher["resumed"] = lambda _n: say("back")
c.display.flush()
while c.display.dispatch(block=True) != -1:
    c.display.flush()
