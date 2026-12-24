"""Input shapes: Gdk.Window.input_shape_combine_region (region, x, y) refuses None in
the Python binding (TypeError); only Gtk.Widget's call (region alone) takes None to
clear the shape. The taskbar raised it on every size-allocate from 2.0.3 to 2.0.15."""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")

# None followed by the x, y offsets is the Gdk.Window form.
GDK_NONE = re.compile(r"input_shape_combine_region\(\s*None\s*,")


def _sources():
    for folder, _dirs, files in os.walk(ROOT):
        for name in files:
            path = os.path.join(folder, name)
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            if name.endswith(".py") or text.startswith("#!/usr/bin/env python3") or text.startswith("#!/usr/bin/python3"):
                yield path, text


def test_no_gdk_window_shape_is_cleared_with_none():
    bad = []
    for path, text in _sources():
        for number, line in enumerate(text.splitlines(), 1):
            if GDK_NONE.search(line):
                bad.append("%s:%d" % (os.path.relpath(path, ROOT), number))
    assert not bad, "Gdk.Window.input_shape_combine_region(None, x, y) raises TypeError: %s" % bad
