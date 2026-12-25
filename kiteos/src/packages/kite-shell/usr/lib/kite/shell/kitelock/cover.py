"""The picture that stays on the screen between the login page and the desktop.

Owner, 2026-12-22: "make sure desktop is render correctly before login page dismiss, put some loading while
waiting, do the same for login/logout". Between the login screen's compositor and the desktop's nothing of ours
runs that could draw a window, so the picture is made beforehand and kept in files that whoever has the screen
shows, all at the same place: the login screen itself, kite-splash (in the console's framebuffer, between two
compositors), the login screen's compositor (kite-cage) and the desktop's (the kite-cover plug-in).

Three per screen size, in /var/cache/kite-cover (the login screen's user writes, everyone may read; they show what
the login page shows anyway):

  login-1920x1080.cover     the login background, the person, a spinner
  welcome-1920x1080.cover   the same with "Welcome" under the spinner
  boot-1920x1080.cover      the boot splash as it looks (boot_picture()): from the splash to the login page, or to
                            the desktop where nobody signs in (kite-boot-handover)

"Signing out" is written into a copy of the first (words()) by the session that ends (kiteshell/cover.py).

The format is described in compositor/kite-wayfire/src/kite-cover-file.h. The person's picture and name are drawn
by the login page's own widgets (compose()), so that they do not move by a pixel when the page gives way to its
picture. The files are only made again when something in them changed (index.json).

No GTK is imported here; compose() is handed the widgets.
"""
import hashlib
import json
import math
import os
import stat
import struct

FOLDER = os.environ.get("KITE_COVER_DIR", "/var/cache/kite-cover")
VERSION = 2                 # 2: the glass card (2026-12-24)
MAGIC = b"KITECOV1"
HEADER = struct.Struct("<8s8I")
RING = 36                   # logical px, the spinner
LINE = 3.0                  # its line
FRAMES, STEP = 30, 33       # one turn a second
WORDS_GAP = 14              # logical px from the ring to the words
WORDS_SIZE = 12             # pt
MAX_SIDE = 16384


def pattern(kind, folder=None):
    """What the programs that show it are given: they put their screen's size in."""
    return os.path.join(folder or FOLDER, kind + "-%ux%u.cover")


def path(kind, width, height, folder=None):
    return os.path.join(folder or FOLDER, "%s-%dx%d.cover" % (kind, width, height))


# ------------------------------------------------------------- the file --
def write(target, width, height, still, spin, frames, step=STEP):
    """STILL: a cairo RGB24 surface of WIDTH x HEIGHT; SPIN: (x, y, w, h); FRAMES: RGB24 surfaces of that size.
    Written beside TARGET and renamed: a program that has the old one open keeps the old one."""
    def rows(surface, w, h):
        surface.flush()
        data, stride = surface.get_data(), surface.get_stride()
        if stride == 4 * w:
            return bytes(data[:4 * w * h])
        return b"".join(bytes(data[y * stride:y * stride + 4 * w]) for y in range(h))

    x, y, w, h = spin
    new = "%s.%d.new" % (target, os.getpid())
    try:
        with open(new, "wb") as f:
            f.write(HEADER.pack(MAGIC, width, height, x, y, w, h, len(frames), step))
            f.write(rows(still, width, height))
            for frame in frames:
                f.write(rows(frame, w, h))
        os.chmod(new, 0o644)
        os.replace(new, target)
        return True
    except OSError as e:
        print("kitelock.cover: %s: %s" % (target, e))
        try:
            os.unlink(new)
        except OSError:
            pass
        return False


def _open(source):
    """(open file, header) of a whole, sane cover file, or None: as kite-cover-file.h does it, without reading its
    pixels. Never a link, never something that is not a file, never one of another length than its header says."""
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        head = HEADER.unpack(os.pread(fd, HEADER.size, 0)) if stat.S_ISREG(info.st_mode) else None
        if head:
            magic, width, height, x, y, w, h, count, step = head
            if magic == MAGIC and 0 < width <= MAX_SIDE and 0 < height <= MAX_SIDE \
                    and x + w <= width and y + h <= height and count <= 240 and (not count or step >= 10) \
                    and info.st_size == HEADER.size + 4 * width * height + 4 * w * h * count:
                return os.fdopen(fd, "rb"), head
    except (OSError, struct.error):
        pass
    os.close(fd)
    return None


def sane(source, width, height):
    """Whether SOURCE is a cover file for that size that can be shown."""
    found = _open(source)
    if not found:
        return False
    found[0].close()
    return found[1][1:3] == (width, height)


def read(source):
    """(width, height, still, spin, frames, step) with cairo surfaces that own their pixels, or None."""
    import cairo
    found = _open(source)
    if not found:
        return None
    f, (_magic, width, height, x, y, w, h, count, step) = found
    with f:
        data = f.read()
    if len(data) != HEADER.size + 4 * width * height + 4 * w * h * count:
        return None

    def surface(offset, wide, high):
        size = 4 * wide * high
        return cairo.ImageSurface.create_for_data(bytearray(data[offset:offset + size]), cairo.FORMAT_RGB24,
                                                  wide, high, 4 * wide)
    still = surface(HEADER.size, width, height)
    first = HEADER.size + 4 * width * height
    frames = [surface(first + n * 4 * w * h, w, h) for n in range(count)] if w and h else []
    return width, height, still, (x, y, w, h), frames, step


# ----------------------------------------------------------- the picture --
def ink(still, spin):
    """What reads on STILL where the spinner is: white, or near black on light glass."""
    x, y, w, h = spin
    still.flush()
    data, stride = still.get_data(), still.get_stride()
    found = [0.0722 * data[i] + 0.7152 * data[i + 1] + 0.2126 * data[i + 2]
             for row in range(y, min(y + h, still.get_height()), max(1, h // 8))
             for i in range(row * stride + 4 * x, row * stride + 4 * min(x + w, still.get_width()), 4 * max(1, w // 8))]
    return (0.106, 0.106, 0.106) if found and sum(found) / len(found) > 140 else (1.0, 1.0, 1.0)


def ring_frames(still, spin, scale):
    """The spinner: a faint ring and a quarter of it, strong, going round; over what is behind it in STILL."""
    import cairo
    colour = ink(still, spin)
    x, y, w, h = spin
    out = []
    for n in range(FRAMES):
        frame = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
        cr = cairo.Context(frame)
        cr.set_source_surface(still, -x, -y)
        cr.paint()
        cr.translate(w / 2.0, h / 2.0)
        cr.set_line_width(LINE * scale)
        radius = (RING - LINE) / 2.0 * scale
        cr.set_source_rgba(*colour, 0.22)
        cr.arc(0, 0, radius, 0, 2 * math.pi)
        cr.stroke()
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(*colour, 0.95)
        start = 2 * math.pi * n / FRAMES - math.pi / 2
        cr.arc(0, 0, radius, start, start + math.pi / 2)
        cr.stroke()
        out.append(frame)
    return out


def words(still, spin, scale, text):
    """TEXT centred under the spinner, white with a soft shadow, dark on light glass; drawn into STILL."""
    import cairo
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    x, y, w, h = spin
    colour = ink(still, spin)
    cr = cairo.Context(still)
    layout = PangoCairo.create_layout(cr)
    PangoCairo.context_set_resolution(layout.get_context(), 96.0 * scale)
    font = Pango.FontDescription.from_string("Inter, sans-serif Medium %d" % WORDS_SIZE)
    layout.set_font_description(font)
    layout.set_text(text, -1)
    wide, _high = layout.get_pixel_size()
    left, top = round(x + (w - wide) / 2.0), round(y + h + WORDS_GAP * scale)
    for dx, dy, alpha in ((0, 1, 0.20), (0, 2, 0.10), (-1, 1, 0.07), (1, 1, 0.07)) if colour[0] == 1.0 else ():
        cr.move_to(left + dx * scale, top + dy * scale)
        cr.set_source_rgba(0, 0, 0, alpha)
        PangoCairo.show_layout(cr, layout)
    cr.move_to(left, top)
    cr.set_source_rgb(*colour)
    PangoCairo.show_layout(cr, layout)
    still.flush()


# ------------------------------------------------------- the boot splash --
def splash_scale(width, height, screens=None):
    """2 where plymouth draws the splash at twice its size (ply_get_device_scale()): over 192 dots per inch."""
    if height < 1200:
        return 1
    if screens is None:
        import glob
        screens = []
        for name in glob.glob("/sys/class/drm/card*-*/edid"):
            try:
                with open(name, "rb") as f:
                    screens.append(f.read(128))
            except OSError:
                pass
    for edid in screens:
        if len(edid) < 128:
            continue
        wide = edid[56] | (edid[58] & 0xF0) << 4
        high = edid[59] | (edid[61] & 0xF0) << 4
        if (wide, high) == (width, height) and edid[21] and edid[22] \
                and width / (edid[21] / 2.54) > 192 and height / (edid[22] / 2.54) > 192:
            return 2
    return 1


def boot_picture(width, height, theme, scale=None):
    """(still, spin, frames, step): KiteOS's boot splash (THEME: its folder, made by kite-plymouth-theme) for a
    screen of WIDTH x HEIGHT as plymouth's two-step plug-in draws it: a gradient, the logo, the turning ring."""
    import cairo
    import configparser
    import glob
    conf = configparser.ConfigParser(interpolation=None, strict=False)
    conf.read(glob.glob(os.path.join(theme, "*.plymouth")), encoding="utf-8")
    keys = conf["two-step"]

    def colour(name):
        value = int(keys.get(name, "0"), 0)
        return [(value >> shift & 255) / 255.0 for shift in (16, 8, 0)]
    if scale is None:
        scale = splash_scale(width, height)
    wide, high = width // scale, height // scale
    still = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    cr = cairo.Context(still)
    shade = cairo.LinearGradient(0, 0, 0, height)
    shade.add_color_stop_rgb(0, *colour("BackgroundStartColor"))
    shade.add_color_stop_rgb(1, *colour("BackgroundEndColor"))
    cr.set_source(shade)
    cr.paint()
    mark = cairo.ImageSurface.create_from_png(os.path.join(theme, "watermark.png"))
    at = [int(room * keys.getfloat(name) - size * keys.getfloat(name)) for room, size, name in (
        (wide, mark.get_width(), "WatermarkHorizontalAlignment"),
        (high, mark.get_height(), "WatermarkVerticalAlignment"))]
    cr.save()
    cr.scale(scale, scale)
    cr.set_source_surface(mark, *at)
    cr.paint()
    cr.restore()
    still.flush()
    ring = [cairo.ImageSurface.create_from_png(name) for name in sorted(glob.glob(os.path.join(theme, "throbber-*.png")))]
    w, h = (ring[0].get_width(), ring[0].get_height()) if ring else (0, 0)
    x = int(wide * keys.getfloat("HorizontalAlignment") - w / 2.0) * scale
    y = int(high * keys.getfloat("VerticalAlignment") - h / 2.0) * scale
    frames = []
    for picture in ring:
        frame = cairo.ImageSurface(cairo.FORMAT_RGB24, w * scale, h * scale)
        cr = cairo.Context(frame)
        cr.set_source_surface(still, -x, -y)
        cr.paint()
        cr.scale(scale, scale)
        cr.set_source_surface(picture, 0, 0)
        cr.paint()
        frames.append(frame)
    return still, (x, y, w * scale, h * scale), frames, round(2000.0 / len(ring)) if ring else STEP


def copy_of(still):
    import cairo
    out = cairo.ImageSurface(cairo.FORMAT_RGB24, still.get_width(), still.get_height())
    cr = cairo.Context(out)
    cr.set_source_surface(still, 0, 0)
    cr.paint()
    out.flush()
    return out


def compose(view, backdrop, width, height, scale):
    """The login page as it stands (VIEW: a kitelock.ui.Screen that has been laid out) with a spinner where its box
    is, for a screen of WIDTH x HEIGHT pixels at SCALE. BACKDROP: the frosted picture of that size, or None.
    Returns (still, spin). A page that spans several screens: the person in the middle of this one."""
    import cairo
    if hasattr(view, "compose_cover"):                  # a phone's page has another form (phonelock)
        return view.compose_cover(width, height, scale, RING + 4)
    still = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    cr = cairo.Context(still)
    if backdrop is not None:
        cr.set_source_surface(backdrop, 0, 0)
    else:
        cr.set_source_rgb(0.106, 0.165, 0.227)          # kitelock.ui.PLAIN
    cr.paint()
    left = (width / scale - view.get_allocated_width()) / 2.0
    top = (height / scale - view.get_allocated_height()) / 2.0
    card = view.card
    at = card.translate_coordinates(view, 0, 0) if card.get_mapped() else None
    if at:
        cr.save()
        cr.scale(scale, scale)
        cr.translate(left + at[0], top + at[1])
        card.draw_glass(cr)
        cr.restore()
    for widget in (card.avatar, card.name):
        at = widget.translate_coordinates(view, 0, 0)
        if not at or not widget.get_mapped():
            continue
        cr.save()
        cr.scale(scale, scale)
        cr.translate(left + at[0], top + at[1])
        widget.draw(cr)
        cr.restore()
    box = card.row if card.row.get_mapped() else card.plain
    at = box.translate_coordinates(view, 0, 0) if box.get_mapped() else None
    middle = top + at[1] + box.get_allocated_height() / 2.0 if at else height / scale / 2.0 + 60
    size = 2 * round((RING + 4) * scale / 2.0)
    spin = (round((width - size) / 2.0), min(height - size, max(0, round(middle * scale - size / 2.0))), size, size)
    still.flush()
    return still, spin


# ------------------------------------------------------------ the index --
def index_path(folder=None):
    return os.path.join(folder or FOLDER, "index.json")


def load_index(folder=None):
    try:
        with open(index_path(folder), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_index(data, folder=None):
    target = index_path(folder)
    try:
        with open(target + ".new", "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(target + ".new", target)
    except OSError as e:
        print("kitelock.cover: %s" % e)


def save_tone(still, folder=None):
    """The picture's average colour as six hex digits, for the console (kite-greeter-cage): it is cleared each
    time the screen changes hands, and for that one frame it had better not be black."""
    import cairo
    small = cairo.ImageSurface(cairo.FORMAT_RGB24, 8, 8)
    cr = cairo.Context(small)
    cr.scale(8.0 / still.get_width(), 8.0 / still.get_height())
    cr.set_source_surface(still, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_GOOD)       # an average when it is made this much smaller
    cr.paint()
    small.flush()
    data, stride = small.get_data(), small.get_stride()
    blue, green, red = (sum(data[y * stride + x * 4 + c] for y in range(8) for x in range(8)) // 64
                        for c in range(3))
    target = os.path.join(folder or FOLDER, "tone")
    try:
        with open(target + ".new", "w", encoding="ascii") as f:
            f.write("%02x%02x%02x\n" % (red, green, blue))
        os.replace(target + ".new", target)
    except OSError as e:
        print("kitelock.cover: %s" % e)


def save_person(name, folder=None):
    """Whose pictures these are. Nobody's any more when the account is removed (person_is_there, kite-greeter-cage)."""
    target = os.path.join(folder or FOLDER, "person")
    try:
        with open(target + ".new", "w", encoding="utf-8") as f:
            f.write(name + "\n")
        os.replace(target + ".new", target)
    except OSError as e:
        print("kitelock.cover: %s" % e)


def person_is_there(folder=None):
    import pwd
    try:
        with open(os.path.join(folder or FOLDER, "person"), encoding="utf-8") as f:
            pwd.getpwnam(f.readline().strip())
        return True
    except (OSError, ValueError, KeyError):
        return False


def stamp(*things):
    """Changes when any of THINGS does; a file's path counts with its time and size."""
    out = [str(VERSION)]
    for thing in things:
        if isinstance(thing, str) and thing.startswith("/"):
            try:
                info = os.stat(thing)
                thing = "%s|%d|%d" % (thing, info.st_mtime_ns, info.st_size)
            except OSError:
                pass
        out.append(str(thing))
    return hashlib.sha1("\n".join(out).encode("utf-8", "replace")).hexdigest()[:16]


def tidy(keep, folder=None):
    """Files of screens and people that are no longer shown go; each is as large as the screen."""
    folder = folder or FOLDER
    try:
        for name in os.listdir(folder):
            if (name.endswith(".cover") or name.endswith(".new")) and name not in keep:
                os.unlink(os.path.join(folder, name))
    except OSError:
        pass


def main(args):
    """--boot makes the boot splash's pictures, --mend only those that are damaged: 0 when it made one."""
    if len(args) < 3 or args[0] not in ("--boot", "--mend"):
        print("usage: cover.py --boot|--mend THEME_FOLDER WIDTHxHEIGHT...  (kite-boot-handover)")
        return 2
    good, made = True, False
    for size in dict.fromkeys(args[2:]):
        try:
            width, height = (int(n) for n in size.split("x"))
            if not 0 < width <= MAX_SIDE or not 0 < height <= MAX_SIDE:
                raise ValueError("a screen of %s" % size)
            target = path("boot", width, height)
            if args[0] == "--mend":
                if sane(target, width, height):
                    continue
                if os.path.lexists(target):
                    os.unlink(target)               # a link itself, never what it leads to
            still, spin, frames, step = boot_picture(width, height, args[1])
            good = write(target, width, height, still, spin, frames, step) and good
            made = True
        except Exception as e:          # the splash ends without it
            print("kitelock.cover: the boot splash's picture: %s: %s" % (type(e).__name__, e))
            good = False
    return 0 if good and (made or args[0] == "--boot") else 1


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
