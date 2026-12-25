#!/usr/bin/python3
"""with.py NAME=VALUE ... PROGRAM [ARGUMENT ...]: a program with settings of its own
for a picture (the test camera, a memory card that is not there: patch=MODULE
runs tests/mobile/data/MODULE.py before the program)."""
import os
import re
import runpy
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
words = sys.argv[1:]
patches = []
while words and "=" in words[0]:
    name, _, value = words.pop(0).partition("=")
    if name == "patch":
        patches.append(value)
    else:
        os.environ[name] = value
program = shutil.which(words[0])
with open(program, encoding="utf-8", errors="replace") as f:
    text = f.read()
if "python" not in text.split("\n", 1)[0]:
    program = re.findall(r'(/usr/lib/kite/\S+) "\$@"\s*$', text)[-1]
sys.argv = [program, *words[1:]]
sys.path[0] = os.path.dirname(os.path.realpath(program))
for patch in patches:
    runpy.run_path(os.path.join(HERE, patch + ".py"))
runpy.run_path(program, run_name="__main__")
