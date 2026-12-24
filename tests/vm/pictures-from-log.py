#!/usr/bin/python3
"""gh run view <id> --log | tests/vm/pictures-from-log.py <folder>: the
screenshots a run of the Image workflow printed (pictures-to-log.py)."""
import base64
import os
import re
import sys

os.makedirs(sys.argv[1], exist_ok=True)
name, text = None, []
for line in sys.stdin:
    m = re.search(r"PICTURE-BEGIN ([\w-]+)\s*$", line)
    if m:
        name, text = m[1], []
    elif name and (m := re.search(r"PICTURE ([A-Za-z0-9+/=]+)\s*$", line)):
        text.append(m[1])
    elif name and "PICTURE-END" in line:
        path = os.path.join(sys.argv[1], name + ".webp")
        with open(path, "wb") as f:
            f.write(base64.b64decode("".join(text)))
        print(path)
        name = None
