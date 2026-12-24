"""kite-wayfire 0.5.12: kite-hang, windows whose program stops responding
(dimmed, "Not responding", the shell's dialog). The rules are checked by
compiling compositor/kite-wayfire/tests/hang-state.cpp when a compiler is
there; the rest reads the sources. No screen, no compositor."""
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
CPP = os.path.join(SRC, "src", "kite-hang.cpp")
STATE = os.path.join(SRC, "src", "kite-hang-state.hpp")
MARK = os.path.join(SRC, "src", "kite-hang-mark.hpp")
DECOR = os.path.join(SRC, "src", "kite-decor.cpp")
XML = os.path.join(SRC, "metadata", "kite-hang.xml")
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(REPO, "packages", "kite-shell", "usr", "bin")
sys.path.insert(0, SHELL)

CONTRACT = {"timeout_ms": ("int", "5000"), "swallow_input": ("bool", "true")}


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def options():
    plugin = ET.parse(XML).getroot().find("plugin")
    return plugin, {o.get("name"): o for o in plugin.iter("option")}


def code_without_comments(path):
    text = read(path)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def test_metadata_declares_what_the_code_reads():
    plugin, opts = options()
    assert plugin.get("name") == "kite-hang"
    got = {n: (o.get("type"), o.find("default").text) for n, o in opts.items()}
    assert got == CONTRACT
    read_by_code = set(re.findall(r'option_or<\w+>\("kite-hang/([a-z_]+)"', read(CPP)))
    assert read_by_code == set(opts), sorted(read_by_code ^ set(opts))
    assert "DECLARE_WAYFIRE_PLUGIN(kite::kite_hang_t)" in read(CPP)
    timeout = opts["timeout_ms"]
    assert int(timeout.find("min").text) >= 1000             # a ping needs a real chance
    assert "DEFAULT_TIMEOUT_MS = 5000" in read(CPP)
    assert 'option_or<bool>("kite-hang/swallow_input", true)' in read(CPP)


def test_installing_into_a_running_session_does_not_abort():
    """Wayfire reads plug-in XML only at its start; an option_wrapper_t for
    an option it never read aborts the compositor (test_compositor_dragraise.py).
    Every option, ours and the other plug-ins', is looked up and may be missing."""
    code = code_without_comments(CPP)
    assert "option_wrapper_t" not in code
    assert "config.get_option<T>(name)" in code
    assert "option ? option->get_value() : fallback" in code


def test_meson_builds_and_tests_it():
    meson = read(os.path.join(SRC, "meson.build"))
    assert "shared_module('kite-hang'" in meson
    assert "install_data('metadata/kite-hang.xml'" in meson
    assert "test('hang-state'" in meson
    assert "'server-header'" in meson and "xdg-shell.xml" in meson
    m = re.search(r"version: '(\d+)\.(\d+)\.(\d+)'", meson)
    assert m and tuple(int(x) for x in m.groups()) >= (0, 5, 12)
    build = read(os.path.join(REPO, "scripts", "build-compositor.sh"))
    assert "'hang-state'" in build, "the test program must not be shipped"
    assert "wayland-protocols" in build and "libwayland-bin" in build      # wayland-scanner


def test_shell_config_adds_it_when_installed():
    with tempfile.TemporaryDirectory() as plugins:
        open(os.path.join(plugins, "libkite-hang.so"), "wb").close()
        old = os.environ.get("KITE_WAYFIRE_PLUGINS")
        os.environ["KITE_WAYFIRE_PLUGINS"] = plugins
        try:
            loader = importlib.machinery.SourceFileLoader("kite_shell_config_hang",
                                                          os.path.join(BIN, "kite-shell-config"))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            config = importlib.util.module_from_spec(spec)
            loader.exec_module(config)
            assert ("kite-hang", "ipc-rules") in config.OWN_ADDONS
            names = config.own_plugins({"core": {"plugins": "ipc ipc-rules move"}})["core"]["plugins"].split()
            assert names[names.index("ipc-rules") + 1] == "kite-hang"
            os.remove(os.path.join(plugins, "libkite-hang.so"))
            out = config.own_plugins({"core": {"plugins": "ipc ipc-rules kite-hang"}})
            assert "kite-hang" not in out["core"]["plugins"].split()
        finally:
            if old is None:
                os.environ.pop("KITE_WAYFIRE_PLUGINS", None)
            else:
                os.environ["KITE_WAYFIRE_PLUGINS"] = old


def test_battery_no_timer_outside_the_hung_state():
    """Pings come from what the person does, never from a timer. The one
    repeating timer (the 5 s recheck) is started only when a program becomes
    hung and stops when none is; the fade's frame hook lives 150 ms."""
    code = code_without_comments(CPP)
    assert code.count("set_timeout(") == 1
    i = code.index("set_timeout(")
    mark = code.rindex("void mark_client(", 0, i)
    assert "state.any_hung()" in code[mark:i], "the recheck starts only while something is hung"
    assert "return state.any_hung();" in code                 # and stops itself when nothing is
    assert "wl_timer<false>" not in code
    assert "post_input_event_signal" not in code
    assert "wlr_pointer_motion" not in code, "nothing per pointer motion"
    assert "set_redraw_always" not in code
    assert code.count("add_effect(") == 1                     # the fade-in only
    assert "if (!fade.running())" in code and "stop_hook();" in code
    # the commit listener exists only while a window is marked (in the veil)
    assert code.count("events.commit") == 1
    assert code.index("events.commit") > code.index("class veil_t")


def test_pings_are_triggered_by_use():
    code = code_without_comments(CPP)
    for trigger in ("trigger_t::click", "trigger_t::key", "trigger_t::focus", "trigger_t::close"):
        assert trigger in code, trigger
    assert "view_ping_timeout_signal" in code                 # emitted on the view, not core
    assert "view->connect(&w->on_timeout)" in code
    assert "ping_timeout = (uint32_t)timeout_ms()" in code    # 5 s for Wayland apps
    state = read(STATE)
    assert "RATE_LIMIT_MS   = 2000" in state and "RECHECK_MS      = 5000" in state


def test_input_to_a_hung_window_is_dropped_but_the_desktop_still_works():
    code = code_without_comments(CPP)
    # keys: after the bindings (Alt+Tab, the shell's keys still work), before the window
    assert "pre_client_input_event_signal<wlr_keyboard_key_event>" in code
    assert "ev->carried_out = true" in code
    # the close binding, before the bindings, so Wayfire does not send a close request
    assert '"core/close_top_view"' in code
    # clicks: only on the app's own surfaces, not its title bar, not with Super held
    assert "wlr_surface_node_t" in code and "get_keyboard_modifiers()" in code
    # a release goes where its press went
    assert "swallowed_buttons.erase(button)" in code and "swallowed_keys.erase(key)" in code
    assert "swallowed_touches.erase(" in code


def test_taps_and_clicks_on_a_hung_window_look_past_the_touch_shield():
    """kite-touch's shield holds the mouse pointer after a finger (no hover
    from touch). What a touch or a click lands on is looked up with the shield
    standing aside, so taps after the first and a click with no motion before
    it still reach kite-hang (swallowed, "close-asked"), whatever the plug-in
    order."""
    code = code_without_comments(CPP)
    assert '#include "kite-touch-mark.hpp"' in read(CPP)
    touch = code[code.index("on_touch_down =\n"):code.index("on_touch_motion =\n")]
    assert "touch::find_node_under(at)" in touch
    assert "scene()->find_node_at(" not in touch
    button = code[code.index("on_button =\n"):code.index("on_touch_down =\n")]
    assert "touch::shield_up()" in button
    assert "touch::find_node_under(wf::get_core().get_cursor_position())" in button
    assert "should_swallow_press(view, target)" in button
    mark = read(os.path.join(SRC, "src", "kite-touch-mark.hpp"))
    assert "core.store_data(std::make_unique<flag_t>(), ASIDE);" in mark
    assert "core.erase_data(ASIDE);" in mark


def test_x11_ping_only_where_it_is_understood():
    code = code_without_comments(CPP)
    assert "WF_HAS_XWAYLAND" in code
    assert "protocols_len" in code                            # _NET_WM_PING in WM_PROTOCOLS
    assert "head->xwayland->xwm != xw->xwm" in code           # the private layout is checked
    assert "wlr_xwayland_get_xwm_connection(head->xwayland) != head->xcb_conn" in code
    assert "->pinging" in code                                # never re-arm wlroots' 10 s timer


def test_events_match_the_shell():
    from kiteshell import hang
    code = read(CPP)
    for state in hang.STATES:
        assert '"%s"' % state in code, state
    for method in (hang.WATCH, hang.STATE, hang.PING):
        assert method.split("/")[1] in re.findall(r'"kite-hang/([a-z]+)"', code), method
    assert 'ev["event"] = "kite-hang"' in code and hang.EVENT == "kite-hang"
    for reason in ("click", "close"):
        assert '"%s")' % reason in code, reason


def test_decor_shows_the_words_and_asks_before_closing():
    decor = read(DECOR)
    assert '#include "kite-hang-mark.hpp"' in decor
    assert "kite::hang::close_or_ask(v->self());" in decor
    assert "v->close();" not in code_without_comments(DECOR)
    assert "kite::hang::TITLE_SUFFIX" in decor
    mark = read(MARK)
    assert 'TITLE_SUFFIX = " (Not responding)"' in mark
    assert "store_data(std::make_unique<mark_t>(), hang::MARK)" in read(CPP)
    assert "erase_data(hang::MARK)" in read(CPP)
    assert "view_title_changed_signal" in read(CPP)             # the bar is drawn again


def test_rules_header_has_no_wayfire():
    assert "#include <wayfire" not in read(STATE)


def test_rules():
    cxx = shutil.which("g++") or shutil.which("c++")
    if not cxx:
        return                                                # no compiler here: meson test does it
    with tempfile.TemporaryDirectory() as out:
        exe = os.path.join(out, "hang-state")
        subprocess.run([cxx, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", os.path.join(SRC, "src"),
                        os.path.join(SRC, "tests", "hang-state.cpp"), "-o", exe], check=True)
        r = subprocess.run([exe], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        assert r.returncode == 0, r.stdout


def test_build_workflow_compiles_on_request_only():
    path = os.path.join(REPO, ".github", "workflows", "build-compositor.yml")
    text = read(path)
    assert "workflow_dispatch" in text
    for trigger in ("push:", "pull_request:", "schedule:"):
        assert trigger not in text, trigger
    assert "debian:trixie" in text
    assert "scripts/build-compositor.sh out" in text
    assert "kite-wayfire-plugins" in text and "out/*.deb" in text
