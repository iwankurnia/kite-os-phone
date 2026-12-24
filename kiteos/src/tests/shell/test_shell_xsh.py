"""The shell's remaining items (2026-12-02): flight mode, Reset desktop,
Reduce motion, taskbar auto-hide, wallpaper per screen / fit / slideshow,
notification bursts and groups, the calendar's today, Wi-Fi failure
reasons, tooltip width, the taskbar's group click. No screen."""
import datetime
import importlib.machinery
import importlib.util
import json
import os
import struct
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
BIN = os.path.join(ROOT, "packages", "kite-shell", "usr", "bin")
DATA = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "shell")
sys.path.insert(0, SHELL)
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "ui"))

from kiteshell import autohide, clock, flight, notify, shellconf, tips, wallpaper  # noqa: E402


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


@pytest.fixture
def config(tmp_path, monkeypatch):
    """A fresh ~/.config for shellconf (no watch: read from the file)."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(shellconf, "_watch", None)
    os.makedirs(tmp_path / "kite", exist_ok=True)

    def write(text):
        (tmp_path / "kite" / "shell.ini").write_text(text, encoding="utf-8")
    return write


# ------------------------------------------------------------ shellconf --
def test_shellconf_reads_only_its_section(config):
    config("[core]\nvwidth = 2\n[kite-shell]\nflight_mode = true\nslideshow_minutes = 10\n# x = 1\n")
    assert shellconf.values() == {"flight_mode": "true", "slideshow_minutes": "10"}
    assert shellconf.get_bool("flight_mode") is True
    assert shellconf.get_bool("reduce_motion") is False
    assert shellconf.get_int("slideshow_minutes") == 10
    assert shellconf.get("missing", "x") == "x"


def test_shellconf_changed_keys():
    assert shellconf.changed_keys({"a": "1", "b": "2"}, {"a": "1", "c": "3"}) == {"b", "c"}
    assert shellconf.changed_keys({}, {}) == set()


# ---------------------------------------------------------------- flight --
def test_flight_on_off_toggle():
    assert flight.want_on("toggle", False) is True
    assert flight.want_on("toggle", True) is False
    assert flight.want_on("on", True) is True
    assert flight.want_on("off", True) is False


def test_flight_notes_only_the_radios_that_are_on():
    state = {"wifi": True, "wwan": None, "bluetooth": False, "rfkill": {"bluetooth": True}}
    assert flight.to_restore(state) == "wifi,rfkill-bluetooth"
    assert flight.restore_list("wifi,rfkill-bluetooth") == ["wifi", "rfkill-bluetooth"]
    assert flight.restore_list("none") == ["none"]            # nothing was on: nothing comes back
    assert flight.restore_list(None) == list(flight.RADIOS)   # never written: every radio


def test_flight_rfkill_event_is_the_kernels_struct():
    raw = flight.rfkill_event("bluetooth", True)
    assert len(raw) == 8
    assert struct.unpack("=IBBBB", raw) == (0, 2, 3, 1, 0)
    assert struct.unpack("=IBBBB", flight.rfkill_event("wlan", False))[1:4] == (1, 3, 0)


def test_flight_rfkill_state_and_radios(tmp_path):
    for i, (kind, soft) in enumerate((("wlan", "0"), ("bluetooth", "1"), ("nfc", "0"))):
        d = tmp_path / ("rfkill%d" % i)
        d.mkdir()
        (d / "type").write_text(kind + "\n")
        (d / "soft").write_text(soft + "\n")
    assert flight.rfkill_state(str(tmp_path)) == {"wlan": True, "bluetooth": False}
    assert flight.has_radios(str(tmp_path))
    assert not flight.has_radios(str(tmp_path / "none"))


def test_flight_cli_status_without_the_shell(config):
    config("[kite-shell]\nflight_mode = true\n")
    out = subprocess.run([sys.executable, "-m", "kiteshell.flight", "status"], cwd=SHELL,
                         capture_output=True, text=True, env=dict(os.environ), timeout=20)
    assert out.returncode == 0 and out.stdout.strip() == "true"


def test_shell_action_takes_a_value_and_falls_back_for_flight_mode():
    text = read(os.path.join(BIN, "kite-shell-action"))
    assert "flight-mode on|off|toggle" in text
    assert "param=\"[<'$2'>]\"" in text
    assert "python3 -m kiteshell.flight" in text
    assert "restart" in text


def test_shell_registers_flight_and_restart():
    app = read(os.path.join(SHELL, "kiteshell", "app.py"))
    assert '"flight"' in app and '("restart", self.on_restart)' in app and "os.execv" in app


# ------------------------------------------------- kite-shell-config parts --
@pytest.fixture(scope="module")
def ksc():
    return load_script("kite_shell_config_xsh", os.path.join(BIN, "kite-shell-config"))


def test_reduce_motion_layer(ksc):
    assert ksc.motion_layer({}) == {}
    assert ksc.motion_layer({"kite-shell": {"reduce_motion": "false"}}) == {}
    layer = ksc.motion_layer({"kite-shell": {"reduce_motion": "true"}})
    assert layer["kite-animate"]["reduce_motion"] == "true"
    assert layer["animate"]["open_animation"] == "fade"
    assert int(layer["vswitch"]["duration"]) <= 1
    assert int(layer["scale"]["duration"]) <= 120


def test_reset_choices_keeps_what_is_not_the_look(ksc):
    choices = {"kite-shell": {"main_output": "HDMI-A-1", "flight_mode": "true", "taskbar_autohide": "true",
                              "taskbar_all_desktops": "false", "wallpaper_HDMI-A-1": "/a.jpg", "wallpaper_fit": "tile",
                              "slideshow_folder": "/p", "slideshow_minutes": "5"},
               "core": {"vwidth": "3"}, "input": {"natural_scroll": "false"}}
    out = ksc.reset_choices(choices)
    assert out["kite-shell"] == {"main_output": "HDMI-A-1", "flight_mode": "true"}
    assert "core" not in out
    assert out["input"] == {"natural_scroll": "false"}
    assert choices["core"] == {"vwidth": "3"}                  # the original is not changed


def test_reset_desktop_json(ksc):
    data = {"wallpaper": "/x.jpg", "taskbar_align": "left", "desktops": ["Work", None], "automount": False,
            "icons": {"size": "large", "positions": {"::home": [3, 2]}}}
    out = ksc.reset_desktop_json(data, "/default.jpg")
    assert out["wallpaper"] == "/default.jpg"
    assert "taskbar_align" not in out and "desktops" not in out
    assert out["automount"] is False
    assert out["icons"] == {"size": "large"}


def test_reset_desktop_runs_without_a_session(tmp_path):
    kite = tmp_path / "kite"
    kite.mkdir()
    (kite / "desktop.json").write_text(json.dumps({"wallpaper": "/x.jpg", "taskbar_align": "left",
                                                   "desktops": [None, None]}))
    (kite / "taskbar.json").write_text("{}")
    (kite / "start.json").write_text("{}")
    (kite / "shell.ini").write_text("[kite-shell]\ntaskbar_autohide = true\nmain_output = eDP-1\n"
                                    "[core]\nvwidth = 2\n")
    empty = tmp_path / "bin"
    empty.mkdir()
    env = {"XDG_CONFIG_HOME": str(tmp_path), "PATH": str(empty), "HOME": str(tmp_path),
           "KITE_SHELL_DATA": DATA, "KITE_ACCENT": "/nonexistent", "KITE_SHELL_LIB": SHELL,
           "KITE_WAYFIRE_PLUGINS": str(tmp_path / "none")}
    out = subprocess.run([sys.executable, os.path.join(BIN, "kite-shell-config"), "reset-desktop"],
                         env=env, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    data = json.loads((kite / "desktop.json").read_text())
    assert data["wallpaper"].endswith("bloom.jpg") and "desktops" not in data and "taskbar_align" not in data
    assert not (kite / "taskbar.json").exists() and not (kite / "start.json").exists()
    ini = (kite / "shell.ini").read_text()
    assert "main_output = eDP-1" in ini and "taskbar_autohide" not in ini and "vwidth" not in ini
    assert (kite / "wayfire.ini").exists()


def test_set_reduce_motion_builds_the_compositor_file(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path),
           "KITE_SHELL_DATA": DATA, "KITE_WAYFIRE_PLUGINS": str(tmp_path / "none")}
    subprocess.run([sys.executable, os.path.join(BIN, "kite-shell-config"), "set", "kite-shell",
                    "reduce_motion", "true"], env=env, check=True, timeout=30)
    built = (tmp_path / "kite" / "wayfire.ini").read_text()
    assert "[kite-shell]" not in built
    section = built.split("[kite-animate]")[1].split("[")[0]
    assert "reduce_motion = true" in section
    got = subprocess.run([sys.executable, os.path.join(BIN, "kite-shell-config"), "get", "kite-shell",
                          "reduce_motion"], env=env, capture_output=True, text=True, timeout=30)
    assert got.stdout.strip() == "true"


def test_polkit_window_rule_is_gone():
    assert "rule_polkit" not in read(os.path.join(DATA, "wayfire.ini"))


# --------------------------------------------------------------- motion --
def test_motion_follows_shell_ini(config):
    from kiteshell import motion
    config("[kite-shell]\nreduce_motion = true\n")
    assert motion.reduced() and motion.slide(8) == 0
    config("[kite-shell]\nreduce_motion = false\n")
    assert not motion.reduced() and motion.slide(8) == 8


# ------------------------------------------------------------- autohide --
def test_autohide_modes(config):
    assert autohide.parse_mode("true") == "always"
    assert autohide.parse_mode("overlap") == "overlap"
    assert autohide.parse_mode("false") == "off"
    assert autohide.parse_mode("") == "off"
    config("[kite-shell]\ntaskbar_autohide = true\n")
    assert autohide.mode() == "always" and autohide.room() == autohide.HEIGHT
    config("[kite-shell]\n")
    assert autohide.room() == 0


def test_autohide_when_to_show():
    assert autohide.should_show("off", False, set(), True)
    assert not autohide.should_show("always", False, set(), False)
    assert autohide.should_show("always", True, set(), False)
    assert autohide.should_show("always", False, {"popup"}, False)
    assert autohide.should_show("overlap", False, set(), False)
    assert not autohide.should_show("overlap", False, set(), True)


def test_autohide_covers():
    out = {"id": 1, "geometry": {"x": 0, "y": 0, "width": 1366, "height": 768}}
    win = {"role": "toplevel", "mapped": True, "output-id": 1,
           "geometry": {"x": 100, "y": 200, "width": 800, "height": 560}}
    assert autohide.covers(win, out)
    assert not autohide.covers(dict(win, geometry={"x": 100, "y": 60, "width": 800, "height": 500}), out)
    assert not autohide.covers(dict(win, minimized=True), out)
    assert not autohide.covers(dict(win, **{"output-id": 2}), out)
    assert not autohide.covers(dict(win, geometry={"x": 1400, "y": 200, "width": 800, "height": 560}), out)
    assert not autohide.covers(dict(win, role="desktop-environment"), out)


def test_autohide_maximized_mode(config):
    # owner, 2026-12-10: hide only for a maximised or full-screen window
    for value in ("maximized", "maximised", "Fullscreen"):
        assert autohide.parse_mode(value) == "maximized"
    config("[kite-shell]\ntaskbar_autohide = maximized\n")
    assert autohide.mode() == "maximized"
    # nothing fills the screen: the bar keeps its place, like auto-hide off
    assert autohide.should_show("maximized", False, set(), False)
    assert autohide.zone("maximized", False) == autohide.HEIGHT
    # a maximised window: the bar gives its place up and slides away
    assert not autohide.should_show("maximized", False, set(), True)
    assert autohide.zone("maximized", True) == 0
    assert autohide.should_show("maximized", True, set(), True)            # the pointer brings it back
    assert autohide.should_show("maximized", False, {"touch"}, True)       # so does a finger
    assert autohide.zone("off", True) == autohide.HEIGHT
    assert autohide.zone("always", False) == 0 and autohide.zone("overlap", False) == 0


def test_autohide_room_follows_the_zone(config):
    # pop-ups leave the bar's height free only while the bar has no zone of its own
    config("[kite-shell]\ntaskbar_autohide = maximized\n")
    try:
        autohide.note_zone(autohide.HEIGHT)
        assert autohide.room() == 0
        autohide.note_zone(0)
        assert autohide.room() == autohide.HEIGHT
        config("[kite-shell]\ntaskbar_autohide = false\n")
        assert autohide.room() == 0
    finally:
        autohide.note_zone(None)


def test_autohide_fills():
    out = {"id": 1, "geometry": {"x": 0, "y": 0, "width": 1366, "height": 768}}
    win = {"role": "toplevel", "mapped": True, "output-id": 1, "tiled-edges": 15, "fullscreen": False,
           "geometry": {"x": 0, "y": 0, "width": 1366, "height": 728}}
    assert autohide.fills(win, out)                                         # maximised
    assert autohide.fills(dict(win, **{"tiled-edges": 0, "fullscreen": True}), out)
    assert not autohide.fills(dict(win, **{"tiled-edges": 0}), out)         # floating, even if it reaches the bar
    assert not autohide.fills(dict(win, **{"tiled-edges": 7}), out)         # tiled to one half
    assert not autohide.fills(dict(win, minimized=True), out)
    assert not autohide.fills(dict(win, mapped=False), out)
    assert not autohide.fills(dict(win, **{"output-id": 2}), out)
    assert not autohide.fills(dict(win, geometry={"x": 1366, "y": 0, "width": 1366, "height": 728}), out)
    assert not autohide.fills(dict(win, role="desktop-environment"), out)


def test_autohide_only_the_focused_window_counts():
    # owner, 2026-12-10: "meaning the focus window", for overlap and maximized alike
    out = {"id": 1, "geometry": {"x": 0, "y": 0, "width": 1366, "height": 768}}
    big = {"role": "toplevel", "mapped": True, "output-id": 1, "tiled-edges": 15, "activated": False,
           "geometry": {"x": 0, "y": 0, "width": 1366, "height": 768}}
    small = {"role": "toplevel", "mapped": True, "output-id": 1, "tiled-edges": 0, "activated": True,
             "geometry": {"x": 300, "y": 100, "width": 600, "height": 400}}
    bar = {"role": "desktop-environment", "app-id": "kite-panel", "activated": True}
    views = [bar, big, small]
    assert autohide.focused(views) is small
    assert not autohide.fills(autohide.focused(views), out)                  # the bar shows
    assert any(autohide.fills(v, out) for v in views)                        # its place stays given up
    views = [bar, dict(big, activated=True), dict(small, activated=False)]
    assert autohide.fills(autohide.focused(views), out)                      # focus the big one: it hides
    assert autohide.focused([dict(small, minimized=True), bar]) is None      # nothing focused: it shows
    assert autohide.focused([]) is None and autohide.focused(None) is None


def test_autohide_touch_reveal():
    asked = []
    assert autohide.reveal_by_touch() is False                              # no bar registered
    autohide.set_revealer(lambda: asked.append(1) or True)
    try:
        assert autohide.reveal_by_touch() is True and asked == [1]
    finally:
        autohide.set_revealer(None)


def test_autohide_holds_reach_the_bar():
    seen = []
    autohide.set_handler(lambda: seen.append(autohide.held()))
    try:
        autohide.hold("popup", True)
        autohide.hold("popup", False)
    finally:
        autohide.set_handler(None)
    assert seen == [{"popup"}, set()]


# ----------------------------------------------------------- wallpaper --
def test_wallpaper_per_screen(tmp_path):
    pic = tmp_path / "a.jpg"
    pic.write_bytes(b"x")
    choices = {"wallpaper_HDMI-A-1": str(pic), "wallpaper_eDP-1": "/missing.jpg", "wallpaper_fit": "tile"}
    assert wallpaper.screen_picture(choices, "HDMI-A-1", "/d.jpg") == str(pic)
    assert wallpaper.screen_picture(choices, "eDP-1", "/d.jpg") == "/d.jpg"
    assert wallpaper.screen_picture(choices, None, "/d.jpg") == "/d.jpg"
    assert wallpaper.screen_picture(choices, "fit", "/d.jpg") == "/d.jpg"      # the fit key is no screen
    assert wallpaper.screen_keys(choices) == ["wallpaper_HDMI-A-1", "wallpaper_eDP-1"]


def test_wallpaper_fit_modes():
    assert wallpaper.fit_mode({}) == "fill"
    assert wallpaper.fit_mode({"wallpaper_fit": "Center"}) == "centre"
    assert wallpaper.fit_mode({"wallpaper_fit": "tile", "wallpaper_fit_HDMI-A-1": "fit"}, "HDMI-A-1") == "fit"
    assert wallpaper.fit_mode({"wallpaper_fit": "bogus"}) == "fill"
    assert wallpaper.placement("stretch", 100, 50, 200, 200) == (200, 200, 0, 0)
    assert wallpaper.placement("fit", 200, 100, 100, 100) == (100, 50, 0, 25)
    assert wallpaper.placement("centre", 50, 50, 100, 100) == (50, 50, 25, 25)
    w, h, x, y = wallpaper.placement("fill", 200, 100, 100, 100)
    assert (w, h) == (200, 100) and x == -50 and y == 0


def test_slideshow(tmp_path):
    for name in ("b.png", "A.jpg", "c.txt", ".hidden.jpg", "C.webp"):
        (tmp_path / name).write_bytes(b"x")
    pictures = wallpaper.slideshow_pictures(str(tmp_path))
    assert [os.path.basename(p) for p in pictures] == ["A.jpg", "b.png", "C.webp"]
    assert wallpaper.next_picture(pictures, pictures[0]) == pictures[1]
    assert wallpaper.next_picture(pictures, pictures[-1]) == pictures[0]
    assert wallpaper.next_picture(pictures, "/other.jpg") == pictures[0]
    assert wallpaper.next_picture([], None) is None
    assert wallpaper.slideshow_settings({"slideshow_folder": "/p", "slideshow_minutes": "10"}) == ("/p", 10)
    assert wallpaper.slideshow_settings({"slideshow_folder": "/p", "slideshow_minutes": "0"}) == (None, 0)
    assert wallpaper.slideshow_settings({"slideshow_minutes": "10"}) == (None, 0)


def test_slideshow_stops_in_battery_saver(tmp_path):
    state = tmp_path / "power"
    state.write_text("saving\n")
    assert wallpaper.saving(str(state))
    state.write_text("balanced\n")
    assert not wallpaper.saving(str(state))
    assert not wallpaper.saving(str(tmp_path / "none"))


# -------------------------------------------------------- notifications --
def note(app, summary="s", urgency=notify.NORMAL):
    return notify.Note(app=app, summary=summary, urgency=urgency)


def test_burst_folds_into_one_summary():
    store = notify.Store()
    for i in range(3):
        assert store.add(note("Chat", "m%d" % i)) == "shown"
    assert store.add(note("Chat", "m3")) == "queued"          # one waiting: not a burst yet
    assert store.add(note("Chat", "m4")) == "queued"          # two: one summary card
    assert len(store.waiting) == 1 and store.waiting[0].count == 2
    assert len(store.absorbed) == 2
    for i in range(5, 8):
        store.add(note("Chat", "m%d" % i))
    summary = store.waiting[0]
    assert summary.count == 5 and summary.summary == "5 new notifications from Chat"
    assert summary.body == "m7"
    assert len(store.history()) == 8                          # each one is in the list
    assert all(r["summary"] != summary.summary for r in store.history())


def test_burst_keeps_other_apps_and_critical_apart():
    store = notify.Store()
    for i in range(3):
        store.add(note("Chat"))
    store.add(note("Mail"))
    store.add(note("Chat"))
    store.add(note("Chat", urgency=notify.CRITICAL))
    assert [n.app for n in store.waiting][:1] == ["Chat"]     # critical first
    assert store.waiting[0].urgency == notify.CRITICAL
    assert not any(n.count for n in store.waiting)


def test_summary_on_screen_grows():
    store = notify.Store(show_max=1)
    store.add(note("Chat"))
    store.add(note("Chat"))
    store.add(note("Chat"))
    summary = store.waiting[0]
    store.close(store.shown[0].id)                            # the summary comes up
    assert store.shown == [summary]
    assert store.add(note("Chat", "late")) == "summarised"
    assert summary.count == 3 and store.summary is summary


def test_forget_many():
    store = notify.Store()
    ids = [store.add(note("Chat")) and store.last_id for _ in range(3)]
    assert store.forget_many(ids[:2])
    assert [r["id"] for r in store.history()] == [ids[2]]


def test_file_hint_is_kept_in_the_history():
    store = notify.Store()
    store.add(notify.Note(app="Screenshot", summary="saved", file="/tmp/a.png"))
    assert store.history()[0]["file"] == "/tmp/a.png"


def test_screenshot_sends_the_file_hint_and_actions():
    text = read(os.path.join(SHELL, "kite-screenshot"))
    assert "x-kite-file" in text and "Show in folder" in text and '"int32 -1"' in text


def test_rtl_alignment():
    assert notify.text_xalign("مرحبا") == 1.0
    assert notify.text_xalign("שלום") == 1.0
    assert notify.text_xalign("Hello") == 0.0


def test_neutral_toast_actions():
    css = read(os.path.join(DATA, "notify.css"))
    assert "alpha(@theme_selected_bg_color, 0.16)" not in css


# ------------------------------------------------------------- calendar --
def test_month_grid_starts_on_monday():
    weeks = clock.month_grid(2026, 12)
    assert len(weeks) == 6 and all(len(w) == 7 for w in weeks)
    assert weeks[0][0] == (datetime.date(2026, 11, 30), False)
    assert weeks[0][1] == (datetime.date(2026, 12, 1), True)
    assert all(d.weekday() == 0 for d, _in in (w[0] for w in weeks))


def test_weeks_start_on_sunday_for_mdy(config):
    assert clock.first_weekday("mdy") == 6
    assert clock.first_weekday("dmy") == 0 and clock.first_weekday("ymd") == 0
    assert clock.first_weekday("bogus") == 0
    weeks = clock.month_grid(2026, 12, clock.first_weekday("mdy"))
    assert weeks[0][0] == (datetime.date(2026, 11, 29), False)       # a Sunday
    assert weeks[0][2] == (datetime.date(2026, 12, 1), True)
    assert all(d.weekday() == 6 for d, _in in (w[0] for w in weeks))
    # The column heads run Sunday to Saturday.
    assert [clock.weekday_short((6 + c) % 7) for c in range(7)] == ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"]
    # The key, as Settings > Region writes it.
    config("[kite-shell]\ndate_order = mdy\n")
    assert clock.first_weekday() == 6
    config("[kite-shell]\ndate_order = ymd\n")
    assert clock.first_weekday() == 0


def test_month_steps_and_midnight():
    assert clock.step_month(2026, 12, 1) == (2027, 1)
    assert clock.step_month(2026, 1, -1) == (2025, 12)
    assert clock.month_title(2026, 12) == "December 2026"
    ms = clock.ms_to_midnight(datetime.datetime(2026, 12, 2, 23, 59, 30))
    assert 30000 <= ms <= 30100


def test_notes_not_grouped():
    # owner, 2026-12-15: one row per notification, each with its app's icon
    assert not hasattr(clock, "group_notes")
    assert clock.app_label({"app": "Chat"}) == "Chat"
    assert clock.app_label({"app": "", "desktop_entry": ""}) == "Notification"
    assert clock.app_key({"app": "Chat"}) == clock.app_key({"app": "chat"}) == "chat"
    assert clock.app_key({"app": "Chat", "desktop_entry": "org.chat"}) == "org.chat"


# --------------------------------------------------------- Wi-Fi reasons --
def test_wifi_failure_text():
    from kiteshell import quick
    assert quick.wifi_failure_text("no-secrets") == "Wrong password"
    assert quick.wifi_failure_text(7) == "Wrong password"
    assert quick.wifi_failure_text("NM_DEVICE_STATE_REASON_SUPPLICANT_TIMEOUT") == \
        "Timed out: the network did not answer"
    assert quick.wifi_failure_text("dhcp-failed") == "No IP address from the network"
    assert quick.wifi_failure_text(53) == "The network went away"
    assert quick.wifi_failure_text("user-requested") == "Could not connect"


# -------------------------------------------------------------- tooltips --
def test_tooltip_wrap():
    text = "word " * 40
    lines = tips.wrap(text.strip()).split("\n")
    assert all(len(line) <= tips.WRAP for line in lines) and len(lines) > 1
    path = "/home/kite/" + "very-long-folder-name/" * 6 + "file.txt"
    assert all(len(line) <= tips.WRAP for line in tips.wrap(path).split("\n"))
    assert tips.wrap(path).replace("\n", "") == path
    assert tips.wrap("Two\nlines") == "Two\nlines"
    assert tips.wrap(None) is None and tips.wrap("") == ""


# ------------------------------------------------------ taskbar group click --
def test_group_click_raises_then_minimises():
    from kiteshell import taskbar
    stamps = {4: 10, 6: 20, 8: 30, 10: 40}
    # Another app on top: bring them forward, the least used first.
    assert taskbar.group_action([(4, False), (6, False), (8, False)], [10, 8, 6, 4], stamps) == \
        ("raise", [0, 1, 2])
    # Already the top three: minimise them all.
    assert taskbar.group_action([(4, False), (6, False), (8, False)], [8, 6, 4, 10], stamps)[0] == "minimise"
    # One minimised: raise (it comes back).
    assert taskbar.group_action([(4, True), (6, False)], [6, 10], stamps)[0] == "raise"
    # A window the compositor cannot match is raised first.
    assert taskbar.group_action([(None, False), (6, False)], [6, 10], stamps) == ("raise", [0, 1])


# ------------------------------------------------ taskbar: every desktop --
def test_taskbar_all_desktops_choice():
    from kiteshell import taskbar
    assert taskbar.all_desktops({}) is True                      # the default, as Windows 11
    assert taskbar.all_desktops({"taskbar_all_desktops": ""}) is True
    assert taskbar.all_desktops({"taskbar_all_desktops": "false"}) is False
    assert taskbar.all_desktops({"taskbar_all_desktops": "True"}) is True


def test_taskbar_split_by_desktop():
    from kiteshell import taskbar
    windows, places = ["a", "b", "c", "d"], [0, 1, 0, 2]
    shown, away = taskbar.split_by_desktop(windows, places, 0)
    assert shown == ["a", "b", "c", "d"] and away == {"b": 1, "d": 2}
    shown, away = taskbar.split_by_desktop(windows, places, 0, everywhere=False)
    assert shown == ["a", "c"] and away == {}
    shown, away = taskbar.split_by_desktop(windows, places, 1)
    assert shown == windows and away == {"a": 0, "c": 0, "d": 2}


def test_taskbar_tips_and_labels_name_the_desktop():
    from kiteshell import taskbar
    assert taskbar.button_tip("Files", []) == "Files"
    assert taskbar.button_tip("Files", [("Home", None)]) == "Home"
    assert taskbar.button_tip("Files", [("Home", "Desktop 2")]) == "Home (Desktop 2)"
    assert taskbar.button_tip("Files", [("", None), ("b", None)]) == "Files (2 windows)"
    assert taskbar.button_tip("Files", [("a", None), ("b", "Work"), ("c", "Work")]) == "Files (3 windows, 2 on Work)"
    assert taskbar.button_tip("Files", [("a", "Work"), ("b", "Desktop 3")]) ==         "Files (2 windows, 2 on other desktops)"
    assert taskbar.window_label("Home", "Work", "Files") == "Home (Work)"
    assert taskbar.window_label("", None, "Files") == "Files"


# -------------------------------------------------------- the docs' table --
def test_config_table_documents_the_contracts():
    doc = read(os.path.join(ROOT, "docs", "DESKTOP2.md"))
    for key in ("flight_mode", "reduce_motion", "taskbar_autohide", "taskbar_all_desktops", "wallpaper_<OUTPUT>",
                "slideshow_folder", "slideshow_minutes", "reset-desktop", "flight-mode on"):
        assert key in doc, key


# ------------------------------------------- Region: date order, language --
def test_date_order(config):
    t = datetime.datetime(2026, 12, 2, 9, 5)
    assert clock.date_text(t, "dmy") == "02/12/2026"
    assert clock.date_text(t, "mdy") == "12/02/2026"
    assert clock.date_text(t, "ymd") == "2026-12-02"
    assert clock.date_text(t, "bogus") == "02/12/2026"
    assert clock.long_date_text(t, "dmy") == "2 December 2026"
    assert clock.long_date_text(t, "mdy") == "December 2, 2026"
    assert clock.long_date_text(t, "ymd") == "2026 December 2"
    assert clock.month_title(2026, 12, "ymd") == "2026 December"
    config("[kite-shell]\ndate_order = mdy\n")
    assert clock.date_order() == "mdy"
    assert clock.clock_text(t) == ("09:05", "12/02/2026")
    config("[kite-shell]\n")
    assert clock.clock_text(t) == ("09:05", "02/12/2026")


def test_names_come_from_the_language():
    # In the C locale (no language chosen) they are English.
    assert clock.month_name(12) == "December"
    assert clock.month_abbr(11) == "Nov"
    assert clock.weekday_name(0) == "Monday"
    assert [clock.weekday_short(i) for i in range(7)] == ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
    now = datetime.datetime(2026, 12, 2, 12, 0).timestamp()
    then = datetime.datetime(2026, 11, 28, 12, 0).timestamp()
    assert clock.ago_text(then, now, order="dmy") == "28 Nov"
    assert clock.ago_text(then, now, order="mdy") == "Nov 28"


def test_names_follow_lc_time():
    """Under another language's LC_TIME (when the system has it) the names
    are that language's."""
    code = ("import locale, sys; sys.path.insert(0, %r)\n"
            "try:\n    locale.setlocale(locale.LC_TIME, 'de_DE.UTF-8')\n"
            "except locale.Error:\n    print('skip'); raise SystemExit\n"
            "from kiteshell import clock; print(clock.month_name(3), clock.weekday_short(2))" % SHELL)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30).stdout.strip()
    if out == "skip":
        pytest.skip("no de_DE locale here")
    assert out == "März Mi"


def test_session_takes_language_from_locale_conf(tmp_path):
    script = read(os.path.join(SHELL, "kite-session"))
    start = script.index('locale_conf="')
    end = script.index("\nfi\n", start) + 4
    block = script[start:end]
    kite = tmp_path / "kite"
    kite.mkdir()
    (kite / "locale.conf").write_text('LANG="de_DE.UTF-8"\nLC_TIME=en_GB.UTF-8  # formats\n'
                                      "PATH=/evil\nLC_MESSAGES=$(touch /tmp/x)\nFOO=bar\n# LC_ALL=C\n")
    lines, _err = run_locale_block(block, tmp_path, "C\nC.utf8\nPOSIX\nde_DE.utf8\nen_GB.utf8\n")
    assert lines.get("LANG") == "de_DE.UTF-8"
    assert lines.get("LC_TIME") == "en_GB.UTF-8"
    assert lines.get("PATH", "").endswith(":/usr/bin:/bin")
    assert "LC_MESSAGES" not in lines and "FOO" not in lines and "LC_ALL" not in lines


def run_locale_block(block, tmp_path, compiled):
    """Run kite-session's locale.conf block with a `locale -a` that lists COMPILED."""
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    tool = fake / "locale"
    tool.write_text("#!/bin/sh\nprintf '%s'\n" % compiled.replace("\n", "\\n"))
    tool.chmod(0o755)
    env = {"XDG_CONFIG_HOME": str(tmp_path), "HOME": str(tmp_path), "PATH": "%s:/usr/bin:/bin" % fake}
    out = subprocess.run(["sh", "-c", block + "\nenv"], env=env, capture_output=True, text=True, timeout=30)
    return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line), out.stderr


def test_session_leaves_out_languages_not_installed(tmp_path):
    # a locale.conf naming locales this computer has not compiled made every
    # shell warn "setlocale: LC_COLLATE: cannot change locale (id_ID.UTF-8)"
    script = read(os.path.join(SHELL, "kite-session"))
    start = script.index('locale_conf="')
    block = script[start:script.index("\nfi\n", start) + 4]
    kite = tmp_path / "kite"
    kite.mkdir()
    (kite / "locale.conf").write_text("LANG=id_ID.UTF-8\nLANGUAGE=id:en\nLC_TIME=en_GB.UTF-8\n"
                                      "LC_NUMERIC=en_US.UTF-8\nLC_PAPER=C.UTF-8\n")
    lines, err = run_locale_block(block, tmp_path, "C\nC.utf8\nPOSIX\nen_US.utf8\n")
    assert "LANG" not in lines and "LC_TIME" not in lines
    assert lines.get("LC_NUMERIC") == "en_US.UTF-8" and lines.get("LC_PAPER") == "C.UTF-8"
    assert lines.get("LANGUAGE") == "id:en"
    assert "LANG=id_ID.UTF-8 is not installed" in err
    assert "locales_compiled" not in lines and "wanted" not in lines
    # when `locale -a` cannot say, nothing is left out
    lines, _err = run_locale_block(block, tmp_path, "")
    assert lines.get("LANG") == "id_ID.UTF-8" and lines.get("LC_TIME") == "en_GB.UTF-8"
