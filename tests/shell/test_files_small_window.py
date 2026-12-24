"""KiteOS Files in a small window (owner, 2026-12-12: every app can be made
as small as kiteui.SMALLEST, 360 x 400, and stays usable there): the side
bar hides behind the title bar's menu button (kiteui.SideLayout), the
search field becomes a button that puts the field in the path's place, the
command row drops its labels and then moves the edit buttons into "…",
Details hides the less needed columns, and the preview pane steps aside.

The toolbar, the preview row and the folder view are real GTK widgets in
off-screen windows."""
import os
import sys
import tempfile

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell",
                   "usr", "lib", "kite")
for part in ("ui", "apps", "shell"):
    sys.path.insert(0, os.path.abspath(os.path.join(LIB, part)))

import gi  # noqa: E402
import pytest  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402


def read(*parts):
    with open(os.path.join(LIB, *parts), encoding="utf-8") as f:
        return f.read()


def spin(times=60):
    ctx = GLib.MainContext.default()
    for _ in range(times):
        ctx.iteration(False)


class Frame(Gtk.Bin):
    """Gives its child exactly WIDTH (an off-screen window sizes itself to
    its child's natural width otherwise)."""
    width = 1000

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        return self.width, self.width

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(self.width)

    def do_get_preferred_height_for_width(self, width):
        child = self.get_child()
        return child.get_preferred_height_for_width(max(width, child.get_preferred_width()[0]))

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        self.get_child().size_allocate(allocation)


def offscreen(widget, width):
    frame = Frame()
    frame.width = width
    frame.add(widget)
    win = Gtk.OffscreenWindow()
    win.add(frame)
    win.show_all()
    win.frame = frame
    spin()
    return win


def resize(win, width):
    win.frame.width = width
    settle(win)


def settle(win):
    spin()
    win.frame.queue_resize()
    win.check_resize()          # an off-screen window keeps its size otherwise
    spin()


def display():
    if not Gtk.init_check(None)[0]:
        pytest.skip("no display")


# ------------------------------------------------------- pure rules --
def test_details_columns_fit_beside_the_name():
    from kitefiles import view
    cols = [("date", 150), ("size", 90), ("type", 170)]
    assert view.fit_columns(1000, 200, cols) == {"date", "size", "type"}
    assert view.fit_columns(360, 200, cols) == {"date"}          # 160 left: the date only
    assert view.fit_columns(300, 200, cols) == {"size"}          # 100 left: the date does not fit, size does
    assert view.fit_columns(250, 200, cols) == set()
    assert view.FIT_ORDER[0] == "date" and view.FIT_ORDER[-1] == "type"
    assert view.NAME_MIN <= view.NAME_WIDTH <= 220


def test_window_uses_the_side_layout_and_closes_it_on_a_pick():
    window = read("apps", "kitefiles", "window.py")
    assert "kiteui.SideLayout(self, self.sidebar, content" in window
    # a place picked by its menu (Open, Open in new tab) closes the drawer too
    assert 'connect("open", lambda _s, loc: self._side_close() or self.go(loc))' in window
    assert 'connect("open-tab", lambda _s, loc: self._side_close() or self.open_in_new_tab(loc))' in window
    # the side bar's drops still reach the window, whichever parent it has
    assert 'self.sidebar.connect("dropped", self._sidebar_dropped)' in window
    assert "self.toolbar.open_search()" in window
    toolbar = read("apps", "kitefiles", "toolbar.py")
    assert "set_size_request(SEARCH_WIDTH" not in toolbar      # never a fixed 280 px minimum


# ------------------------------------------------------------ toolbar --
def _toolbar():
    import kiteui  # noqa: F401
    from kitefiles.toolbar import Toolbar, menus
    tb = Toolbar(*menus())
    tb.path.set_parts([("Home", "/home/x"), ("Documents", "/home/x/Documents"),
                       ("A rather long folder name", "/home/x/Documents/A rather long folder name")],
                      "user-home-symbolic")
    return tb


def test_toolbar_wide_is_as_before():
    display()
    tb = _toolbar()
    win = offscreen(tb, 1000)
    assert not tb.compact
    assert tb.search.get_visible() and tb.path.get_visible() and not tb.search_button.get_visible()
    assert tb.search.get_allocated_width() == 280
    assert tb.commands.shown_child is tb.commands.kids[0]           # the labelled row
    win.destroy()


def test_toolbar_narrow_search_button_and_compact_commands():
    display()
    tb = _toolbar()
    assert tb.get_preferred_width()[0] <= 360 - 20
    win = offscreen(tb, 1000)
    resize(win, 340)
    assert tb.compact
    assert tb.path.get_visible() and not tb.search.get_visible() and tb.search_button.get_visible()
    assert tb.commands.shown_child is tb.commands.kids[2]           # icons, edit commands in "…"
    # the button (or Ctrl+F) puts the field in the path's place ...
    tb.search_button.clicked()
    settle(win)
    assert tb.searching and tb.search.get_visible() and not tb.path.get_visible()
    assert tb.search.get_allocated_width() > 150
    # ... words keep it there; emptied and left, the path comes back
    tb.search.set_text("report")
    spin()
    assert tb.searching
    tb.search.set_text("")
    win.set_focus(None)
    tb._search_moved()
    spin()
    assert not tb.searching and tb.path.get_visible() and not tb.search.get_visible()
    # wide again: both, no button
    resize(win, 1000)
    assert not tb.compact and tb.search.get_visible() and tb.path.get_visible()
    assert not tb.search_button.get_visible()
    win.destroy()


def test_command_rows_share_the_buttons_state():
    display()
    tb = _toolbar()
    tb.set_new_sensitive(False)
    assert not any(b.get_sensitive() for b in tb.new_buttons)
    tb.set_sort_icon(True)
    for b in tb.sort_buttons:
        assert b.get_child().get_children()[0].get_icon_name()[0] == "view-sort-descending-symbolic"
    # icon-only copies carry a tooltip (their words are not on screen)
    for b in tb.new_buttons[1:] + tb.sort_buttons[1:] + tb.view_buttons[1:]:
        assert b.get_tooltip_text()


# ------------------------------------------------------- preview row --
def test_preview_steps_aside_in_a_narrow_window():
    display()
    from kitefiles.preview import PreviewPane, PreviewRow, WIDTH, FILES_ROOM
    main = Gtk.Label(label="files")
    main.set_size_request(250, -1)
    pane = PreviewPane()
    row = PreviewRow(main, pane)
    win = offscreen(row, 1000)
    assert row.get_preferred_width()[0] == 250                     # never held wider by the pane
    assert pane.get_mapped() and main.get_allocated_width() == 1000 - WIDTH
    resize(win, FILES_ROOM + WIDTH - 1)
    assert not row.scroller.get_child_visible() and main.get_allocated_width() == FILES_ROOM + WIDTH - 1
    resize(win, 1000)
    assert row.scroller.get_child_visible()
    pane.hide()                                                     # View > Preview pane off
    settle(win)
    assert not row.scroller.get_visible() and main.get_allocated_width() == 1000
    win.destroy()


# -------------------------------------------------------- folder view --
def test_details_hides_columns_when_narrow():
    display()
    import kiteui  # noqa: F401
    from kitefiles.view import FolderView
    folder = tempfile.mkdtemp(prefix="kite-small-")
    with open(os.path.join(folder, "a.txt"), "w") as f:
        f.write("x")
    view = FolderView("details")
    view.load(folder)
    spin(200)
    assert view.get_preferred_width()[0] <= 340
    win = offscreen(view, 1000)
    view._show_page()
    spin()
    assert all(c.get_visible() for c in view.columns.values())
    resize(win, 360)
    spin()
    shown = {k for k, c in view.columns.items() if c.get_visible()}
    assert "name" in shown and "type" not in shown and shown <= {"name", "date", "size"}
    resize(win, 1000)
    spin()
    assert all(c.get_visible() for c in view.columns.values())
    win.destroy()
