"""What somebody's home may hold, long and awkward names above all. Standard
library and Pillow only; sound and film are made with GStreamer's or numpy-free tools."""
import math
import os
import struct
import time
import wave

LONG = "Quarterly report on the reimbursement of outpatient claims for the third quarter, final version (corrected) - copy 2"
SOLID = "IMG_20261225_143522_HDR_PANO_burst0001_cover_edited_final_FINAL_v2_exported_for_print"


def fill(home):
    def put(name, data=b"text\n"):
        path = os.path.join(home, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    # the settings an account has after its first login
    put(".config/gtk-3.0/gtk.css", b'@import url("/usr/share/kite/shell/gtk-apps.css");\n')
    put(".config/kite/setup-done", b"")
    for name in ("notes.txt", "Shopping list.txt", LONG + ".txt", SOLID + ".txt", "Straße, naïve café – 日本語のファイル名 🪁.txt"):
        put("Documents/" + name, ("A line of text, %s\n" % name).encode() * 40)
    put("Documents/long line.txt", b"word " * 4000 + b"\n" + b"x" * 6000 + b"\n")
    put("Documents/script.sh", b"#!/bin/sh\necho hello\n")
    put("Documents/" + LONG[:60] + "/inside.txt")
    put("Documents/Empty folder/.keep")
    for n in range(300):
        put("Documents/Many files/File number %03d.txt" % n)
    put("Downloads/" + SOLID + ".zip", b"PK\5\6" + b"\0" * 18)
    put("Desktop/Read me.txt")
    put("Desktop/" + LONG + ".txt")
    try:
        from PIL import Image, ImageDraw
        for n, (name, size) in enumerate((("Kites.jpg", (1600, 1000)), ("Upright.jpg", (900, 1600)), (SOLID + ".jpg", (2400, 600)), ("Small.png", (48, 48)))):
            picture = Image.new("RGB", size)
            draw = ImageDraw.Draw(picture)
            for y in range(0, size[1], 4):
                draw.rectangle((0, y, size[0], y + 4), fill=(60 + 40 * n, 90 + y * 120 // size[1], 200 - y * 90 // size[1]))
            draw.ellipse((size[0] // 3, size[1] // 4, size[0] // 3 * 2, size[1] // 4 * 3), fill=(250, 200, 80))
            path = put("Pictures/" + name)
            picture.save(path)
    except ImportError:
        pass
    for n, title in enumerate(("Tone one", LONG[:90])):
        path = put("Music/An artist with quite a long name and his very large orchestra/%s.wav" % title)
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i * (0.06 + 0.02 * n)))) for i in range(22050 * 20)))
    os.utime(os.path.join(home, "Documents/notes.txt"), (time.time() - 86400 * 400,) * 2)
