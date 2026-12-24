#!/usr/bin/python3 -I
"""Icons on dark surfaces (owner, 2026-12-02): "maybe use the same icon pack
but apply a filter to it, so other 3rd party icons or other icon packs still
fit"; "the icon should be more pop in dark mode".

GTK 3 has no CSS filter for icons (-gtk-icon-filter is GTK 4 only), so this
makes a small icon theme of filtered copies, once per icon theme, in
~/.cache/kite/icons/Kite-Dark-Icons, inheriting the theme in use. Processes
whose surfaces are dark (kitetheme.py: the shell in dark and mixed mode, apps
in dark mode) put it first; anything it does not hold (every symbolic icon)
falls through to the theme in use, unchanged.

Each copy is one SVG that draws the original (SVG or PNG, any theme: a
third-party icon pack works the same) through an SVG filter, so librsvg
filters it at whatever size GTK asks for. An SVG's drawing goes in as it is,
not as an <image>: librsvg draws an embedded SVG at 48 px first and stretches
that, which looked pixelated in Files' large views (owner, 2026-12-16). The
filter:
  - colour icons: saturation x 1.22 and brightness x 1.10;
  - near-white icons (the white pages of file-type icons): saturation only,
    no brightness, so they do not glare;
  - dark icons (average lightness under 0.3): also a very soft light edge,
    so they do not sink into a dark surface.
Only coloured icons of the Applications, Places, MimeTypes, Devices,
Categories and Status folders are copied; symbolic ones never are.

A theme that is drawn for dark surfaces as well says X-Kite-Dark=ready in its
index.theme (KiteOS's own does since 2026-12-22). Its icons are not copied:
they show as drawn, also their fitted drawings for small sizes, and the copy
then only holds the icons apps bring themselves.

    kitedarkicons.py [--theme NAME] [--out DIR] [--force]   make it if stale
Prints the folder it was made in. Cost: nothing while idle; one run per icon
theme change or app install (the classification renders each picture once at
24 px), short with KiteOS's theme, which needs no copies of its own.
"""
import base64
import configparser
import fcntl
import hashlib
import os
import shutil
import re
import sys
import xml.etree.ElementTree as ET

VARIANT = "Kite-Dark-Icons"
VERSION = "7"                     # bump when the filter changes: every copy is made again
SATURATE = 1.22
BRIGHTEN = 1.10
DARK_BELOW = 0.36                 # average lightness of an icon's opaque pixels
WHITE_ABOVE = 0.78
CONTEXTS = {"Applications", "Places", "MimeTypes", "Devices", "Categories", "Status"}
BIGGEST_PNG = 256


def cache_root():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    return os.path.join(base, "kite", "icons")


def icon_dirs():
    data = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    dirs = [os.path.join(data, "icons"), os.path.expanduser("~/.icons")]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(os.path.join(d, "icons"))
    return dirs


def read_index(path):
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    try:
        cfg.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return None
    return cfg if cfg.has_section("Icon Theme") else None


def theme_folders(name, dirs):
    """Every folder that holds part of theme NAME (a theme may be split
    over several icon directories), with its index (the first found)."""
    folders, index = [], None
    for d in dirs:
        folder = os.path.join(d, name)
        if os.path.isdir(folder):
            folders.append(folder)
            if index is None:
                index = read_index(os.path.join(folder, "index.theme"))
    return folders, index


def chain(base, dirs):
    """[(name, folders, index)] in GTK's order: the theme, what it inherits
    (depth first), hicolor last. Our own variant is never part of it."""
    out, seen = [], set()

    def walk(name):
        if not name or name in seen or name == VARIANT:
            return
        seen.add(name)
        folders, index = theme_folders(name, dirs)
        if index is None:
            return
        out.append((name, folders, index))
        for parent in index["Icon Theme"].get("Inherits", "").split(","):
            if parent.strip() != "hicolor":
                walk(parent.strip())

    walk(base)
    walk("hicolor")
    return out


def colour_dirs(index):
    """[(subdir, context, size)] of the theme's coloured icon folders."""
    head = index["Icon Theme"]
    names = [d.strip() for d in (head.get("Directories", "") + "," + head.get("ScaledDirectories", "")).split(",")]
    out = []
    for sub in names:
        if not sub or not index.has_section(sub) or "symbolic" in sub.lower():
            continue
        sec = index[sub]
        if sec.get("Context") not in CONTEXTS:
            continue
        try:
            size = int(sec.get("Size", "0")) * int(sec.get("Scale", "1") or 1)
        except ValueError:
            size = 0
        kind = sec.get("Type", "Threshold")
        out.append((sub, sec.get("Context"), 4096 if kind == "Scalable" else size))
    return out


def sources(themes):
    """{name: (path, context)}: for every coloured icon name, the picture GTK
    would take (the first theme that has it; in it, an SVG first, else the
    biggest PNG up to BIGGEST_PNG). Not the names a theme ready for dark
    surfaces has: those fall through to it."""
    found, ready = {}, set()
    for _name, folders, index in themes:
        here = {}
        as_drawn = index["Icon Theme"].get("X-Kite-Dark") == "ready"
        for sub, context, size in colour_dirs(index):
            for folder in folders:
                try:
                    files = os.listdir(os.path.join(folder, sub))
                except OSError:
                    continue
                for f in files:
                    stem, ext = os.path.splitext(f)
                    if ext not in (".svg", ".png") or stem.endswith("-symbolic") or stem in found or stem in ready:
                        continue
                    rank = 10000 if ext == ".svg" else (size if size <= BIGGEST_PNG else BIGGEST_PNG - size / 10000)
                    old = here.get(stem)
                    if old is None or rank > old[2]:
                        here[stem] = (os.path.join(folder, sub, f), context, rank)
        if as_drawn:
            ready.update(here)
            continue
        for stem, (path, context, _rank) in here.items():
            found[stem] = (path, context)
    return found


def signature(base, themes):
    h = hashlib.sha1(("%s|%s|%s|%s|%s" % (VERSION, base, SATURATE, BRIGHTEN, DARK_BELOW)).encode())
    for name, folders, index in themes:
        h.update(name.encode())
        for folder in folders:
            for sub in [""] + [d for d, _c, _s in colour_dirs(index)]:
                try:
                    h.update(b"%d" % os.stat(os.path.join(folder, sub)).st_mtime_ns)
                except OSError:
                    h.update(b"-")
    return h.hexdigest()


def lightness(path):
    """(average lightness 0..1 of the opaque pixels, None if unreadable)."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_size(path, 24, 24)
    except Exception:
        return None
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    data = pb.get_pixels()
    n, stride = pb.get_n_channels(), pb.get_rowstride()
    total = weight = 0.0
    for y in range(pb.get_height()):
        row = y * stride
        for x in range(pb.get_width()):
            i = row + x * n
            a = data[i + 3] / 255.0
            if a < 0.5:
                continue
            total += a * (0.2126 * data[i] + 0.7152 * data[i + 1] + 0.0722 * data[i + 2]) / 255.0
            weight += a
    return total / weight if weight else None


SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def inline_svg(raw):
    """The drawing of an SVG file as an <svg> element that fills the copy's 48
    units, or None when it is not one that can be put inside another."""
    try:
        root = ET.fromstring(raw)
    except (ET.ParseError, ValueError, LookupError):
        return None
    if root.tag != "{%s}svg" % SVG_NS:
        return None
    if not root.get("viewBox"):                       # its size is its drawing area then
        sides = [re.fullmatch(r"\s*([0-9.]+)\s*(?:px)?\s*", root.get(k, "")) for k in ("width", "height")]
        if not all(sides):
            return None
        root.set("viewBox", "0 0 %s %s" % tuple(m.group(1) for m in sides))
    for key, value in (("x", "0"), ("y", "0"), ("width", "48"), ("height", "48")):
        root.set(key, value)
    return ET.tostring(root, encoding="unicode")


def wrapper(path, light):
    """The filtered copy of PATH as SVG text."""
    with open(path, "rb") as f:
        raw = f.read()
    svg = path.endswith(".svg")
    body = inline_svg(raw) if svg else None
    if body is None:
        body = '<image width="48" height="48" xlink:href="data:%s;base64,%s"/>' % (
            "image/svg+xml" if svg else "image/png", base64.b64encode(raw).decode())
    slope = 1.0 if light is not None and light > WHITE_ABOVE else BRIGHTEN
    halo = light is not None and light < DARK_BELOW
    steps = ['<feColorMatrix in="SourceGraphic" type="saturate" values="%s" result="s"/>' % SATURATE,
             '<feComponentTransfer in="s" result="b"><feFuncR type="linear" slope="%s"/>'
             '<feFuncG type="linear" slope="%s"/><feFuncB type="linear" slope="%s"/>'
             '</feComponentTransfer>' % (slope, slope, slope)]
    if halo:
        # a soft glow outside (where the picture leaves room) and a light
        # rim just inside its outline (which full-bleed tiles, such as
        # KiteOS Terminal's, have room for)
        steps += ['<feMorphology in="SourceAlpha" operator="dilate" radius="0.8" result="d"/>',
                  '<feGaussianBlur in="d" stdDeviation="1.0" result="g"/>',
                  '<feFlood flood-color="#ffffff" flood-opacity="0.35"/>',
                  '<feComposite in2="g" operator="in" result="h"/>',
                  '<feMorphology in="SourceAlpha" operator="erode" radius="1.1" result="e"/>',
                  '<feComposite in="SourceAlpha" in2="e" operator="out" result="r0"/>',
                  '<feGaussianBlur in="r0" stdDeviation="0.5" result="r1"/>',
                  '<feFlood flood-color="#ffffff" flood-opacity="0.28"/>',
                  '<feComposite in2="r1" operator="in" result="r2"/>',
                  '<feComposite in="r2" in2="SourceAlpha" operator="in" result="rim"/>',
                  '<feMerge><feMergeNode in="h"/><feMergeNode in="b"/><feMergeNode in="rim"/></feMerge>']
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'width="48" height="48" viewBox="0 0 48 48">'
            '<filter id="kitedark" filterUnits="userSpaceOnUse" x="-4.8" y="-4.8" width="57.6" height="57.6" '
            'color-interpolation-filters="sRGB">%s</filter>'
            '<g filter="url(#kitedark)">%s</g></svg>\n'
            % ("".join(steps), body))


def build(base, out_root=None, force=False, dirs=None):
    """Make (or keep) the variant for icon theme BASE; returns its folder,
    or None when BASE is not found."""
    dirs = dirs or icon_dirs()
    out_root = out_root or cache_root()
    themes = chain(base, dirs)
    if not themes or themes[0][0] != base:
        return None
    target = os.path.join(out_root, VARIANT)
    sig = signature(base, themes)
    stamp = os.path.join(target, ".stamp")
    os.makedirs(out_root, exist_ok=True)
    with open(os.path.join(out_root, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)              # another process may be making it
        try:
            with open(stamp, encoding="utf-8") as f:
                if f.read().strip() == sig and not force:
                    return target
        except OSError:
            pass
        work = target + ".new"
        shutil.rmtree(work, ignore_errors=True)
        contexts = {}
        classes, made = {}, {}                        # made: picture -> its copy, for its other names
        for stem, (path, context) in sorted(sources(themes).items()):
            real = os.path.realpath(path)
            if real not in classes:
                classes[real] = lightness(real)
            sub = "scalable/" + context.lower()
            contexts[sub] = context
            os.makedirs(os.path.join(work, sub), exist_ok=True)
            copy = os.path.join(work, sub, stem + ".svg")
            if real in made:                          # an alias: a link costs neither time nor room
                os.symlink(os.path.relpath(made[real], os.path.dirname(copy)), copy)
                continue
            try:
                text = wrapper(real, classes[real])
            except OSError:
                continue
            with open(copy, "w", encoding="utf-8") as f:
                f.write(text)
            made[real] = copy
        inherits = ",".join([base] + (["hicolor"] if base != "hicolor" else []))
        lines = ["[Icon Theme]", "Name=%s" % VARIANT,
                 "Comment=%s through KiteOS's dark-surface filter (made by kitedarkicons.py)" % base,
                 "Inherits=%s" % inherits, "Hidden=true", "Directories=%s" % ",".join(sorted(contexts)), ""]
        for sub in sorted(contexts):
            lines += ["[%s]" % sub, "Context=%s" % contexts[sub], "Size=48", "MinSize=8",
                      "MaxSize=512", "Type=Scalable", ""]
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "index.theme"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        with open(os.path.join(work, ".stamp"), "w", encoding="utf-8") as f:
            f.write(sig + "\n")
        old = target + ".old"
        shutil.rmtree(old, ignore_errors=True)
        if os.path.isdir(target):
            os.rename(target, old)
        os.rename(work, target)
        shutil.rmtree(old, ignore_errors=True)
    return target


def current_theme():
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
        return Gio.Settings.new("org.gnome.desktop.interface").get_string("icon-theme") or "KiteOS"
    except Exception:
        return "KiteOS"


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--theme")
    ap.add_argument("--out")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    folder = build(a.theme or current_theme(), a.out, a.force)
    if folder is None:
        print("kitedarkicons: icon theme not found", file=sys.stderr)
        return 1
    print(folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
