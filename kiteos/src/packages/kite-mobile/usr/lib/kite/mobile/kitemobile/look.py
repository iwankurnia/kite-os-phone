"""The phone's style sheet, and the colours that depend on the mode; one of them
is worked out: accent-coloured words that read (4.5:1) on a card, on the page and on the
soft accent fill, in light and in dark."""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

FLOOR = 4.7
PRIORITY = Gtk.STYLE_PROVIDER_PRIORITY_USER + 5
CLEAR = 7.0                     # the same while High contrast is on
_state = {"done": False, "words": None, "colour": None}
# High contrast (Settings > Accessibility): the phone's greys at full strength on black or white, every line drawn.
CONTRAST = """@define-color theme_fg_color %(ink)s;
@define-color theme_text_color %(ink)s;
@define-color kite_page %(paper)s;
@define-color kite_surface %(paper)s;
@define-color km_second %(ink)s;
@define-color kite_muted %(ink)s;
@define-color km_line %(ink)s;
@define-color kite_line %(ink)s;
@define-color km_press alpha(%(ink)s, 0.25);
@define-color kite_fill alpha(%(ink)s, 0.14);
@define-color kite_fill_hover alpha(%(ink)s, 0.18);
@define-color kite_fill_active alpha(%(ink)s, 0.30);
.km-window, .km-window.background, .km-sheet, .km-sheet.background, .ms-surface, .ms-surface.background,
.km-window list, .km-window row, .km-sheet list, .km-sheet row, .ms-surface list, .ms-surface row { color: %(ink)s; }
.km-window button.km-big, .km-sheet button.km-big { box-shadow: inset 0 0 0 1px %(ink)s; }
.km-window list.kite-card > row.km-chosen { box-shadow: inset 0 0 0 2px %(ink)s; }
"""


def high_contrast():
    """GTK's own HighContrast theme is in use (its other name is the dark one)."""
    settings = Gtk.Settings.get_default()
    return settings is not None and "highcontrast" in (settings.get_property("gtk-theme-name") or "").lower()


def readable(accent, grounds, floor=FLOOR):
    """ACCENT (r, g, b), moved towards black or white (whichever the GROUNDS
    are far from) until it reads on every one of them."""
    import kitetheme as kt
    dark = sum(kt.luminance(g) for g in grounds) / len(grounds) < 0.18
    goal = (255, 255, 255) if dark else (0, 0, 0)
    for step in range(0, 51):
        colour = kt.mix(accent, goal, step / 50.0)
        if min(kt.contrast(colour, g) for g in grounds) >= floor:
            break
    return tuple(int(round(c)) for c in colour)


def own_contrast():
    """High contrast is white on black in dark mode here (CONTRAST): the shared module leaves it light on laptops."""
    try:
        import kitetheme
        kitetheme.CONTRAST_HAS_DARK = True
    except ImportError:
        pass


def load():
    """Put mobile.css on the screen (once) and follow the theme."""
    screen = Gdk.Screen.get_default()
    if _state["done"] or screen is None:
        return
    _state["done"] = True
    own_contrast()
    from . import SHARE
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(os.path.join(SHARE, "mobile.css"))
    except GLib.Error as e:
        print("kitemobile: mobile.css: %s" % e.message, flush=True)
        return
    # above the account's gtk.css (KiteOS's rules for every GTK app) and the
    # dark sheets of kitetheme.py
    Gtk.StyleContext.add_provider_for_screen(screen, provider, PRIORITY)
    _state["words"] = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_screen(screen, _state["words"], PRIORITY + 1)
    follow()
    try:
        import kitetheme
        kitetheme.connect(lambda *_: follow())
    except ImportError:
        pass
    Gtk.Settings.get_default().connect("notify::gtk-theme-name", lambda *_: GLib.idle_add(follow))


def app_css(path):
    """An app's own style sheet, above the phone's."""
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(path)
    except GLib.Error as e:
        print("kitemobile: %s: %s" % (path, e.message), flush=True)
        return
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, PRIORITY + 2)


def follow():
    import kitetheme as kt
    clear = high_contrast()
    if _state["colour"] and _state["colour"].get("clear") != clear:
        _state["words"].load_from_data(b"")             # else its own colours would be read below
    context = Gtk.StyleContext()
    context.set_screen(Gdk.Screen.get_default())
    path = Gtk.WidgetPath()
    path.append_type(Gtk.Window)
    context.set_path(path)

    def colour(name):
        found, c = context.lookup_color(name)
        return tuple(int(round(v * 255)) for v in (c.red, c.green, c.blue)) if found else None
    accent, page, card = colour("kite_accent"), colour("kite_page"), colour("kite_surface")
    if None in (accent, page, card):
        return False
    dark = is_dark(kt, page, clear)
    if clear:
        page = card = (0, 0, 0) if dark else (255, 255, 255)
    # glass: a card's colour over the brightest or darkest wallpaper there may be
    pane = kt.mix(card, (255, 255, 255) if dark else (0, 0, 0), 0.12)
    grounds = [page, card, *(kt.over(accent, 0.16, ground) for ground in (card, page, pane))]
    names = {"km_accent_words": kt.hexc(readable(accent, grounds, CLEAR if clear else FLOOR)),
             "km_raised": "#4b4b4b" if dark else kt.hexc(card),
             "km_snack": "#ededed" if dark else "#2e2e2e", "km_on_snack": "#1b1b1b" if dark else "#ffffff",
             "km_success": "#6ccb5f" if dark else "#0f7b0f"}
    if dict(names, clear=clear) != _state["colour"]:
        _state["colour"] = dict(names, clear=clear)
        text = "".join("@define-color %s %s;\n" % n for n in names.items())
        if clear:
            text += CONTRAST % ({"ink": "#ffffff", "paper": "#000000"} if dark else {"ink": "#000000", "paper": "#ffffff"})
        _state["words"].load_from_data(text.encode())
    return False


def is_dark(kt, page, clear):
    """High contrast has colours of its own, so only the mode says whether it is dark."""
    return kt.is_dark() if clear else kt.luminance(page) < 0.18
