#!/usr/bin/env python3
"""Another program than the test's own: an app that has nothing to do with the
one in front, or one in a sandbox. It does what the test writes to it, one
line of Python at a time (scenes.Stranger).

    stranger.py FOLDER
"""
import os
import sys

import puppet as P


def main():
    if os.fork():
        os._exit(0)                 # nobody's child: what the app in front starts itself may come to the front
    sys.unraisablehook = lambda _e: None
    names = {"P": P, "out": sys.argv[1]}
    print(os.getpid(), flush=True)
    for line in sys.stdin:
        try:
            try:
                said = eval(line, names)
            except SyntaxError:
                said = exec(line, names)
            if "c" in names:
                names["c"].sync()
        except Exception as e:
            said = "%s: %s" % (type(e).__name__, e)
        print(repr(said) if isinstance(said, (int, str, list, tuple, dict, bool, type(None))) else "None", flush=True)


main()
