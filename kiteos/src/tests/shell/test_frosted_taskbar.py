"""The frosted taskbar (owner, 2026-12-11: "try frosted blur on the taskbar";
"the tint should be light or dark (depend on the light mode)"). Wayfire's
stock blur plug-in blurs what is behind the taskbar and nothing else; the
shell paints the bar in a see-through tint of the mode's own colour, light
in shell.css and dark in shell-dark.css. Tuned on the Chromebook: kawase
4.0 over 3 passes, an 85 % tint. No screen, no compositor.

Runs with pytest or plain python (python3 tests/shell/test_frosted_taskbar.py)."""
import configparser
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHARE = os.path.join(REPO, "packages", "kite-shell", "usr", "share", "kite", "shell")
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def wayfire():
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read_string(read(os.path.join(SHARE, "wayfire.ini")))
    return config


def css_colour(path, name):
    """The value of `@define-color NAME ...;` in PATH (comments taken out)."""
    text = re.sub(r"/\*.*?\*/", "", read(path), flags=re.S)
    found = re.findall(r"@define-color\s+%s\s+([^;]+);" % re.escape(name), text)
    assert len(found) == 1, (path, name, found)
    return found[0].strip()


def test_blur_plugin_is_loaded():
    assert "blur" in wayfire()["core"]["plugins"].split()


def test_blur_is_for_the_shell_surfaces_alone():
    blur = wayfire()["blur"]
    # A layer-shell namespace is the surface's app-id in the compositor.
    for module, namespace in (("panel.py", "kite-panel"), ("start.py", "kite-start"),
                              ("popup.py", "kite-popup"), ("notify.py", "kite-notify")):
        source = read(os.path.join(SHELL, "kiteshell", module))
        assert re.search(r'^NAMESPACE = "%s"$' % namespace, source, re.M), module
    source = read(os.path.join(SHELL, "kiteshell", "statusbar.py"))
    assert re.search(r'^NAMESPACE = "kite-statusbar"$', source, re.M)
    source = read(os.path.join(SHELL, "kiteshell", "popup.py"))
    assert re.search(r'^SHADE_NAMESPACE = "kite-shade"$', source, re.M)
    assert blur["blur_by_default"] == ('app_id is "kite-panel" | app_id is "kite-start" | '
                                       'app_id is "kite-popup" | app_id is "kite-notify"')
    # the tablet layout's surfaces paint Mica instead (no live blur)
    assert "kite-statusbar" not in blur["blur_by_default"] and "kite-shade" not in blur["blur_by_default"]
    assert blur["toggle"] == "none"           # no hidden binding that blurs a window


def test_blur_strength_as_tuned():
    blur = wayfire()["blur"]
    assert blur["method"] == "kawase"
    assert float(blur["kawase_offset"]) == 4.0
    assert int(blur["kawase_iterations"]) == 3


def test_tint_follows_the_mode():
    light = css_colour(os.path.join(SHARE, "shell.css"), "shell_bar")
    dark = css_colour(os.path.join(SHARE, "shell-dark.css"), "shell_bar")
    assert light == "alpha(@theme_bg_color, 0.85)", light
    assert dark == "alpha(@kite_dark_page, 0.85)", dark


def test_glass_edge_in_both_modes():
    """Owner: "a thin top border like glass edge": a faint line on top and a
    bright hair line under it, each light or dark with the mode."""
    for sheet in ("shell.css", "shell-dark.css"):
        for name in ("shell_bar_edge", "shell_bar_shine"):
            assert css_colour(os.path.join(SHARE, sheet), name).startswith("alpha(")
    dark = re.sub(r"/\*.*?\*/", "", read(os.path.join(SHARE, "shell-dark.css")), flags=re.S)
    assert ".panel-bar" not in dark          # the colours alone, no rule of its own


def test_the_bar_is_painted_with_the_tint():
    text = re.sub(r"/\*.*?\*/", "", read(os.path.join(SHARE, "shell.css")), flags=re.S)
    rule = re.search(r"window\.kite-panel \.panel-bar \{([^}]*)\}", text)
    assert rule and "background-color: @shell_bar;" in rule.group(1)
    assert "border-top: 1px solid @shell_bar_edge;" in rule.group(1)
    assert "box-shadow: inset 0 1px @shell_bar_shine;" in rule.group(1)
    # The window round the bar stays clear, so only the bar is tinted.
    window = re.search(r"window\.kite-panel \{([^}]*)\}", text)
    assert window and "background-color: transparent;" in window.group(1)


def test_start_is_frosted_too():
    """Owner, 2026-12-12: "do the same for start menu". The drawer takes the
    tint and the glass edge; the pinned title is frosted by start.py; the
    menus stay solid."""
    start = os.path.join(SHARE, "start.css")
    assert css_colour(start, "start_glass") == "alpha(@theme_bg_color, 0.78)"   # 85 until 2026-12-25
    for sheet in (start, os.path.join(SHARE, "shell-dark.css")):
        for name in ("start_glass_edge", "start_glass_shine"):
            assert css_colour(sheet, name).startswith("alpha(")
    text = re.sub(r"/\*.*?\*/", "", read(start), flags=re.S)
    drawer = re.search(r"\n\.kite-start \{([^}]*)\}", text).group(1)
    assert "background-color: @start_glass;" in drawer
    assert "border: 1px solid @start_glass_edge;" in drawer
    assert "inset 0 1px @start_glass_shine" in drawer
    # The pinned section title: owner, "make the section subtitle stick as pills
    # with solid background" (2026-12-12; a blurred strip was tried first).
    # then "make the pills like frosted glass": a see-through tint and the glass
    # edge, over the apps under it blurred by start.py (frosted_backdrop)
    pill = re.search(r"\.kite-start \.pinned-heading \{([^}]*)\}", text).group(1)
    assert css_colour(start, "start_pill_glass") == "alpha(@theme_base_color, 0.55)"
    assert "background-color: @start_pill_glass;" in pill
    assert "border: 1px solid @start_glass_edge;" in pill and "inset 0 1px @start_glass_shine" in pill
    assert "border-radius: 999px;" in pill and "padding: 6px 14px;" in pill
    code = read(os.path.join(SHELL, "kiteshell", "start.py"))
    assert "pinned-shadow" not in code
    assert 'self.pinned.connect("draw", self.draw_pill_backdrop)' in code
    # the label is the pill: GTK 3 gives an event box no CSS padding or line
    assert 'self.pinned = style(Gtk.Label(xalign=0), "heading", "pinned-heading")' in code
    # The open folder is a frosted panel over the lists (owner, 2026-12-26, as
    # Windows 11; for a day it was a card unfolded in place): what lies under
    # it is blurred, and hardly seen through its tint in both modes.
    apps = read(os.path.join(SHELL, "kiteshell", "startapps.py"))
    panel = apps[apps.index("    def draw_panel(self"):apps.index("    # ---- opening and closing ----")]
    assert '"start_folder"' in panel and '"start_line_strong"' in panel and "FILTER_BILINEAR" in panel and "\nRADIUS = 8 " in apps
    assert css_colour(start, "start_folder") == "alpha(@theme_base_color, 0.72)"
    assert css_colour(os.path.join(SHARE, "shell-dark.css"), "start_folder").startswith("alpha(#")


def test_frosted_backdrop_blurs_what_is_under_it():
    """start.frosted_backdrop, drawn off screen: a sharp black and white edge
    under the pill comes out as a soft ramp, and the base colour covers the
    sharp content first. Needs GTK and a display; skipped without them."""
    try:
        import sys
        sys.path.insert(0, SHELL)
        import cairo
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        if not Gtk.init_check()[0]:
            return
        from kiteshell import start
    except Exception:
        return

    class Stripes:
        """A stand-in source: black left half, white right half, 400 x 200."""
        def get_allocated_height(self):
            return 200

        def draw(self, cr):
            cr.set_source_rgb(0, 0, 0)
            cr.rectangle(0, 0, 200, 200)
            cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.rectangle(200, 0, 200, 200)
            cr.fill()

    out = cairo.ImageSurface(cairo.FORMAT_RGB24, 120, 30)
    cr = cairo.Context(out)
    cache = {}
    start.frosted_backdrop(cr, Stripes(), 140, 50, 120, 30, 15, (0.5, 0.5, 0.5), cache)
    out.flush()
    data, stride = out.get_data(), out.get_stride()

    def grey(x, y):
        return data[y * stride + x * 4 + 1]          # green channel, BGRx
    row = [grey(x, 15) for x in range(0, 120, 2)]
    assert row[0] < 40 and row[-1] > 215, row          # dark left, light right
    middle = [v for v in row if 40 <= v <= 215]
    assert len(middle) >= 3, row                       # a soft ramp, not a cut
    assert cache, "the blurred copy is kept"


def test_folder_animation_eases_out():
    """The folder's level follows start.ease_out: quick at first, settling."""
    import sys
    sys.path.insert(0, SHELL)
    from kiteshell import start
    assert start.ease_out(0) == 0 and start.ease_out(1) == 1
    assert start.ease_out(0.5) > 0.5
    assert start.ease_out(-1) == 0 and start.ease_out(2) == 1


def test_popups_and_notifications_are_frosted():
    """Owner, 2026-12-12: "apply frosted and tint to quick setting, calendar
    and notification": the pop-up cards (quick settings, the bar's overflow
    lists), the calendar's two cards and the notification cards take an 85 %
    tint of their own colour and the glass edge, light or dark with the mode."""
    shell = os.path.join(SHARE, "shell.css")
    notify = os.path.join(SHARE, "notify.css")
    dark = os.path.join(SHARE, "shell-dark.css")
    assert css_colour(shell, "shell_glass") == "alpha(@shell_surface, 0.85)"
    assert css_colour(notify, "notify_glass") == \
        "alpha(mix(@theme_bg_color, @theme_base_color, 0.5), 0.85)"
    for sheet in (shell, notify, dark):
        for name in ("shell_glass_edge", "shell_glass_shine"):
            assert css_colour(sheet, name).startswith("alpha("), (sheet, name)
    text = re.sub(r"/\*.*?\*/", "", read(shell), flags=re.S)
    for selector in (r"\.kite-popup-card", r"\.kite-subcard"):
        rule = re.search(r"\n%s \{([^}]*)\}" % selector, text).group(1)
        assert "background-color: @shell_glass;" in rule, selector
        assert "border: 1px solid @shell_glass_edge;" in rule, selector
    shadows = re.search(r"\.kite-popup-card,\n\.kite-subcard \{([^}]*)\}", text).group(1)
    assert "inset 0 1px @shell_glass_shine" in shadows
    card = re.search(r"\.kite-notify \.card \{([^}]*)\}",
                     re.sub(r"/\*.*?\*/", "", read(notify), flags=re.S)).group(1)
    assert "background-color: @notify_glass;" in card
    assert "border: 1px solid @shell_glass_edge;" in card and "inset 0 1px @shell_glass_shine" in card


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
