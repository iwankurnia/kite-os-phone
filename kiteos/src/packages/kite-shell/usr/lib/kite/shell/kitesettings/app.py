"""The Settings window: a side bar of pages with a search field, and the
page on its right. See page.py for what a page is.

One instance (Gtk.Application org.kiteos.Settings): `kite-settings PAGE`
while it runs hands PAGE to the running window and raises it. Other parts
can also call the action `open-page` with a page id:

    gdbus call --session --dest org.kiteos.Settings --object-path /org/kiteos/Settings \
        --method org.gtk.Actions.Activate open-page "[<'network'>]" {}

Nothing runs while the window is closed (the process exits with it), and a
page only listens to the system while it is the one on screen.
"""
import importlib
import os
import signal
import sys
import traceback

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import PAGES, search, widgets  # noqa: E402
from .page import BasePage  # noqa: E402

APP_ID = "org.kiteos.Settings"
CSS = os.environ.get("KITE_SETTINGS_CSS", "/usr/share/kite/shell/settings.css")
USAGE = """kite-settings [PAGE [ROW]]

Open KiteOS Settings, on PAGE when one is named, at its ROW (Start's search). A window that is already
open is raised and shown on that page.

Pages: %s

  -h, --help    this text
  --list        the page ids, one per line"""

JUMP_MS = 350
AIM_MS = 3000                   # how long a row is held in its place while its page fills in


def log(text):
    print("kite-settings: %s" % text, file=sys.stderr)


class BrokenPage(BasePage):
    """Stands in for a page whose file could not even be loaded."""

    def __init__(self, window, name, error):
        super().__init__(window)
        self.id = name
        self.title = name.capitalize()
        self.icon = "dialog-warning-symbolic"
        self.error = error

    def build(self):
        return widgets.error_card("This page could not be loaded.", self.error)


def load_pages(window):
    """One Page object per name in PAGES; a page that fails to load is
    replaced by a stand-in, so the others still work."""
    pages = []
    for name in PAGES:
        try:
            module = importlib.import_module("kitesettings.pages." + name)
            page = module.Page(window)
            if page.id != name:
                raise ValueError("the page's id is %r, not %r" % (page.id, name))
        except Exception:                                   # a broken page must not take the window down
            log("page %s did not load:\n%s" % (name, traceback.format_exc()))
            page = BrokenPage(window, name, traceback.format_exc(limit=1).strip().splitlines()[-1])
        pages.append(page)
    return pages


def fit_to_screen(width, height):
    """The default window size, cut down to fit a small or scaled screen: the
    taskbar (40 px) and a little air are left free."""
    try:
        display = Gdk.Display.get_default()
        area = (display.get_primary_monitor() or display.get_monitor(0)).get_geometry()
        return min(width, area.width - 24), min(height, area.height - 40 - 28)
    except (AttributeError, TypeError):
        return width, height


class SettingsWindow(kiteui.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Settings", default_size=fit_to_screen(1040, 680))
        self.set_icon_name("preferences-system")
        # no minimum of its own: it shrinks to kiteui.SMALLEST, the side bar
        # hiding behind the title bar's menu button (kiteui.SideLayout)
        kiteui.add_class(self, "kite-settings")
        self.pages = {}                 # id -> page
        self.order = []                 # ids of the pages the side bar lists
        self.built = {}                 # id -> the page's scroller in the stack
        self.current = None
        self.filling = False

        for page in load_pages(self):
            try:
                listed = bool(page.available())
            except Exception:
                log("%s.available():\n%s" % (page.id, traceback.format_exc()))
                listed = True
            self.pages[page.id] = page
            if listed:
                self.order.append(page.id)
        self.index = search.build_index([self.pages[i] for i in self.order])

        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        kiteui.add_class(side, "kite-settings-side")
        kiteui.mica_side(side)          # the frosted wallpaper under it while focused (kiteui)
        side.set_size_request(self.side_width(), -1)
        self.side = side
        # a new text size (Appearance) widens or narrows the side bar with it
        settings = Gtk.Settings.get_default()
        text_size = settings.connect("notify::gtk-xft-dpi", lambda *_: GLib.idle_add(self.on_text_size))
        self.connect("destroy", lambda *_: settings.disconnect(text_size))      # (it would keep a closed window)
        self.search = kiteui.search_entry("Search settings")
        self.search.set_margin_top(12)
        self.search.set_margin_start(12)
        self.search.set_margin_end(12)
        self.search.connect("search-changed", self.on_search)
        self.search.connect("activate", self.on_search_enter)
        self.search.connect("stop-search", lambda *_: self.search.set_text(""))
        self.search.connect("key-press-event", self.on_search_key)
        side.pack_start(self.search, False, False, 0)
        # "Nothing found" sits right under the field, where the eye is (A4-19)
        self.no_hits = kiteui.label("Nothing found", "kite-muted", xalign=0.5)
        self.no_hits.set_no_show_all(True)
        self.no_hits.set_margin_top(12)
        side.pack_start(self.no_hits, False, False, 0)
        self.sidebar = Gtk.ListBox()
        kiteui.add_class(self.sidebar, "kite-sidebar")
        self.sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.sidebar.connect("row-selected", self.on_row_selected)
        self.sidebar.connect("row-activated", self.on_row_activated)
        self.sidebar.connect("key-press-event", self.on_sidebar_key)
        self.sidebar.connect("button-press-event", lambda *_: self.mark(None))
        self.side_scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(self.side_scroller).add(self.sidebar)
        # keyboard focus moving down the list scrolls it along
        self.sidebar.set_focus_vadjustment(self.side_scroller.get_vadjustment())
        side.pack_start(self.side_scroller, True, True, 0)
        # No line between the side bar and the page, as in Windows 11's
        # Settings: space separates them (a line would also stop short of the
        # top now that the title bar has no line under it).

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)
        self.stack.set_hexpand(True)
        self.stack.set_hhomogeneous(False)  # only the page on show says how narrow the window may be
        self.stack.set_vhomogeneous(False)
        body = kiteui.SideLayout(self, side, self.stack, tooltip="Pages")
        body.connect_narrow(self.on_narrow)
        self.layout = body
        self.add(body)

        self.fill_sidebar(search.search(self.index, ""))
        self.connect("key-press-event", self.on_key)
        self.connect("delete-event", self.on_close)
        body.show_all()
        self.header.show_all()

    # -------------------------------------------------------------- side bar --
    PAGE_MARGIN = (24, 12)              # px either side of a page: wide, narrow

    def on_narrow(self, narrow):
        """A narrow window gives its page more of the width: smaller margins."""
        for scroller in self.built.values():
            self.page_margins(scroller.column, narrow)

    def page_margins(self, column, narrow):
        margin = self.PAGE_MARGIN[1 if narrow else 0]
        column.set_margin_start(margin)
        column.set_margin_end(margin)

    def side_width(self):
        """Wide enough for the longest page name at the text size in use
        ("Mouse and touchpad" at 1.25), never under 232 px."""
        widest = 0
        for page_id in self.order:
            layout = self.create_pango_layout(self.pages[page_id].title)
            widest = max(widest, layout.get_pixel_size()[0])
        # list padding 8 + row padding 14 + icon 16 + gap 12 ... and the same on the right
        return max(232, widest + 8 + 14 + 16 + 12 + 14 + 8 + 12)

    def on_text_size(self):
        self.side.set_size_request(self.side_width(), -1)
        self.refit()
        return False

    def fill_sidebar(self, hits):
        """The side bar's rows for HITS: pages, then the rows found in them."""
        self.filling = True
        for child in self.sidebar.get_children():
            self.sidebar.remove(child)
        select = None
        for hit in hits:
            page = self.pages[hit.page]
            row = Gtk.ListBoxRow()
            row.page_id, row.row_key = hit.page, hit.row
            box = Gtk.Box(spacing=12)
            if hit.row is None:
                box.pack_start(kiteui.icon_image(page.icon, 16), False, False, 0)
                box.pack_start(kiteui.label(page.title, ellipsize=True), True, True, 0)
            else:
                kiteui.add_class(row, "kite-search-hit")
                box.pack_start(kiteui.icon_image("go-next-symbolic", 16), False, False, 0)
                text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                text.set_valign(Gtk.Align.CENTER)
                text.pack_start(kiteui.label(hit.title, ellipsize=True), False, False, 0)
                text.pack_start(kiteui.label(hit.page_title, "kite-muted", "kite-small", ellipsize=True),
                                False, False, 0)
                box.pack_start(text, True, True, 0)
            row.add(box)
            self.sidebar.add(row)
            if hit.row is None and hit.page == self.current:
                select = row
        self.sidebar.show_all()
        self.sidebar.select_row(select)
        self.no_hits.set_visible(not hits)
        self.filling = False

    def mark(self, row=None):
        """Ring the side-bar row the keyboard is on (GTK 3 gives a list row
        no :focus state to draw one by, A4-3); None clears it."""
        for other in self.sidebar.get_children():
            other.get_style_context().remove_class("kite-keyfocus")
        if row is not None:
            row.get_style_context().add_class("kite-keyfocus")

    def on_search(self, entry):
        self.fill_sidebar(search.search(self.index, entry.get_text()))

    def on_search_enter(self, _entry):
        rows = self.sidebar.get_children()
        if rows:
            self.show_page(rows[0].page_id, rows[0].row_key)

    def on_row_selected(self, _listbox, row):
        if row is not None and not self.filling:
            self.show_page(row.page_id, row.row_key)

    def on_row_activated(self, _listbox, row):
        # Enter on a row, or a click on the row that is already selected
        if row is not None and not self.filling and (row.row_key or row.page_id != self.current):
            self.show_page(row.page_id, row.row_key)

    def on_sidebar_key(self, _listbox, event):
        """As in Windows 11 (A4-3): the arrow keys walk the side bar without
        opening every page on the way (Bluetooth would make the computer
        visible, Network would scan), Enter or Space opens the one with the
        focus, Tab goes to the page and Shift+Tab back to the search field."""
        keys = event.keyval
        rows = [r for r in self.sidebar.get_children() if r.get_visible()]
        focus = self.get_focus()
        here = rows.index(focus) if focus in rows else -1
        step = {Gdk.KEY_Up: -1, Gdk.KEY_KP_Up: -1, Gdk.KEY_Down: 1, Gdk.KEY_KP_Down: 1,
                Gdk.KEY_Home: -len(rows), Gdk.KEY_End: len(rows)}.get(keys)
        if step is not None and rows:
            target = rows[max(0, min(len(rows) - 1, (here if here >= 0 else 0) + step))]
            target.grab_focus()
            self.mark(target)
            return True
        if keys in (Gdk.KEY_Tab, Gdk.KEY_KP_Tab) and not event.state & Gdk.ModifierType.SHIFT_MASK:
            self.mark(None)
            return self.focus_page()
        if keys == Gdk.KEY_ISO_Left_Tab or (keys == Gdk.KEY_Tab and event.state & Gdk.ModifierType.SHIFT_MASK):
            self.mark(None)
            self.search.grab_focus()
            return True
        return False

    def on_search_key(self, _entry, event):
        """Down or Tab from the search field goes to the side bar's chosen row."""
        if event.keyval in (Gdk.KEY_Down, Gdk.KEY_Tab) and not event.state & Gdk.ModifierType.SHIFT_MASK:
            rows = [r for r in self.sidebar.get_children() if r.get_visible()]
            if rows:
                target = self.sidebar.get_selected_row() or rows[0]
                target.grab_focus()
                self.mark(target)
                return True
        return False

    def focus_page(self):
        """The first control of the page on screen takes the focus."""
        scroller = self.built.get(self.current)
        if scroller is not None and scroller.child_focus(Gtk.DirectionType.TAB_FORWARD):
            return True
        return False

    def scroll_sidebar_to(self, row):
        """Keep the chosen row in view (kite-settings about at 768 px)."""
        if row is None or not row.get_mapped():
            return False
        alloc = row.get_allocation()
        adj = self.side_scroller.get_vadjustment()
        if alloc.y < adj.get_value():
            adj.set_value(alloc.y)
        elif alloc.y + alloc.height > adj.get_value() + adj.get_page_size():
            adj.set_value(alloc.y + alloc.height - adj.get_page_size())
        return False

    def select_in_sidebar(self, page_id):
        self.filling = True
        chosen = None
        for row in self.sidebar.get_children():
            if row.page_id == page_id and row.row_key is None:
                chosen = row
        if chosen is not None:
            self.sidebar.select_row(chosen)
            GLib.idle_add(self.scroll_sidebar_to, chosen)
        elif self.sidebar.get_selected_row() is not None and \
                self.sidebar.get_selected_row().page_id != page_id:
            self.sidebar.unselect_all()
        self.filling = False

    def on_key(self, _window, event):
        ctrl = event.state & Gdk.ModifierType.CONTROL_MASK
        if ctrl and event.keyval in (Gdk.KEY_f, Gdk.KEY_k):
            self.search.grab_focus()
            return True
        if ctrl and event.keyval in (Gdk.KEY_q, Gdk.KEY_w):
            self.close()
            return True
        if event.keyval == Gdk.KEY_Escape and self.search.get_text():
            self.search.set_text("")
            return True
        return False

    # ------------------------------------------------------------------ pages --
    def call(self, page, name):
        """Run a page's shown() or hidden(); its errors stay its own."""
        page.on_screen = name == "shown"
        if page.on_screen:
            page.visit += 1
            self.clear_trouble(page)
        try:
            getattr(page, name)()
        except Exception as e:
            log("%s.%s():\n%s" % (page.id, name, traceback.format_exc()))
            if page.on_screen:
                self.show_trouble(page, e)

    def show_trouble(self, page, error):
        """The page's work failed: a card that says so and "Try again", in
        place of a page that would wait for ever."""
        scroller = self.built.get(page.id)
        if scroller is None or scroller.trouble is not None:
            return
        again = kiteui.pill_button("Try again")
        again.connect("clicked", lambda _b: self.try_again(page))
        scroller.trouble = widgets.error_card("This page could not read what it shows.", str(error), again)
        scroller.column.pack_start(scroller.trouble, False, False, 0)
        scroller.trouble.show_all()
        scroller.body.hide()

    def clear_trouble(self, page):
        scroller = self.built.get(page.id)
        if scroller is not None and scroller.trouble is not None:
            scroller.trouble.destroy()
            scroller.trouble = None
            scroller.body.show()

    def try_again(self, page):
        self.call(page, "hidden")
        self.call(page, "shown")
        self.focus_page()

    def build_page(self, page):
        try:
            body = page.build()
            if not isinstance(body, Gtk.Widget):
                raise TypeError("build() returned %r, not a widget" % (body,))
        except Exception:
            log("page %s did not build:\n%s" % (page.id, traceback.format_exc()))
            page.shown = page.hidden = lambda: None          # what was not built has nothing to refresh
            body = widgets.error_card("This page could not be shown.",
                                      traceback.format_exc(limit=1).strip().splitlines()[-1])
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        column.set_margin_top(22)
        column.set_margin_bottom(28)
        self.page_margins(column, bool(self.layout.narrow))
        title = kiteui.page_title(page.title)
        page.heading = title.get_children()[0]      # a sub-page has a title of its own (page.set_heading)
        column.pack_start(title, False, False, 0)
        column.pack_start(body, False, False, 0)
        clamp = widgets.Clamp(720)
        clamp.add(column)
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroller.add(clamp)
        kiteui.let_go(scroller)
        scroller.column, scroller.body, scroller.trouble = column, body, None
        scroller.show_all()
        self.stack.add_named(scroller, page.id)
        self.built[page.id] = scroller
        return scroller

    def show_page(self, page_id, row_key=None):
        if page_id not in self.pages:
            log("there is no page called %r" % page_id)
            return False
        page = self.pages[page_id]
        if self.current != page_id:
            if self.current is not None:
                self.call(self.pages[self.current], "hidden")
            if page_id not in self.built:
                self.build_page(page)
            self.current = page_id
            if not row_key:                     # a page opens at its top (A4-34)
                adj = self.built[page_id].get_vadjustment()
                adj.set_value(adj.get_lower())
            self.stack.set_visible_child_name(page_id)
            self.call(page, "shown")
            GLib.idle_add(self.refit, page_id)
        self.select_in_sidebar(page_id)
        if row_key:
            GLib.idle_add(self.jump_to, page, row_key)
        return True

    def refit(self, page_id=None):
        """Make the page's column measure itself again, so that it scrolls to
        its last row (at text scale 1.25 and 1.5 a page could keep the height
        it had before it filled in, or before the text size changed, and lose
        its last row under the window's edge). GTK 3 stops passing a "size
        changed" up the widget tree at a widget that is already marked, and a
        page that is not on screen is never laid out, so a mark can stay on
        a row of it while the rows above keep their old sizes. Marking every
        widget of the page clears that. Runs when a page comes on screen,
        after it fills in (BasePage.later) and on a text-size change: a walk
        over one page's widgets, nothing while idle."""
        scroller = self.built.get(page_id or self.current)
        if scroller is None:
            return False

        def mark(widget):
            widget.queue_resize()
            if isinstance(widget, Gtk.Container):
                widget.forall(mark)
        mark(scroller)
        return False

    def jump_to(self, page, row_key):
        """Scroll a row into view and mark it for a moment. What a page shows comes in after it (networks,
        devices): the row is held in its place for AIM_MS while the page grows above it, or waited for
        when it is not there yet, unless somebody scrolls or goes to another page meanwhile."""
        self.end_aim()
        scroller = self.built.get(page.id)
        if page.anchors.get(row_key) is None or scroller is None:
            return False
        adj = scroller.get_vadjustment()
        aim = self.aim = {"page": page, "row": row_key, "adj": adj, "value": None, "upper": adj.get_upper(), "marked": False}
        aim["handlers"] = [adj.connect("changed", lambda *_: GLib.idle_add(self.aim_again, aim)),
                           adj.connect("value-changed", self.on_aim_moved, aim)]
        aim["timer"] = GLib.timeout_add(AIM_MS, lambda: (aim.update(timer=0), self.end_aim())[1])
        self.aim_again(aim)
        return False

    aim = None

    def end_aim(self):
        aim, self.aim = self.aim, None
        if aim is not None:
            for handler in aim["handlers"]:
                aim["adj"].disconnect(handler)
            if aim["timer"]:
                GLib.source_remove(aim["timer"])
        return False

    def on_aim_moved(self, adj, aim):
        """Moved by hand (and not by the page's growing or shrinking): the person has it."""
        if aim is self.aim and aim["value"] is not None and abs(adj.get_value() - aim["value"]) > 1 \
                and adj.get_upper() == aim["upper"]:
            self.end_aim()

    def aim_again(self, aim):
        if aim is not self.aim:
            return False
        if self.current != aim["page"].id:
            return self.end_aim()
        widget, adj = aim["page"].anchors.get(aim["row"]), aim["adj"]
        if widget is None or not widget.get_mapped():
            return False                                # hidden until the page knows more
        spot = widget.translate_coordinates(self.built[aim["page"].id].column, 0, 0)
        if spot is not None:
            aim["value"], aim["upper"] = max(0, min(spot[1] - 60, adj.get_upper() - adj.get_page_size())), adj.get_upper()
            adj.set_value(aim["value"])
        if not aim["marked"]:
            aim["marked"] = True
            kiteui.add_class(widget, "kite-flash")
            GLib.timeout_add(1200, lambda: (widget.get_style_context().remove_class("kite-flash"), False)[1])
        return False

    def show_first(self):
        if self.current is None and self.order:
            self.show_page(self.order[0])

    def on_close(self, *_):
        self.end_aim()
        if self.current is not None:
            self.call(self.pages[self.current], "hidden")
            self.current = None
        return False


class Settings(kiteui.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        kiteui.init("kite-settings", extra_css=CSS)
        action = Gio.SimpleAction.new("open-page", GLib.VariantType.new("s"))
        action.connect("activate", lambda _a, page: self.open(page.get_string()))
        self.add_action(action)

    def on_signal(self):
        for window in Gtk.Window.list_toplevels():     # an open dialog has its own loop: close it first
            if window is not self.window:
                window.destroy()
        if self.window is not None:
            self.window.on_close()
        self.quit()
        return GLib.SOURCE_REMOVE

    def do_activate(self):
        self.open(None)

    def do_command_line(self, command_line):
        args = [a for a in command_line.get_arguments()[1:] if not a.startswith("-")]
        page = args[0] if args else None
        if page is not None and page not in PAGES:
            command_line.printerr_literal("kite-settings: there is no page called %s (pages: %s)\n"
                                          % (page, ", ".join(PAGES)))
            page = None
        self.open(page, args[1] if page and len(args) > 1 else None)
        return 0

    def open(self, page, row=None):
        if self.window is None:
            self.window = SettingsWindow(self)
            self.window.connect("destroy", self.on_destroyed)
        if page:
            self.window.show_page(page)
            if row:
                # a window just made is laid out, and the page filled in, a moment later
                GLib.timeout_add(JUMP_MS, self.jump, page, row)
        self.window.show_first()
        self.window.present()
        focus = self.window.get_focus()
        if focus is self.window.search or focus is not None and focus.get_parent() is self.window.sidebar:
            # (the row of the page before kept the keyboard's ring when another program asked for a page)
            selected = self.window.sidebar.get_selected_row()
            (selected or self.window.sidebar).grab_focus()

    def jump(self, page, row):
        if self.window is not None and self.window.current == page:
            self.window.jump_to(self.window.pages[page], row)
        return False

    def on_destroyed(self, *_):
        self.window = None


def _phone_form():
    """On a phone the app is another one (package kite-mobile, phonesettings/):
    a list and pages over it. It uses this package's pages and code; the names
    below are what kite-settings and kite-apphost ask for."""
    try:
        import kitemobile
    except ImportError:
        return
    if not kitemobile.active():
        return
    try:
        from phonesettings import app
    except Exception:                       # the laptop's form still works, in one column
        log("no phone form:\n%s" % traceback.format_exc())
        return
    globals().update(Settings=app.Settings, main=app.main)


def main(argv):
    args = argv[1:]
    if any(a in ("-h", "--help") for a in args):
        print(USAGE % ", ".join(PAGES))
        return 0
    if "--list" in args:
        print("\n".join(PAGES))
        return 0
    GLib.set_prgname("kite-settings")
    app = Settings()
    # (in kite-apphost the host handles the signals for all its apps)
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, app.on_signal)
    return app.run(argv)


_phone_form()
