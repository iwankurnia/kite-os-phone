#!/usr/bin/python3
"""Print the screenshots of a folder as text, small enough for a job's log.
tests/vm/pictures-from-log.py makes files of them again."""
import base64
import glob
import io
import os
import sys

from PIL import Image

for path in sorted(glob.glob(os.path.join(sys.argv[1], "*.png"))):
    picture = Image.open(path).convert("RGB")
    picture.thumbnail((648, 1332))
    data = io.BytesIO()
    picture.save(data, "WEBP", quality=70, method=6)
    text = base64.b64encode(data.getvalue()).decode()
    print("PICTURE-BEGIN %s" % os.path.basename(path)[:-4])
    for i in range(0, len(text), 1000):
        print("PICTURE " + text[i:i + 1000])
    print("PICTURE-END")
