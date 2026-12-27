#!/usr/bin/python3
"""sheet.py OUT.png DIR NAME [NAME ...] : pictures side by side, their times under them."""
import sys
from PIL import Image, ImageDraw
out, d, names = sys.argv[1], sys.argv[2], sys.argv[3:]
W, H, C = 330, 186, 4
R = -(-len(names) // C); s = Image.new("RGB", (C * (W + 6), R * (H + 20)), (120, 120, 120)); g = ImageDraw.Draw(s)
for i, n in enumerate(names):
    p = Image.open("%s/%s.png" % (d, n)).convert("RGB"); p.thumbnail((W, H)); x, y = i % C * (W + 6), i // C * (H + 20)
    s.paste(p, (x, y)); g.text((x + 4, y + H + 4), "%.2f s" % (int(n.split("-")[1]) / 1000), fill=(255, 255, 255))
s.save(out)
