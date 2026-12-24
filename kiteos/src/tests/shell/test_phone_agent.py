"""kite-phoned's decisions with a fake adb: which phone is which, USB before
Wi-Fi, one phone at a time, what LaunchApp refuses, pairing, forgetting and
ending when idle. Needs python3-gi (no phone, adb or session bus)."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone"))

from kitephone import agent as ag  # noqa: E402
from kitephone import registry, sessions  # noqa: E402


class FakeAdb:
    path = "/fake/adb"

    def __init__(self):
        self.props = {}           # serial -> (serialno, model, android, device name)
        self.calls = []
        self.mdns_list = []
        self.pair_answer = None
        self.connected = []

    def run(self, *args, serial=None, timeout=20, binary=False):
        self.calls.append((serial,) + args)
        if args[0] == "shell" and "getprop ro.serialno" in args[1]:
            if serial not in self.props:
                return 1, "", "device offline"
            return 0, "\n".join(self.props[serial]) + "\n", ""
        if args[:3] == ("shell", "pm", "list"):
            return 0, "", ""
        return 0, "", ""

    def shell(self, serial, *args, **kw):
        return 1, b"", "no provider"

    def mdns(self):
        return self.mdns_list

    def pair(self, addr, code):
        self.calls.append(("pair", addr, code))
        return self.pair_answer

    def connect(self, addr):
        self.connected.append(addr)
        return True

    def disconnect(self, serial):
        self.calls.append(("disconnect", serial))

    def start_server(self):
        return True

    def kill_server(self):
        self.calls.append(("kill-server",))

    def install(self, serial, apk):
        return False


class Loop:
    quitted = False

    def quit(self):
        self.quitted = True


class Inline:
    """threading.Thread that runs at once, in this thread."""

    def __init__(self, target, args=(), kwargs=None, daemon=None):
        self.target, self.args, self.kwargs = target, args, kwargs or {}

    def start(self):
        self.target(*self.args, **self.kwargs)


def make(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(ag.threading, "Thread", Inline)
    monkeypatch.setattr(ag, "idle", lambda f, *a, **k: f(*a, **k))
    monkeypatch.setattr(ag.adbmod, "installed", lambda: True)
    monkeypatch.setattr(ag.sessions, "POWER_FILE", str(tmp_path / "power"))
    fake = FakeAdb()
    a = ag.Agent(Loop(), adb=fake, reg=registry.Registry())
    a.tracker = None               # `adb track-devices` is not run in the tests
    a.apps_worker = lambda pid, serial: a.refreshing.discard(pid)
    a.run_scrcpy_encoders = lambda serial: ""      # no real scrcpy in the tests
    a.measure_link = lambda phone_id: None          # no real ping in the tests
    a.sound_spawned = []                            # no real sound scrcpy in the tests
    a.spawn_sound = lambda argv, env: a.sound_spawned.append(argv) or FakeProc()
    a.messages = []
    a.message = lambda kind, text, notify=False: a.messages.append((kind, text))
    return a, fake


class FakeProc:
    def __init__(self):
        self.signals, self.ended = [], None

    def send_signal(self, n):
        self.signals.append(n)

    def wait_async(self, cancellable, callback):
        self.ended = callback

    def wait_finish(self, res):
        pass


def dev(serial, state="device"):
    return {"serial": serial, "state": state, "wifi": ":" in serial or "._adb-tls-connect." in serial}


def test_second_phone_is_paired_but_not_taken_into_use(tmp_path, monkeypatch):
    # owner, 2026-12-08: several phones, one connected at a time
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "Iwan's AQUOS")
    fake.props["INF"] = ("INFSERIAL9", "X6731", "16", "null")
    a.on_devices([dev("AQ1")])
    assert list(a.reg.phones) == ["aq1serial"] and a.active_phone() == "aq1serial"
    assert a.reg.phones["aq1serial"]["name"] == "Iwan's AQUOS"
    assert a.live["aq1serial"] == {"serial": "AQ1", "state": "device", "wifi": False}
    a.on_devices([dev("AQ1"), dev("INF")])
    assert sorted(a.reg.phones) == ["aq1serial", "infserial9"]      # remembered
    assert list(a.live) == ["aq1serial"] and a.active_phone() == "aq1serial"   # not in use
    assert "paired too" in a.messages[-1][1]
    st = a.state()["phones"]
    assert [p["id"] for p in st] == ["aq1serial", "infserial9"] and st[0]["active"] and not st[1]["active"]


def test_usb_beats_wifi_and_offline(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    fake.props["192.168.1.5:4000"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("192.168.1.5:4000")])
    assert a.live["aq1serial"]["wifi"]
    a.on_devices([dev("192.168.1.5:4000"), dev("AQ1")])
    assert a.live["aq1serial"]["serial"] == "AQ1"
    a.on_devices([dev("192.168.1.5:4000"), dev("AQ1", "offline")])
    assert a.live["aq1serial"]["serial"] == "192.168.1.5:4000"
    assert a.reg.phones["aq1serial"]["name"] == "SH-M30"         # no device name: the model
    a.on_devices([])
    assert a.serial_of("aq1serial") is None
    assert a.state()["phones"][0]["state"] == "away"


def test_unauthorized_and_permissions_notes(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    a.on_devices([dev("NEW", "unauthorized"), dev("USB2", "no-permissions")])
    assert a.unknown == {"NEW": "unauthorized", "USB2": "no-permissions"}
    assert a.reg.phones == {}
    # allowed on the phone: now it is asked who it is
    fake.props["NEW"] = ("NEWSERIAL1", "X6731", "16", "")
    a.on_devices([dev("NEW")])
    assert list(a.reg.phones) == ["newserial1"] and a.unknown == {}


def test_phone_that_went_away_while_asked(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    a.on_devices([dev("GONE")])          # getprop fails: not registered, asked again next time
    assert a.reg.phones == {} and "GONE" not in a.identifying


def test_launch_rules(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    spawned = []
    a.spawn = lambda s: spawned.append(s)
    focused = []
    a.focus = lambda pid, pkg: focused.append(pkg) or True
    for args, name in ((("nobody", "com.x"), "NoPhone"), (("../x", "com.x"), "NoPhone")):
        try:
            a.m_LaunchApp(*args)
            assert False
        except ag.Failure as e:
            assert e.name == name
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    try:
        a.m_LaunchApp("aq1serial", "../../bin/sh")
        assert False
    except ag.Failure as e:
        assert e.name == "BadPackage"
    a.reg.save_apps("aq1serial", [{"package": "com.whatsapp", "label": "WhatsApp"}], "scrcpy")
    a.m_LaunchApp("aq1serial", "com.whatsapp")
    assert len(spawned) == 1 and spawned[0].label == "WhatsApp" and not spawned[0].audio   # sound on its own
    assert len(a.sound_spawned) == 1 and "--no-video" in a.sound_spawned[0]
    assert os.path.isfile(sessions.desktop_path("aq1serial", "com.whatsapp"))   # before the window opens
    a.m_LaunchApp("aq1serial", "com.whatsapp")
    assert len(spawned) == 1 and focused == ["com.whatsapp"]                    # no second window
    a.m_LaunchApp("aq1serial", "com.android.settings")
    assert len(spawned) == 2 and not spawned[1].audio and len(a.sound_spawned) == 1   # sound once
    # not connected: the launch waits for the phone (a click in Start that
    # started the agent, a Wi-Fi phone reconnecting) instead of failing
    a.on_devices([])
    a.ensure_tracking = lambda: None
    a.m_LaunchApp("aq1serial", "com.other")
    assert ("aq1serial", "com.other") in a.waiting and len(spawned) == 2 and a.busy()
    a.on_devices([dev("AQ1")])
    assert not a.waiting and len(spawned) == 3 and spawned[2].package == "com.other"
    # ... and gives up with a message (a notification too) when it does not come
    a.on_devices([])
    a.m_LaunchApp("aq1serial", "com.late")
    a.give_up_waiting(("aq1serial", "com.late"))
    assert not a.waiting and "not connected" in a.messages[-1][1]


def test_quick_failure_is_retried_once(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    spawned = []
    a.spawn = lambda s: spawned.append(s.restarted)

    class Proc:
        def __init__(self, ok):
            self.ok = ok

        def wait_finish(self, res):
            return True

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0 if self.ok else 1

    a.m_LaunchApp("aq1serial", "com.x")
    s = a.sessions[("aq1serial", "com.x")]
    s.started = time.monotonic()
    a.on_session_end(Proc(False), None, s)
    # first again without the encoder settings (a phone may refuse them), then restarted
    assert spawned == [False, False] and not s.encoder_options and ("aq1serial", "com.x") in a.sessions
    s.started = time.monotonic()
    a.on_session_end(Proc(False), None, s)
    assert spawned == [False, False, True] and ("aq1serial", "com.x") in a.sessions
    s.started = time.monotonic()
    s.log = "ERROR: Could not find any ADB device\n"
    a.on_session_end(Proc(False), None, s)          # the second quick failure is shown
    assert ("aq1serial", "com.x") not in a.sessions
    assert a.messages[-1][0] == "error" and "not connected" in a.messages[-1][1]
    # closed by the person: no message
    a.m_LaunchApp("aq1serial", "com.y")
    s = a.sessions[("aq1serial", "com.y")]
    s.closing = True
    n = len(a.messages)
    a.on_session_end(Proc(False), None, s)
    assert len(a.messages) == n


def test_own_window_falls_back_to_scrcpy(tmp_path, monkeypatch):
    # where the graphics chip cannot show the picture (exit 75 before the
    # first frame), the same window opens again in scrcpy, and stays so
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    a.own_window = {"h264": True}
    spawned = []
    a.spawn = lambda s: spawned.append(a.own_window_for(s.codec or "h264"))

    class Proc:
        def __init__(self, status):
            self.status = status

        def wait_finish(self, res):
            return True

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return self.status

    a.m_LaunchApp("aq1serial", "com.x")
    s = a.sessions[("aq1serial", "com.x")]
    s.codec, s.own = "h264", True
    s.started = time.monotonic()
    a.on_session_end(Proc(sessions.OWN_WINDOW_NO_PICTURE), None, s)
    assert spawned == [True, False] and a.own_window["h264"] is False
    assert ("aq1serial", "com.x") in a.sessions and s.encoder_options and not s.restarted
    # scrcpy's own failures keep their retries (no own window now)
    s.own = False
    s.started = time.monotonic()
    a.on_session_end(Proc(1), None, s)
    assert len(spawned) == 3 and not s.encoder_options


def test_keys_button_reaches_the_own_window(tmp_path, monkeypatch):
    # the title bar's keyboard button: SIGUSR1 to KiteOS Phone's own window
    # (its keys menu); scrcpy's windows have no mapped keys, so a message
    import signal as sig
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    a.spawn = lambda s: None
    a.m_LaunchApp("aq1serial", "com.x")
    s = a.sessions[("aq1serial", "com.x")]

    class Proc:
        def __init__(self):
            self.sent = []

        def send_signal(self, n):
            self.sent.append(n)

    s.proc, s.own = Proc(), True
    a.m_KeysMenu("aq1serial", "com.x")
    assert s.proc.sent == [sig.SIGUSR1]
    s.own = False
    a.m_KeysMenu("aq1serial", "com.x")
    assert s.proc.sent == [sig.SIGUSR1] and "own window" in a.messages[-1][1]


def test_screen_timeout_held_while_windows_are_open(tmp_path, monkeypatch):
    # each app display sleeps at the phone's screen timeout (30 s on a
    # HOT 60 Pro+) and its window goes black for good: the timeout is held at
    # its longest while windows are open, the phone's own value kept on disk
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    put = []
    own = {"value": "30000"}

    def run(*args, serial=None, timeout=20, binary=False):
        if args[1:4] == ("settings", "get", "system"):
            return 0, own["value"] + "\n", ""
        if args[1:4] == ("settings", "put", "system"):
            put.append(args[5])
            own["value"] = args[5]
            return 0, "", ""
        return FakeAdb.run(fake, *args, serial=serial, timeout=timeout, binary=binary)

    fake.run = run
    a.run_hold_timeout("aq1serial", "AQ1")
    path = sessions.held_timeout_file("aq1serial")
    assert open(path).read().strip() == "30000" and put == [str(sessions.HELD_SCREEN_TIMEOUT)]
    a.run_hold_timeout("aq1serial", "AQ1")          # again (a crash left the file): the true value stays
    assert open(path).read().strip() == "30000"
    monkeypatch.setattr(ag.GLib, "idle_add", lambda f, *x: f(*x))
    a.run_release_timeout("aq1serial", "AQ1")
    assert put[-1] == "30000" and not os.path.exists(path)
    assert sessions.parse_timeout("600000\n") == 600000 and sessions.parse_timeout("null") is None


def test_pairing(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    import threading
    cancel = threading.Event()
    name, pw = "kiteos-abc", "secret12"
    a.pairing = {"name": name, "payload": "x", "status": "waiting", "cancel": cancel}
    fake.mdns_list = [(name, "_adb-tls-pairing._tcp", "192.168.1.5:37000"),
                      ("adb-AQ1-xyz", "_adb-tls-connect._tcp", "192.168.1.5:41000")]
    fake.pair_answer = "adb-AQ1-xyz"
    a.pair_worker(name, pw, cancel)
    assert ("pair", "192.168.1.5:37000", pw) in fake.calls
    assert fake.connected == ["192.168.1.5:41000"]
    assert a.pairing["status"] == "connecting" and a.pairing["guid"] == "adb-AQ1-xyz"
    fake.props["adb-AQ1-xyz._adb-tls-connect._tcp"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("adb-AQ1-xyz._adb-tls-connect._tcp")])
    assert a.pairing["status"] == "done" and a.messages[-1] == ("paired", "SH-M30")
    assert a.reg.phones["aq1serial"]["guid"] == "adb-AQ1-xyz"
    # another phone may be paired now (several phones, one in use)
    a.ensure_tracking = lambda: None
    a.pair_worker = lambda *args: None
    assert a.m_StartPairing()
    a.m_CancelPairing()


def test_pairing_refused_and_typed_codes(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    import threading
    cancel = threading.Event()
    a.pairing = {"name": "kiteos-q", "payload": "x", "status": "waiting", "cancel": cancel}
    fake.mdns_list = [("kiteos-q", "_adb-tls-pairing._tcp", "10.0.0.2:1")]
    fake.pair_answer = None
    a.pair_worker("kiteos-q", "pw", cancel)
    assert a.pairing["status"] == "failed" and "refused" in a.pairing["error"]
    for addr, code, name in (("10.0.0.2", "123456", "BadAddress"), ("10.0.0.2:5", "12345", "BadCode"),
                             ("10.0.0.2:5", "12a456", "BadCode")):
        try:
            a.m_PairWithCode(addr, code)
            assert False
        except ag.Failure as e:
            assert e.name == name


def test_pairing_cancelled_stops_looking(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    import threading
    cancel = threading.Event()
    cancel.set()
    a.pairing = None
    a.pair_worker("kiteos-z", "pw", cancel)
    assert not any(c[0] == "pair" for c in fake.calls if c)


def test_forget_and_idle(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["192.168.1.5:4000"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("192.168.1.5:4000")])
    a.m_Forget("aq1serial")
    assert a.reg.phones == {} and ("disconnect", "192.168.1.5:4000") in fake.calls
    assert "Revoke" in a.messages[-1][1]
    # idle: nothing open and no call for longer than the limit -> it ends, adb too
    a.tracker = None
    a.last_call = time.monotonic() - ag.IDLE - 1
    assert a.check_idle() is False
    assert a.loop.quitted and ("kill-server",) in fake.calls


def test_idle_waits_for_windows_and_saving_is_quicker(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    a.sessions[("p", "com.x")] = ag.Session("p", "com.x", "X", "s")
    a.last_call = time.monotonic() - 10 * ag.IDLE
    assert a.check_idle() is True and not a.loop.quitted
    a.sessions.clear()
    (tmp_path / "power").write_text("saving\n")
    a.last_call = time.monotonic() - ag.IDLE_SAVING - 1
    assert a.check_idle() is False


def test_remote_adb_server_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("ADB_SERVER_SOCKET", "tcp:192.168.195.1:5037")
    a, fake = make(tmp_path, monkeypatch)
    a.tracker = None
    a.stop()
    assert ("kill-server",) not in fake.calls


def connect_with_apps(a, fake):
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    a.reg.save_apps("aq1serial", [{"package": "com.a", "label": "A"}, {"package": "com.b", "label": "B"}],
                    "companion")


def launchers():
    folder = registry.apps_dir()
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def test_start_lists_phone_apps_only_while_connected(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    connect_with_apps(a, fake)
    a.shown["aq1serial"] = False
    a.update_launchers()
    assert launchers() == ["phone.aq1serial.com.a.desktop", "phone.aq1serial.com.b.desktop", "phone.aq1serial.screen.desktop"]
    a.on_devices([])                       # gone: the apps leave Start at once
    assert launchers() == [] and a.shown["aq1serial"] is False
    a.on_devices([dev("AQ1", "offline")])  # offline is not connected
    assert launchers() == []
    a.on_devices([dev("AQ1")])             # back: the apps return to Start
    assert len(launchers()) == 3                    # with "Phone screen"
    a.stop()                               # nobody watches the phone: they go
    assert launchers() == []


def test_agent_stays_while_a_phone_is_paired(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    connect_with_apps(a, fake)
    a.on_devices([])
    a.last_call = time.monotonic() - 10 * ag.IDLE
    assert a.busy() and a.check_idle() is True and not a.loop.quitted


def test_phone_kept_awake_while_windows_open(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    connect_with_apps(a, fake)
    a.spawn = lambda s: None
    timers, removed = {}, []

    def add(secs, func, data):
        timers[len(timers) + 1] = (secs, func, data)
        return len(timers)

    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", add)
    monkeypatch.setattr(ag.GLib, "source_remove", removed.append)

    def awake(what):
        args = tuple(ag.companion.awake_args(what, ag.AWAKE_FOR))
        return [c for c in fake.calls if c == ("AQ1", "shell") + args]

    a.m_LaunchApp("aq1serial", "com.a")
    assert ("AQ1", "shell", "input", "keyevent", "KEYCODE_WAKEUP") in fake.calls   # woken
    t = a.keepers["aq1serial"]
    secs, tick, data = timers[t]
    renewers = lambda: [k for k, v in timers.items() if v[1] == a.renew_awake]
    assert len(awake("start")) == 1 and secs == ag.AWAKE_RENEW < ag.AWAKE_FOR
    a.m_LaunchApp("aq1serial", "com.b")               # one screen per phone, not per window
    assert len(awake("start")) == 1 and renewers() == [t]
    # renewing while windows are open; a broadcast, never opens it again
    assert tick(data) is True and len(awake("renew")) == 1
    live = a.live.pop("aq1serial")                     # phone away for now: no call, keep renewing
    assert tick(data) is True and len(awake("renew")) == 1
    a.live["aq1serial"] = live

    class Proc:
        def wait_finish(self, res):
            return True

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0

    a.on_session_end(Proc(), None, a.sessions[("aq1serial", "com.a")])
    assert not awake("stop") and t not in removed      # com.b still open
    a.on_session_end(Proc(), None, a.sessions[("aq1serial", "com.b")])
    assert len(awake("stop")) == 1 and t in removed and a.keepers == {}
    assert tick(data) is False                         # a late tick ends itself
    # stop() closes it too
    a.m_LaunchApp("aq1serial", "com.a")
    t2 = a.keepers["aq1serial"]
    a.stop()
    assert len(awake("stop")) == 2 and t2 in removed and a.keepers == {}


def test_locked_since_restart_is_said(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    connect_with_apps(a, fake)
    a.spawn = lambda s: None
    state = {"v": "RUNNING_LOCKED\n"}
    real_run = fake.run

    def run(*args, **kw):
        if args == ("shell", ag.sessions.USER_STATE_COMMAND):
            return 0, state["v"], ""
        return real_run(*args, **kw)

    fake.run = run
    a.m_LaunchApp("aq1serial", "com.a")
    assert any("Unlock" in text for kind, text in a.messages)
    a.messages.clear()
    state["v"] = "RUNNING_UNLOCKED\n"
    a.m_LaunchApp("aq1serial", "com.b")
    assert not any("Unlock" in text for kind, text in a.messages)


def test_companion_installed_for_keep_awake(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    apk = tmp_path / "companion.apk"
    apk.write_bytes(b"apk")
    monkeypatch.setattr(ag.companion, "APK", str(apk))
    installed = []
    fake.install = lambda serial, path: installed.append((serial, path)) or True
    versions = {"v": 1}
    real_run = fake.run

    def run(*args, **kw):
        if args[:3] == ("shell", "pm", "list"):
            fake.calls.append((kw.get("serial"),) + args)
            return 0, "package:%s versionCode:%d\n" % (ag.companion.PACKAGE, versions["v"]), ""
        return real_run(*args, **kw)

    fake.run = run
    assert a.ensure_companion("AQ1") and installed == [("AQ1", str(apk))]   # old one replaced
    versions["v"] = ag.companion.MIN_VERSION
    assert a.ensure_companion("AQ1") and len(installed) == 1                # new enough
    grants = [c for c in fake.calls if c[1:4] == ("shell", "pm", "grant")]
    assert len(grants) == 2 and grants[0][-1] == "android.permission.WRITE_SECURE_SETTINGS"   # auto-connect
    versions["v"] = 0
    apk.unlink()
    assert not a.ensure_companion("AQ1")                                      # none and no APK
    assert len([c for c in fake.calls if c[1:4] == ("shell", "pm", "grant")]) == 2           # no grant then


def test_settings_and_disconnect(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["192.168.1.5:4000"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("192.168.1.5:4000")])
    assert a.state()["settings"] == {"screen_off": False, "sound": True, "prefer_cable": True, "link": True,
                                     "notifications": True, "clipboard": True, "vibrate": True, "active": "",
                                     "quality": 0, "max_fps": 0}
    assert a.state()["phones"][0]["address"] == "192.168.1.5:4000"
    a.m_SetSetting("screen_off", "true")
    a.m_SetSetting("sound", "false")
    assert sessions.load_settings() == {"screen_off": True, "sound": False, "prefer_cable": True, "link": True,
                                        "notifications": True, "clipboard": True, "vibrate": True,
                                        "active": "", "quality": 0, "max_fps": 0}
    for name, value in (("evil", "true"), ("sound", "yes")):
        try:
            a.m_SetSetting(name, value)
            assert False
        except ag.Failure as e:
            assert e.name == "BadSetting"
    a.spawn = lambda s: None
    a.m_LaunchApp("aq1serial", "com.x")
    assert not a.sessions[("aq1serial", "com.x")].audio and "aq1serial" not in a.sound   # sound off: none
    a.m_Disconnect("aq1serial")
    assert ("disconnect", "192.168.1.5:4000") in fake.calls


def test_connected_phone_kept_awake_with_auto_connect(tmp_path, monkeypatch):
    # The companion's KiteOS tile on: the phone is kept awake the whole time it
    # is connected (it neither sleeps nor locks by itself), not only while a
    # window is open; read once per connection; let go when it goes away.
    a, fake = make(tmp_path, monkeypatch)
    timers, removed = {}, []

    def add(secs, func, *data):
        timers[len(timers) + 1] = (secs, func, data)
        return len(timers)

    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", add)
    monkeypatch.setattr(ag.GLib, "source_remove", removed.append)
    state = {"data": b'{"auto_connect":true}'}
    reads = []

    def shell(serial, *args, **kw):
        if args[-1] == ag.companion.STATE_URI:
            reads.append(serial)
            return 0, state["data"], ""
        return 1, b"", "no provider"

    fake.shell = shell
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "Iwan's AQUOS")
    starts = lambda: [c for c in fake.calls if c[1:4] == ("shell", "am", "start")]     # noqa: E731
    stops = lambda: [c for c in fake.calls if c[-1:] and "STOP" in " ".join(c[1:])]   # noqa: E731
    a.on_devices([dev("AQ1")])
    pid = "aq1serial"
    assert pid in a.awake_connected and pid in a.keepers and len(starts()) == 1
    a.on_devices([dev("AQ1")])                      # the same connection: not read again
    assert reads == ["AQ1"] and len(starts()) == 1
    a.release_awake(pid)                            # no window open: it stays up
    assert pid in a.keepers and not stops()
    t = a.keepers[pid]
    a.on_devices([])                                # the phone went away: let go
    assert pid not in a.awake_connected and pid not in a.keepers and t in removed
    state["data"] = b'{"auto_connect":false}'       # tile off: only windows keep it awake
    a.on_devices([dev("AQ1")])
    assert reads == ["AQ1", "AQ1"] and pid not in a.keepers and len(starts()) == 1


def test_parse_auto_connect_state():
    assert ag.companion.parse_state(b'{"auto_connect":true}') is True
    for data in (b'{"auto_connect":false}', b"", b"no", b'{"auto_connect":"true"}', b"[1]"):
        assert ag.companion.parse_state(data) is False


def test_away_wifi_phone_is_looked_for_and_connected(tmp_path, monkeypatch):
    # Wireless debugging switched on again gets a new port; adb does not
    # always connect by itself: the agent looks (only while the phone is away)
    # and connects by the announced name.
    a, fake = make(tmp_path, monkeypatch)
    timers, removed = {}, []

    def add(secs, func, *data):
        timers[len(timers) + 1] = (secs, func)
        return len(timers)

    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", add)
    monkeypatch.setattr(ag.GLib, "source_remove", removed.append)
    name = "adb-AQ1SERIAL-x._adb-tls-connect._tcp"
    fake.props[name] = ("AQ1SERIAL", "SH-M30", "17", "Iwan's AQUOS")
    a.on_devices([dev(name)])
    assert a.away_id == 0                            # connected: nobody looks
    a.on_devices([])                                 # gone (Wi-Fi off)
    assert a.away_id and timers[a.away_id][0] == ag.AWAY_FIRST       # the first look comes soon
    fake.mdns_list = [("adb-AQ1SERIAL-x", "_adb-tls-connect._tcp", "192.168.0.5:46025")]
    timers[a.away_id][1]()                           # the look: announced again
    assert fake.connected == [name]
    a.on_devices([dev(name)])                        # back: the looking stops
    assert a.away_id == 0 and removed


def test_companion_lock_is_told_connected_instead_of_keep_awake(tmp_path, monkeypatch):
    # Companion 9+ with its accessibility service running: the computer only
    # says "connected" (renewed); the companion's own lock keeps the phone
    # awake, so the old keep-awake screen is never opened.
    a, fake = make(tmp_path, monkeypatch)
    timers, removed = {}, []

    def add(secs, func, *data):
        timers[len(timers) + 1] = (secs, func, data)
        return len(timers)

    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", add)
    monkeypatch.setattr(ag.GLib, "source_remove", removed.append)
    fake.shell = lambda serial, *args, **kw: (0, b'{"auto_connect":true,"lock":true}', "") \
        if args[-1] == ag.companion.STATE_URI else (1, b"", "")
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "Iwan's AQUOS")
    said = lambda what: [c for c in fake.calls if c[1:5] == ("shell", "am", "broadcast", "-a")  # noqa: E731
                         and c[5].endswith(what)]
    a.on_devices([dev("AQ1")])
    pid = "aq1serial"
    assert pid in a.linked and len(said(".CONNECTED")) == 1
    secs, renew, data = timers[a.linked[pid]]
    assert secs == ag.LINK_RENEW < ag.LINK_FOR
    assert renew(*data) is True and len(said(".CONNECTED")) == 2
    a.keep_awake(pid)                                # a window opens: no keep-awake screen
    assert pid not in a.keepers and not [c for c in fake.calls if c[1:4] == ("shell", "am", "start")]
    a.m_Disconnect(pid)                              # the owner disconnects: the lock is told
    assert pid not in a.linked and len(said(".DISCONNECTED")) == 1


def test_first_pairing_opens_the_companion_setup(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    assert "aq1serial" in a.just_paired
    monkeypatch.setattr(a, "ensure_companion", lambda serial: True)
    order = []
    real_run = fake.run
    fake.run = lambda *args, **kw: (order.append(args[1:3]), real_run(*args, **kw))[1]

    def shell(serial, *args, **kw):
        order.append(("read", args[-1]))
        return 1, b"", ""
    fake.shell = shell
    monkeypatch.setattr(a, "apps_done", lambda *x: None)
    ag.Agent.apps_worker(a, "aq1serial", "AQ1")
    assert ("AQ1", "shell") + tuple(ag.companion.setup_args()) in fake.calls
    assert order[0] == ("am", "start")              # before the catalogue and its icons
    ag.Agent.apps_worker(a, "aq1serial", "AQ1")      # only the first time
    assert len([c for c in fake.calls if c[1:] == ("shell",) + tuple(ag.companion.setup_args())]) == 1


def test_companion_state_asked_again_until_its_lock_runs(tmp_path, monkeypatch):
    # Right after pairing the companion's setup is not done yet: the agent
    # asks again a minute later (only while connected and not linked).
    a, fake = make(tmp_path, monkeypatch)
    timers = {}

    def add(secs, func, *data):
        timers[len(timers) + 1] = (secs, func, data)
        return len(timers)

    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", add)
    monkeypatch.setattr(ag.GLib, "source_remove", lambda s: None)
    state = {"data": b'{"auto_connect":false,"lock":false}'}
    fake.shell = lambda serial, *args, **kw: (0, state["data"], "") \
        if args[-1] == ag.companion.STATE_URI else (1, b"", "")
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    pid = "aq1serial"
    assert pid not in a.linked and pid in a.rechecks
    again = [t for t in timers.values() if t[0] == ag.LINK_RENEW and t[1].__name__ == "again"]
    assert len(again) == 1
    state["data"] = b'{"auto_connect":true,"lock":true}'          # setup finished on the phone
    again[0][1]()
    assert pid in a.linked and pid not in a.rechecks


def fake_compositor(monkeypatch):
    """kiteshell.wf with one screen (the Fujitsu's): its views, its calls and its watches."""
    import types
    wf = types.SimpleNamespace(open=[], calls=[], watches=[])

    def call(method, data=None):
        wf.calls.append((method, data))
        if method == "window-rules/list-outputs":
            return [{"id": 1, "workarea": {"x": 0, "y": 0, "width": 1536, "height": 824}}]

    class Watch:
        def __init__(self, callback, events=None):
            self.callback, self.events, self.closed = callback, events, False
            wf.watches.append(self)

        def close(self):
            self.closed = True
    wf.views, wf.call, wf.Watch = lambda: wf.open, call, Watch
    monkeypatch.setitem(sys.modules, "kiteshell", types.ModuleType("kiteshell"))
    monkeypatch.setitem(sys.modules, "kiteshell.wf", wf)
    sys.modules["kiteshell"].wf = wf
    return wf


class SplashProc:
    def __init__(self):
        self.signals = []

    def send_signal(self, n):
        self.signals.append(n)

    def get_identifier(self):
        return "4242"


def phone_view(view_id, pid, app_id, w, h):
    return {"app-id": app_id, "pid": pid, "id": view_id, "output-id": 1,
            "geometry": {"x": 10, "y": 20, "width": w, "height": h}}


CARD = ("window-rules/configure-view", {"id": 2, "geometry": {"x": 1136, "y": 9, "width": 392, "height": 807}})


def test_app_window_opens_as_a_card_on_the_right(tmp_path, monkeypatch):
    # owner, 2026-12-16
    a, fake = make(tmp_path, monkeypatch)
    later = []
    monkeypatch.setattr(ag.GLib, "timeout_add", lambda ms, f, *d: later.append((ms, f, d)) or 1)
    wf = fake_compositor(monkeypatch)
    s = ag.Session("aq1serial", "com.a", "A", "AQ1")
    s.splash, s.splash_until = SplashProc(), ag.time.monotonic() + ag.SPLASH_MAX
    splash, want = s.splash, ag.sessions.app_id("aq1serial", "com.a")
    a.await_window(s)
    watch = wf.watches[0]
    assert watch.events == ["view-mapped"] and s.awaited is watch
    # not the launch window, nor another app's
    watch.callback({"event": "view-mapped", "view": phone_view(1, 4242, want, 162, 162)})
    watch.callback({"event": "view-mapped", "view": phone_view(3, 77, "org.kiteos.Files", 900, 600)})
    assert not wf.calls and not watch.closed and s.splash is splash
    watch.callback({"event": "view-mapped", "view": phone_view(2, 5000, want, 392, 807)})
    assert CARD in wf.calls and wf.calls[-1] == ("window-rules/focus-view", {"id": 2})
    assert watch.closed and s.awaited is None and s.splash is None      # nothing listens once it is there
    ms, end, _ = later[-1]
    assert ms == ag.SPLASH_AFTER_MS and not splash.signals
    end()
    assert splash.signals == [ag.signal.SIGTERM]
    # the phone's own screen is not an app's window
    a.await_window(ag.Session("aq1serial", ag.sessions.SCREEN, "Phone", "AQ1"))
    assert len(wf.watches) == 1


def test_launch_window_ends_when_the_app_window_opens(tmp_path, monkeypatch):
    # looked for too, should the event not come
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.GLib, "timeout_add", lambda ms, f, *d: 1)
    wf = fake_compositor(monkeypatch)
    s = ag.Session("aq1serial", "com.a", "A", "AQ1")
    s.splash, s.splash_until = SplashProc(), ag.time.monotonic() + ag.SPLASH_MAX
    want = ag.sessions.app_id("aq1serial", "com.a")
    wf.open.append(phone_view(1, 4242, want, 162, 162))
    assert a.look_for_window(s) is True and s.splash is not None and not wf.calls
    wf.open.append(phone_view(2, 5000, want, 392, 807))
    assert a.look_for_window(s) is False and s.splash is None and CARD in wf.calls
    s.splash, s.splash_until = SplashProc(), ag.time.monotonic() - 1   # too long: ended anyway
    assert a.look_for_window(s) is False and s.splash is None


def test_side_card_places():
    from kitephone import sidecard
    room = {"x": 0, "y": 40, "width": 1366, "height": 680}             # under a status bar
    # at the bottom right (owner, 2026-12-16: "align to bottom, especially on landscape")
    assert sidecard.spot(394, 600, room) == (1366 - 8 - 394, 720 - 8 - 600)
    assert sidecard.spot(802, 433, room) == (1366 - 8 - 802, 720 - 8 - 433)
    # the launch icon: in the middle of the card that comes
    x, y = sidecard.spot(162, 162, room, (392, 567))
    assert (x + 81, y + 81) == (1366 - 8 - 197, 720 - 8 - 300)
    x, y = sidecard.spot(162, 162, room, (392, 900))                   # a tall phone: as high as fits
    assert y + 81 == 40 + 336
    assert sidecard.spot(1500, 900, room) == (0, 40)                   # too large: its title bar shows


def test_away_phone_reached_at_its_last_address(tmp_path, monkeypatch):
    # The laptop's restarted adb server did not hear the phone's announcement
    # again (Infinix, 2026-12-08): its last address is tried too.
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda *x: 1)
    monkeypatch.setattr(ag.GLib, "source_remove", lambda s: None)
    name = "adb-AQ1SERIAL-x._adb-tls-connect._tcp"
    fake.props[name] = ("AQ1SERIAL", "SH-M30", "17", "")
    fake.mdns_list = [("adb-AQ1SERIAL-x", "_adb-tls-connect._tcp", "192.168.0.5:43727")]
    a.on_devices([dev(name)])
    assert a.reg.phones["aq1serial"]["address"] == "192.168.0.5:43727"     # remembered
    a.on_devices([])
    fake.mdns_list = []                                 # not heard any more
    a.away_worker()
    assert fake.connected == ["192.168.0.5:43727"]


def test_reconnect_says_so_when_the_phone_cannot_be_reached(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda *x: 1)
    monkeypatch.setattr(ag.GLib, "source_remove", lambda s: None)
    monkeypatch.setattr(ag.time, "sleep", lambda s: None)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "Iwan's AQUOS")
    a.on_devices([dev("AQ1")])
    a.on_devices([])
    a.m_Reconnect("aq1serial")
    assert a.messages and "could not be reached" in a.messages[-1][1]


def test_h265_falls_back_to_h264_once(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    a.reg.set_codec("aq1serial", "h265")
    spawned = []
    a.spawn_real = a.spawn
    monkeypatch.setattr(a, "spawn", lambda s: (spawned.append(s.codec),
                                               setattr(s, "codec", s.codec or a.reg.phones["aq1serial"]["codec"])))
    s = ag.Session("aq1serial", "com.a", "A", "AQ1")
    s.codec = "h265"
    a.sessions[("aq1serial", "com.a")] = s
    s.started = ag.time.monotonic()

    class Proc:
        def wait_finish(self, res):
            pass

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 1
    a.on_session_end(Proc(), None, s)                  # failed at once with H.265
    assert spawned == ["h265"] and not s.encoder_options   # first: the same, without the encoder settings
    s.started = ag.time.monotonic()
    a.on_session_end(Proc(), None, s)                  # failed at once again
    assert spawned == ["h265", "h264"] and a.reg.phones["aq1serial"]["codec"] == "h264"


def test_cable_preference_and_switch_to_wifi(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda *x: 1)
    monkeypatch.setattr(ag.GLib, "source_remove", lambda s: None)
    monkeypatch.setattr(ag.time, "sleep", lambda s: None)
    usb, wifi = "INF123", "192.168.0.181:5555"
    for s in (usb, wifi):
        fake.props[s] = ("INFSERIAL9", "X6886", "16", "Iwan's HOT")
    a.on_devices([dev(usb), dev(wifi)])
    pid = "infserial9"
    assert a.live[pid]["serial"] == usb                       # the cable first
    a.m_SetSetting("prefer_cable", "false")
    assert a.live[pid]["serial"] == wifi                      # stays on Wi-Fi with the cable in
    a.m_SetSetting("prefer_cable", "true")
    a.on_devices([dev(usb)])
    real = fake.run

    def run(*args, **kw):
        if args[:2] == ("shell", "ip -f inet addr show wlan0"):
            return 0, "    inet 192.168.0.181/24 brd 192.168.0.255 scope global wlan0\\n", ""
        return real(*args, **kw)
    fake.run = run
    a.m_SwitchToWifi(pid)
    assert (usb, "tcpip", "5555") in fake.calls and fake.connected == [wifi]
    assert a.reg.phones[pid]["address"] == wifi and a.settings["prefer_cable"] is False
    try:
        a.on_devices([dev(wifi)])
        a.m_SwitchToWifi(pid)                                  # already on Wi-Fi
        assert False
    except ag.Failure:
        pass


def test_usb_debugging_switched_on_over_wifi(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda *x: 1)
    monkeypatch.setattr(ag.GLib, "source_remove", lambda s: None)
    real = fake.run
    usb = {"on": "0"}

    def run(*args, **kw):
        if args[:2] == ("shell", "settings get global adb_enabled"):
            return 0, usb["on"] + "\n", ""
        if args[:2] == ("shell", "settings put global adb_enabled 1"):
            usb["on"] = "1"
        return real(*args, **kw)
    fake.run = run
    wifi = "192.168.0.181:43727"
    fake.props[wifi] = ("INFSERIAL9", "X6886", "16", "")
    a.on_devices([dev(wifi)])
    assert usb["on"] == "1"


def test_fit_switch_reopens_the_app_the_other_way(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    started = []
    monkeypatch.setattr(a, "start_session", lambda pid, pkg, serial, **kw: started.append((pid, pkg, serial)))
    s = ag.Session("aq1serial", "com.a", "A", "AQ1")
    s.started = ag.time.monotonic()

    class Proc:
        signals = []

        def send_signal(self, n):
            self.signals.append(n)

        def wait_finish(self, res):
            pass

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0
    s.proc = Proc()
    a.sessions[("aq1serial", "com.a")] = s
    assert a.m_ToggleFit("aq1serial", "com.a") == "phone"          # follows the window by default
    assert sessions.kept_phone_size() == {"com.a"} and Proc.signals == [ag.signal.SIGTERM]
    a.on_session_end(s.proc, None, s)
    assert started == [("aq1serial", "com.a", "AQ1")] and not a.messages   # reopened, quietly
    assert a.m_ToggleFit("aq1serial", "com.a") == "window" and sessions.kept_phone_size() == set()


def test_quality_button_reaches_the_own_window(tmp_path, monkeypatch):
    # the title bar's quality button: SIGUSR2 to KiteOS Phone's own window
    # (its menu of steps); scrcpy's windows cannot draw fewer pixels
    import signal as sig
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    a.spawn = lambda s: None
    a.m_LaunchApp("aq1serial", "com.x")
    s = a.sessions[("aq1serial", "com.x")]

    class Proc:
        def __init__(self):
            self.sent = []

        def send_signal(self, n):
            self.sent.append(n)

    s.proc, s.own = Proc(), True
    a.m_QualityMenu("aq1serial", "com.x")
    assert s.proc.sent == [sig.SIGUSR2]
    s.own = False
    a.m_QualityMenu("aq1serial", "com.x")
    assert s.proc.sent == [sig.SIGUSR2] and "own window" in a.messages[-1][1]


def test_quality_chosen_reopens_this_window_only(tmp_path, monkeypatch):
    # the window answers "QUALITY: N": it reopens at N, quietly; the next
    # time the app is opened it is back at the default (owner, 2026-12-12)
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    started = []
    monkeypatch.setattr(a, "start_session",
                        lambda pid, pkg, serial, quality=None: started.append((pkg, quality)))
    s = ag.Session("aq1serial", "com.a", "A", "AQ1")
    assert s.quality is None                        # the default, decided when it opens
    s.started = ag.time.monotonic()
    s.own, s.quality = True, 80

    class Proc:
        signals = []

        def send_signal(self, n):
            self.signals.append(n)

        def wait_finish(self, res):
            pass

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0
    s.proc = Proc()
    a.sessions[("aq1serial", "com.a")] = s
    a.session_line(s, "QUALITY: 80")                # the same: nothing happens
    assert Proc.signals == []
    a.session_line(s, "QUALITY: 60")
    assert Proc.signals == [ag.signal.SIGTERM] and s.quality == 60 and s.reopen
    assert "QUALITY" not in s.log
    a.on_session_end(s.proc, None, s)
    assert started == [("com.a", 60)] and not a.messages
    # the fit switch's reopen keeps the window's quality too
    s2 = ag.Session("aq1serial", "com.b", "B", "AQ1")
    s2.started, s2.own, s2.quality, s2.proc = ag.time.monotonic(), True, 70, Proc()
    a.sessions[("aq1serial", "com.b")] = s2
    a.m_ToggleFit("aq1serial", "com.b")
    a.on_session_end(s2.proc, None, s2)
    assert started[-1] == ("com.b", 70)


def bundle(icons):
    out = b""
    for name, png in icons.items():
        out += len(name).to_bytes(4, "big") + name.encode() + len(png).to_bytes(4, "big") + png
    return out


def test_icons_read_many_at_once(tmp_path, monkeypatch):
    # One read for up to ICONS_AT_ONCE icons (a round trip each took minutes
    # over Wi-Fi); an older companion that has no bundle: one icon a read.
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    monkeypatch.setattr(a, "ensure_companion", lambda serial: True)
    png = ag.companion.PNG_MAGIC + b"icon"
    pkgs = ["com.app%d" % i for i in range(45)]
    catalog = json.dumps({"apps": [{"package": p, "label": p, "icon_hash": "h"} for p in pkgs]}).encode()
    reads = []
    old = {"on": False}

    def shell(serial, *args, **kw):
        uri = args[-1]
        reads.append(uri)
        if uri == ag.companion.CATALOG_URI:
            return 0, catalog, ""
        if "/icons/" in uri and not old["on"]:
            return 0, bundle({p: png for p in uri.rsplit("/", 1)[1].split("+")}), ""
        if "/icon/" in uri:
            return 0, png, ""
        return 0, b"Error: no such file", ""

    fake.shell = shell
    apps, icons = a.catalog_from_companion("aq1serial", "AQ1")
    assert len(icons) == 45 and len(reads) == 3                 # the catalogue, 40, then 5
    reads.clear()
    old["on"] = True
    apps, icons = a.catalog_from_companion("aq1serial", "AQ1")
    assert len(icons) == 45 and len(reads) == 1 + 1 + 45        # one bundle tried, then one by one


def test_parse_icon_bundle():
    png = ag.companion.PNG_MAGIC + b"x"
    assert ag.companion.parse_icon_bundle(bundle({"com.a": png, "com.b": png})) == {"com.a": png, "com.b": png}
    assert ag.companion.parse_icon_bundle(b"Error: java.io.FileNotFoundException") == {}
    cut = bundle({"com.a": png, "com.b": png})[:-3]
    assert ag.companion.parse_icon_bundle(cut) == {"com.a": png}       # a cut-off read keeps what came whole
    assert ag.companion.parse_icon_bundle(bundle({"com.a": b"GIF89a"})) == {}


def test_usb_debugging_left_to_a_companion_that_switches_it(tmp_path, monkeypatch):
    # Companion 1.0.24+: USB debugging on only with a computer's cable in
    # (owner, 2026-12-08), so the computer no longer switches it on over Wi-Fi.
    for state, expect in ((b'{"auto_connect":true,"lock":true,"usb_on_demand":true}', False),
                          (b'{"auto_connect":true,"lock":true}', True)):
        a, fake = make(tmp_path, monkeypatch)
        monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda *x: 1)
        monkeypatch.setattr(ag, "idle", lambda f, *args: None)
        monkeypatch.setattr(a, "measure_link", lambda pid: None)
        monkeypatch.setattr(a, "status_worker", lambda pid, serial, wifi=False: None)
        monkeypatch.setattr(a, "run_scrcpy_encoders", lambda serial: "")
        fake.shell = lambda serial, *args, **kw: (0, state, "")
        fake.run_real = fake.run

        def run(*args, serial=None, timeout=20, binary=False):
            if args[:2] == ("shell", "settings get global adb_enabled"):
                fake.calls.append((serial,) + args)
                return 0, "0\n", ""
            return fake.run_real(*args, serial=serial, timeout=timeout, binary=binary)
        fake.run = run
        a.reg.phones["p1"] = {"name": "P", "screen": [1080, 2400, 420], "codec": "h264"}
        a.auto_connect_worker("p1", "192.168.0.5:5555")
        put = [c for c in fake.calls if "settings put global adb_enabled 1" in " ".join(c[1:])]
        assert bool(put) is expect


def test_closed_window_closes_the_app_on_the_phone(tmp_path, monkeypatch):
    # owner, 2026-12-08: closing an app's window here takes it off the phone
    # too (scrcpy ends it, but Android kept it in the recent apps)
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    monkeypatch.setattr(ag.threading, "Thread", lambda target, args=(), kwargs=None, daemon=None:
                        type("T", (), {"start": lambda self: target(*args, **(kwargs or {}))})())
    s = ag.Session("aq1serial", "com.x.y", "X", "AQ1")
    s.started = ag.time.monotonic() - 60

    class Proc:
        def wait_finish(self, res):
            pass

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0
    a.sessions[("aq1serial", "com.x.y")] = s
    a.on_session_end(Proc(), None, s)
    sent = [c for c in fake.calls if len(c) > 2 and "am stack remove" in str(c[2])]
    assert len(sent) == 1 and "com\\.x\\.y" in sent[0][2] and sent[0][0] == "AQ1"
    fake.calls.clear()
    s2 = ag.Session("aq1serial", "com.x.y", "X", "AQ1")
    s2.started, s2.reopen = ag.time.monotonic() - 60, True     # the fit switch: it opens again at once
    a.sessions[("aq1serial", "com.x.y")] = s2
    monkeypatch.setattr(a, "start_session", lambda *x, **kw: None)
    a.on_session_end(Proc(), None, s2)
    assert not [c for c in fake.calls if len(c) > 2 and "am stack remove" in str(c[2])]


def test_sound_for_the_whole_connection(tmp_path, monkeypatch):
    # owner, 2026-12-08: the phone's sound is a stream of its own while the
    # phone is connected, as a speaker, not tied to any window
    a, fake = make(tmp_path, monkeypatch)
    later = []
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda secs, f, *d: later.append((secs, f)) or 7)
    monkeypatch.setattr(ag.GLib, "source_remove", lambda src: None)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    assert len(a.sound_spawned) == 1 and "aq1serial" in a.sound          # on connecting, no window yet
    a.spawn = lambda s: None
    a.m_LaunchApp("aq1serial", "com.a")
    assert len(a.sound_spawned) == 1                                      # the windows add none

    class Ended:
        def wait_finish(self, res):
            pass

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0
    s = a.sessions[("aq1serial", "com.a")]
    s.started = ag.time.monotonic() - 60
    a.on_session_end(Ended(), None, s)
    assert "aq1serial" in a.sound                                         # all windows closed: it plays on
    a.m_SetSetting("sound", "false")
    assert "aq1serial" not in a.sound
    a.m_SetSetting("sound", "true")
    assert "aq1serial" in a.sound and len(a.sound_spawned) == 2
    # ended at once (a locked phone): tried again later, not in a loop
    entry = a.sound["aq1serial"]
    a.on_sound_end(entry["proc"], None, "aq1serial", entry)
    assert "aq1serial" not in a.sound and later and later[-1][0] == ag.SOUND_RETRY
    later[-1][1]()
    assert "aq1serial" in a.sound and len(a.sound_spawned) == 3
    proc = a.sound["aq1serial"]["proc"]
    a.on_devices([])                                                      # the phone went: its sound too
    assert "aq1serial" not in a.sound and proc.signals == [ag.signal.SIGTERM]

def test_phone_screen_mirrored_with_the_lock_away(tmp_path, monkeypatch):
    # owner, 2026-12-08: a click on the phone shows its own screen; the
    # companion's lock closes meanwhile and comes back when the window closes
    a, fake = make(tmp_path, monkeypatch)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    spawned = []
    a.spawn = lambda s: spawned.append(s)
    a.m_MirrorScreen("aq1serial")
    s = a.sessions[("aq1serial", sessions.SCREEN)]
    assert spawned == [s] and not s.audio and len(a.sound_spawned) == 1
    sent = [" ".join(c[1:]) for c in fake.calls]
    assert any("MIRROR" in c and "on true" in c for c in sent)
    a.m_MirrorScreen("aq1serial")
    assert spawned == [s]                                     # open already: brought forward

    class Ended:
        def wait_finish(self, res):
            pass

        def get_if_exited(self):
            return True

        def get_exit_status(self):
            return 0
    s.started = ag.time.monotonic() - 60
    fake.calls.clear()
    a.on_session_end(Ended(), None, s)
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    assert any("MIRROR" in c and "on false" in c for c in sent)
    assert not any("am stack remove" in c for c in sent)       # no app task to close for it


def test_closed_window_pauses_its_music_on_the_phone(tmp_path, monkeypatch):
    # owner, 2026-12-08: music played on, on the phone, after its window closed
    a, fake = make(tmp_path, monkeypatch)
    playing = ("@@MEDIA\n      package=com.music\n      active=true\n"
               "      state=PlaybackState {state=PLAYING(3)}\n      metadata: size=1, description=Song, Artist, Album")
    fake.run_real = fake.run
    fake.run = lambda *args, serial=None, timeout=20, binary=False: (
        fake.calls.append((serial,) + args) or (0, playing, "")) if "@@MEDIA" in " ".join(args) \
        else fake.run_real(*args, serial=serial, timeout=timeout, binary=binary)
    a.close_on_phone("AQ1", "com.music")
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    assert any("dispatch pause" in c for c in sent) and any("am stack remove" in c for c in sent)
    fake.calls.clear()
    a.close_on_phone("AQ1", "com.other")                      # another app's music plays on
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    assert not any("dispatch pause" in c for c in sent)


def test_wifi_window_measures_the_link_first(tmp_path, monkeypatch):
    # the link measured with the phone's Wi-Fi out of power saving, just
    # before the stream starts; a cable starts at once
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(ag.time, "sleep", lambda s: None)
    steps = []
    a.measure_link = lambda pid: steps.append("measure")
    a.spawn = lambda s: steps.append("spawn")
    s = ag.Session("p1", "com.a", "A", "192.168.0.5:5555")
    a.sessions[("p1", "com.a")] = s
    a.live["p1"] = {"serial": "192.168.0.5:5555", "state": "device", "wifi": True}
    a.spawn_measured(s)
    assert steps == ["measure", "spawn"]
    steps.clear()
    a.live["p1"]["wifi"] = False
    a.spawn_measured(s)
    assert steps == ["spawn"]


def test_link_measures_pool_for_the_next_windows_buffer(tmp_path, monkeypatch):
    # owner, 2026-12-11: the buffer follows what the link did lately, not one ping
    a, fake = make(tmp_path, monkeypatch)
    rough = {"rtt": 60.0, "jitter": 40.0, "loss": 0.0, "rtts": [30.0, 35.0, 150.0, 210.0, 40.0, 33.0]}
    clean = {"rtt": 4.0, "jitter": 1.0, "loss": 0.0, "rtts": [4.0, 4.2, 4.1, 4.3, 4.0, 4.4]}
    a.keep_link_measure("p1", rough, 100.0)
    a.keep_link_measure("p1", clean, 160.0)
    q = a.quality["p1"]
    assert q["time"] == 160.0 and q["rtt"] == 4.0 and q["spread"] == 146.0
    a.keep_link_measure("p1", clean, 500.0)                 # over five minutes on: both earlier ones are gone
    assert len(a.link_history["p1"]) == 1 and a.quality["p1"]["spread"] < 1


def test_laptop_wifi_is_read_with_each_link_measure(tmp_path, monkeypatch):
    # owner, 2026-12-12: the laptop's own Wi-Fi leg, read whenever the link
    # is measured (before a window, once a minute while one streams): no timer
    a, fake = make(tmp_path, monkeypatch)
    laptop = {"freq": 2442.0, "tx_mbps": 216.0, "iface": "wlp0s20f3"}
    monkeypatch.setattr(ag.sessions, "host_wifi", lambda: laptop)
    a.reg.phones["p1"] = {"name": "P", "address": ""}     # no address: no ping, the laptop still read
    ag.Agent.measure_link(a, "p1")
    assert a.host_link == laptop


def test_wifi_window_takes_the_slower_leg(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    (tmp_path / "power").write_text("ac\n")
    a.live["p1"] = {"serial": "192.168.0.5:5555", "state": "device", "wifi": True}
    a.status["p1"] = {"phone": {"wifi_link": 259}}
    a.quality["p1"] = {"time": time.monotonic(), "rtt": 4.0, "jitter": 2.0, "loss": 0.0, "spread": 5.0}
    assert a.stream_settings("p1")["rate"] == "6M"         # the laptop's link not known: as before
    a.host_link = {"freq": 2442.0, "tx_mbps": 216.0}
    assert a.stream_settings("p1")["rate"] == "3M"         # the laptop on 2.4 GHz
    a.host_link = {"freq": 2442.0, "tx_mbps": 11.0}
    s = a.stream_settings("p1")
    assert (s["fps"], s["rate"], s["audio_rate"]) == (20, "2M", "64K")    # a poor laptop link
    a.live["p1"]["wifi"] = False
    assert a.stream_settings("p1")["rate"] == "16M"        # the phone on a cable
    # Settings' "Maximum frame rate" (owner, 2026-12-16)
    assert a.stream_settings("p1")["fps"] == 60
    a.m_SetSetting("max_fps", "45")
    assert a.stream_settings("p1")["fps"] == 45 and a.stream_settings("p1")["rate"] == "16M"
    a.live["p1"]["wifi"], a.host_link = True, None
    assert a.stream_settings("p1")["fps"] == 45            # over Wi-Fi's own 30 too
    for bad in ("50", "-1", "fast", "true"):
        try:
            a.m_SetSetting("max_fps", bad)
            assert False
        except ag.Failure as e:
            assert "Maximum frame rate" in str(e) and "45" in str(e)
    assert sessions.load_settings()["max_fps"] == 45


def test_streaming_window_measures_the_link_once_a_minute(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    measured = []
    a.measure_link = lambda pid: measured.append(pid)
    s = ag.Session("p1", "com.a", "A", "192.168.0.5:5555")
    a.live["p1"] = {"serial": "192.168.0.5:5555", "state": "device", "wifi": True}
    a.measure_while_streaming(s)                            # never measured: now
    assert measured == ["p1"] and "p1" not in a.measuring
    a.quality["p1"] = {"time": time.monotonic()}
    a.measure_while_streaming(s)                            # fresh: not again
    assert measured == ["p1"]
    a.quality["p1"] = {"time": time.monotonic() - ag.QUALITY_FRESH - 1}
    a.measuring.add("p1")
    a.measure_while_streaming(s)                            # one already running
    assert measured == ["p1"]
    a.measuring.clear()
    a.live["p1"]["wifi"] = False
    a.measure_while_streaming(s)                            # a cable is not measured
    assert measured == ["p1"]
    a.live["p1"]["wifi"] = True
    a.measure_while_streaming(s)
    assert measured == ["p1", "p1"]


def test_protected_video_goes_to_the_phone_and_back(tmp_path, monkeypatch):
    # owner, 2026-12-08: stuck on a protected TikTok video, Android dropping
    # every input from here; the app goes to the phone's screen (lock away),
    # and back into its window once the video is no longer protected
    a, fake = make(tmp_path, monkeypatch)
    timers = []
    monkeypatch.setattr(ag.GLib, "timeout_add_seconds", lambda secs, f, *d: timers.append((f, d)) or 9)
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("AQ1")])
    a.focus = lambda pid, pkg: True
    s = ag.Session("aq1serial", "com.tt", "TikTok", "AQ1")
    a.sessions[("aq1serial", "com.tt")] = s
    state = {"input": "      2: name=a27a87b com.tt/com.tt.Main, id=1, displayId=65, inputConfig=DROP_INPUT | "
                      "SENSITIVE_FOR_PRIVACY, alpha=1, applicationInfo.name=ActivityRecord{1 u0 com.tt/.Main t751}, x"}
    fake.run_real = fake.run

    def run(*args, serial=None, timeout=20, binary=False):
        fake.calls.append((serial,) + args)
        if args[:2] == ("shell", "dumpsys input"):
            return 0, state["input"], ""
        return 0, "", ""
    fake.run = run
    a.to_phone("aq1serial", "com.tt")
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    assert any("MIRROR" in c and "on true" in c for c in sent)
    assert any("am display move-stack 751 0" in c for c in sent)
    assert s.on_phone["task"] == 751 and s.on_phone["display"] == 65 and "carry on there" in a.messages[-1][1]
    check, data = timers[-1]
    fake.calls.clear()
    state["input"] = state["input"].replace("displayId=65, inputConfig=DROP_INPUT | SENSITIVE_FOR_PRIVACY",
                                            "displayId=0, inputConfig=SENSITIVE_FOR_PRIVACY")
    assert check(*data) is True and s.on_phone is not None           # still protected: stays on the phone
    assert not any("move-stack 751 65" in " ".join(str(x) for x in c[1:]) for c in fake.calls)
    state["input"] = state["input"].replace("inputConfig=SENSITIVE_FOR_PRIVACY", "inputConfig=0x0")
    check(*data)
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    assert any("am display move-stack 751 65" in c for c in sent)
    assert any("MIRROR" in c and "on false" in c for c in sent)
    assert s.on_phone is None and "back here" in a.messages[-1][1]


def test_link_reports_the_busiest_windows_frame_rate(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    now = ag.time.monotonic()
    for pkg, fps, at in (("com.a", 12, now), ("com.b", 30, now), ("com.c", 60, now - 60)):
        s = ag.Session("p1", pkg, pkg, "S")
        s.fps, s.fps_at = fps, at
        a.sessions[("p1", pkg)] = s
    assert a.stream_fps("p1") == 30          # the busiest one still printing (com.c went quiet)
    assert a.stream_fps("p2") is None


def test_handed_over_app_closed_here_closes_on_the_phone(tmp_path, monkeypatch):
    # owner, 2026-12-08: closing a window while its app is on the phone's
    # screen for a protected video closes it there too, the lock back
    a, fake = make(tmp_path, monkeypatch)
    a.close_on_phone("AQ1", "com.tt", handed_over=True)
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    closing = [c for c in sent if "am stack remove" in c]
    assert closing and "topResumedActivity" not in closing[0]           # even though it is on the screen
    assert any("MIRROR" in c and "on false" in c for c in sent)
    fake.calls.clear()
    a.close_on_phone("AQ1", "com.tt")
    sent = [" ".join(str(x) for x in c[1:]) for c in fake.calls]
    assert "topResumedActivity" in [c for c in sent if "am stack remove" in c][0]   # an ordinary close: in use is kept
    assert not any("MIRROR" in c for c in sent)


def test_companion_brought_up_to_date_on_each_connection(tmp_path, monkeypatch):
    # owner, 2026-12-08: a KiteOS Phone update with a newer companion updates
    # the phone's when it next connects
    a, fake = make(tmp_path, monkeypatch)
    checked = []
    monkeypatch.setattr(a, "ensure_companion", lambda serial: checked.append(serial) or True)
    monkeypatch.setattr(a, "status_worker", lambda pid, serial, wifi=False: None)
    a.reg.phones["p1"] = {"name": "P", "screen": [1080, 2400, 420], "codec": "h264"}
    a.auto_connect_worker("p1", "192.168.0.5:5555")
    assert checked == ["192.168.0.5:5555"]


def test_switching_phones(tmp_path, monkeypatch):
    # owner, 2026-12-08: choose the phone in quick settings or the Phone app
    a, fake = make(tmp_path, monkeypatch)
    fake.props["192.168.1.5:4000"] = ("AQ1SERIAL", "SH-M30", "17", "")
    fake.props["INF"] = ("INFSERIAL9", "X6731", "16", "null")
    a.on_devices([dev("192.168.1.5:4000"), dev("INF")])
    assert a.active_phone() == "aq1serial" and list(a.live) == ["aq1serial"]
    a.spawn = lambda s: None
    a.m_LaunchApp("aq1serial", "com.x")
    proc = FakeProc()
    a.sessions[("aq1serial", "com.x")].proc = proc
    a.m_SetActivePhone("infserial9")
    assert proc.signals                                         # the old phone's windows close
    assert ("disconnect", "192.168.1.5:4000") in fake.calls     # its Wi-Fi connection is dropped
    assert a.active_phone() == "infserial9" and list(a.live) == ["infserial9"]   # the cable one at once
    assert sessions.load_settings()["active"] == "infserial9"
    assert a.state()["phones"][0]["id"] == "infserial9"         # first: what shows one phone shows it
    # forgetting the phone in use: the other one is in use
    a.m_Forget("infserial9")
    assert a.active_phone() == "aq1serial" and "infserial9" not in a.reg.phones
    try:
        a.m_SetActivePhone("nope")
        assert False
    except ag.Failure:
        pass


def test_sound_moves_with_the_connection(tmp_path, monkeypatch):
    # found 2026-12-08: plugged in, the windows went over the cable but the
    # sound stayed on Wi-Fi and stuttered
    a, fake = make(tmp_path, monkeypatch)
    a.auto_connect_worker = lambda pid, serial: None
    fake.props["192.168.1.5:4000"] = ("AQ1SERIAL", "SH-M30", "17", "")
    fake.props["AQ1"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.on_devices([dev("192.168.1.5:4000")])
    wifi_sound = a.sound["aq1serial"]["proc"]
    assert "--serial=192.168.1.5:4000" in a.sound_spawned[-1]
    assert "--audio-output-buffer=10" in a.sound_spawned[-1]
    a.on_devices([dev("192.168.1.5:4000"), dev("AQ1")])          # the cable goes in
    assert wifi_sound.signals == [15]
    assert "--serial=AQ1" in a.sound_spawned[-1] and a.sound["aq1serial"]["serial"] == "AQ1"
    cable_sound = a.sound["aq1serial"]["proc"]
    a.on_devices([dev("192.168.1.5:4000")])                      # and out again
    assert cable_sound.signals == [15] and "--serial=192.168.1.5:4000" in a.sound_spawned[-1]
