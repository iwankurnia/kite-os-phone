#!/usr/bin/python3
"""Made-up files for the pictures of the media and tool apps, in $HOME:
media.py PART ... (folders, photos, recent, trash, shares, many, music, video,
notes, notes_open, text, recordings, interrupted). All names and pictures are invented here."""
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import time
import wave

HOME = os.environ["HOME"]
CONFIG = os.environ.get("XDG_CONFIG_HOME", HOME + "/.config")
DATA = os.environ.get("XDG_DATA_HOME", HOME + "/.local/share")
STATE = os.environ.get("XDG_STATE_HOME", HOME + "/.local/state")
NOW = time.time()
DAY = 86400.0
PLACES = {"DOCUMENTS": "Documents", "DOWNLOAD": "Downloads", "MUSIC": "Music", "PICTURES": "Pictures", "VIDEOS": "Videos"}


def at(path, days=0.0, size=None, text=None):
    path = path if path.startswith("/") else os.path.join(HOME, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.isdir(path):
        with open(path, "wb") as f:
            if text is not None:
                f.write(text.encode())
            elif size:
                f.truncate(size)
    age(path, days)
    return path


def age(path, days):
    os.utime(path, (NOW - days * DAY, NOW - days * DAY))


def folders():
    for name in PLACES.values():
        os.makedirs(os.path.join(HOME, name), exist_ok=True)
    os.makedirs(CONFIG, exist_ok=True)
    with open(os.path.join(CONFIG, "user-dirs.dirs"), "w", encoding="utf-8") as f:
        f.writelines('XDG_%s_DIR="$HOME/%s"\n' % pair for pair in PLACES.items())
    for name, count, days in (("Kite festival", 14, 1), ("Work", 32, 8), ("Receipts", 8, 23)):
        for n in range(count):
            at("Documents/%s/Sheet %02d.txt" % (name, n + 1), days, 1200 + n)
        age(os.path.join(HOME, "Documents", name), days)
    at("Documents/Flight booking.pdf", 0.05, 240000)
    at("Documents/Weekend plans.md", 1, text="# Weekend in Bandung\n\n- Leave at 06:30\n")
    at("Documents/Budget 2027.ods", 9, 18400)
    at("Documents/Letter to the housing association about the lift.odt", 30, 32100)
    at("Documents/Garden photos.zip", 40, 5400000)
    at("Documents/.hidden notes", 3, 100)
    at("Downloads/Bus timetable.pdf", 0.3, 830000)
    at("Downloads/Knitting pattern.pdf", 4, 1830000)
    at("Notes to self.txt", 2, text="Buy string and tape.\n")


def scene(seed, size=(1200, 900)):
    """A landscape with a kite in it, another one for each SEED."""
    from PIL import Image, ImageDraw, ImageFilter
    r = random.Random(seed)
    w, h = size
    skies = [((70, 140, 220), (200, 226, 246)), ((250, 160, 110), (255, 224, 170)), ((40, 60, 120), (220, 130, 130)),
             ((120, 190, 210), (236, 244, 240)), ((150, 170, 200), (225, 230, 235))]
    top, low = skies[seed % len(skies)]
    image = Image.new("RGB", (1, h))
    for y in range(h):
        t = min(1.0, y / (h * 0.65))
        image.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, low)))
    image = image.resize(size)
    draw = ImageDraw.Draw(image)
    sun = r.randint(int(w * .15), int(w * .85)), r.randint(int(h * .12), int(h * .35))
    draw.ellipse([sun[0] - 50, sun[1] - 50, sun[0] + 50, sun[1] + 50], fill=(255, 244, 214))
    greens = [(96, 150, 96), (60, 120, 84), (34, 84, 62)]
    if seed % 5 == 2:
        greens = [(90, 70, 110), (60, 46, 84), (34, 26, 56)]
    for n, colour in enumerate(greens):
        base, wave_, turn = h * (0.6 + 0.12 * n), h * (0.07 - 0.015 * n), r.random() * 6
        points = [(x, base - math.sin(x / w * (4 + n) + turn) * wave_) for x in range(0, w + 20, 20)]
        draw.polygon([(0, h), *points, (w, h)], fill=colour)
    image = image.filter(ImageFilter.GaussianBlur(1))
    draw = ImageDraw.Draw(image)
    for _ in range(1 + seed % 3):
        x, y, s = r.randint(150, w - 150), r.randint(100, int(h * .45)), r.randint(40, 90)
        colour = r.choice([(227, 72, 80), (250, 190, 60), (60, 120, 220), (160, 90, 200), (40, 170, 150)])
        draw.polygon([(x, y - s), (x + s * .7, y), (x, y + s * 1.3), (x - s * .7, y)], fill=colour)
        draw.line([(x, y - s), (x, y + s * 1.3)], fill=(255, 255, 255), width=3)
        draw.line([(x, y + s * 1.3), (x - s, y + s * 2.4), (x + s * .4, y + s * 3.4)], fill=(255, 255, 255), width=3)
    return image


def photos():
    where = os.path.join(HOME, "Pictures", "Camera")
    os.makedirs(where, exist_ok=True)
    for n in range(26):
        days = [0.1, 0.12, 0.2, 1, 1.1, 2][n] if n < 6 else 20 + n * 3
        path = os.path.join(where, time.strftime("IMG_%Y%m%d_%H%M%S.jpg", time.localtime(NOW - days * DAY - n)))
        if not os.path.exists(path) and len(os.listdir(where)) < 26:
            scene(n, (1200, 900) if n % 4 else (900, 1200)).save(path, quality=85)
            age(path, days)
    path = os.path.join(HOME, "Pictures", "Kite festival.jpg")
    if not os.path.exists(path):
        scene(3, (2016, 1512)).save(path, quality=88)
        age(path, 1)
    path = os.path.join(HOME, "Pictures", "Screenshots", "Screenshot 24 December 2026.png")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        scene(8, (1080, 2220)).save(path)
        age(path, 1)


def recent():
    from xml.sax.saxutils import quoteattr
    from urllib.parse import quote
    os.makedirs(DATA, exist_ok=True)
    rows = []
    for n, (name, kind) in enumerate((("Documents/Flight booking.pdf", "application/pdf"),
                                      ("Pictures/Kite festival.jpg", "image/jpeg"),
                                      ("Documents/Weekend plans.md", "text/markdown"),
                                      ("Downloads/Bus timetable.pdf", "application/pdf"),
                                      ("Documents/Budget 2027.ods", "application/vnd.oasis.opendocument.spreadsheet"))):
        path = os.path.join(HOME, name)
        if not os.path.exists(path):
            continue
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - n * 9 * 3600))
        rows.append('<bookmark href=%s added="%s" modified="%s" visited="%s"><info><metadata owner="http://freedesktop.org">'
                    '<mime:mime-type type="%s"/><bookmark:applications><bookmark:application name="Files" exec="kite-files" '
                    'modified="%s" count="1"/></bookmark:applications></metadata></info></bookmark>' %
                    (quoteattr("file://" + quote(path)), when, when, when, kind, when))
    with open(os.path.join(DATA, "recently-used.xbel"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<xbel version="1.0" '
                'xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks" '
                'xmlns:mime="http://www.freedesktop.org/standards/shared-mime-info">%s</xbel>\n' % "".join(rows))


def trash():
    base = os.path.join(DATA, "Trash")
    for part in ("files", "info"):
        os.makedirs(os.path.join(base, part), exist_ok=True)
    for name, place, days in (("Old shopping list.txt", "Documents", 0.2), ("Blurred.jpg", "Pictures/Camera", 1),
                              ("Draft 3.odt", "Documents/Work", 6)):
        at(os.path.join(base, "files", name), days, 4000)
        with open(os.path.join(base, "info", name + ".trashinfo"), "w", encoding="utf-8") as f:
            f.write("[Trash Info]\nPath=%s/%s/%s\nDeletionDate=%s\n" % (
                HOME, place, name.replace(" ", "%20"), time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(NOW - days * DAY))))


def shares():
    os.makedirs(os.path.join(CONFIG, "gtk-3.0"), exist_ok=True)
    with open(os.path.join(CONFIG, "gtk-3.0", "bookmarks"), "w", encoding="utf-8") as f:
        f.write("smb://attic/photos Family photos\nsftp://garden-server/home Garden server\n")


def many():
    """10,000 files, for the speed of a large folder."""
    where = os.path.join(HOME, "Documents", "Many")
    os.makedirs(where, exist_ok=True)
    kinds = (".txt", ".pdf", ".jpg", ".odt", ".mp3")
    for n in range(10000):
        with open(os.path.join(where, "Item %05d%s" % (n, kinds[n % 5])), "wb") as f:
            f.truncate(1000 + n)


def interrupted():
    os.makedirs(os.path.join(HOME, "Backup"), exist_ok=True)
    where = os.path.join(STATE, "kite", "files")
    os.makedirs(where, exist_ok=True)
    with open(os.path.join(where, "copy-0123456789ab.json"), "w", encoding="utf-8") as f:
        json.dump({"op": "copy", "sources": [HOME + "/Documents/Work", HOME + "/Documents/Receipts"], "dest": HOME + "/Backup",
                   "pid": 1, "born": 0, "boot": "another", "point": "", "there": [], "started": int(NOW - 7200)}, f)


def tone(path, seconds=2.0, pitch=440.0):
    """A quiet tone that swells and fades: something to see in a waveform."""
    rate = 16000
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        total = int(rate * seconds)
        f.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(n * pitch * 2 * math.pi / rate) *
                                                     abs(math.sin(n / rate * 2.1)))) for n in range(total)))


ALBUMS = (("Paper Skies", "The Lantern Choir", 2025, ("Ribbons in the Wind", "Paper Skies", "A Longer String", "Low Clouds")),
          ("Low Tide Radio", "Marisol Bay", 2024, ("Harbour Lights", "Salt", "Slow Boat Home")),
          ("Monsoon Letters", "Ardi and the Weekends", 2026, ("Umbrella Street", "First Rain", "Dear Bandung")),
          ("Small Hours", "Nadia Fern", 2023, ("Kettle Song", "Four in the Morning")),
          ("Kite Season", "Pelangi Club", 2026, ("Run!", "Up", "Tangled")),
          ("Northern Line", "Echo Harbour", 2022, ("Platform Two", "Mind the Gap")))
COVERS = (((61, 120, 209), (83, 64, 210)), ((39, 185, 164), (19, 117, 159)), ((247, 157, 67), (220, 87, 51)),
          ((155, 114, 234), (90, 63, 204)), ((251, 196, 72), (238, 145, 39)), ((227, 111, 169), (140, 73, 206)))


def music():
    import io
    from mutagen.flac import FLAC, Picture
    from PIL import Image, ImageDraw
    for (album, artist, year, songs), (a, b) in zip(ALBUMS, COVERS):
        where = os.path.join(HOME, "Music", artist, album)
        if os.path.isdir(where):
            continue
        os.makedirs(where)
        size = 500
        cover = Image.new("RGB", (size, size))
        for y in range(size):
            for x in range(0, size, 4):
                t = (x + y) / (2.0 * size)
                cover.paste(tuple(int(p + (q - p) * t) for p, q in zip(a, b)), (x, y, x + 4, y + 1))
        draw = ImageDraw.Draw(cover)
        draw.ellipse([150, 150, 350, 350], outline=(255, 255, 255), width=14)
        draw.polygon([(250, 60), (330, 170), (250, 300), (170, 170)], fill=(255, 255, 255))
        data = io.BytesIO()
        cover.save(data, "JPEG", quality=85)
        for n, title in enumerate(songs):
            path = os.path.join(where, "%02d %s.flac" % (n + 1, title.replace("!", "")))
            tone(path + ".wav", 3 + n, 220 * (1 + n * 0.25))
            subprocess.run(["gst-launch-1.0", "-q", "filesrc", "location=" + path + ".wav", "!", "wavparse", "!", "audioconvert",
                            "!", "flacenc", "!", "filesink", "location=" + path], check=True)
            os.unlink(path + ".wav")
            song = FLAC(path)
            song.update(title=title, album=album, artist=artist, date=str(year), tracknumber=str(n + 1))
            picture = Picture()
            picture.type, picture.mime, picture.data = 3, "image/jpeg", data.getvalue()
            song.add_picture(picture)
            song.save()
            age(path, n)


def video():
    path = os.path.join(HOME, "Videos", "Kite festival 2026.ogv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        frames = "/tmp/kite-video-%d" % os.getpid()
        os.makedirs(frames)
        for n in range(12):
            scene(3 + n // 6, (640, 360)).save("%s/%03d.png" % (frames, n))
        subprocess.run(["gst-launch-1.0", "-q", "multifilesrc", "location=%s/%%03d.png" % frames,
                        "caps=image/png,framerate=1/2", "!", "pngdec", "!", "videoconvert", "!", "videorate", "!",
                        "video/x-raw,framerate=10/1", "!", "theoraenc", "quality=40", "!", "oggmux", "!", "filesink",
                        "location=" + path], check=False)
        with open(path[:-4] + ".srt", "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,000 --> 00:00:22,000\nHold the line, the wind is turning!\n")


def notes():
    """Three notebooks, the first with drawings, words and eight pages."""
    sys.path.insert(0, "/usr/lib/kite/notes")
    from kitenotes import model
    folder = os.path.join(HOME, "Documents", "Notes")
    if os.path.isdir(folder):                   # each variant sets up again
        shutil.rmtree(folder)
    os.makedirs(folder)

    def stroke(points, colour="#1d3a8a", width=45, tool="pen", **more):
        flat = [int(v) for x, y in points for v in (x * 100, y * 100, 128)]
        item = {"id": model.new_id(), "type": "stroke", "tool": tool, "colour": colour, "width": width, "points": flat,
                "t": model.now_ms()}
        if tool == "pen":
            item["pen"] = "ballpoint"
        return dict(item, **more)

    def words(text, x, y, size=140, bold=False):
        return {"id": model.new_id(), "type": "text", "x": int(x * 100), "y": int(y * 100), "w": 11000, "text": text, "size": size,
                "bold": bold, "colour": "#1b1b1f", "t": model.now_ms()}

    def curve(x, y, wide, high, turns=2.0):
        return [(x + wide * n / 80.0, y - high * math.sin(n / 80.0 * turns * 2 * math.pi)) for n in range(81)]
    for title, cover, pages, days in (("Shopping lists", 2, 2, 9), ("Garden plans", 3, 5, 3), ("Physics revision", 0, 8, 0)):
        nb = model.create(folder, title, paper={"size": "A5", "pattern": "grid" if cover == 3 else "lined"},
                          cover=model.COVERS[cover])
        while len(nb.page_ids) < pages:
            nb.add_page()
        for number, pid in enumerate(nb.page_ids):
            items = [words(title if not number else "Waves, part %d" % number, 22, 14, 200, True)]
            items += [stroke([(24, 60), (24, 110), (120, 110)], "#1b1b1f", 40), stroke(curve(24, 86, 90, 14 - number)),
                      stroke(curve(24, 86, 90, 9, 1.0), "#c62828"),
                      stroke([(60, 70), (84, 71)], "#ffd600", 500, "highlighter"),
                      words("The higher the wave, the more energy it carries.", 24, 118),
                      stroke([(60, 140), (78, 158), (60, 190), (42, 158), (60, 140)], "#2e7d32", 60),
                      stroke([(60, 140), (60, 190)], "#2e7d32", 40), stroke([(42, 158), (78, 158)], "#2e7d32", 40)]
            nb.page(pid)["items"] = items
            nb.save_page(pid)
        nb.data["last_page"] = nb.page_ids[min(2, pages - 1)]
        nb.save_notebook()
        time.sleep(0.01)
    with open(os.path.join(CONFIG, "kite", "notes.json"), "w", encoding="utf-8") as f:
        json.dump({"last": None}, f)


def notes_open():
    """The physics notebook is the one that was open last."""
    folder = os.path.join(HOME, "Documents", "Notes")
    for name in os.listdir(folder):
        with open(os.path.join(folder, name, "notebook.json"), encoding="utf-8") as f:
            if "Physics" in f.read():
                with open(os.path.join(CONFIG, "kite", "notes.json"), "w", encoding="utf-8") as g:
                    json.dump({"last": name}, g)


def notes_long():
    """Forty full pages of handwriting (some 300 strokes each), open."""
    sys.path.insert(0, "/usr/lib/kite/notes")
    import random
    from kitenotes import model
    folder = os.path.join(HOME, "Documents", "Notes")
    nb = model.create(folder, "Lectures", paper={"size": "A5", "pattern": "lined"}, cover=model.COVERS[1])
    while len(nb.page_ids) < 40:
        nb.add_page()
    for number, pid in enumerate(nb.page_ids):
        rnd, items = random.Random(number), []
        for row in range(20):
            x = 14.0
            while x < 132:
                wide, points = rnd.uniform(4, 9), []
                for n in range(24):         # a word: loops along the line
                    points += [int((x + wide * n / 24 + rnd.uniform(-.2, .2)) * 100),
                               int((20 + row * 9 + 2.2 * math.sin(n * 1.7) + rnd.uniform(-.3, .3)) * 100), rnd.randint(70, 200)]
                items.append({"id": model.new_id(), "type": "stroke", "tool": "pen", "pen": "ballpoint", "width": 40, "points": points,
                              "colour": rnd.choice(("#1b1b1f", "#1d3a8a", "#1d3a8a", "#c62828")), "t": model.now_ms()})
                x += wide + 1.5
        nb.page(pid)["items"] = items
        nb.save_page(pid)
    nb.data["last_page"] = nb.page_ids[3]
    nb.save_notebook()
    with open(os.path.join(CONFIG, "kite", "notes.json"), "w", encoding="utf-8") as f:
        json.dump({"last": os.path.basename(nb.path)}, f)


def text():
    at("Documents/trip.md", 0.1, text="""# Weekend in Bandung

## Friday
- Leave at 06:30, before the toll queue builds
- Check in after 14:00, booking KT-4471

## Saturday
- Tea plantation walk, about 2 hours
- Lunch at the noodle place by the station
- Batik for Mum

## To pack
- [x] Chargers and the power bank
- [ ] Rain jacket
- [ ] Walking shoes

Budget: 1.8 million rupiah, fuel included.
""")
    at("Documents/recipes.txt", 3, text="Pancakes\n\n200 g flour, 2 eggs, 400 ml milk\nA pinch of salt\n")


def drafts():
    """Two texts that were not saved when the editor was ended."""
    text()
    folder = os.path.join(STATE, "kite", "phone", "text")
    os.makedirs(folder, exist_ok=True)
    trip = os.path.join(HOME, "Documents", "trip.md")
    for n, (path, words) in enumerate(((trip, "# Weekend in Bandung\n\n- Leave at 06:00 already\n"), (None, "Ask about the kite string\n"))):
        with open(os.path.join(folder, "%016x.json" % n), "w", encoding="utf-8") as f:
            json.dump({"path": path, "text": words, "encoding": "utf-8", "newline": "\n", "cursor": 5}, f)


def document():
    """A PDF of three pages with words to find and mark."""
    import cairo
    path = os.path.join(HOME, "Documents", "Kite making.pdf")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    surface = cairo.PDFSurface(path, 595, 842)
    cr = cairo.Context(surface)
    pages = [("Kite making", ["A kite flies because the wind is turned downwards.", "What you need: two bamboo sticks, strong paper,",
                              "string, glue and a tail as long as five kites.", "", "1. Tie the sticks to a cross, the short one at a third.",
                              "2. Run the string around the four ends.", "3. Cut the paper two fingers larger than the frame."]),
             ("The bridle", ["The bridle holds the kite at its angle to the wind.", "Tie it at the crossing and at the lower end.",
                             "A kite that will not rise wants the knot higher."]),
             ("Flying", ["Stand with your back to the wind.", "Let the string run while the kite pulls.",
                         "Never fly near power lines or in a storm."])]
    for title, lines in pages:
        cr.set_source_rgb(0.1, 0.12, 0.2)
        cr.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(30)
        cr.move_to(64, 110)
        cr.show_text(title)
        cr.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(17)
        for n, line in enumerate(lines):
            cr.move_to(64, 160 + n * 30)
            cr.show_text(line)
        cr.set_source_rgb(0.89, 0.28, 0.31)
        cr.move_to(300, 470)
        for x, y in ((390, 590), (300, 760), (210, 590)):
            cr.line_to(x, y)
        cr.close_path()
        cr.fill()
        cr.show_page()
    surface.finish()


def broken():
    at("Pictures/Not a picture.jpg", 1, text="These are words, not a picture.")


def odd_names():
    """What a card from another computer, or a stranger, may bring."""
    folder = os.path.join(HOME, "Documents", "Odd names")
    os.makedirs(folder, exist_ok=True)
    for name in (b"caf\xe9 menu.txt", b"two\nlines.txt", "invoice\u202egpj.exe".encode(), b"<b>bold<%2Fb> & more.txt",
                 b"@first.txt", b"100% done", "a very long name that goes on and on ".encode() * 5 + b".txt", b"-rf"):
        with open(os.path.join(os.fsencode(folder), name), "wb") as f:
            f.write(b"x")
    os.makedirs(os.path.join(os.fsencode(folder), b"caf\xe9"), exist_ok=True)


def edits():
    """A photo that was turned and drawn on when Preview was ended."""
    path = os.path.join(HOME, "Pictures", "Kite festival.jpg")
    st = os.stat(path)
    shape = {"kind": "ellipse", "points": [[300, 300], [700, 640]], "colour": "#e5484d", "width": 12, "text": "", "size": 0}
    folder = os.path.join(STATE, "kite", "phone")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "preview.json"), "w", encoding="utf-8") as f:
        json.dump({"path": path, "stamp": [st.st_mtime_ns, st.st_size], "kind": "image",
                   "state": [[["rotate", 90], ["shape", shape]], [0.0, 0.0, 0.0, 0.0, 0.0, "original"]]}, f)


def locked():
    """A PDF with the password "kite", and changes to it that were not saved: its first page turned, the second gone."""
    import subprocess
    sys.path.insert(0, "/usr/lib/kite/mobile")
    from kitemedia.sealed import Seal
    document()
    path = os.path.join(HOME, "Documents", "Contract.pdf")
    subprocess.run(["qpdf", "--encrypt", "kite", "kite", "256", "--", os.path.join(HOME, "Documents", "Kite making.pdf"), path], check=True)
    st = os.stat(path)
    folder = os.path.join(STATE, "kite", "phone")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "preview.json"), "w", encoding="utf-8") as f:
        json.dump({"path": path, "stamp": [st.st_mtime_ns, st.st_size], "kind": "pdf", "state": None,
                   "sealed": Seal("kite").close([[[0, 0, 90], [0, 2, 0]], []])}, f)


def leds():
    """A flash, as the kernel shows one (KITE_LEDS)."""
    at("leds/white:flash/max_brightness", text="7\n")


def recordings():
    where = os.path.join(HOME, "Music", "Recordings")
    os.makedirs(where, exist_ok=True)
    for name, seconds, days in (("Kite workshop", 6, 0.1), ("Rehearsal, second half", 9, 1), ("Recording 3", 3, 12)):
        path = os.path.join(where, name + ".wav")
        tone(path, seconds, 300)
        age(path, days)


if __name__ == "__main__":
    for part in sys.argv[1:]:
        globals()[part]()
