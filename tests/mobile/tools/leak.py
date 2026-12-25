#!/usr/bin/python3
"""Does the kit let go of what it showed? leak.py [CASE,CASE...] [-v]

Every part of kitemobile is put on a page, tied to it the way apps do (an attribute, a callback), and the
page is opened and left ROUNDS times; the sheets are opened and closed. Afterwards none of their widgets may
be left. Needs a Wayland session, and nothing of KiteOS installed when REPO is set to a copy of the
repository. -v says who holds the first one that is left. Exit 1 when something stays.

What to look for: GTK's references are invisible to Python's collector. A widget that was not destroyed keeps
its children, they their callbacks, and those the page. So: destroy what is left, and give GTK no bound
method where it keeps the function for the widget's life (set_header_func, set_sort_func, set_filter_func)."""
import gc
import os
import sys
import time
import types

if os.environ.get("REPO"):
    P = os.environ["REPO"] + "/kiteos/src/packages/"
    sys.path[:0] = [P + "kite-mobile/usr/lib/kite/mobile", P + "kite-shell/usr/lib/kite/ui", P + "kite-shell/usr/lib/kite/shell"]
    os.environ.setdefault("KITE_MOBILE_SHARE", P + "kite-mobile/usr/share/kite/mobile")
    os.environ.setdefault("KITE_UI_DIR", P + "kite-shell/usr/lib/kite/ui")
else:
    sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/ui", "/usr/lib/kite/shell"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402
import kitemobile as km  # noqa: E402

WARM, ROUNDS = 3, 6
PAIR = [("a", "One"), ("b", "Two")]


class Shown(km.Page):
    """A page as apps write them: it keeps its parts, and they call it."""

    def __init__(self, make=None, **how):
        super().__init__("A page", **how)
        self.on_shown = self.go
        self.keep = make(self) if make else None
        if self.keep is not None:
            self.add(self.keep)
            self.keep.kite_page = self

    def go(self, *_):
        """What a button does."""


def swipe(p):
    return km.Card(km.SwipeRow(km.Row("A row", on_activate=p.go), left=("user-trash-symbolic", "Delete", p.go)))


def pressed_long(p):
    return km.on_long_press(km.Card(km.Row("A row", on_activate=p.go)), p.go)


def list_box(p):
    box = Gtk.ListBox()
    box.add(km.Row("A row", on_activate=p.go))
    return box


def in_scroller(p):
    entry = Gtk.TextView()
    entry.get_buffer().connect("changed", p.go)
    scroller = km.Scroller(entry)
    scroller.kite_page = p
    return scroller


PAGES = {
    "nothing": None,
    "button": lambda p: km.BigButton("Go", p.go),
    "words button": lambda p: km.TextButton("Go", p.go),
    "icon button": lambda p: km.IconButton("list-add-symbolic", "Add", p.go),
    "label": lambda p: km.Label("Words", lines=3),
    "row": lambda p: km.Card(km.Row("A row", "Below", icon="list-add-symbolic", on_activate=p.go), km.Row("Another")),
    "switch": lambda p: km.Card(km.SwitchRow("A switch", on_change=p.go)),
    "slider": lambda p: km.Card(km.SliderRow("A slider", 1, 0, 5, 1, p.go)),
    "swipe row": swipe,
    "long press": pressed_long,
    "list": list_box,
    "chips": lambda p: km.Chips(PAIR, p.go, "a", name="Which"),
    "segmented": lambda p: km.Segmented(PAIR, p.go, "a", name="Which"),
    "field": lambda p: km.Field("Name", "", on_change=p.go, on_done=p.go),
    "password": lambda p: km.Field("Password", purpose="password", on_change=p.go),
    "search": lambda p: km.SearchField("Search", p.go),
    "tiles": lambda p: km.Tiles(km.Tile("folder", "A tile", p.go)),
    "meter": lambda p: km.Panel(km.Meter(0.4, "Used")),
    "person": lambda p: km.Avatar("Alex Morgan"),
    "scroller": in_scroller,
    "foot": lambda p: None,
    "top": lambda p: None,
    "refresh": lambda p: None,
    "state": lambda p: None,
}


def make_page(name):
    make = PAGES[name]
    if name == "foot":
        page = Shown(make, foot=km.BigButton("Go", lambda: page.go()))
    elif name == "top":
        page = Shown(make, top=km.SearchField("Search", lambda _t: page.go()),
                     actions=[km.IconButton("view-more-symbolic", "More", lambda: page.go())])
    elif name == "refresh":
        page = Shown(make, on_refresh=lambda: page.go())
    else:
        page = Shown(make)
    if name == "state":
        page.set_state("failed", button=("Again", page.go))
    return page


def soon(sheet_of, value=None):
    """Answer a question that waits, as a tap would."""
    def answer():
        if not sheet_of.kite_phone.sheets:
            return True
        sheet_of.kite_phone.sheets[-1].close(value)
        return False
    GLib.timeout_add(80, answer)


def ask(window):
    soon(window, "words")
    assert km.ask_text(window, "A name", value="Old") == "words"


def ask_long(window):
    soon(window, "words")
    assert km.ask_text(window, "A note", multiline=True) == "words"


def confirm(window):
    soon(window, True)
    assert km.confirm(window, "Delete it?", "It cannot be put back.", ok="Delete", danger=True)


SHEETS = {
    "sheet": lambda w: km.Sheet(w, "A sheet", km.Card(km.Row("A row", on_activate=w.present))).open(),
    "actions": lambda w: km.ActionSheet(w, "One thing", [("user-trash-symbolic", "Delete", w.present), None,
                                                        ("list-add-symbolic", "Add", w.present)]).open(),
    "choice": lambda w: km.choose(w, "Which", PAIR, "a", w.present),
    "question": confirm,
    "words asked for": ask,
    "a note asked for": ask_long,
    "snackbar": lambda w: w.snack("Deleted", undo=w.present),
}


def spin(ms):
    end = time.monotonic() + ms / 1000
    GLib.timeout_add(ms, lambda: False)
    while time.monotonic() < end:
        Gtk.main_iteration()


def there():
    gc.collect()
    gc.collect()
    return [o for o in gc.get_objects() if isinstance(o, (Gtk.Widget, km.Sheet))]


def holders(thing, depth=0, seen=None):
    seen = seen if seen is not None else {id(thing)}
    for by in gc.get_referrers(thing) if depth < 5 else ():
        if id(by) in seen or isinstance(by, (types.FrameType, list)):
            continue
        seen.add(id(by))
        what = [k for k, v in by.items() if v is thing][:2] if isinstance(by, dict) else repr(by)[:100]
        print("     " + "  " * depth, type(by).__name__, "refs=%d" % by.__grefcount__ if hasattr(by, "__grefcount__") else "", what)
        holders(by, depth + 1, seen)


def main(window, wanted):
    bad = 0
    for name in [*PAGES, *SHEETS]:
        if wanted and name not in wanted:
            continue

        def once():
            if name in PAGES:
                window.push(make_page(name))
                spin(90)
                window.pop()
            else:
                SHEETS[name](window)
                spin(60)
                if window.kite_phone.sheets:
                    window.kite_phone.sheets[-1].dismissed("back")
                if window.kite_phone.snackbar:
                    window.kite_phone.snackbar.gone()
            spin(40)
        for _ in range(WARM):
            once()
        spin(500)
        before = {id(o) for o in there()}
        for _ in range(ROUNDS):
            once()
        spin(500)
        left = [o for o in there() if id(o) not in before]
        # one more or less of something is GTK's own coming and going; each round leaving something is not
        fault = len(left) >= ROUNDS
        bad += fault
        kinds = sorted({type(o).__name__ for o in left})
        print("%-4s %-18s %3d left %s" % ("FAIL" if fault else "ok", name, len(left), " ".join(kinds[:8])), flush=True)
        if fault and "-v" in sys.argv:
            holders(next((o for o in left if isinstance(o, (Shown, km.Sheet))), left[0]))
        del left
    sys.stdout.flush()
    os._exit(1 if bad else 0)           # nothing of a widget's end may hold it up


if __name__ == "__main__":
    names = [n for a in sys.argv[1:] if a != "-v" for n in a.split(",")]
    WINDOW = km.PhoneWindow(title="Leaks")
    WINDOW.push(km.Page("First"))
    WINDOW.show_all()
    GLib.timeout_add(400, main, WINDOW, names)
    Gtk.main()
