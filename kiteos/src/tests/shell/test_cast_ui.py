"""Cast to a wireless display, the shell's side (kiteshell/castui.py): the
engine's events turned into what the Cast page, the tile and the tray sign
show, the projection mode memory, the cast screens' names for Settings, the
engine's life with a stand-in engine (tests/shell/data/fake-kite-cast, no
Wi-Fi touched), the `cast` action and Super+K. The page itself needs a
screen (a headless compositor will do) and is skipped without one."""
import json
import os
import subprocess
import sys
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
BIN = os.path.join(PKG, "usr", "bin")
FAKE = os.path.join(HERE, "data", "fake-kite-cast")
sys.path.insert(0, SHELL)

from kiteshell import castui as C  # noqa: E402

TV = {"id": "02:11:22:33:44:01", "name": "Living room TV"}
ROOM = {"id": "02:11:22:33:44:02", "name": "Meeting room"}


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def model_after(*events):
    m = C.Model()
    for ev in events:
        m.apply(ev)
    return m


def casting(mode="duplicate", ident=TV["id"], name=TV["name"]):
    return {"event": "state", "state": "casting", "id": ident, "name": name, "mode": mode,
            "size": "1920x1080", "error": None}


# ------------------------------------------------------------ the protocol --
def test_commands_are_one_json_line_each():
    assert C.command("scan") == '{"cmd": "scan"}\n'
    line = C.command("connect", id=TV["id"], mode="extend")
    assert line.endswith("\n") and line.count("\n") == 1
    assert json.loads(line) == {"cmd": "connect", "id": TV["id"], "mode": "extend"}
    assert json.loads(C.command("mode", mode=None)) == {"cmd": "mode"}      # nothing for a missing value


def test_events_are_parsed_and_noise_is_ignored():
    assert C.parse_event('{"event": "ready", "supported": true}\n') == {"event": "ready", "supported": True}
    for junk in ("", "hello", "[1, 2]", '{"cmd": "scan"}', '{"event": 3}', '{"event": "ready"'):
        assert C.parse_event(junk) is None, junk


def test_display_lists_are_cleaned_and_sorted_by_name():
    found = C.clean_displays([{"id": "b", "name": " meeting room "}, {"id": "a", "name": "Living room TV"},
                              {"id": "a", "name": "twice"}, {"name": "no id"}, "junk", {"id": "c"}])
    assert found == [{"id": "c", "name": "c"}, {"id": "a", "name": "Living room TV"},
                     {"id": "b", "name": "meeting room"}]
    assert C.clean_displays(None) == []


def test_the_model_follows_the_engine():
    m = C.Model()
    assert not m.apply({"event": "nonsense"})
    assert m.apply({"event": "ready", "supported": False, "reason": "wifi-off"})
    assert (m.supported, m.reason) == (False, "wifi-off")
    assert m.apply({"event": "ready", "supported": True}) and m.reason is None
    assert m.apply({"event": "displays", "list": [ROOM, TV]})
    assert [d["name"] for d in m.displays] == ["Living room TV", "Meeting room"]
    assert not m.apply({"event": "displays", "list": [TV, ROOM]})       # the same list: no change
    assert m.apply(casting("extend")) and m.casting and m.busy and m.size == "1920x1080"
    assert m.apply({"event": "screen", "output": "HEADLESS-1"}) and m.screen == "HEADLESS-1"
    assert not m.apply({"event": "state", "state": "flying"})            # an unknown state is ignored
    m.apply({"event": "state", "state": "idle"})
    assert not m.busy and m.screen is None and m.id is None
    assert m.apply({"event": "state", "state": "casting", "id": "x", "mode": "sideways"}) and m.mode is None


def test_an_error_stays_with_its_display_until_the_next_try():
    m = model_after({"event": "state", "state": "connecting", "id": TV["id"], "name": TV["name"]},
                    {"event": "state", "state": "idle", "id": TV["id"], "error": "The display did not answer."})
    assert (m.error, m.error_id) == ("The display did not answer.", TV["id"])
    assert C.display_subtitle(TV["id"], m) == ("Could not connect", True)
    assert C.display_subtitle(ROOM["id"], m) == ("", False)
    m.apply({"event": "state", "state": "connecting", "id": ROOM["id"]})
    assert m.error is None


# ------------------------------------------------------------ what is shown --
def test_subtitles_follow_the_cast():
    m = model_after({"event": "state", "state": "connecting", "id": TV["id"]})
    assert C.display_subtitle(TV["id"], m) == ("Connecting…", False)
    m.apply({"event": "state", "state": "negotiating", "id": TV["id"]})
    assert C.display_subtitle(TV["id"], m) == ("Connecting…", False)       # one word for both steps
    m.apply(casting())
    assert C.display_subtitle(TV["id"], m) == ("Connected", False)
    m.apply({"event": "state", "state": "disconnecting", "id": TV["id"]})
    assert C.display_subtitle(TV["id"], m) == ("Disconnecting…", False)


def test_the_display_in_use_comes_first_and_stays_listed():
    m = model_after({"event": "displays", "list": [TV, ROOM]}, casting(ident=ROOM["id"], name=ROOM["name"]))
    assert [d["id"] for d in C.display_list(m)] == [ROOM["id"], TV["id"]]
    m.apply({"event": "displays", "list": [TV]})                         # the search lost it while casting
    assert C.display_list(m)[0] == {"id": ROOM["id"], "name": ROOM["name"]}
    m.apply({"event": "state", "state": "idle"})
    assert C.display_list(m) == [TV]


def test_tile_and_sign():
    m = C.Model()
    assert C.tile_view(m) == (C.ICON, "Cast", False) and C.tile_tip(m) is None
    m.apply({"event": "state", "state": "connecting", "id": TV["id"], "name": TV["name"]})
    assert C.tile_view(m) == (C.ICON, "Connecting…", True)
    m.apply(casting())
    assert C.tile_view(m) == (C.ICON, "Living room TV", True)
    assert C.tile_tip(m) == C.sign_tip(m) == "Casting to Living room TV"


def test_the_page_view():
    m = C.Model()
    view = C.page_view(m, searching=True)
    assert view == {"message": "", "wifi_button": False, "displays": [], "searching": True, "hint": "",
                    "modes": True}
    assert C.page_view(m, searching=True, hint_due=True)["hint"] == C.HINT
    m.apply({"event": "displays", "list": [TV]})
    view = C.page_view(m, searching=True, hint_due=True)
    assert view["displays"] == [TV] and view["hint"] == ""                # found something: no hint
    m.apply(casting())
    assert not C.page_view(m, searching=True)["searching"]               # no spinner while casting


def test_why_it_cannot_cast():
    view = C.page_view(C.Model(), precheck="no-p2p")
    assert view["message"] == "This computer cannot cast: its Wi-Fi does not support Wi-Fi Direct."
    assert not view["modes"] and not view["searching"] and not view["wifi_button"]
    assert C.page_view(C.Model(), precheck="wifi-off")["wifi_button"]
    m = model_after({"event": "ready", "supported": False, "reason": "no-wifi"})
    assert C.page_view(m)["message"] == C.REASONS["no-wifi"]
    assert C.page_view(C.Model(), failed=True)["message"] == C.REASONS["failed"]
    assert C.reason_text("something new") == C.REASONS["no-p2p"]
    for text in C.REASONS.values():
        assert text.endswith(".") and "  " not in text


def test_the_precheck_from_networkmanager():
    assert C.p2p_reason(False, True, True, True) == "no-nm"
    assert C.p2p_reason(True, False, False, False) == "no-wifi"
    assert C.p2p_reason(True, True, False, True) == "no-p2p"
    assert C.p2p_reason(True, True, True, False) == "wifi-off"
    assert C.p2p_reason(True, True, True, True) is None


def test_p2p_devices_are_picked_by_type():
    NM = types.SimpleNamespace(DeviceType=types.SimpleNamespace(WIFI_P2P=30, WIFI=2))
    wifi = types.SimpleNamespace(get_device_type=lambda: 2)
    p2p = types.SimpleNamespace(get_device_type=lambda: 30)
    assert C.p2p_devices([wifi, p2p], NM) == [p2p]
    assert C.p2p_devices([wifi], NM) == [] and C.p2p_devices(None, NM) == []
    assert C.p2p_devices([p2p], types.SimpleNamespace()) == []          # an old libnm without the type


def test_words_are_british_and_sentence_case():
    words = [C.SEARCHING, C.HINT, C.STOPPED, C.ENDED] + list(C.MODE_NAMES.values()) + \
        list(C.MODE_EXPLAIN.values()) + list(C.REASONS.values())
    for text in words:
        assert text[0].isupper() and "Color" not in text and "..." not in text, text
    assert C.MODE_NAMES == {"duplicate": "Duplicate", "extend": "Extend", "second": "Second screen only"}
    for explain in C.MODE_EXPLAIN.values():
        assert not explain.endswith(".")                    # single-line labels: no full stop


# ------------------------------------------------------- the mode memory --
def test_modes_are_remembered_per_display_newest_first():
    value = C.remember(None, TV["id"], "extend")
    assert value == "%s=extend" % TV["id"]
    value = C.remember(value, ROOM["id"], "second")
    value = C.remember(value, TV["id"], "duplicate")
    assert C.parse_modes(value) == [(TV["id"], "duplicate"), (ROOM["id"], "second")]
    assert C.remembered(value, ROOM["id"]) == "second" and C.remembered(value, "nobody") is None
    assert C.remember(value, "bad=id", "extend") == value                 # nothing that breaks the format
    assert C.parse_modes("x=sideways, =extend,y=extend,y=second") == [("y", "extend")]
    many = None
    for n in range(C.REMEMBERED + 5):
        many = C.remember(many, "id%d" % n, "extend")
    assert len(C.parse_modes(many)) == C.REMEMBERED and C.parse_modes(many)[0][0] == "id%d" % (C.REMEMBERED + 4)


def test_the_mode_a_connection_starts_in():
    value = C.remember(None, TV["id"], "extend")
    assert C.connect_mode(None, value, TV["id"]) == "extend"              # as last time with it
    assert C.connect_mode("second", value, TV["id"]) == "second"          # chosen on the page first
    assert C.connect_mode(None, value, ROOM["id"]) == "duplicate"         # Windows' default


# ------------------------------------------------ the state file (Settings) --
def test_cast_screens_are_named_after_their_display(tmp_path):
    path = tmp_path / "cast.json"
    assert C.read_state(str(path)) == {}
    path.write_text("not json")
    assert C.read_state(str(path)) == {}
    path.write_text(json.dumps({"name": "Living room TV", "outputs": ["HEADLESS-1"]}))
    assert C.cast_outputs(C.read_state(str(path))) == {"HEADLESS-1": "Living room TV"}
    assert C.cast_outputs({"display": {"name": "TV"}, "outputs": [{"output": "HEADLESS-2", "width": 1920}]}) == \
        {"HEADLESS-2": "TV"}
    assert C.cast_outputs({"outputs": {"HEADLESS-3": {"display": "Projector"}}}) == {"HEADLESS-3": "Projector"}
    assert C.cast_outputs({"outputs": ["HEADLESS-1"]}) == {"HEADLESS-1": "Wireless display"}
    assert C.cast_outputs({"outputs": "HEADLESS-1"}) == {} and C.cast_outputs({}) == {}


def test_settings_names_and_leaves_out_the_cast_screen():
    pytest.importorskip("gi")
    sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "ui"))         # kiteui
    try:
        from kitesettings.pages import display
    except (ImportError, ValueError) as e:
        pytest.skip("Settings cannot load here: %s" % e)
    outs = [{"name": "eDP-1", "make": "BOE", "model": "0x0BCA", "description": ""},
            {"name": "HEADLESS-1", "make": "headless", "model": "headless", "description": ""}]
    named = display.name_cast_screens(outs, {"HEADLESS-1": "Living room TV"})
    from kitesettings import randr
    assert randr.title(named[1]) == "Living room TV" and named[1]["cast"] == "Living room TV"
    assert [o["name"] for o in display.arranged(named)] == ["eDP-1"]
    titles = [t for _k, t, _w in display.Page.rows]
    assert "Connect to a wireless display" in titles


# ---------------------------------------------------------- the engine's life --
def sandbox(monkeypatch, tmp_path, scenario="normal", **extra):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    log = tmp_path / "engine.log"
    for key, value in dict(XDG_RUNTIME_DIR=str(run), FAKE_CAST_SCENARIO=scenario, FAKE_CAST_STEP="0.05",
                           FAKE_CAST_LOG=str(log), **extra).items():
        monkeypatch.setenv(key, value)
    return log


def spin(until, seconds=5.0):
    from gi.repository import GLib
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if until():
            return True
        ctx.iteration(False)
        time.sleep(0.005)
    return until()


def commands(log):
    try:
        return [json.loads(line)["cmd"] if line.startswith("{") else line.strip()
                for line in log.read_text().splitlines()]
    except FileNotFoundError:
        return []


@pytest.fixture
def engine(monkeypatch, tmp_path):
    pytest.importorskip("gi")
    saved, notes = [], []
    holder = {}

    def make(scenario="normal", modes=None, **extra):
        log = sandbox(monkeypatch, tmp_path, scenario, **extra)
        c = C.Controller(engine=FAKE, notify=lambda t, b: notes.append((t, b)),
                         save_modes=saved.append, modes_value=lambda: saved[-1] if saved else modes)
        holder["c"] = c
        return c, log
    yield make, saved, notes
    c = holder.get("c")
    if c is not None and c.proc is not None:
        c.shutdown()
        spin(lambda: c.proc is None, 3)
        if c.proc is not None:
            c.proc.force_exit()


def test_no_engine_until_the_page_opens_and_none_after_it_closes(engine):
    make, _saved, _notes = engine
    c, log = make()
    assert c.proc is None
    c.view(True)
    assert c.proc is not None and c.searching
    assert spin(lambda: len(c.model.displays) == 3)
    assert c.model.supported is True
    c.view(False)
    assert spin(lambda: c.proc is None)
    assert commands(log)[:3] == ["scan", "stop-scan", "quit"]


def test_connect_switch_mode_and_disconnect(engine):
    make, saved, notes = engine
    c, log = make(modes=C.remember(None, TV["id"], "extend"))
    c.view(True)
    assert spin(lambda: c.model.displays)
    c.connect(TV["id"])
    assert c.model.state == "connecting" and c.shown_mode() == "extend"      # remembered for this TV
    assert spin(lambda: c.model.casting)
    assert c.model.mode == "extend" and not c.searching
    c.choose_mode("second")
    assert c.shown_mode() == "second"                                       # marked at once
    assert spin(lambda: c.model.mode == "second")
    assert C.remembered(saved[-1], TV["id"]) == "second"
    c.view(False)                                                           # the page closes: the cast goes on
    assert c.proc is not None and spin(lambda: "stop-scan" in commands(log))
    c.disconnect()
    assert c.model.state == "disconnecting"
    assert spin(lambda: c.proc is None)                                     # idle and nobody looking: ended
    assert notes == []                                                      # we asked: no notification
    sent = [json.loads(line) for line in log.read_text().splitlines() if line.startswith("{")]
    assert {"cmd": "connect", "id": TV["id"], "mode": "extend"} in sent
    assert {"cmd": "mode", "mode": "second"} in sent


def test_a_mode_chosen_first_is_used_for_the_next_connection(engine):
    make, _saved, _notes = engine
    c, log = make()
    c.view(True)
    assert spin(lambda: c.model.displays)
    c.choose_mode("extend")
    assert c.shown_mode() == "extend" and c.proc is not None
    c.connect(ROOM["id"])
    assert spin(lambda: c.model.casting) and c.model.mode == "extend"
    assert c.pending_mode is None


def test_a_failure_shows_on_the_row_or_as_a_notification(engine):
    make, _saved, notes = engine
    c, _log = make("fail")
    c.view(True)
    assert spin(lambda: c.model.displays)
    c.connect(TV["id"])
    assert spin(lambda: c.model.state == "idle" and c.model.error)
    assert C.display_subtitle(TV["id"], c.model) == ("Could not connect", True)
    assert notes == [] and c.proc is not None                               # the page shows it
    c.connect(TV["id"])
    c.view(False)                                                           # closed while connecting
    assert spin(lambda: notes)
    assert notes[0][0] == "Could not cast" and "did not answer" in notes[0][1]
    assert spin(lambda: c.proc is None)


def test_an_engine_that_dies_is_restored_and_said(engine, tmp_path):
    make, _saved, notes = engine
    c, log = make("drop")
    c.view(True)
    assert spin(lambda: c.model.displays)
    c.choose_mode("extend")
    c.connect(TV["id"])
    assert spin(lambda: c.model.casting)
    state = tmp_path / "run" / "kite" / "cast.json"
    assert spin(lambda: state.exists())                                     # the fake made a screen
    c.view(False)
    assert spin(lambda: c.proc is None)
    assert spin(lambda: "--restore" in commands(log))
    assert spin(lambda: not state.exists())
    assert spin(lambda: notes) and notes == [(C.STOPPED, C.ENDED)]
    assert not c.model.busy


def cast_in_extend(c):
    c.view(True)
    assert spin(lambda: c.model.displays)
    c.choose_mode("extend")
    c.connect(TV["id"])
    assert spin(lambda: c.model.casting)


def test_the_notification_waits_for_the_restore(engine, tmp_path):
    """"Your screens are back as they were" only once kite-cast --restore
    has ended and the state file is gone."""
    make, _saved, _notes = engine
    c, log = make("drop", FAKE_CAST_RESTORE_DELAY="1")
    state = tmp_path / "run" / "kite" / "cast.json"
    seen = []
    c.notify = lambda title, body: seen.append((title, body, state.exists(), "--restore" in commands(log)))
    cast_in_extend(c)
    assert spin(lambda: state.exists())
    c.view(False)
    assert spin(lambda: seen, 10)
    assert seen == [(C.STOPPED, C.ENDED, False, True)]


def test_a_restore_that_fails_is_not_called_a_success(engine, tmp_path):
    make, _saved, _notes = engine
    c, log = make("drop", FAKE_CAST_RESTORE_FAIL="1")
    seen = []
    c.notify = lambda title, body: seen.append((title, body))
    cast_in_extend(c)
    c.view(False)
    assert spin(lambda: seen, 10)
    assert seen == [(C.STOPPED, C.ENDED_UNSURE)]
    assert "--restore failed" in commands(log)
    assert C.ENDED_UNSURE == "Casting ended unexpectedly. If a screen stays dark, sign out and in again."


def test_an_engine_deaf_to_quit_and_sigterm_is_killed_and_restored(engine, monkeypatch, tmp_path):
    make, _saved, notes = engine
    monkeypatch.setattr(C, "QUIT_WAIT_S", 1)
    monkeypatch.setattr(C, "KILL_WAIT_S", 1, raising=False)
    c, log = make("stubborn")
    state = tmp_path / "run" / "kite" / "cast.json"
    c.view(True)
    assert spin(lambda: c.model.displays) and state.exists()
    c.view(False)                                                           # idle, nobody looking: "quit"
    assert spin(lambda: c.proc is None, 8)                                  # SIGTERM ignored: SIGKILL
    assert spin(lambda: "--restore" in commands(log)) and spin(lambda: not state.exists())
    assert notes == []


def test_a_disconnect_that_never_ends_is_ended_by_the_shell(engine, monkeypatch, tmp_path):
    """The shell's safety net over the engine's own deadline: stuck in
    "disconnecting", the engine is told to end, then killed, then the
    screens are restored, so the screen is never left off."""
    make, _saved, notes = engine
    for name, value in (("QUIT_WAIT_S", 1), ("KILL_WAIT_S", 1), ("DISCONNECT_LIMIT_S", 1)):
        monkeypatch.setattr(C, name, value, raising=False)
    c, log = make("stubborn")
    state = tmp_path / "run" / "kite" / "cast.json"
    cast_in_extend(c)
    c.disconnect()
    assert c.model.state == "disconnecting"
    assert spin(lambda: c.proc is None, 10)
    assert spin(lambda: "--restore" in commands(log)) and spin(lambda: not state.exists())
    assert not c.model.busy
    assert notes == []                                                      # restored: nothing to say


def test_a_busy_engine_is_tried_again_without_alarm(engine, monkeypatch, tmp_path):
    """Another engine still holds the cast (the last one finishing): the page
    says so and tries again; no "ended unexpectedly", no crash handling."""
    make, _saved, notes = engine
    monkeypatch.setattr(C, "BUSY_RETRY_S", 1, raising=False)
    c, log = make("busy", FAKE_CAST_BUSY_FILE=str(tmp_path / "busy-once"))
    c.view(True)
    assert spin(lambda: c.model.reason == "busy" and c.proc is None)        # it said busy and ended (exit 1)
    view = C.page_view(c.model, failed=c.failed)
    assert view["message"] == C.REASONS["busy"] and not view["wifi_button"] and not c.failed
    assert spin(lambda: len(c.model.displays) == 3, 10)                     # tried again: a working engine
    assert notes == [] and not c.failed
    assert "--restore" not in commands(log)                                 # the cast was not ours to undo


def test_an_engine_that_dies_while_the_page_is_open_is_not_started_in_a_loop(engine):
    make, _saved, _notes = engine
    c, _log = make("drop")
    c.view(True)
    assert spin(lambda: c.model.displays)
    c.connect(TV["id"])
    assert spin(lambda: c.proc is None)
    assert c.failed and C.page_view(c.model, failed=c.failed)["message"] == C.REASONS["failed"]
    c.view(False)
    c.view(True)                                                            # opened again: tried again
    assert c.proc is not None and not c.failed


def test_unsupported_and_precheck(engine):
    make, _saved, _notes = engine
    c, log = make("unsupported", FAKE_CAST_REASON="no-p2p")
    c.view(True, precheck="wifi-off")
    assert c.proc is None                                                   # Wi-Fi off: nothing started
    c.view(True)
    assert spin(lambda: c.model.supported is False)
    assert not c.searching
    assert C.page_view(c.model)["message"] == C.REASONS["no-p2p"]


def test_a_missing_engine_says_so(engine):
    make, _saved, _notes = engine
    c, _log = make()
    c.engine = "/nonexistent/kite-cast"
    c.view(True)
    assert c.proc is None and C.page_view(c.model)["message"] == C.REASONS["no-engine"]


def test_a_leftover_state_file_is_restored(monkeypatch, tmp_path):
    pytest.importorskip("gi")
    log = sandbox(monkeypatch, tmp_path)
    assert not C.restore(engine=FAKE)                                       # nothing to do: nothing run
    state = tmp_path / "run" / "kite" / "cast.json"
    state.parent.mkdir(parents=True)
    state.write_text('{"outputs": ["HEADLESS-1"]}')
    assert not C.restore(engine="/nonexistent/kite-cast")
    assert C.restore(engine=FAKE)
    assert spin(lambda: not state.exists())
    assert commands(log) == ["--restore"]


def test_the_fake_engine_ends_on_eof(tmp_path):
    env = dict(os.environ, FAKE_CAST_LOG=str(tmp_path / "log"), XDG_RUNTIME_DIR=str(tmp_path))
    out = subprocess.run([FAKE], input='{"cmd": "scan"}\n', capture_output=True, text=True, timeout=10, env=env)
    assert out.returncode == 0 and json.loads(out.stdout.splitlines()[0])["event"] == "ready"
    assert (tmp_path / "log").read_text().splitlines()[-1] == "EOF"


# ------------------------------------------------------------- registration --
def test_the_action_the_key_and_the_module():
    help_text = subprocess.run(["sh", os.path.join(BIN, "kite-shell-action"), "--help"],
                               capture_output=True, text=True).stdout
    assert "\n  cast " in help_text and "Super+K" in help_text
    assert help_text.rstrip().endswith("2 wrong use.")
    sys.path.insert(0, SHELL)
    source = read(os.path.join(SHELL, "kiteshell", "castui.py"))
    assert 'Gio.SimpleAction.new("cast", None)' in source
    app_source = read(os.path.join(SHELL, "kiteshell", "app.py"))
    assert '("castui",)' in app_source
    ini = read(os.path.join(PKG, "usr", "share", "kite", "shell", "wayfire.ini"))
    assert "binding_cast = <super> KEY_K\ncommand_cast = kite-shell-action cast\n" in ini
    assert ini.count("<super> KEY_K\n") == 1                                # Super+K is not taken twice
    from kitesettings import xkb
    assert xkb.COMMANDS["cast"][1] == "Cast to a wireless display"
    tray = read(os.path.join(SHELL, "kiteshell", "tray.py"))
    assert "castui.Sign(self)" in tray


def test_the_icons_are_in_the_theme():
    theme = os.path.join(PKG, "usr", "share", "icons", "KiteOS", "symbolic", "status")
    for name in [C.ICON] + list(C.MODE_ICONS.values()):
        assert os.path.isfile(os.path.join(theme, name + ".svg")), name


# ------------------------------------------------------------ the page (GTK) --
@pytest.fixture
def card(monkeypatch, tmp_path):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Gtk
    if Gdk.Display.get_default() is None:
        pytest.skip("no screen")
    from kiteshell import quick
    sandbox(monkeypatch, tmp_path)
    c = C.Controller(engine=FAKE, save_modes=lambda v: None, modes_value=lambda: None)
    monkeypatch.setattr(C, "_controller", c)
    status = types.SimpleNamespace(
        network={"wifi": True, "wifi_on": True, "icon": "network-wireless-signal-excellent-symbolic",
                 "detail": "Residence4", "tooltip": "Wi-Fi: Residence4"},
        battery=None, volume=None, level=None, client=None, hotspot=None,
        listen=lambda fn: None, unlisten=lambda fn: None, set_wifi=lambda on: None)
    monkeypatch.setattr(quick, "status", lambda: status)
    app = types.SimpleNamespace(lookup_action=lambda name: None)
    qc = quick._make_card(app)
    qc.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    qc.card.pack_start(qc.build(), True, True, 0)
    qc.mode_usable = lambda: False
    qc.launch = lambda argv: None
    qc.p2p_present = lambda: True
    qc.cast_precheck = lambda: None
    qc.is_open = True
    qc.refresh_tiles()
    yield qc
    qc.show_page("main", animate=False)
    if c.proc is not None:
        c.shutdown()
        spin(lambda: c.proc is None, 3)


def test_the_tile_is_there_only_with_wifi_direct(card):
    assert card.cast_tile in card.laid_out
    assert card.cast_tile.label.get_text() == "Cast"
    assert not card.cast_tile.face.get_style_context().has_class("on")
    flight = card.laid_out.index(card.flight) if card.flight in card.laid_out else -1
    assert card.laid_out.index(card.cast_tile) > flight                  # after Flight mode and Mobile hotspot
    card.p2p_present = lambda: False
    card.refresh_tiles()
    assert card.cast_tile not in card.laid_out


def test_the_page_finds_connects_and_disconnects(card):
    cast = C.controller()
    card.show_page("cast", animate=False)
    page = card.cast_page
    assert page.status_line.get_visible()                                    # searching, with its spinner
    assert spin(lambda: len(page.rows) == 3)
    assert [r.name.get_text() for r in page.list.get_children() if r in page.rows.values()] == \
        ["Fire TV Stick", "Living room TV", "Meeting room"]
    assert page.modes.get_visible() and page.mode_rows["duplicate"].get_style_context().has_class("current")
    page.toggle_row(page.rows[TV["id"]])
    assert page.rows[TV["id"]].sub.get_text() == "Connecting…"
    assert spin(lambda: cast.model.casting)
    row = page.rows[TV["id"]]
    assert row.sub.get_text() == "Connected" and row.expanded()
    assert [b.get_label() for b in row.body.get_children()[0].get_children()] == ["Disconnect"]
    assert not page.status_line.get_visible()
    card.refresh_tiles()
    assert card.cast_tile.label.get_text() == "Living room TV"
    page.toggle_row(page.mode_rows["extend"])
    assert page.mode_rows["extend"].get_style_context().has_class("current")
    card.toggle_cast()                                                       # the tile while casting: disconnect
    assert spin(lambda: not cast.model.busy)
    assert spin(lambda: not page.rows[TV["id"]].expanded())
