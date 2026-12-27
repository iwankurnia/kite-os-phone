"""Task view by keyboard (A3-7), the slide between desktops and the desktop
pictures: the shell's side (kiteshell/taskview.py) with the compositor's IPC
stood in, and the plug-ins' sources and metadata (compositor/kite-wayfire).
No screen needed."""
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(REPO, "packages", "kite-shell")
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

import pytest  # noqa: E402
import wf_fake  # noqa: E402

taskview = pytest.importorskip("kiteshell.taskview")
from gi.repository import Gdk  # noqa: E402

NONE = Gdk.ModifierType(0)


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ keys --
def test_arrows_and_tab_move_the_selection():
    d = taskview.nav_direction
    assert d(Gdk.KEY_Left, NONE) == "left" and d(Gdk.KEY_KP_Left, NONE) == "left"
    assert d(Gdk.KEY_Right, NONE) == "right"
    assert d(Gdk.KEY_Up, NONE) == "up" and d(Gdk.KEY_Down, NONE) == "down"
    assert d(Gdk.KEY_Tab, NONE) == "next"
    assert d(Gdk.KEY_Tab, Gdk.ModifierType.SHIFT_MASK) == "prev"
    assert d(Gdk.KEY_ISO_Left_Tab, Gdk.ModifierType.SHIFT_MASK) == "prev"


def test_desktop_keys_and_letters_are_not_moves():
    d = taskview.nav_direction
    both = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SUPER_MASK
    assert d(Gdk.KEY_Left, both) is None              # Ctrl+Super+Left: the desktop to the left
    assert d(Gdk.KEY_Right, Gdk.ModifierType.MOD1_MASK) is None
    assert d(Gdk.KEY_a, NONE) is None
    assert d(Gdk.KEY_Return, NONE) is None
    # and the arrows still add nothing to the search
    assert taskview.typed(Gdk.KEY_Left, NONE) is None and taskview.typed(Gdk.KEY_Tab, NONE) is None


def test_delete_and_ctrl_w_close_the_chosen_window():
    k = taskview.is_close_window_key
    assert k(Gdk.KEY_Delete, NONE) and k(Gdk.KEY_KP_Delete, NONE)
    assert k(Gdk.KEY_w, Gdk.ModifierType.CONTROL_MASK)
    assert not k(Gdk.KEY_w, NONE)                      # a "w" typed into the search
    assert not k(Gdk.KEY_w, Gdk.ModifierType.SUPER_MASK)   # Super+W closes Task view instead
    assert not k(Gdk.KEY_Delete, Gdk.ModifierType.SHIFT_MASK)


# ------------------------------------------- the shell with a stand-in IPC --
class Key:
    def __init__(self, keyval, state=0):
        self.keyval, self.state = keyval, Gdk.ModifierType(state)


class FakeModel:
    count = 3

    def __init__(self):
        self.did = []

    def step(self, delta):
        self.did.append(("step", delta))

    def add(self, then_switch=False):
        self.did.append(("add", then_switch))
        return 2

    def close(self, index, done=None):
        self.did.append(("close", index))

    def current(self):
        return 0

    def names(self):
        return ["Desktop 1", "Work", "Desktop 3"]


@pytest.fixture
def tv(monkeypatch):
    """An open TaskView without surfaces; the plug-in's calls are recorded."""
    view = taskview.TaskView.__new__(taskview.TaskView)
    view.calls, view.answers = [], {}

    def call(method, data=None):
        view.calls.append((method, data or {}))
        answer = view.answers.get(method, {"result": "ok"})
        if isinstance(answer, Exception):
            raise answer
        return answer
    wf_fake.answer_with(monkeypatch, taskview.wf, call)
    view.app = type("App", (), {"parts": {}})()
    view.model = FakeModel()
    view.open, view.text = True, ""
    view.search = None
    view.renaming, view.renamed_from = -1, ""
    view.for_start = ""
    monkeypatch.setattr(taskview.GLib, "timeout_add", lambda _ms, fn, *a: fn(*a) and 0)
    return view


def press(tv, *keys):
    for key in keys:
        assert tv.on_search_key(None, key if isinstance(key, Key) else Key(key)) is True


def test_typing_filters_the_windows_and_backspace_takes_a_letter_off(tv):
    press(tv, Gdk.KEY_f, Gdk.KEY_i)
    assert tv.text == "fi"
    assert tv.calls == [("kite-overview/filter", {"text": "f"}), ("kite-overview/filter", {"text": "fi"})]
    press(tv, Gdk.KEY_BackSpace)
    assert tv.text == "f" and tv.calls[-1] == ("kite-overview/filter", {"text": "f"})


def test_escape_clears_the_search_first_then_closes(tv):
    press(tv, Gdk.KEY_f, Gdk.KEY_Escape)
    assert tv.text == "" and tv.calls[-1] == ("kite-overview/filter", {"text": ""})
    press(tv, Gdk.KEY_Escape)
    assert tv.calls[-1] == ("kite-overview/close", {})


def test_arrow_keys_reach_the_compositor_not_the_search(tv):
    for key, way in ((Gdk.KEY_Left, "left"), (Gdk.KEY_Down, "down"), (Gdk.KEY_Tab, "next")):
        press(tv, key)
        assert tv.calls[-1] == ("kite-overview/select", {"direction": way})
    assert tv.text == ""


def test_pages_and_ends_change_the_desktop(tv):
    press(tv, Gdk.KEY_Page_Down, Gdk.KEY_Page_Up, Gdk.KEY_Home, Gdk.KEY_End)
    assert tv.calls == [("kite-overview/step", {"delta": 1}), ("kite-overview/step", {"delta": -1}),
                        ("kite-overview/go", {"desktop": 0}), ("kite-overview/go", {"desktop": 2})]


def test_f2_names_the_desktop_on_screen(tv, monkeypatch):
    asked = []
    monkeypatch.setattr(tv, "start_rename", asked.append)
    place = {"x": 5, "y": 6, "width": 100, "height": 50}
    tv.answers["kite-overview/state"] = {"current": 1, "thumbnails": [{}, place]}
    press(tv, Gdk.KEY_F2)
    assert asked == [dict(place, desktop=1)] and tv.text == ""
    tv.answers["kite-overview/state"] = {"current": 1}
    press(tv, Gdk.KEY_F2)
    assert len(asked) == 1


class Field:
    """The name's field, and its window."""
    def __init__(self, text=""):
        self.text = text

    def get_text(self):
        return self.text

    def hide(self):
        pass


@pytest.mark.parametrize("typed, plan, named", [
    ("Music", [1, 2, 3], (1, "Music")),            # the first went: the third is the second now
    ("Music", [0, 1, 3], None),                    # it went itself
    ("Music", [0, 1, None, 2, 3], (3, "Music")),   # one came before it
    ("Desktop 3", [1, 2, 3], None),                # nothing was typed
    ("Music", [0, 1, 2, 3], (2, "Music")),
])
def test_a_name_being_typed_stays_with_its_desktop(tv, monkeypatch, typed, plan, named):
    done = []
    tv.search = type("S", (), {"queue_draw": lambda s: None})()
    monkeypatch.setattr(taskview, "set_keyboard", lambda *_a: None)
    tv.model.on_plan = lambda event: done.append("plan")
    tv.model.rename = lambda index, name: done.append((index, name))
    tv.osd_wait = 0
    tv.renaming, tv.renamed_from = 2, "Desktop 3"
    tv.rename, tv.rename_entry = Field(), Field(typed)
    tv.on_overview({"event": "kite-overview/desktops", "map": plan, "names": []})
    assert done == ["plan"] + ([named] if named else [])
    assert tv.renaming == -1


def test_enter_opens_what_the_compositor_would(tv):
    tv.answers["kite-overview/state"] = {"target": 7, "selected": None}
    press(tv, Gdk.KEY_Return)
    assert tv.calls[-1][0] == "kite-overview/activate"


def test_enter_with_no_match_hands_the_words_to_start(tv):
    asked = []
    tv.app.parts["start"] = type("Start", (), {"search_for": lambda _self, words: asked.append(words)})()
    tv.text = "paint"
    tv.answers["kite-overview/state"] = {"target": None}
    press(tv, Gdk.KEY_Return)
    assert asked == [] and tv.calls[-1] == ("kite-overview/close", {})
    # not before Task view has closed: Start goes when a window gets the keyboard
    tv.on_overview({"event": "kite-overview", "state": "closed"})
    assert asked == ["paint"]
    tv.on_overview({"event": "kite-overview", "state": "closed"})
    assert asked == ["paint"]


def test_enter_on_an_empty_desktop_closes(tv):
    tv.answers["kite-overview/state"] = {"target": None}
    press(tv, Gdk.KEY_Return)
    assert tv.calls[-1] == ("kite-overview/close", {})


def test_space_opens_the_ringed_window_and_is_a_letter_otherwise(tv):
    tv.answers["kite-overview/state"] = {"selected": 4}
    press(tv, Gdk.KEY_space)
    assert tv.calls[-1][0] == "kite-overview/activate"
    tv.answers["kite-overview/state"] = {"selected": None}
    press(tv, Gdk.KEY_space)                       # nothing typed yet: no blank search
    assert tv.text == ""
    press(tv, Gdk.KEY_a, Gdk.KEY_space, Gdk.KEY_b)
    assert tv.text == "a b"


def test_delete_closes_through_the_plugin(tv):
    press(tv, Gdk.KEY_Delete)
    assert tv.calls[-1] == ("kite-overview/close-selected", {})


def test_a_compositor_that_is_gone_breaks_nothing(tv):
    for name in ("select", "state", "filter", "close"):
        tv.answers["kite-overview/" + name] = taskview.wf.Error("gone")
    press(tv, Gdk.KEY_Left, Gdk.KEY_a, Gdk.KEY_Return, Gdk.KEY_Escape)


def test_without_the_plugin_the_stock_one_opens(tv, monkeypatch):
    tv.open = False
    tv.model.reload = lambda: None
    monkeypatch.setattr(taskview.TaskView, "listen", lambda self: None)
    monkeypatch.setattr(taskview.TaskView, "hold_bar", lambda self, on: 0)
    tv.answers["kite-overview/open"] = taskview.wf.Error("No such method found!")
    monkeypatch.setattr(taskview.wf, "methods", lambda: {"scale/toggle"})
    tv.start_open()
    assert tv.calls[-1][0] == "scale/toggle"
    # the plug-in is there but cannot open now (the session is locked): then nothing does, or Wayfire's own overview
    # would stay behind and keep Task view shut after it
    monkeypatch.setattr(taskview.wf, "methods", lambda: {"scale/toggle", "kite-overview/open"})
    tv.answers["kite-overview/open"] = taskview.wf.Error("Task view cannot open now")
    tv.start_open()
    assert tv.calls[-1][0] == "kite-overview/open"


def test_the_search_field_follows_to_another_screen(tv, monkeypatch):
    seen = []
    tv.search = type("Search", (), {"show": lambda s: seen.append("shown"), "hide": lambda s: seen.append("hidden"),
                                    "queue_draw": lambda s: None})()
    monkeypatch.setattr(taskview, "set_keyboard", lambda _w, mode: seen.append(mode))
    named = []
    tv.model.rename = lambda index, name: named.append((index, name))
    tv.text, tv.renaming, tv.renamed_from = "mail", 1, "Work"
    tv.rename, tv.rename_entry = Field(), Field("Home")
    tv.on_overview({"event": "kite-overview", "state": "moved", "output-id": 1})
    assert named == [(1, "Home")] and tv.open and tv.text == "mail"
    assert seen[-3:] == ["hidden", "EXCLUSIVE", "shown"]
    tv.open = False
    seen.clear()
    tv.on_overview({"event": "kite-overview", "state": "moved", "output-id": 1})
    assert seen == []


def test_task_view_outlives_a_screen():
    """The screen goes: everything that is on it is let go of before Wayfire gives its windows to the others, and the
    rest waits for the idle. (Whether that holds, the random runs with AddressSanitizer say.)"""
    gone = OVERVIEW[OVERVIEW.index("void handle_output_removed("):OVERVIEW.index("void leave_screen(")]
    assert gone.index("finish();") < gone.index("leave_screen(") < gone.index("screens.erase(output)")
    assert gone.index("screens.erase(output)") < gone.index("settle_soon()")
    leave = OVERVIEW[OVERVIEW.index("void leave_screen("):OVERVIEW.index("// ------------------------------------------------- opening and closing --")]
    for name in ("again.disconnect()", "drag.from", "drag.over", "selected", "hovered", "pressed", "touch_hit",
                 "touch_on", "pointer_on", "put_away(s)"):
        assert name in leave, name


def between(start, end):
    return OVERVIEW[OVERVIEW.index(start):OVERVIEW.index(end, OVERVIEW.index(start))]


def test_what_is_in_the_hand_waits_for_its_window():
    """The window in the hand, or the one with the ring, went to another screen: it is given back after every look at
    the windows, until the button, finger or tip is let go or Task view closes."""
    assert OVERVIEW.count("scan(true); regain();") == 2  # (the desktop's news; a new size or desktop)
    settle = between("    void settle_screens()", "    void regain()")
    assert settle.index("scan(true);") < settle.index("regain();")
    for start, end in (("on_mouse_button =", "void carried_by_mouse()"), ("    bool taken_up(", "touch_forget();"),
                       ("    void drop_nothing()", "    // ----"), ("    void finish()\n", "    void put_away(")):
        assert "held_over.reset();" in between(start, end), start


def test_a_window_in_the_air_is_carried_over():
    """Task view opened in the middle of a move: Wayfire's move ends, without snapping, before Task view asks for the
    screens, and the window is picked up after they are up. The mouse is followed only for that."""
    opening = OVERVIEW[OVERVIEW.index("bool open(wf::output_t *on, bool gesture)"):]
    # (asked before the window leaves Wayfire's hand: when Task view cannot open, it stays there)
    assert (opening.index("free_to_open(") < opening.index("take_drag()") < opening.index("make_way(o)")
            < opening.index("activate_plugin(")
            < opening.index("raise(*s)") < opening.index("carry_on(*held)"))
    take = OVERVIEW[OVERVIEW.index("std::optional<held_t> take_drag()"):]
    assert take.index("nowhere.focus_output = nullptr") < take.index("handle_input_released()")
    finish = OVERVIEW[OVERVIEW.index("    void finish()\n"):]
    assert "let_go_of_mouse();" in finish[:finish.index("tell_state(")]
    fini = OVERVIEW[OVERVIEW.index("void fini() override"):OVERVIEW.index("void handle_new_output")]
    assert "let_go_of_mouse();" in fini


def test_the_keys_open_it_while_a_window_is_being_moved():
    """Wayfire's command plug-in leaves a plain binding alone while a window is moved: the whole desktop showed it."""
    from kitesettings import xkb
    text = read(PKG, "usr", "share", "kite", "shell", "wayfire.ini")
    command = xkb.parse_ini(text)["command"]
    for name, key in (("taskview", "<super> KEY_W"), ("taskview_tab", "<super> KEY_TAB")):
        assert command["always_binding_" + name] == key and "binding_" + name not in command
        assert command["command_" + name] == "kite-shell-action task-view"
    keys = [k for _g, words, k in xkb.shortcuts(text) if words.startswith("Task view")]
    assert keys == ["Super + W", "Super + Tab"]                  # Settings > Keyboard still lists them,
    assert xkb.bindings_in_use(text)["<super> KEY_TAB"].startswith("Task view")  # and knows the keys are taken


def test_opening_takes_the_icons_away_and_closing_brings_them_back(tv, monkeypatch):
    seen = []
    tv.app.parts["desktop"] = type("Desktop", (), {"set_away": lambda _self, away: seen.append(away)})()
    monkeypatch.setattr(taskview.TaskView, "build", lambda self: None)
    monkeypatch.setattr(taskview.TaskView, "hold_bar", lambda self, on: 40 if on else 0)
    monkeypatch.setattr(taskview, "set_keyboard", lambda win, mode: seen.append(mode))
    tv.search = type("Window", (), {"show": lambda _s: seen.append("shown"), "hide": lambda _s: seen.append("hidden"),
                                    "queue_draw": lambda _s: None})()
    tv.query = type("Label", (), {"get_style_context": lambda _s: type("C", (), {
        "add_class": lambda _s, _n: None, "remove_class": lambda _s, _n: None})(), "set_text": lambda _s, _t: None})()
    tv.note = type("Note", (), {"hide": lambda _s: None})()
    tv.open = False
    tv.on_overview({"event": "kite-overview", "state": "opening"})
    # (a gesture opened it: the plug-in is told of a taskbar that has no place of its own)
    assert tv.open and seen == [True, "EXCLUSIVE", "shown"] and tv.calls[-1][0] == "kite-overview/room"
    tv.on_overview({"event": "kite-overview", "state": "open"})
    tv.on_overview({"event": "kite-overview", "state": "closing"})
    assert not tv.open and seen[3:] == [False, "NONE"]
    tv.on_overview({"event": "kite-overview", "state": "closed"})
    assert seen[5:] == ["hidden"]


def test_plugin_calls_from_the_method_list(monkeypatch):
    monkeypatch.setattr(taskview.wf, "methods", lambda: {"kite-overview/select", "scale/toggle",
                                                         "kite-overview/desktop-picture"})
    assert taskview.plugin_calls() == {"select", "desktop-picture"}


# ------------------------------------------------- the compositor's side --
OVERVIEW = read(SRC, "src", "kite-overview.cpp")


def test_overview_answers_every_call_the_shell_makes():
    names = set(re.findall(r'method\("([a-z-]+)"', OVERVIEW)) | {"watch"}
    shell = os.path.join(PKG, "usr", "lib", "kite", "shell", "kiteshell")
    asked = set()
    for name in ("taskview.py", "desktops.py"):
        code = read(shell, name)
        asked |= set(re.findall(r'\b(?:ask|tell)\("([a-z-]+)"', code)) | set(re.findall(r'PLUGIN \+ "([a-z-]+)"', code))
    assert {"open", "close", "filter", "select", "go", "add", "desktops", "watch", "desktop-picture"} <= asked
    assert asked <= names, sorted(asked - names)
    # and gives every one of them back when it is unloaded
    fini = OVERVIEW[OVERVIEW.index("void fini() override"):OVERVIEW.index("void handle_new_output")]
    for name in names:
        assert '"%s"' % name in fini, name


def test_ring_follows_the_accent():
    assert re.search(r"RING_W\s*=\s*3, RING_GAP = 3;", OVERVIEW)
    parts = read(SRC, "src", "kite-overview-parts.hpp")
    assert '"kite-switcher/accent_color"' in parts             # the shell's accent, not a fixed blue


def test_search_field_and_plugin_agree():
    layout = read(SRC, "src", "kite-overview-layout.hpp")
    assert "SEARCH_TOP   = %d;" % taskview.SEARCH_TOP in layout
    assert 'PILL_ID     = "%s"' % taskview.SEARCH_NAMESPACE in OVERVIEW


def test_version_has_the_task_view_ipc():
    # The IPC calls came in 0.5.3; later versions keep them.
    m = re.search(r"version: '(\d+)\.(\d+)\.(\d+)'", read(SRC, "meson.build"))
    assert m and tuple(int(x) for x in m.groups()) >= (0, 5, 3)


@pytest.mark.parametrize("name", ["kite-magnifier", "kite-follow-focus"])
def test_new_plugins_declare_what_they_read(name):
    plugin = ET.parse(os.path.join(SRC, "metadata", name + ".xml")).getroot().find("plugin")
    assert plugin.get("name") == name
    options = {o.get("name") for o in plugin.iter("option")}
    for o in plugin.iter("option"):
        assert o.find("default") is not None, o.get("name")
    code = read(SRC, "src", name + ".cpp")
    read_by_code = set(re.findall(r'"%s/([a-z_]+)"' % re.escape(name), code))
    assert read_by_code == options, sorted(read_by_code ^ options)
    meson = read(SRC, "meson.build")
    assert "'%s'" % name in meson and "DECLARE_WAYFIRE_PLUGIN" in code


def test_magnifier_has_the_windows_keys():
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-magnifier.xml")).getroot().find("plugin")
    value = {o.get("name"): o.find("default").text for o in plugin.iter("option")}
    assert "<super> KEY_EQUAL" in value["zoom_in"] and "KEY_KPPLUS" in value["zoom_in"]
    assert "<super> KEY_MINUS" in value["zoom_out"]
    assert value["reset"] == "<super> KEY_ESC"
    assert float(value["step"]) == 1.0


def test_follow_focus_waits_and_does_not_raise():
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-follow-focus.xml")).getroot().find("plugin")
    value = {o.get("name"): o.find("default").text for o in plugin.iter("option")}
    assert 100 <= int(value["delay"]) <= 500 and value["raise"] == "false"
    code = read(SRC, "src", "kite-follow-focus.cpp")
    assert "wl_timer" in code and "set_redraw_always" not in code
