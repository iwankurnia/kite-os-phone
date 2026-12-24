"""Tabs in the title bar, shared by Files, Terminal and Text Editor
(owner, 2026-12-02; A4-17, A5-14): the GTK-free order and keys (ui/kitetabs.py),
the Terminal's tab names, and that the three apps use the one strip."""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "ui"))
sys.path.insert(0, os.path.join(ROOT, "apps"))

import kitetabs  # noqa: E402
from kiteapps import termargs  # noqa: E402
from kitefiles import tabs as filetabs  # noqa: E402


class T:
    def __init__(self, name):
        self.id = kitetabs.new_id()
        self.name = name

    def __repr__(self):
        return self.name


def names(model):
    return [t.name for t in model]


def test_add_selects_and_beside_stacks_after_current():
    m = kitetabs.TabList()
    assert m.active is None and m.current == -1
    a, b = m.add(T("a")), m.add(T("b"))
    assert m.active is b
    m.select(0)
    m.add_beside(T("a1"))
    m.add_beside(T("a2"))
    assert names(m) == ["a", "a1", "a2", "b"] and m.active is a
    assert m.find(b.id) is b and m.find(-1) is None


def test_close_chooses_right_neighbour_then_left():
    m = kitetabs.TabList()
    for n in "abcd":
        m.add(T(n))
    m.select(1)
    m.close(1)
    assert m.active.name == "c"
    m.select(len(m) - 1)
    m.close(len(m) - 1)
    assert m.active.name == "c" and names(m) == ["a", "c"]
    m.close(0)
    m.close(0)
    assert m.active is None and m.current == -1


def test_step_wraps_and_numbers():
    m = kitetabs.TabList()
    for n in "abc":
        m.add(T(n))
    assert m.select_next(1).name == "a"            # from the last: round to the first
    assert m.select_next(-1).name == "c"
    assert m.select_number(2).name == "b"
    assert m.select_number(9).name == "c"          # Ctrl+9: the last
    assert m.select_number(5) is None and m.active.name == "c"


def test_move_keeps_the_chosen_tab():
    m = kitetabs.TabList()
    for n in "abc":
        m.add(T(n))
    m.select(0)
    m.move(0, 2)
    assert names(m) == ["b", "c", "a"] and m.active.name == "a"


def test_files_model_is_the_shared_one():
    m = filetabs.Tabs()
    assert isinstance(m, kitetabs.TabList)
    one = m.new("/a")
    m.open_beside("/a/1")
    assert [t.location for t in m] == ["/a", "/a/1"] and m.active is one


def test_keys_every_app():
    k = kitetabs.key_action
    assert k("Tab", ctrl=True) == ("step", 1)
    assert k("ISO_Left_Tab", ctrl=True, shift=True) == ("step", -1)
    assert k("Tab", ctrl=True, shift=True) == ("step", -1)
    assert k("Page_Down", ctrl=True) == ("step", 1) and k("Page_Up", ctrl=True) == ("step", -1)
    assert k("1", ctrl=True) == ("number", 1) and k("9", ctrl=True) == ("number", 9)
    assert k("0", ctrl=True) is None                # Ctrl+0 is the zoom's
    assert k("t", ctrl=True) == ("new",) and k("w", ctrl=True) == ("close",)
    assert k("T", ctrl=True, shift=True) == ("new",) and k("W", ctrl=True, shift=True) == ("close",)
    assert k("t") is None and k("Tab") is None and k("t", ctrl=True, alt=True) is None


def test_keys_terminal_leaves_ctrl_t_and_w_to_the_shell():
    k = kitetabs.key_action
    assert k("t", ctrl=True, terminal=True) is None
    assert k("w", ctrl=True, terminal=True) is None
    assert k("T", ctrl=True, shift=True, terminal=True) == ("new",)
    assert k("W", ctrl=True, shift=True, terminal=True) == ("close",)
    assert k("Tab", ctrl=True, terminal=True) == ("step", 1)
    assert k("3", ctrl=True, terminal=True) == ("number", 3)


def test_terminal_tab_names_are_the_folder():
    assert termargs.tab_title("kite@kite-rig: ~") == "~"
    assert termargs.tab_title("kite@kite-rig: ~/notes") == "notes"
    assert termargs.tab_title("kite@kite-rig: /usr/share/doc") == "doc"
    assert termargs.tab_title("kite@kite-rig: /") == "/"
    assert termargs.tab_title("htop") == "htop"
    assert termargs.tab_title("vim: notes.txt") == "vim: notes.txt"
    assert termargs.tab_title("") == "" and termargs.tab_title(None) is None


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def test_the_three_apps_use_the_one_strip():
    files = read("apps", "kitefiles", "window.py")
    assert "kiteui.TitleTabs(" in files and "set_title_tabs(" in files
    assert not os.path.exists(os.path.join(ROOT, "apps", "kitefiles", "tabstrip.py"))
    for app in ("kite-terminal", "kite-text"):
        text = read("apps", app)
        assert "kiteui.TitleTabs(" in text and "set_title_tabs(" in text, app
        assert "Gtk.Notebook" not in text, app          # no second row of tabs any more
        assert "kitetabs.TabList()" in text and "kiteui.tab_key(" in text, app
    assert "terminal=True" in read("apps", "kite-terminal")
    assert "modified_of=" in read("apps", "kite-text")   # the unsaved dot


def test_tab_css_is_shared():
    css = os.path.join(ROOT, "..", "..", "share", "kite")
    with open(os.path.join(css, "ui", "kite-ui.css"), encoding="utf-8") as f:
        shared = f.read()
    with open(os.path.join(css, "apps", "files.css"), encoding="utf-8") as f:
        files = f.read()
    for cls in ("kite-title-tab-body", "kite-title-tab-close", "kite-title-tab-dot", "kite-title-tab-scroll",
                "kite-title-tab-new", "kite-title-tabbed"):
        assert "." + cls in shared, cls
    assert not re.search(r"\.kite-files-tab\b", files)


def test_app_css_leaves_the_tab_buttons_to_kite_ui():
    """gtk-apps.css is a user style sheet (it wins over kite-ui.css): its
    generic title-bar button size must leave the tab strip's close button,
    "+" and scroll arrows alone."""
    with open(os.path.join(ROOT, "..", "..", "share", "kite", "shell", "gtk-apps.css"), encoding="utf-8") as f:
        css = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    rules = [r for r in re.findall(r"([^{}]+)\{([^}]*)\}", css) if "min-height: 26px" in r[1]]
    assert rules
    for selectors, _ in rules:
        for sel in selectors.split(","):
            if re.search(r"headerbar button\b", sel):
                for cls in ("titlebutton", "kite-title-tab-close", "kite-title-tab-new", "kite-title-tab-scroll"):
                    assert ":not(.%s)" % cls in sel, (sel, cls)


# ------------------------------------- a tab let go of just under its strip --
WINDOW = (26, 23, 1126, 723)        # left, top, right, bottom (the shadow outside)
BAR = 23 + 36                       # the tab bar's lower edge


def test_tear_tolerance_grows_with_the_text_scale():
    assert kitetabs.TEAR_TOLERANCE == 50
    assert kitetabs.tear_tolerance() == 50 and kitetabs.tear_tolerance(1.0) == 50
    assert kitetabs.tear_tolerance(1.25) == 62 and kitetabs.tear_tolerance(1.5) == 75
    assert kitetabs.tear_tolerance(0) == 50 and kitetabs.tear_tolerance("x") == 50 and kitetabs.tear_tolerance(None) == 50


def test_a_drop_just_under_the_bar_stays_on_the_strip():
    tol = kitetabs.tear_tolerance(1.0)
    assert kitetabs.drop_on_strip(400, BAR + 30, WINDOW, BAR, tol)          # +30 px: stays
    assert kitetabs.drop_on_strip(400, BAR + 50, WINDOW, BAR, tol)          # the line itself
    assert not kitetabs.drop_on_strip(400, BAR + 51, WINDOW, BAR, tol)
    assert not kitetabs.drop_on_strip(400, BAR + 80, WINDOW, BAR, tol)      # +80 px: a new window
    assert kitetabs.drop_on_strip(1100, 30, WINDOW, BAR, tol)               # over the caption buttons
    assert kitetabs.drop_on_strip(30, BAR + 10, WINDOW, BAR, tol)           # far left, still the window


def test_a_drop_outside_the_window_always_tears_out():
    tol = kitetabs.tear_tolerance(1.0)
    assert not kitetabs.drop_on_strip(10, BAR + 10, WINDOW, BAR, tol)       # left of the window (shadow)
    assert not kitetabs.drop_on_strip(1130, BAR + 10, WINDOW, BAR, tol)     # right of it
    assert not kitetabs.drop_on_strip(400, 10, WINDOW, BAR, tol)            # above it
    assert not kitetabs.drop_on_strip(None, None, WINDOW, BAR, tol)         # place unknown: as before
    assert not kitetabs.drop_on_strip(400, -5, WINDOW, BAR, tol)


def test_a_larger_text_scale_keeps_more_room():
    assert not kitetabs.drop_on_strip(400, BAR + 60, WINDOW, BAR, kitetabs.tear_tolerance(1.0))
    assert kitetabs.drop_on_strip(400, BAR + 60, WINDOW, BAR, kitetabs.tear_tolerance(1.25))


def test_nearest_slot_along_the_row():
    slots = [(30, 246), (246, 462), (462, 678)]
    assert kitetabs.nearest_slot(100, slots) == 0
    assert kitetabs.nearest_slot(300, slots) == 1                         # over a tab: that tab
    assert kitetabs.nearest_slot(677, slots) == 2
    assert kitetabs.nearest_slot(900, slots) == 2                         # past the last
    assert kitetabs.nearest_slot(0, slots) == 0                           # before the first
    assert kitetabs.nearest_slot(10, []) is None


def test_the_strip_asks_before_tearing_out():
    with open(os.path.join(ROOT, "ui", "kiteui.py"), encoding="utf-8") as f:
        text = f.read()
    failed = text[text.index("def _drag_failed"):text.index("def _drag_motion")]
    assert failed.index("strip.dropped_back(ctx, self.tab)") < failed.index("strip.on_tear_out(self.tab)")
    back = text[text.index("def dropped_back"):]
    assert "kitetabs.tear_tolerance(text_scale())" in back and "kitetabs.drop_on_strip(" in back
    assert "kitetabs.nearest_slot(" in back and "self.on_reorder(" in back


def test_a_leave_with_the_pointer_still_on_the_tab_does_not_end_the_hover():
    """The hover loop (a terminal at 100 % CPU, 2026-12-04): the close button
    appeared, the layout moved, a leave arrived, the button hid, the tab came
    back under the pointer, and so on. Only a pointer outside the tab ends it."""
    assert kitetabs.pointer_inside(0, 0, 160, 36) and kitetabs.pointer_inside(159, 35, 160, 36)
    assert not kitetabs.pointer_inside(160, 10, 160, 36) and not kitetabs.pointer_inside(10, -1, 160, 36)
    assert not kitetabs.pointer_inside(-3, 10, 160, 36)
    ui = open(os.path.join(ROOT, "ui", "kiteui.py"), encoding="utf-8").read()
    leave = ui[ui.index("    def _leave(self, _w, event):"):ui.index("    # ------------------------------------------------------ drag and drop")]
    assert "kitetabs.pointer_inside" in leave and "get_pointer()" in leave
    assert leave.index("pointer_inside") < leave.index('remove_class("hover")')
    enter = ui[ui.index("    def _enter(self, _w, _event):"):ui.index("    def _leave(self, _w, event):")]
    assert 'has_class("hover")' in enter              # already hovered: nothing to redo


def test_only_one_tab_shows_hover_and_leaving_the_strip_clears_it():
    """A fast pointer must not leave an old tab looking hovered."""
    ui = open(os.path.join(UI_DIR, "kiteui.py")).read() if "UI_DIR" in globals() else None
    if ui is None:
        import pathlib
        ui = (pathlib.Path(__file__).resolve().parents[2]
              / "packages/kite-shell/usr/lib/kite/ui/kiteui.py").read_text()
    enter = ui[ui.index("    def _enter(self, _w, _event):"):ui.index("    def _leave(self, _w, event):")]
    assert "self.strip.hover_only(self)" in enter
    assert "def hover_only(self, keep=None):" in ui
    assert "def _strip_leave(self, _w, event):" in ui
    assert 'self.connect("leave-notify-event", self._strip_leave)' in ui
