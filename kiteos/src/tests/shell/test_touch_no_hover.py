"""A finger leaves no hover behind (owner, 2026-12-07: "make sure there is no
hover thing when I use the touchscreen"). The compositor side is kite-touch
(compositor/kite-wayfire: the mouse pointer's focus is taken off everything
after a touch, until the next mouse, touchpad or pen event; its rules are
checked by tests/touch-shield.cpp, compiled here when a compiler is there),
kite-decor and kite-touchpad put the hidden cursor back after using it under
the finger, and the taskbar's hover previews and desktops flyout ignore the
enter GTK makes from a finger. No screen, no compositor.

Runs with pytest or plain python (python3 tests/shell/test_touch_no_hover.py)."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(REPO, "packages", "kite-shell", "usr", "bin")
sys.path.insert(0, SHELL)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def code(path):
    """The source without // comments, so a check cannot pass on a comment."""
    return "\n".join(line.split("//")[0] for line in read(path).splitlines())


def gdk():
    try:
        import gi
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk
        return Gdk
    except (ImportError, ValueError):
        return None


class Device:
    def __init__(self, source):
        self.source = source

    def get_source(self):
        return self.source


class Crossing:
    def __init__(self, mode=None, source=None):
        Gdk = gdk()
        self.detail = Gdk.NotifyType.NONLINEAR
        self.mode = Gdk.CrossingMode.NORMAL if mode is None else mode
        self.device = Device(source) if source is not None else None

    def get_source_device(self):
        return self.device


# ------------------------------------------------------------ the shell --

def test_from_touch_tells_a_finger_from_a_pointer():
    Gdk = gdk()
    if Gdk is None:
        return
    from kiteshell import taskbar
    S, M = Gdk.InputSource, Gdk.CrossingMode
    assert taskbar.from_touch(Crossing(M.TOUCH_BEGIN, S.TOUCHSCREEN))
    assert taskbar.from_touch(Crossing(M.TOUCH_END, S.TOUCHSCREEN))
    assert taskbar.from_touch(Crossing(M.TOUCH_BEGIN))              # the mode alone
    assert taskbar.from_touch(Crossing(M.NORMAL, S.TOUCHSCREEN))    # the device alone
    assert not taskbar.from_touch(Crossing(M.NORMAL, S.MOUSE))
    assert not taskbar.from_touch(Crossing(M.NORMAL, S.TOUCHPAD))
    assert not taskbar.from_touch(Crossing(M.NORMAL, S.PEN))
    assert not taskbar.from_touch(Crossing(M.NORMAL))               # no source device
    assert not taskbar.from_touch(object())                         # not a crossing at all
    assert not taskbar.from_touch(None)


class Bar:
    def __init__(self):
        self.tucked = []
        self.hovered = []
        self.unhovered = []

    def hover(self, item):
        self.hovered.append(item)

    def unhover(self, item):
        self.unhovered.append(item)


def test_a_finger_on_a_taskbar_button_starts_no_preview():
    Gdk = gdk()
    if Gdk is None:
        return
    from kiteshell import taskbar
    item = taskbar.AppButton.__new__(taskbar.AppButton)
    item.bar, item.key = Bar(), "kite-files"
    item.windows, item.elsewhere = ["w"], []
    S, M = Gdk.InputSource, Gdk.CrossingMode
    item.on_enter(None, Crossing(M.TOUCH_BEGIN, S.TOUCHSCREEN))
    assert item.bar.hovered == []                                   # the tap only clicks
    item.on_leave(None, Crossing(M.TOUCH_END, S.TOUCHSCREEN))
    assert item.bar.unhovered == [item]                             # a leave still cancels
    item.on_enter(None, Crossing(M.NORMAL, S.MOUSE))
    assert item.bar.hovered == [item]                               # the mouse as before
    item.on_enter(None, Crossing(M.NORMAL, S.TOUCHPAD))
    assert item.bar.hovered == [item, item]                         # and the touchpad


def test_a_finger_on_the_task_view_button_opens_no_flyout():
    Gdk = gdk()
    if Gdk is None:
        return
    try:
        from kiteshell import deskflyout
    except Exception:
        return
    calls = []
    fly = deskflyout.Flyout.__new__(deskflyout.Flyout)
    fly.hover = type("H", (), {"enter_button": lambda _s: calls.append("enter"),
                               "leave_button": lambda _s: calls.append("leave")})()
    fly.tip_due = False
    fly.task_view = lambda: None
    S, M = Gdk.InputSource, Gdk.CrossingMode
    fly.on_button_crossing(None, Crossing(M.TOUCH_BEGIN, S.TOUCHSCREEN), True)
    assert calls == []
    fly.on_button_crossing(None, Crossing(M.NORMAL, S.MOUSE), True)
    assert calls == ["enter"]


def test_a_leave_to_the_touch_shield_ends_a_title_tab_hover():
    """kite-touch's leave comes from the mouse (mode NORMAL) and get_pointer()
    still reads the spot inside the tab where the mouse was left; after it
    the pointer is over none of the app's windows, which ends the hover. A
    leave GDK makes inside the app (the 2026-12-04 loop) keeps the pointer
    over one of its windows, so the anti-flicker guard still holds then."""
    sys.path.insert(0, os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "ui"))
    try:
        import kitetouch
    except (ImportError, ValueError):
        return

    class Pointer:
        def __init__(self, window):
            self.window = window

        def get_window_at_position(self):
            return (self.window, 10.0, 10.0)

    class Leave:
        def __init__(self, device):
            self.device = device

        def get_device(self):
            return self.device

    assert kitetouch.pointer_gone(Leave(Pointer(None)))
    assert not kitetouch.pointer_gone(Leave(Pointer(object())))
    assert not kitetouch.pointer_gone(Leave(None))
    assert not kitetouch.pointer_gone(object())
    assert not kitetouch.pointer_gone(None)
    ui = read(os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "ui", "kiteui.py"))
    leave = ui[ui.index("    def _leave(self, _w, event):"):ui.index("    # ------------------------------------------------------ drag and drop")]
    assert "kitetouch.pointer_gone(event)" in leave
    assert leave.index("kitetouch.pointer_gone(event)") < leave.index("x, y = self.get_pointer()")


def test_shell_config_adds_kite_touch_when_installed():
    with tempfile.TemporaryDirectory() as plugins:
        open(os.path.join(plugins, "libkite-touch.so"), "wb").close()
        old = os.environ.get("KITE_WAYFIRE_PLUGINS")
        os.environ["KITE_WAYFIRE_PLUGINS"] = plugins
        try:
            loader = importlib.machinery.SourceFileLoader("kite_shell_config_touch",
                                                          os.path.join(BIN, "kite-shell-config"))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            config = importlib.util.module_from_spec(spec)
            loader.exec_module(config)
            assert ("kite-touch", "ipc") in config.OWN_ADDONS
            names = config.own_plugins({"core": {"plugins": "ipc move resize"}})["core"]["plugins"].split()
            assert names[names.index("ipc") + 1] == "kite-touch" and names.count("kite-touch") == 1
            os.remove(os.path.join(plugins, "libkite-touch.so"))
            out = config.own_plugins({"core": {"plugins": "ipc move kite-touch"}})
            assert "kite-touch" not in out["core"]["plugins"].split()
        finally:
            if old is None:
                os.environ.pop("KITE_WAYFIRE_PLUGINS", None)
            else:
                os.environ["KITE_WAYFIRE_PLUGINS"] = old


def test_kite_touch_listens_after_kite_decor_and_before_kite_hang():
    """Signals run in connection order, which is the plug-in list's: kite-decor
    puts the cursor under the finger first, then kite-touch stands its shield
    aside for that touch and takes it down for a click, then kite-hang looks
    up what the touch or click lands on (it would meet the shield otherwise)."""
    with tempfile.TemporaryDirectory() as plugins:
        for name in ("kite-touch", "kite-hang", "kite-decor", "kite-keyboard", "kite-drag-raise"):
            open(os.path.join(plugins, "lib%s.so" % name), "wb").close()
        old = os.environ.get("KITE_WAYFIRE_PLUGINS")
        os.environ["KITE_WAYFIRE_PLUGINS"] = plugins
        try:
            loader = importlib.machinery.SourceFileLoader("kite_shell_config_touch_order",
                                                          os.path.join(BIN, "kite-shell-config"))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            config = importlib.util.module_from_spec(spec)
            loader.exec_module(config)
            stock = ("animate autostart command decoration foreign-toplevel grid gtk-shell idle ipc "
                     "ipc-rules move place preserve-output resize scale")
            names = config.own_plugins({"core": {"plugins": stock}})["core"]["plugins"].split()
            assert names.index("kite-decor") < names.index("kite-touch") < names.index("kite-hang"), names
            assert names.index("kite-touch") < names.index("move"), names
            assert names.count("kite-touch") == 1
        finally:
            if old is None:
                os.environ.pop("KITE_WAYFIRE_PLUGINS", None)
            else:
                os.environ["KITE_WAYFIRE_PLUGINS"] = old


# ------------------------------------------------------- the compositor --

def test_meson_builds_and_tests_kite_touch():
    meson = read(os.path.join(SRC, "meson.build"))
    # 0.5.18 or later (kite-touch maps touch and pen to the turned screen);
    # not one exact number, so a later plug-ins release does not break this.
    found = re.search(r"version: '(\d+)\.(\d+)\.(\d+)'", meson)
    assert found and tuple(int(n) for n in found.groups()) >= (0, 5, 18), found
    loop = re.search(r"foreach name : \[([^\]]*)\]\n    shared_module\(name, 'src/' \+ name \+ '\.cpp',\n"
                     r"        dependencies: \[wayfire, wlroots, wfconfig\]", meson)
    assert loop and "'kite-touch'" in loop.group(1)
    assert "tests/touch-shield.cpp" in meson and "test('touch-shield'" in meson
    plugin = ET.parse(os.path.join(SRC, "metadata", "kite-touch.xml")).getroot().find("plugin")
    assert plugin.get("name") == "kite-touch"
    assert "DECLARE_WAYFIRE_PLUGIN(kite::touch_plugin_t)" in read(os.path.join(SRC, "src", "kite-touch.cpp"))


def test_the_rules_need_no_wayfire():
    header = read(os.path.join(SRC, "src", "kite-touch-shield.hpp"))
    assert "#include <wayfire" not in header and "#include <wlr" not in header


def test_kite_touch_shields_only_the_cursor_and_wakes_nothing():
    cpp = code(os.path.join(SRC, "src", "kite-touch.cpp"))
    # the shield: input only, at the top of the scene, only at the cursor
    assert "layers[(int)wf::scene::layer::DWIDGET]" in cpp
    assert "rules.hits(" in cpp and "get_cursor_position()" in cpp
    assert "wf::scene::update(wf::get_core().scene(), wf::scene::update_flag::INPUT_STATE)" in cpp
    # while a touch-down is dispatched it stands aside only where that finger is
    assert "rules.finger_down(ev->event->touch_id, *at)" in cpp
    # it stands aside for a plug-in that asks what lies beneath (kite-hang)
    assert "touch::standing_aside()" in cpp
    # the other plug-ins learn that it is up: a flag on core and a signal
    assert "store_data(std::make_unique<touch::flag_t>(), touch::SHIELD_UP)" in cpp
    assert "erase_data(touch::SHIELD_UP)" in cpp and "core.emit(&ev)" in cpp
    # stands aside while Wayfire dispatches a touch-down, goes up after it
    assert "input_event_signal<wlr_touch_down_event>" in cpp
    assert "post_input_event_signal<wlr_touch_down_event>" in cpp
    assert "post_input_event_signal<wlr_touch_up_event>" in cpp
    # every pointer and pen event takes it down (mouse and touchpad as before)
    for kind in ("pointer_motion", "pointer_motion_absolute", "pointer_button", "pointer_axis",
                 "pointer_swipe_begin", "pointer_pinch_begin", "pointer_hold_begin",
                 "tablet_tool_tip", "tablet_tool_axis", "tablet_tool_button", "tablet_tool_proximity"):
        assert "input_event_signal<wlr_%s_event>" % kind in cpp, kind
    # Touchpad mode is left alone; no timer, no polling
    assert '"kite-touchpad/mode"' in cpp
    assert "wl_timer" not in cpp and "set_timeout" not in cpp
    # the pointer listeners are connected once, in init, so they keep their
    # place before kite-hang's (connected later they would run last)
    init = cpp[cpp.index("void init() override"):cpp.index("void fini() override")]
    for name in ("on_motion", "on_motion_absolute", "on_button", "on_axis", "on_swipe", "on_pinch",
                 "on_hold", "on_tip", "on_tool_axis", "on_tool_button", "on_proximity"):
        assert "core.connect(&%s);" % name in init, name
        assert cpp.count("connect(&%s);" % name) == 1, name
    assert "void watch(" not in cpp
    # nothing drawn
    shield = cpp[cpp.index("class shield_node_t"):cpp.index("class touch_plugin_t")]
    assert "render_instance" in shield and "push_back" not in shield


def test_the_hidden_cursor_goes_back_after_a_finger_used_it():
    decor = code(os.path.join(SRC, "src", "kite-decor.cpp"))
    assert "warped_from = was;" in decor
    assert "post_input_event_signal<wlr_touch_down_event>> on_raw_touch_down_done" in decor
    # connected while the touch-down is handled (not in init), so it runs
    # after kite-touch's post-event listener: the shield is up before the
    # cursor goes back, and the spot under the resting mouse gets no enter
    assert decor.count("connect(&on_raw_touch_down_done)") == 1
    init = decor[decor.index("void init() override"):decor.index("void fini() override")]
    assert "on_raw_touch_down_done" not in init
    down = decor[decor.index("on_raw_touch_down =\n"):decor.index("on_raw_touch_down_done =")]
    assert "wf::get_core().connect(&on_raw_touch_down_done);" in down
    assert "on_raw_touch_down_done.disconnect();" in decor
    touchpad = code(os.path.join(SRC, "src", "kite-touchpad.cpp"))
    assert "lp_back = was;" in touchpad
    assert "warp_cursor(back)" in touchpad
    # the same for a long press: back once Wayfire has handled the lift
    assert "post_input_event_signal<wlr_touch_up_event>> on_up_done" in touchpad
    assert touchpad.count("connect(&on_up_done)") == 1
    done = touchpad[touchpad.index("on_up_done =\n"):]
    assert done.index("warp_cursor(back)") < done.index("void flush()")


def test_position_based_hover_waits_for_the_pointer():
    """Task view's title and close button, and the taskbar's
    hover card, show no hover from the hidden cursor's position after a
    finger (kite-touch's shield holds the pointer then)."""
    mark = read(os.path.join(SRC, "src", "kite-touch-mark.hpp"))
    assert 'SHIELD_UP = "kite-touch/shield-up"' in mark and "struct shield_signal" in mark
    assert "inline bool shield_up()" in mark and "find_node_under(" in mark
    overview = code(os.path.join(SRC, "src", "kite-overview.cpp"))
    assert '#include "kite-touch-mark.hpp"' in overview
    under = overview[overview.index("void look_under()"):]
    assert "if (!pointer_on || kite::touch::shield_up())" in under[:under.index("const auto h = hit(")]
    assert "connection_t<kite::touch::shield_signal> on_shield" in overview
    assert "core.connect(&on_shield)" in overview
    peek = code(os.path.join(SRC, "src", "kite-peek.cpp"))
    hover = peek[peek.index("void update_hover()"):]
    assert "inside && (i < (int)tiles.size())" in hover[:hover.index("const bool ch")]


def test_shield_rules_compile_and_hold():
    cxx = shutil.which("g++") or shutil.which("c++") or shutil.which("clang++")
    if not cxx:
        return                                    # the build-compositor workflow runs meson test
    with tempfile.TemporaryDirectory() as out:
        exe = os.path.join(out, "touch-shield")
        subprocess.run([cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", os.path.join(SRC, "src"),
                        os.path.join(SRC, "tests", "touch-shield.cpp"), "-o", exe], check=True)
        subprocess.run([exe], check=True)


if __name__ == "__main__":
    failed = 0
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            try:
                test()
                print("ok   %s" % name)
            except Exception as e:              # noqa: BLE001
                failed += 1
                print("FAIL %s: %r" % (name, e))
    sys.exit(1 if failed else 0)


def test_taskview_close_buttons_follow_the_input():
    """Owner, 2026-12-13: "when using touchscreen, in task viewer makes the close
    button always visible, when using mouse again make it only visible when
    hover"; 2026-12-22: "make sure close button always show on touch"."""
    src = read(os.path.join(SRC, "src", "kite-overview.cpp"))
    body = src[src.index("    double for_finger("):]
    body = body[:body.index("\n    }\n")]
    assert "if (!kite::touch::shield_up() || i.gone || i.hidden)" in body
    assert "settled(" not in body                        # through every slide and while it opens, not only at rest
    # drawn with it, tapped with it, and shown or gone at once when the input changes
    assert "const double finger = for_finger(i, now);" in src and "std::max(finger, show)" in src
    assert "(for_finger(*i, now) > 0.5) || (furniture(*i, now) > 0.3)" in src
    shield = src[src.index("on_shield = [this]"):]
    assert "kick(true);" in shield[:shield.index("};")]
