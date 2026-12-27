"""Touch and touchpad gestures (owner, 2026-12-07): one-finger swipes in from
the touch screen's edges (kite-edge), a finger in Task view (kite-overview:
tap picks, swipe changes the desktop, hold grabs and a tile shrinks the
window), three fingers sideways on the touchpad (vswipe), the notification
centre that fills the screen's height and slides in from the right, and the
calendar paging one month at a time. The compositor's rules are C++ (compiled
when a compiler is there); the rest runs without a screen, except the layout
check, which needs GTK and a display."""
import configparser
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest
import wf_fake

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
PKG = os.path.join(REPO, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
SHARE = os.path.join(PKG, "usr", "share", "kite", "shell")
sys.path.insert(0, SHELL)


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def compile_and_run(tmp_path, name):
    cxx = shutil.which("g++") or shutil.which("c++") or shutil.which("clang++")
    if not cxx:
        pytest.skip("no C++ compiler")
    exe = tmp_path / name
    subprocess.run([cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", os.path.join(SRC, "src"),
                    os.path.join(SRC, "tests", name + ".cpp"), "-o", str(exe)], check=True)
    r = subprocess.run([str(exe)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    assert r.returncode == 0, r.stdout


# ------------------------------------------------------------ compositor --

def test_edge_swipe_rules(tmp_path):
    compile_and_run(tmp_path, "edge-swipe")


def test_taskview_touch_rules(tmp_path):
    compile_and_run(tmp_path, "taskview-touch")


def test_rule_headers_have_no_wayfire():
    for name in ("kite-edge-swipe.hpp", "kite-taskview-touch.hpp", "kite-overview-layout.hpp",
                 "kite-overview-rules.hpp"):
        assert "#include <wayfire" not in read(SRC, "src", name), name


def test_kite_edge_plugin_is_built_and_listed():
    code = read(SRC, "src", "kite-edge.cpp")
    assert "DECLARE_WAYFIRE_PLUGIN(kite::edge_plugin_t)" in code
    for what in ("wlr_touch_down_event", "wlr_touch_motion_event", "wlr_touch_up_event",
                 "input_event_processing_mode_t::IGNORE", "cancel_client_touch(id)",
                 '"kite-edge/watch"', "KEY_BACK", "wlr_seat_keyboard_notify_key",
                 'is_plugin_active("kite-overview")', "layer::LOCK", "kite-touchpad/mode",
                 "kite-shell-action task-view", "kite-shell-action calendar"):
        assert what in code, what
    assert "BTN_SIDE" not in code                    # one Back signal only: never twice
    # Back only on a committed lift (owner, 2026-12-07): never at recognition
    recognised = code[code.index("void recognised()"):code.index("bool tell(")]
    assert "back(" not in recognised and "back_to_app" not in recognised
    up = code[code.index("on_up ="):code.index("void recognised()")]
    assert "back_to_app(swipe.commits())" in up
    assert up.index("back_to_app(swipe.commits())") < up.index('tell("end")')  # the key first, then the shell
    assert code.count("back(target);") == 1
    to_app = code[code.index("wayfire_toplevel_view live_target()"):code.index("static void back(")]
    assert "back(target);" in to_app and "back_end(commits" in to_app
    # ... to "the app in front" (owner, 2026-12-07): recorded before Wayfire
    # handles the touch-down (the strip over the desktop moved the keyboard
    # there), given the keyboard back as for a focus request, never the desktop
    down = code[code.index("on_down ="):code.index("on_motion =")]
    assert "swipe.may_be(edge_t::LEFT)" in down and "record_back_target(out)" in down
    record = code[code.index("void record_back_target("):code.index("static bool scale_on_at(")]
    assert "get_active_view_for_output(out)" in record and "toplevel_cast" in record
    assert "WSET_CURRENT_WORKSPACE" in record and "WSET_SORT_STACKING" in record
    assert "choose_back_target(" in record and "weak_from_this()" in record
    assert "default_wm->focus_raise_view(target)" in to_app
    assert "refocus_on_recognition(" in to_app
    assert "refocus_app()" in recognised                       # the desktop gives it back at once
    assert recognised.index("refocus_app()") < recognised.index('tell("begin")')
    assert "left_cancelled" in up and up.count("back_to_app(false)") == 1   # a second finger
    back = code[code.index("static void back("):code.index("DECLARE_WAYFIRE_PLUGIN")]
    assert "wl_surface_to_wayfire_view" in back and "find_topmost_parent" in back
    assert back.index("find_topmost_parent") < back.index("wlr_seat_keyboard_notify_key")
    assert "set_timeout" not in code and "wl_timer" not in code   # battery: no timers
    swipe_rules = read(SRC, "src", "kite-edge-swipe.hpp")
    for what in ("choose_back_target", "back_end(", "refocus_on_recognition(", "focus_now_t", "bool may_be("):
        assert what in swipe_rules, what
    for field in ('event["armed"]', 'event["threshold"]', 'event["commit"]', 'event["y"]'):
        assert field in code, field
    assert "(swipe.edge() != edge_t::BOTTOM) && !swipe.cancelled()" in code   # left moves are told
    meson = read(SRC, "meson.build")
    block = meson[meson.index("if json.found()\n    preview_deps"):]
    assert "'kite-edge'" in block[:block.index("endforeach")]
    assert "tests/edge-swipe.cpp" in meson and "tests/taskview-touch.cpp" in meson
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-edge.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-edge"


def test_kite_edge_comes_after_kite_touch(tmp_path, monkeypatch):
    import importlib.machinery
    import importlib.util
    plugins = tmp_path / "wayfire"
    plugins.mkdir()
    for name in ("kite-touch", "kite-edge", "kite-hang", "kite-overview"):
        (plugins / ("lib%s.so" % name)).write_bytes(b"")
    monkeypatch.setenv("KITE_WAYFIRE_PLUGINS", str(plugins))
    loader = importlib.machinery.SourceFileLoader("ksc_edge", os.path.join(PKG, "usr", "bin", "kite-shell-config"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    config = importlib.util.module_from_spec(spec)
    loader.exec_module(config)
    assert ("kite-edge", "kite-touch") in config.OWN_ADDONS
    base = read(SHARE, "wayfire.ini")
    core = re.search(r"^plugins = (.*)$", base, re.M).group(1)
    names = config.own_plugins({"core": {"plugins": core}})["core"]["plugins"].split()
    assert names.index("ipc") + 1 == names.index("kite-touch")       # kite-touch keeps its place
    assert names.index("kite-touch") + 1 == names.index("kite-edge")
    assert names.count("kite-edge") == 1
    os.remove(str(plugins / "libkite-edge.so"))
    names = config.own_plugins({"core": {"plugins": core + " kite-edge"}})["core"]["plugins"].split()
    assert "kite-edge" not in names


def test_touch_cancel_is_shared_and_keeps_the_menu_grab_fix():
    cancel = read(SRC, "src", "kite-touch-cancel.hpp")
    assert "!grab->interface->wl_cancel" in cancel and "wlr_seat_touch_send_cancel" in cancel
    body = cancel[cancel.index("inline bool cancel_client_touch"):]
    assert body.index("wlr_seat_touch_send_cancel(") < body.index("wlr_seat_touch_notify_cancel(")


def test_taskview_takes_its_touches_before_wayfire_hands_them_on():
    code = read(SRC, "src", "kite-overview.cpp")
    for what in ("on_touch_down", "on_touch_motion", "on_touch_up", "input_event_processing_mode_t::IGNORE",
                 "kite::touch::set_taken(true)", "kite::touch::set_taken(false)",
                 '#include "kite-taskview-touch.hpp"'):
        assert what in code, what
    # connected once in init (before kite-touchpad's listener: it must see the IGNORE)
    init = code[code.index("void init() override"):code.index("void fini() override")]
    assert "core.connect(&on_touch_down)" in init


def test_bottom_edge_swipe_takes_task_view_along():
    """The shell decides (a hidden taskbar comes up first), then the two
    plug-ins talk to each other: no message per movement goes to the shell."""
    edge = read(SRC, "src", "kite-edge.cpp")
    for phase in ("MOVE", "END", "CANCEL"):
        assert "edge_swipe_signal::%s" % phase in edge, phase
    assert "wf::signal::connection_t<edge_swipe_signal> on_edge" in read(SRC, "src", "kite-overview.cpp")
    gestures = read(SHELL, "kiteshell", "gestures.py")
    assert "task_view(True, follow=True)" in gestures and "autohide.reveal_by_touch()" in gestures


def test_three_fingers_are_the_compositors():
    """No daemon and no D-Bus name: kite-overview reads up and down, vswipe
    sideways; the shell only has the touch screen's edges."""
    overview = read(SRC, "src", "kite-overview.cpp")
    for step in ("begin", "update", "end"):
        assert "core.connect(&on_swipe_%s);" % step in overview, step
    assert '("kite-overview", "scale")' in read(REPO, "packages", "kite-shell", "usr", "bin", "kite-shell-config")
    gestures = read(SHELL, "kiteshell", "gestures.py")
    assert "org.kiteos.Switcher" not in gestures and "def swipe(" not in gestures


def test_the_edge_swipe_opens_task_view(monkeypatch):
    """The shell's own Task view under the finger, never closed by it;
    without the shell's one, the compositor's scale alone."""
    from kiteshell import gestures
    calls = []
    wf_fake.answer_with(monkeypatch, gestures.wf, lambda method, data=None: calls.append(method) or {})
    monkeypatch.setattr(gestures.wf, "methods", lambda: set())
    monkeypatch.setattr(gestures.wf, "Watch", lambda *a, **k: None)
    swipe = {"event": "edge-swipe", "edge": "bottom", "phase": "begin", "distance": 60, "speed": 0.5}

    class View:
        open = False
        def start_open(self, follow=False):
            calls.append("follow" if follow else "open")

    class App:
        parts = {"taskview": View()}
        def lookup_action(self, name):
            return object()

    app = App()
    edges = gestures.Edges(app, gestures.Gestures(app))
    edges.on_event(swipe)
    assert calls == ["follow"]
    app.parts["taskview"].open = True
    edges.on_event(swipe)
    assert calls == ["follow"]
    alone = gestures.Gestures(None)
    edges = gestures.Edges(None, alone)
    edges.on_event(swipe)
    assert calls == ["follow", "scale/toggle"]
    alone.on_event({"event": "plugin-activation-state-changed", "plugin": "scale", "state": True})
    edges.on_event(swipe)
    assert calls == ["follow", "scale/toggle"]


def test_touchpad_long_press_stays_out_of_a_taken_touch():
    code = read(SRC, "src", "kite-touchpad.cpp")
    assert "kite::touch::taken()" in code
    mark = read(SRC, "src", "kite-touch-mark.hpp")
    assert 'TAKEN = "kite-touch/taken"' in mark


def test_taskview_hold_is_the_long_press():
    hpp = read(SRC, "src", "kite-taskview-touch.hpp")
    value = lambda name: float(re.search(r"\b%s\s*=\s*([\d.]+);" % name, hpp).group(1))
    lp = read(SRC, "src", "kite-touchpad-gesture.hpp")
    lp = lp[lp.index("class longpress_t"):]
    assert int(value("hold_ms")) == int(re.search(r"uint32_t delay_ms\s*=\s*(\d+);", lp).group(1))
    assert value("slop") == float(re.search(r"double slop\s*=\s*([\d.]+);", lp).group(1))


# ------------------------------------------------------------- vswipe --

def test_three_finger_sideways_is_vswipe():
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(read(SHARE, "wayfire.ini").replace("\\#", "#"))
    assert "vswipe" in parser.get("core", "plugins").split()
    v = parser["vswipe"]
    assert v["fingers"] == "3" and v["enable_horizontal"] == "true"
    assert v["enable_vertical"] == "false" and v["enable_free_movement"] == "false"
    stock = "/usr/share/wayfire/metadata/vswipe.xml"
    if os.path.isfile(stock):
        names = {o.get("name") for o in ET.parse(stock).getroot().iter("option")}
        assert set(v.keys()) <= names, set(v.keys()) - names


def test_edge_events_reach_task_view_and_the_calendar(monkeypatch):
    from kiteshell import gestures

    class Cal:
        def __init__(self):
            self.calls = []
        def drag_begin(self, d):
            self.calls.append(("begin", d))
        def drag_to(self, d):
            self.calls.append(("to", d))
        def drag_end(self, d, v):
            self.calls.append(("end", d, v))

    class G:
        scale_on = False
        def __init__(self):
            self.opened = 0
        def task_view(self, on, follow=False):
            self.opened += on
            return True

    monkeypatch.setattr(gestures.wf, "methods", lambda: set())
    cal, g = Cal(), G()
    edges = gestures.Edges(object(), g)
    assert edges.watch is None                      # no kite-edge: nothing watched
    edges.calendar = lambda: cal
    edges.on_event({"event": "edge-swipe", "edge": "bottom", "phase": "begin", "distance": 60, "speed": 0.5})
    assert g.opened == 1
    # a hidden taskbar comes up first (owner, 2026-12-10); Task view only once it is up
    from kiteshell import autohide
    autohide.set_revealer(lambda: True)
    try:
        edges.on_event({"event": "edge-swipe", "edge": "bottom", "phase": "begin", "distance": 60, "speed": 0.5})
        assert g.opened == 1
    finally:
        autohide.set_revealer(None)
    for phase, d in (("begin", 55), ("move", 120), ("end", 200)):
        edges.on_event({"event": "edge-swipe", "edge": "right", "phase": phase, "distance": d, "speed": 0.2})
    edges.on_event({"event": "edge-swipe", "edge": "right", "phase": "cancel", "distance": 9, "speed": 0})
    class Bubble:
        def __init__(self):
            self.events = []
        def on_event(self, event):
            self.events.append(event["phase"])
    bubble = Bubble()
    edges.back_bubble = lambda: bubble
    for phase in ("begin", "move", "move", "end"):
        edges.on_event({"event": "edge-swipe", "edge": "left", "phase": phase, "distance": 60, "speed": 0})
    edges.on_event({"event": "something-else"})
    assert cal.calls == [("begin", 55.0), ("to", 120.0), ("end", 200.0, 0.2), ("end", 0, -1.0)]
    assert bubble.events == ["begin", "move", "move", "end"]      # the left edge only draws
    assert g.opened == 1


# -------------------------------------------- the notification centre --

def test_sliding_card_geometry():
    popup = pytest.importorskip("kiteshell.popup")
    assert popup.slide_x(1366, 364, 1.0) == 1366 - 364 - popup.GAP
    assert popup.slide_x(1366, 364, 0.0) == 1366                 # just off the right edge
    assert popup.slide_x(1366, 364, 0.5) == 1366 - 364 - popup.GAP + 186
    assert popup.slide_x(1366, 364, 0.0, slide=False) == 1366 - 364 - popup.GAP
    assert popup.drag_level(186, 364) == pytest.approx(0.5)
    assert popup.drag_level(-20, 364) == 0.0 and popup.drag_level(900, 364) == 1.0
    assert popup.drag_opens(0.5, 0.0) and not popup.drag_opens(0.2, 0.0)
    assert popup.drag_opens(0.1, 0.5)                             # a quick flick inwards
    assert not popup.drag_opens(0.9, -0.5)                        # flicked back out


def test_calendar_slides_in_and_fills_the_height():
    code = read(SHELL, "kiteshell", "clock.py")
    assert 'slide_from = "right"' in code and "fill_height = True" in code
    # The desktop pop-up's list fills the height (Windows 11); only the tablet
    # layout's shade makes the card as tall as what it holds, and the desktop
    # arrangement undoes that (clock.py, arrange).
    desktop = code[code.index("def arrange(self, shade, portrait)"):]
    desktop = desktop[:desktop.index('part = getattr(self, "shade_part", None)')]   # the branch without a shade
    assert "set_propagate_natural_height(False)" in desktop and "set_max_content_height(-1)" in desktop
    assert "def default_anchor(self)" in code


def test_month_pager():
    from kiteshell import clock
    p = clock.MonthPager()
    # a touchpad gesture of many small steps turns ONE month however far it goes
    steps = [p.smooth(0.2, 1000 + 10 * i) for i in range(40)]
    assert sum(steps) == 1 and steps.index(1) == 4
    assert p.smooth(0, 1400, stop=True) == 0                      # the fingers lift
    assert sum(p.smooth(-0.3, 2000 + 10 * i) for i in range(20)) == -1
    # a pause ends a gesture even without a stop
    assert p.smooth(0.6, 3000) == 0 and p.smooth(0.6, 3010) == 1 and p.smooth(5, 3020) == 0
    assert p.smooth(1.2, 3500) == 1
    # a mouse wheel: one month a notch, however quick
    w = clock.MonthPager()
    assert [w.smooth(1.0, 100 + i, wheel=True) for i in range(3)] == [1, 1, 1]
    assert w.smooth(-1.0, 110, wheel=True) == -1
    assert w.notch(True) == 1 and w.notch(False) == -1
    # a finger's swipe over the month
    assert clock.swipe_months(5, -80) == 1 and clock.swipe_months(-5, 70) == -1
    assert clock.swipe_months(0, 20) == 0 and clock.swipe_months(90, 60) == 0


# ---------------------------------------------------------------- Back --

def test_apps_with_back_answer_xf86back():
    centre = read(REPO, "packages", "kite-storage", "usr", "bin", "kite-app-centre")
    assert "Gdk.KEY_Back" in centre and "def go_back(self)" in centre
    shot = read(PKG, "usr", "lib", "kite", "apps", "kite-screenshot-app")
    assert "Gdk.KEY_Back" in shot


# ------------------------------------------------- the layout, on screen --

def test_calendar_layout_fills_the_height(monkeypatch):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    if Gdk.Display.get_default() is None:
        pytest.skip("no display")
    from kiteshell import clock, popup
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    win = Gtk.OffscreenWindow()
    win.set_size_request(1024, 560)
    win.present = lambda *a: None                  # an offscreen window cannot be presented
    monkeypatch.setattr(popup, "layer_window", lambda monitor=None, keyboard=False: win)
    monkeypatch.setattr(popup.GtkLayerShell, "set_monitor", lambda *a: None)
    monkeypatch.setattr(popup, "toasts", lambda show: None)

    class App:
        parts = {}
        def lookup_action(self, _n):
            return None

    cal = clock._make_calendar(App())
    cal.open(None)
    win.show_all()
    loop = GLib.MainLoop()
    GLib.timeout_add(300, loop.quit)
    loop.run()
    x, y, w, h = cal.card_rect
    assert (y, h) == (popup.GAP, 560 - 2 * popup.GAP)          # top to bottom of the room
    assert x == 1024 - w - popup.GAP                            # flush right, open
    cal.drag_begin(40)
    assert not cal.dragging and cal.level == 1.0               # already out: nothing changes
    cal.close(animate=False)
    cal.drag_begin(0)
    assert cal.dragging and cal.is_open and cal.level == 0.0
    assert cal.card_rect[0] >= 1024 - popup.GAP                 # still off the screen
    cal.drag_to((w + popup.GAP) / 2.0)
    assert cal.level == pytest.approx(0.5)
    cal.drag_end(30, 0.0)                                       # short and slow: back
    assert not cal.is_open
    cal.close(animate=False)
