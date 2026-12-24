#!/usr/bin/env python3
"""Contact sheets of the KiteOS icon theme, to judge the drawings by eye.

    python3 artwork/icons/contact-sheet.py THEME_DIR OUT_PREFIX [--only TEXT] [--cols N]

writes OUT_PREFIX-<set>-grey.png and -white.png for each set (apps, places,
devices, mimetypes, and the symbolic directories). Every icon is shown at 16,
24, 32, 48 and 96 px, and its 16 px picture again four times enlarged, pixel for
pixel, because that is where a drawing goes muddy first.

Needs rsvg-convert (librsvg2-bin) and Pillow (python3-pil); the test rig has
both. Aliases are skipped: they are the same pictures.
"""
import argparse
import io
import os
import subprocess
import sys

from PIL import Image, ImageDraw

SIZES = (16, 24, 32, 48, 96)       # 16-48 first: scale 1 at 1366 x 768 is the main case
PAD = 8
BACKGROUNDS = {"grey": (233, 236, 240), "white": (255, 255, 255)}
INK = (60, 66, 74)


def render(path, size):
    png = subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), path],
                         check=True, capture_output=True).stdout
    return Image.open(io.BytesIO(png)).convert("RGBA")


def sheet(files, background, cols):
    cell_w = sum(SIZES) + 64 + PAD * (len(SIZES) + 2)
    cell_h = max(SIZES) + 14 + PAD * 2
    rows = (len(files) + cols - 1) // cols
    img = Image.new("RGB", (cols * cell_w, rows * cell_h), background)
    draw = ImageDraw.Draw(img)
    for i, path in enumerate(files):
        x0, y0 = (i % cols) * cell_w, (i // cols) * cell_h
        x = x0 + PAD
        for s in SIZES:
            pic = render(path, s)
            img.paste(pic, (x, y0 + PAD + (max(SIZES) - s) // 2), pic)
            if s == 16:
                big = pic.resize((64, 64), Image.NEAREST)
                img.paste(big, (x0 + cell_w - 64 - PAD, y0 + PAD + 16), big)
            x += s + PAD
        name = os.path.basename(path)[:-4].replace("-symbolic", "")
        draw.text((x0 + PAD, y0 + cell_h - 14), name, fill=INK)
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("theme")
    ap.add_argument("prefix")
    ap.add_argument("--only", default="", help="only directories or names containing this text")
    ap.add_argument("--cols", type=int, default=5)
    ap.add_argument("--rows", type=int, default=9, help="rows per picture; a longer set gets several pictures")
    args = ap.parse_args()
    for group in ("scalable", "symbolic"):
        base = os.path.join(args.theme, group)
        for ctx in sorted(os.listdir(base)) if os.path.isdir(base) else []:
            d = os.path.join(base, ctx)
            files = sorted(os.path.join(d, n) for n in os.listdir(d)
                           if n.endswith(".svg") and not os.path.islink(os.path.join(d, n)))
            files = [p for p in files if args.only in p.replace(os.sep, "/")]
            per = args.cols * args.rows
            for part, start in enumerate(range(0, len(files), per), 1):
                chunk = files[start:start + per]
                tag = ("sym-" if group == "symbolic" else "") + ctx + (f"-{part}" if len(files) > per else "")
                for bg, colour in BACKGROUNDS.items():
                    out = f"{args.prefix}-{tag}-{bg}.png"
                    sheet(chunk, colour, args.cols).save(out)
                    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
