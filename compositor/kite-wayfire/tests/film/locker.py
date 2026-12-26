#!/usr/bin/env python3
"""A lock screen in a program of its own, to be killed (scenes.lock_page_dies): locker.py FOLDER"""
import sys

import puppet as P
from film import H, W

c = P.Client(sys.argv[1])
c.lock()
c.lock_page.draw(P.plain(W, H, (50, 80, 200)))
print("locked", flush=True)
while True:
    c.sync()
    if c.display.dispatch(block=True) < 0:
        break
