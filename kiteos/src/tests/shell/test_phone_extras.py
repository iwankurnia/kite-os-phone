"""KiteOS Phone beyond the windows (owner, 2026-12-08): the phone's
notifications here, the clipboard both ways, ring/vibrate/silent, Phone in
Quick settings switching the link, and the companion's reads for Photos and
the app manager. A fake adb and a fake session bus; no phone needed."""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone"))

from gi.repository import GLib  # noqa: E402

from kitephone import agent as ag  # noqa: E402
from kitephone import companion, extras, sessions, status  # noqa: E402
from test_phone_agent import FakeProc, Inline, dev, make  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20


class FakeBus:
    def __init__(self):
        self.calls, self.subs, self.next_id = [], [], 41

    def call(self, name, path, iface, method, args, rtype, flags, timeout, cancel, callback):
        self.calls.append((method, args.unpack() if args else None))
        if callback:
            self.next_id += 1
            callback(self, self.next_id)

    def call_finish(self, res):
        return GLib.Variant("(u)", (res,))

    def signal_subscribe(self, *args):
        self.subs.append(args)
        return len(self.subs)

    def emit_signal(self, *args):
        pass


class Pipe:
    def __init__(self):
        self.written = []

    def write_bytes(self, data, cancel):
        self.written.append(data.get_data().decode())

    def flush(self, cancel):
        pass


def connected(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    monkeypatch.setattr(extras.threading, "Thread", Inline)
    a.bus = FakeBus()
    fake.env = {}
    fake.props["192.168.1.5:4000"] = ("AQ1SERIAL", "SH-M30", "17", "")
    a.auto_connect_worker = lambda pid, serial: None
    a.on_devices([dev("192.168.1.5:4000")])
    spawned = []

    def spawn(argv, env, stdin=False):
        proc = FakeProc()
        proc.argv = argv
        proc.stdin = Pipe()
        proc.get_stdin_pipe = lambda: proc.stdin
        spawned.append(proc)
        return proc, None
    a.spawn_lines = spawn
    a.read_lines = lambda stream, on_line, on_end: None
    return a, fake, spawned


# ------------------------------------------------------------- the companion
def test_event_lines():
    line = json.dumps({"type": "posted", "key": "0|com.whatsapp|1|x|10", "package": "com.whatsapp",
                       "app": "WhatsApp", "title": "Ann", "text": "Hi", "when": 5,
                       "actions": [{"index": 1, "title": "Mark as read"}, {"index": "x", "title": "bad"}]})
    e = companion.parse_event(line)
    assert e["type"] == "posted" and e["app"] == "WhatsApp" and e["actions"] == [{"index": 1, "title": "Mark as read"}]
    assert companion.parse_event('{"type":"removed","key":"k"}') == {"type": "removed", "key": "k"}
    assert companion.parse_event('{"type":"hello","ringer":"vibrate"}') ==         {"type": "hello", "ringer": "vibrate", "volume": None, "volume_max": None}
    assert companion.parse_event('{"type":"ringer","mode":"loud"}') == {"type": "ringer", "ringer": None}
    for junk in ("", "nonsense", '{"type":"posted"}', '{"type":"other","key":"k"}', "[1]"):
        assert companion.parse_event(junk) is None


def test_clipboard_lines():
    line = companion.clip_line("héllo\nthere")
    assert line.startswith("S ") and line.endswith("\n") and "\n" not in line[:-1]
    assert companion.parse_clip_line("C " + line[2:].strip()) == ("clip", "héllo\nthere")
    assert companion.parse_clip_line("READY") == ("ready", None)
    assert companion.parse_clip_line("ERROR listen") == ("error", "listen")
    assert companion.clip_line("") is None and companion.clip_line("x" * (companion.MAX_CLIP + 1)) is None
    for junk in ("C !!!", "C ", "N", "", "hello"):
        assert companion.parse_clip_line(junk) is None


def test_commands_are_quoted_for_the_phone():
    args = companion.dismiss_args("0|com.x|1|null|10123")
    assert args[:6] == ["am", "broadcast", "-n", "org.kiteos.phone.companion/.CommandReceiver",
                        "-a", "org.kiteos.phone.companion.DISMISS"]
    assert args[-1] == "'0|com.x|1|null|10123'"
    assert companion.press_args("k", 2)[-3:] == ["--ei", "index", "2"]
    # silent is a plain mute: the shell's ringer, not an app's (which turns on Do Not Disturb)
    assert companion.ringer_args("silent") == ["cmd", "audio", "set-ringer-mode", "SILENT"]
    try:
        companion.ringer_args("loud")
        assert False
    except ValueError:
        pass
    assert companion.listener_args(True)[2] == "allow_listener"
    assert companion.listener_args(False)[3] == "org.kiteos.phone.companion/org.kiteos.phone.companion.PhoneNotifications"


def test_media_and_packages_reads():
    doc = {"total": 3, "offset": 0, "items": [
        {"id": 5, "kind": "video", "name": "a.mp4", "path": "/sdcard/DCIM/a.mp4", "size": 10, "duration": 3000},
        {"id": 6, "kind": "photo", "name": "b.jpg", "path": "relative/b.jpg"},             # not a path
        {"id": 7, "kind": "photo", "name": "c.jpg", "path": "/sdcard/../etc/c.jpg"},       # out of storage
        {"id": "8", "path": "/sdcard/d.jpg"}]}
    m = companion.parse_media(json.dumps(doc).encode())
    assert m["total"] == 3 and [i["id"] for i in m["items"]] == [5] and m["items"][0]["kind"] == "video"
    assert companion.parse_media(b"oops") is None
    assert companion.thumb_name({"id": 5, "kind": "video"}) == "v5" and companion.thumb_name({"id": 6}) == "i6"
    jpeg = b"\xff\xd8\xff" + b"1" * 10
    blob = (2).to_bytes(4, "big") + b"v5" + len(jpeg).to_bytes(4, "big") + jpeg + b"junk"
    assert companion.parse_thumbs(blob) == {"v5": jpeg}
    apps = companion.parse_packages(json.dumps({"apps": [
        {"package": "com.x", "label": "X", "version": "1.2", "apk": 100, "data_bytes": 5},
        {"package": "bad name"}, {"label": "no package"}]}))
    assert [a["package"] for a in apps] == ["com.x"] and apps[0]["data_bytes"] == 5
    assert apps[0]["cache_bytes"] is None


def test_ringer_read_with_the_status():
    out = "level: 50\n@@WIFI\n@@TEL\n@@RINGER\n1\n@@MEDIA\n"
    assert status.parse(out)["ringer"] == "vibrate"
    assert status.parse("level: 50\n")["ringer"] is None


# --------------------------------------------------------------- the agent
def test_companion_ready_starts_notifications_and_clipboard(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.extras_on("aq1serial", "192.168.1.5:4000")
    argvs = [p.argv for p in spawned]
    assert any("exec-out" in v and companion.EVENTS_URI in v for v in argvs)
    assert any(v[-1] == companion.CLIP_COMMAND for v in argvs)
    assert any(v[0] == "wl-paste" and "--watch" in v for v in argvs)
    assert a.bus.subs                                    # hears what is done with the cards
    # the phone goes: all three end
    a.extras_off("aq1serial")
    assert all(p.signals == [15] for p in spawned)
    assert not a.events and not a.clips and a.clip_watch is None


def test_picture_quality_setting_from_the_phone_app(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.m_SetSetting("quality", "60")
    assert a.settings["quality"] == 60 and sessions.load_settings()["quality"] == 60
    a.m_SetSetting("quality", "0")
    assert a.settings["quality"] == 0
    for bad in ("65", "true", "-10", ""):
        try:
            a.m_SetSetting("quality", bad)
        except Exception as e:
            assert "BadSetting" in str(type(e).__name__) or "Picture quality" in str(e)
        else:
            raise AssertionError("accepted %r" % bad)
    assert a.settings["quality"] == 0


def test_settings_off_start_nothing(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.m_SetSetting("notifications", "false")
    a.m_SetSetting("clipboard", "false")
    a.extras_on("aq1serial", "192.168.1.5:4000")
    # only the events stream (the ringer comes on it); no clipboard bridge or watch
    assert [p.argv[-1] for p in spawned] == [companion.EVENTS_URI]
    assert ("192.168.1.5:4000", "shell", *companion.listener_args(False)) in fake.calls


def test_phone_notification_shown_updated_and_closed(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    a.reg.save_apps("aq1serial", [{"package": "com.whatsapp", "label": "WhatsApp"}], "companion")
    event = {"type": "posted", "key": "k1", "package": "com.whatsapp", "app": "WhatsApp", "title": "Ann",
             "text": "1 < 2", "actions": [{"index": 0, "title": "Mark as read"}],
             "picture": base64.b64encode(PNG).decode()}
    a.on_event("aq1serial", json.dumps(event))
    method, args = a.bus.calls[-1]
    assert method == "Notify"
    app, replaces, icon, summary, body, actions, hints, timeout = args
    assert (app, replaces, summary, body) == ("WhatsApp", 0, "Ann", "1 &lt; 2")
    assert actions == ["default", "Open", "press-0", "Mark as read"]
    assert os.path.isfile(hints["image-path"])
    nid = a.notes[("aq1serial", "k1")]
    # the same notification again: changed in place
    a.on_event("aq1serial", json.dumps(dict(event, text="again")))
    assert a.bus.calls[-1][1][1] == nid
    # gone on the phone: gone here
    nid = a.notes[("aq1serial", "k1")]
    picture = a.note_info[nid]["picture"]
    a.on_event("aq1serial", '{"type":"removed","key":"k1"}')
    assert a.bus.calls[-1] == ("CloseNotification", (nid,))
    assert ("aq1serial", "k1") not in a.notes and not os.path.exists(picture)


def test_earlier_notifications_go_quietly_into_the_list(tmp_path, monkeypatch):
    """Already in the phone's tray when it connected (companion 1.0.44's
    "earlier"): the shell's quiet and time hints, no card; new ones as before."""
    a, fake, spawned = connected(tmp_path, monkeypatch)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    event = {"type": "posted", "key": "k1", "package": "com.whatsapp", "app": "WhatsApp", "title": "Ann",
             "text": "Hi", "when": 1765790000123, "earlier": True}
    assert companion.parse_event(json.dumps(event))["earlier"] is True
    a.on_event("aq1serial", json.dumps(event))
    hints = a.bus.calls[-1][1][6]
    assert hints["x-kite-quiet"] is True and hints["x-kite-time"] == 1765790000.123
    # a new one while connected: a card as before
    a.on_event("aq1serial", json.dumps(dict(event, key="k2", earlier=False)))
    hints = a.bus.calls[-1][1][6]
    assert "x-kite-quiet" not in hints and "x-kite-time" not in hints
    # an older companion says nothing of it: not earlier
    assert companion.parse_event(json.dumps(dict(event, earlier="yes")))["earlier"] is False
    # filed quietly, the shell says it expired: still answered from the list
    nid = a.notes[("aq1serial", "k1")]
    a.on_note_signal(None, None, None, None, "NotificationClosed", GLib.Variant("(uu)", (nid, 1)))
    assert nid in a.note_info


def test_what_is_done_here_goes_to_the_phone(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.reg.save_apps("aq1serial", [{"package": "com.whatsapp", "label": "WhatsApp"}], "companion")
    a.on_event("aq1serial", json.dumps({"type": "posted", "key": "k1", "package": "com.whatsapp",
                                        "app": "WhatsApp", "title": "Ann", "text": "Hi"}))
    nid = a.notes[("aq1serial", "k1")]
    launched = []
    a.m_LaunchApp = lambda pid, pkg: launched.append((pid, pkg))
    a.on_note_signal(None, None, None, None, "ActionInvoked", GLib.Variant("(us)", (nid, "default")))
    assert launched == [("aq1serial", "com.whatsapp")]
    a.on_note_signal(None, None, None, None, "ActionInvoked", GLib.Variant("(us)", (nid, "press-2")))
    assert ("192.168.1.5:4000", "shell", *companion.press_args("k1", 2)) in fake.calls
    # timed out: stays on the phone
    a.on_note_signal(None, None, None, None, "NotificationClosed", GLib.Variant("(uu)", (nid, 1)))
    assert ("192.168.1.5:4000", "shell", *companion.dismiss_args("k1")) not in fake.calls
    # closed by the person: closed on the phone too
    a.on_note_signal(None, None, None, None, "NotificationClosed", GLib.Variant("(uu)", (nid, 2)))
    assert ("192.168.1.5:4000", "shell", *companion.dismiss_args("k1")) in fake.calls
    assert nid not in a.note_info
    # someone else's notification: nothing
    n = len(fake.calls)
    a.on_note_signal(None, None, None, None, "NotificationClosed", GLib.Variant("(uu)", (999, 2)))
    assert len(fake.calls) == n


def test_clipboard_both_ways_without_echo(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    timers = []
    monkeypatch.setattr(extras.GLib, "timeout_add", lambda ms, f: timers.append(f) or len(timers))

    def settle():
        while timers:
            timers.pop(0)()
    copied = []
    a.set_local_clip = copied.append
    a.clip_on("aq1serial", "192.168.1.5:4000")
    bridge = a.clips["aq1serial"]
    watch = a.clip_watch
    # what was copied here before the phone came is not sent
    a.on_local_clip(watch, "C " + base64.b64encode(b"old").decode())
    assert spawned[0].stdin.written == []
    # copied here: to the phone
    a.on_local_clip(watch, "C " + base64.b64encode(b"from laptop").decode())
    settle()
    assert spawned[0].stdin.written == [companion.clip_line("from laptop")]
    # the phone copied: here, and not sent back when wl-paste sees it
    a.on_clip_line("aq1serial", bridge, "C " + base64.b64encode("dari HP".encode()).decode())
    assert copied == ["dari HP"]
    a.on_local_clip(watch, "C " + base64.b64encode("dari HP".encode()).decode())
    settle()
    assert len(spawned[0].stdin.written) == 1
    # a password manager's copy, or nothing: N, never sent
    a.on_local_clip(watch, "N")
    settle()
    assert len(spawned[0].stdin.written) == 1


def test_phone_link_off_and_on(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.spawn = lambda s: None
    a.m_LaunchApp("aq1serial", "com.x")
    assert a.sessions
    procs = []
    for s in a.sessions.values():
        s.proc = FakeProc()
        procs.append(s.proc)
    a.m_SetSetting("link", "false")
    assert all(p.signals for p in procs)                 # its windows close
    assert ("kill-server",) in fake.calls                # adb stops: Wi-Fi and cable connections end
    a.sessions.clear()                                   # (scrcpy ended)
    assert a.live == {} and not a.busy()                 # the agent may end when idle
    assert a.state()["settings"]["link"] is False
    try:
        a.m_LaunchApp("aq1serial", "com.y")
        assert False
    except Exception as e:
        assert e.name == "LinkOff"
    tracked = []
    a.ensure_tracking = lambda: tracked.append(True)
    a.m_SetSetting("link", "true")
    assert tracked and a.busy()


def test_pairing_switches_the_link_on(tmp_path, monkeypatch):
    a, fake = make(tmp_path, monkeypatch)
    a.m_SetSetting("link", "false")
    a.pair_worker = lambda *args: None
    a.ensure_tracking = lambda: None
    a.m_StartPairing()
    assert a.link_on()


def test_ringer_from_the_phone_app(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.status_worker = lambda pid, serial, wifi=False: None
    a.m_SetRinger("aq1serial", "silent")
    assert ("192.168.1.5:4000", "shell", *companion.ringer_args("silent")) in fake.calls
    try:
        a.m_SetRinger("aq1serial", "loud")
        assert False
    except Exception as e:
        assert e.name == "BadMode"


def test_vibrate_setting_goes_with_the_link(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.linked["aq1serial"] = 1
    a.renew_link("aq1serial")
    last = [c for c in fake.calls if "CONNECTED" in " ".join(map(str, c))][-1]
    assert last[-9:-6] == ("--ez", "vibrate", "true")
    a.m_SetSetting("vibrate", "false")
    last = [c for c in fake.calls if "CONNECTED" in " ".join(map(str, c))][-1]
    assert last[-9:-6] == ("--ez", "vibrate", "false")


def test_low_latency_wifi_only_over_wifi(tmp_path, monkeypatch):
    """Over a cable the companion's low-latency Wi-Fi lock broke the phone's
    own Wi-Fi (SH-M33, 2026-12-10): streaming still says windows are open
    (media volume), wifi_link says whether the stream goes over Wi-Fi."""
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.linked["aq1serial"] = 1
    a.sessions[("aq1serial", "com.x")] = object()

    def last():
        call = [c for c in fake.calls if "CONNECTED" in " ".join(map(str, c))][-1]
        i = call.index("streaming")
        j = call.index("wifi_link")
        return call[i + 1], call[j + 1]

    a.renew_link("aq1serial")
    assert last() == ("true", "true")                    # 192.168.1.5:4000
    monkeypatch.setattr(a, "serial_of", lambda pid: "357787510082895")
    a.renew_link("aq1serial")
    assert last() == ("true", "false")                   # a USB cable
    del a.sessions[("aq1serial", "com.x")]
    a.renew_link("aq1serial")
    assert last() == ("false", "false")


# ------------------------------------------------- Photos and Manage (library)
class LibAdb:
    """adb for kitephone.library: answers reads from a table, pulls write a file."""

    def __init__(self, reads=None, runs=None):
        self.reads, self.runs, self.calls = reads or {}, runs or {}, []

    def shell(self, serial, *args, timeout=30, binary=False):
        self.calls.append(args)
        return (0, self.reads[args[-1]], "") if args[-1] in self.reads else (1, b"", "no")

    def run(self, *args, serial=None, timeout=20, binary=False):
        self.calls.append(args)
        if args[0] == "pull":
            with open(args[2], "wb") as f:
                f.write(b"photo")
            return 0, "1 file pulled", ""
        for key, answer in self.runs.items():
            if args[:len(key)] == key:
                return answer
        return 0, "", ""


def test_thumbnails_read_in_bundles_and_kept(tmp_path, monkeypatch):
    from kitephone import library
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    jpeg = b"\xff\xd8\xff" + b"x" * 8
    blob = b"".join(len(n).to_bytes(4, "big") + n + len(jpeg).to_bytes(4, "big") + jpeg for n in (b"i1", b"v2"))
    adb = LibAdb(reads={companion.thumbs_uri(["i1", "v2"]): blob})
    lib = library.Library(adb, "s", "p1")
    items = [{"id": 1, "kind": "photo"}, {"id": 2, "kind": "video"}]
    got = lib.thumbs(items)
    assert sorted(got) == ["i1", "v2"] and open(got["v2"], "rb").read() == jpeg
    adb.calls.clear()
    assert lib.thumbs(items) == got and adb.calls == []          # from the cache, no read


def test_pull_never_overwrites_and_names_are_safe(tmp_path):
    from kitephone import library
    lib = library.Library(LibAdb(), "s", "p1")
    a = lib.pull("/sdcard/DCIM/a.jpg", str(tmp_path))
    b = lib.pull("/sdcard/DCIM/a.jpg", str(tmp_path))
    assert os.path.basename(a) == "a.jpg" and os.path.basename(b) == "a (2).jpg"
    assert library.safe_name("../../etc/passwd") == "passwd" and library.safe_name("..") == "file"
    assert library.safe_name('we:ird*name?.jpg') == "we_ird_name_.jpg"
    assert not [n for n in os.listdir(tmp_path) if n.endswith(".part")]


def test_apk_saved_as_one_file_or_a_folder_of_parts(tmp_path):
    from kitephone import library
    one = LibAdb(runs={("shell", "pm", "path"): (0, "package:/data/app/x/base.apk\n", "")})
    path = library.Library(one, "s", "p").save_apk({"package": "com.x", "label": "X", "version": "1.2"},
                                                   str(tmp_path))
    assert os.path.basename(path) == "X 1.2.apk"
    split = LibAdb(runs={("shell", "pm", "path"): (0, "package:/d/base.apk\npackage:/d/split_en.apk\n", "")})
    folder = library.Library(split, "s", "p").save_apk({"package": "com.y", "label": "Y", "version": "2"},
                                                       str(tmp_path))
    assert os.path.isdir(folder) and sorted(os.listdir(folder)) == ["base.apk", "split_en.apk"]
    # and installs back as one app
    inst = LibAdb(runs={("install-multiple",): (0, "Success\n", "")})
    assert library.Library(inst, "s", "p").install(folder)[0]
    assert inst.calls[-1][:2] == ("install-multiple", "-r")


def test_uninstall_and_what_may_be_removed():
    from kitephone import library
    adb = LibAdb(runs={("shell", "pm", "uninstall"): (0, "Success\n", "")})
    assert library.Library(adb, "s", "p").uninstall("com.x") == (True, "Success")
    assert library.Library(adb, "s", "p").uninstall("com.x; reboot")[0] is False
    assert library.removable({"system": False}) and library.removable({"system": True, "updated_system": True})
    assert not library.removable({"system": True})
    assert library.app_size({"apk": 10, "app_bytes": 5, "data_bytes": 7}) == 12
    assert library.app_size({"apk": 10, "app_bytes": None}) == 10


def test_files_stay_in_the_phones_storage():
    from kitephone import library
    for ok in ("/sdcard", "/sdcard/DCIM/a b.jpg", "/storage/ABCD-1234/x"):
        assert library.phone_path_ok(ok), ok
    for bad in ("/sdcard/../data", "/data/x", "sdcard/x", "/sdcard/x\ny", "/sdcardx", "/sdcard/./x", None):
        assert not library.phone_path_ok(bad), bad
    lib = library.Library(LibAdb(), "s", "p")
    assert lib.listing("/data") is None and lib.delete("/sdcard") is False and lib.delete("/sdcard/Android") is False
    assert library.safe_name("../b") == "b"


def test_memory_cards_from_the_phones_volumes():
    """The Files tab shows the microSD card too (owner, 2026-12-15): Android's
    mounted public volumes, an SD/MMC card by block major 179."""
    from kitephone import library
    out = ("private mounted null\npublic:179,2 mounted 6AB8-DE0D\nemulated;0 mounted null\n"
           "public:8,1 mounted 1234-ABCD\npublic:179,9 unmounted 9999-0000\npublic:8,3 mounted ../x\n"
           "public:8,5 mounted 5555-EEEE\n")
    assert library.parse_volumes(out) == [
        {"path": "/storage/6AB8-DE0D", "name": "SD card", "icon": "media-flash-symbolic"},
        {"path": "/storage/1234-ABCD", "name": "USB drive", "icon": "drive-removable-media-symbolic"},
        {"path": "/storage/5555-EEEE", "name": "USB drive 2", "icon": "drive-removable-media-symbolic"}]
    assert library.parse_volumes("") == [] and library.parse_volumes(None) == []
    adb = LibAdb(runs={("shell", "sm", "list-volumes"): (0, out, "")})
    assert library.Library(adb, "s", "p").volumes()[0]["name"] == "SD card"
    assert library.Library(LibAdb(runs={("shell", "sm", "list-volumes"): (1, "", "no")}), "s", "p").volumes() == []
    # a card's root and its Android folder are never deleted; what is in it may be
    for kept in ("/storage/6AB8-DE0D", "/storage/6AB8-DE0D/Android", "/storage/emulated/0", "/storage/emulated/0/Android",
                 "/storage/6AB8-DE0D/"):
        assert library.kept_path(kept), kept
    assert not library.kept_path("/storage/6AB8-DE0D/DCIM") and not library.kept_path("/sdcard/DCIM")
    lib = library.Library(LibAdb(), "s", "p")
    assert lib.delete("/storage/6AB8-DE0D") is False and lib.delete("/storage/6AB8-DE0D/Android") is False


def test_files_tab_offers_the_memory_card():
    """The storage button and the folder in it on a line under the Files
    title (owner, 2026-12-15); the cards asked on opening and rescans (no
    polling), Up stopping at each storage's top."""
    with open(os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone", "kitephone", "pages.py"),
              encoding="utf-8") as f:
        pages = f.read()
    files = pages[pages.index("class FilesPage"):]
    assert files.index("self.pack_start(head, False, False, 0)") < files.index("self.pack_start(crumbs, False, False, 0)")
    assert "crumbs.pack_start(self.place" in files and "crumbs.pack_start(self.where" in files
    assert "head.lead.pack_start(self.where" not in files
    assert "kiteui.run_async(lib.volumes" in files and "timeout_add" not in files[:files.index("def place_items")]
    assert "self.up.set_sensitive(root is not None and norm != root)" in files


def test_copies_of_several_files_show_a_progress_bar():
    """Owner, 2026-12-15: "when copy many files, please show progress bar":
    every copy of several files (Photos save, send and drag; Files send and
    drag) counts on the page's bar."""
    with open(os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone", "kitephone", "pages.py"),
              encoding="utf-8") as f:
        pages = f.read()
    assert pages.count('self.copy_progress("Copying from the phone"') == 3
    assert pages.count('self.copy_progress("Sending to the phone"') == 2
    assert pages.count("each_with(step, [") == 3               # the loops step after each file
    drag = pages[pages.index("class DragOut"):pages.index("class Page")]
    assert drag.count("self.step()") == 2                      # a copy that fails counts as ended too
    assert "if n < 2:" in pages[pages.index("def copy_progress"):pages.index("def show_copy")]


def test_listing_folders_first():
    from kitephone import library
    out = "regular file/12/2/b.txt\ndirectory/4096/1/DCIM\nsymbolic link/9/1/x\nnonsense\ndirectory/0/0/.\n"
    got = library.parse_listing(out, "/sdcard/")
    assert [(e["name"], e["dir"]) for e in got] == [("DCIM", True), ("b.txt", False), ("x", False)]
    assert got[0]["path"] == "/sdcard/DCIM" and got[1]["size"] == 12


def test_ringer_follows_the_phone_at_once(tmp_path, monkeypatch):
    # owner, 2026-12-08: what the phone has was not always what the toggle showed
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.status["aq1serial"] = {"phone": {"battery": 50, "ringer": "normal"}, "ms": 5, "time": 0}
    changed = []
    a.changed = lambda: changed.append(True)
    a.on_event("aq1serial", '{"type":"ringer","mode":"silent"}')
    assert a.status["aq1serial"]["phone"]["ringer"] == "silent" and changed
    # a status read that started before the change does not bring "normal" back
    a.status_done("aq1serial", {"battery": 50, "ringer": "normal"}, 5)
    assert a.status["aq1serial"]["phone"]["ringer"] == "silent"


def test_photo_deleted_from_the_phone_and_its_list():
    from kitephone import library
    adb = LibAdb()
    lib = library.Library(adb, "s", "p")
    assert lib.delete_media({"path": "/sdcard/DCIM/a.jpg"})
    assert ("shell", "rm", "-rf", "--", "/sdcard/DCIM/a.jpg") in adb.calls
    assert any(c[:2] == ("shell", "am") and "file:///sdcard/DCIM/a.jpg" in c[-1] for c in adb.calls)
    assert not lib.delete_media({"path": "/data/system/x"})


def test_notes_forgotten_when_the_shell_starts_again(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.on_event("aq1serial", json.dumps({"type": "posted", "key": "k1", "package": "com.x", "app": "X",
                                        "title": "T", "text": "t"}))
    assert a.notes
    a.watch_notes()
    owner_changed = [sub for sub in a.bus.subs if sub[2] == "NameOwnerChanged"]
    assert owner_changed and owner_changed[0][4] == "org.freedesktop.Notifications"
    a.forget_all_notes()
    assert not a.notes and not a.note_info
    # the next one is a new notification, not a "replace" of an id from before
    a.on_event("aq1serial", json.dumps({"type": "posted", "key": "k1", "package": "com.x", "app": "X",
                                        "title": "T", "text": "again"}))
    assert a.bus.calls[-1][1][1] == 0


def test_streams_move_with_the_connection(tmp_path, monkeypatch):
    a, fake, spawned = connected(tmp_path, monkeypatch)
    a.extras_on("aq1serial", "192.168.1.5:4000")
    old = list(spawned)
    a.extras_moved("aq1serial", "AQ1")
    assert not a.events and not a.clips                          # the Wi-Fi ones end
    assert all(p.signals == [15] for p in old)
    a.extras_moved("aq1serial", "AQ1")                           # nothing running: nothing to do


def test_apps_events_ignored():
    # owner, 2026-12-10: no detection; an older companion's app reports are ignored
    assert companion.parse_event('{"type":"hello","ringer":"normal","apps":{"typing":["com.a"]}}') == {
        "type": "hello", "ringer": "normal", "volume": None, "volume_max": None}
    assert companion.parse_event('{"type":"apps","videos":["com.zhiliaoapp.musically"]}') is None


def test_seek_keys_go_to_the_phone():
    assert status.media_key_args("rewind") == ["cmd", "media_session", "dispatch", "rewind"]
    assert status.media_key_args("fast-forward") == ["cmd", "media_session", "dispatch", "fast-forward"]
    assert status.media_key_args("seek") is None


def test_media_volume_said_and_set():
    # companion 1.0.37: the media volume in hello and in media events, MEDIA to set it
    assert companion.parse_event('{"type":"hello","ringer":"silent","media":7,"mediaMax":15}') ==         {"type": "hello", "ringer": "silent", "volume": 7, "volume_max": 15}
    assert companion.parse_event('{"type":"media","level":0,"max":25}') ==         {"type": "media", "ringer": None, "volume": 0, "volume_max": 25}
    assert companion.parse_event('{"type":"media","level":"x","max":25}')["volume"] is None
    assert companion.volume_args(9) == ["am", "broadcast", "-n", companion.COMMANDS, "-a",
                                        "org.kiteos.phone.companion.MEDIA", "--ei", "level", "9"]
    assert companion.volume_args(-3)[-1] == "0"


# ------------------------------------------------------------ managed sleep
class Ended:
    """A window's process that ended well."""

    def wait_finish(self, res):
        pass

    def get_if_exited(self):
        return True

    def get_exit_status(self):
        return 0


def managed(tmp_path, monkeypatch):
    """A connected phone whose companion is new enough; timers kept as
    (seconds, function, data), not run."""
    a, fake, spawned = connected(tmp_path, monkeypatch)
    timers = []
    monkeypatch.setattr(extras.GLib, "timeout_add", lambda ms, f, *d: timers.append((ms / 1000, f, d)) or 7)
    monkeypatch.setattr(extras.GLib, "timeout_add_seconds", lambda secs, f, *d: timers.append((secs, f, d)) or 8)
    monkeypatch.setattr(extras.GLib, "source_remove", lambda source: True)
    a.extras_on("aq1serial", "192.168.1.5:4000")
    return a, fake, spawned, timers


def bridges(spawned):
    return [p for p in spawned if p.argv[-1] == companion.SCREEN_COMMAND]


def connected_words(fake):
    """(managed_sleep, dark) of the last CONNECTED said to the phone."""
    call = [c for c in fake.calls if len(c) > 5 and c[5] == companion.PACKAGE + ".CONNECTED"][-1]
    return call[call.index("managed_sleep") + 1], call[call.index("dark") + 1]


def test_managed_sleep_bridge(tmp_path, monkeypatch):
    # owner, 2026-12-14: while connected the phone never really sleeps;
    # ScreenBridge darkens it on connect, the companion holds the screen on
    # only while it is dark, and a dark phone sleeps for real when let go
    a, fake, spawned, timers = managed(tmp_path, monkeypatch)
    pid = "aq1serial"
    assert not bridges(spawned) and not a.managed(pid)          # not before the companion's service is on
    a.companion_ok.discard(pid)
    a.link(pid)
    assert not bridges(spawned)                                  # nor with a companion too old for it
    a.unlink(pid, "192.168.1.5:4000")
    a.companion_ok.add(pid)
    a.link(pid)                                                  # linked: its accessibility service is on
    [bridge] = bridges(spawned)
    assert bridge.argv[:5] == ["/fake/adb", "-s", "192.168.1.5:4000", "shell", "-T"]
    assert a.managed(pid) and bridge.stdin.written == []         # nothing said before READY
    assert connected_words(fake) == ("true", "false")
    entry = a.screens[pid]
    a.on_screen_line(pid, entry, "READY")
    assert bridge.stdin.written == [companion.SCREEN_DARK]       # dark at once on connect
    a.on_screen_line(pid, entry, "DARK")
    assert pid in a.dark and connected_words(fake) == ("true", "true")    # the companion holds the screen
    told = len(fake.calls)
    a.on_screen_line(pid, entry, "DARK")
    assert len(fake.calls) == told                               # no change, nothing said
    a.on_screen_line(pid, entry, "LIGHT")                        # the power button on the dark phone
    assert pid not in a.dark and connected_words(fake) == ("true", "false")
    for line in ("ERROR panel nope", "DEBUG display on=true", ""):
        a.on_screen_line(pid, entry, line)                       # logged, or not for us
    assert bridge.stdin.written == [companion.SCREEN_DARK] and not bridge.signals
    a.m_Disconnect(pid)                                          # the phone is let go
    assert bridge.stdin.written[-1] == companion.SCREEN_END and not a.managed(pid)
    assert not bridge.signals                                    # END has its moment first
    [(_secs, stop, data)] = [t for t in timers if t[0] == extras.SCREEN_END_GRACE]
    stop(*data)
    assert bridge.signals == [15]
    told = len(timers)
    a.on_screen_end(pid, entry)                                  # stopped by us: not started again
    assert len(timers) == told and not a.managed(pid)


def test_managed_phone_keeps_its_own_screen_timeout(tmp_path, monkeypatch):
    # owner, 2026-12-14 ("let ScreenBridge time out"): a managed phone's
    # screen timeout is not held at "never" (companion 1.0.42 keeps the app
    # displays awake); one held before the bridge was ready goes back on READY
    a, fake, spawned, timers = managed(tmp_path, monkeypatch)
    pid = "aq1serial"
    a.hold_screen_timeout(pid)                                   # not managed yet: held as before
    assert pid in a.timeout_held
    released = []
    monkeypatch.setattr(a, "release_screen_timeout", lambda p, wait=False, managed=False: released.append((p, managed)))
    a.link(pid)
    entry = a.screens[pid]
    a.on_screen_line(pid, entry, "READY")
    assert released == [(pid, True)]                             # put back although windows may be open
    a.timeout_held.discard(pid)
    a.hold_screen_timeout(pid)                                   # managed: the phone keeps its own
    assert pid not in a.timeout_held


def test_managed_sleep_moves_with_the_connection_and_comes_back(tmp_path, monkeypatch):
    a, fake, spawned, timers = managed(tmp_path, monkeypatch)
    pid = "aq1serial"
    a.link(pid)
    [old] = bridges(spawned)
    old_entry = a.screens[pid]
    a.on_screen_line(pid, old_entry, "READY")
    a.on_screen_line(pid, old_entry, "DARK")
    a.extras_moved(pid, "AQ1")                                   # Wi-Fi to the cable: the old bridge just goes
    assert old.signals == [15] and old.stdin.written == [companion.SCREEN_DARK] and not a.managed(pid)
    assert pid in a.dark                                         # no END: the phone stays dark
    monkeypatch.setattr(a, "serial_of", lambda p: "AQ1")
    a.extras_on(pid, "AQ1")
    new = bridges(spawned)[-1]
    assert new is not old and new.argv[2] == "AQ1" and a.managed(pid)
    told = len(timers)
    a.on_screen_end(pid, old_entry)                              # the old one's end changes nothing
    assert len(timers) == told and a.managed(pid)
    # the new one ends by itself (the companion updated, a hiccup): not dark
    # any more, and started again after a while
    a.on_screen_end(pid, a.screens[pid])
    assert not a.managed(pid) and pid not in a.dark and connected_words(fake)[1] == "false"
    secs, again, data = timers[-1]
    assert secs == extras.STREAM_RESTART
    again(*data)
    assert len(bridges(spawned)) == 3 and a.managed(pid)


def test_managed_sleep_around_the_phone_screen_and_protected_videos(tmp_path, monkeypatch):
    a, fake, spawned, timers = managed(tmp_path, monkeypatch)
    pid, serial = "aq1serial", "192.168.1.5:4000"
    a.link(pid)
    [bridge] = bridges(spawned)
    entry = a.screens[pid]
    # the phone's own screen in a window: left lit on READY, dark when it closes
    m = ag.Session(pid, sessions.SCREEN, "Phone", serial)
    m.started = ag.time.monotonic() - 60
    a.sessions[(pid, sessions.SCREEN)] = m
    a.on_screen_line(pid, entry, "READY")
    assert bridge.stdin.written == []
    a.on_session_end(Ended(), None, m)
    assert bridge.stdin.written == [companion.SCREEN_DARK]       # locked and dark again
    # a protected video goes to the phone's screen (lit) and comes back (dark)
    state = {"input": "      2: name=a27a87b com.tt/com.tt.Main, id=1, displayId=65, inputConfig=DROP_INPUT | "
                      "SENSITIVE_FOR_PRIVACY, alpha=1, applicationInfo.name=ActivityRecord{1 u0 com.tt/.Main t751}, x"}

    def run(*args, serial=None, timeout=20, binary=False):
        fake.calls.append((serial,) + args)
        if args[:2] == ("shell", "dumpsys input"):
            return 0, state["input"], ""
        return 0, "", ""
    fake.run = run
    a.focus = lambda p, pkg: True
    t = ag.Session(pid, "com.tt", "TikTok", serial)
    a.sessions[(pid, "com.tt")] = t
    a.to_phone(pid, "com.tt")
    assert t.on_phone is not None and bridge.stdin.written[-1] == companion.SCREEN_LIGHT
    _secs, check, data = timers[-1]
    state["input"] = state["input"].replace("inputConfig=DROP_INPUT | SENSITIVE_FOR_PRIVACY", "inputConfig=0x0")
    check(*data)
    assert t.on_phone is None and bridge.stdin.written[-1] == companion.SCREEN_DARK
    # a window closed while its app is on the phone's screen: dark again too
    said = len(bridge.stdin.written)
    t.on_phone = {"task": 751, "display": 65, "since": ag.time.monotonic()}
    t.started = ag.time.monotonic() - 60
    a.on_session_end(Ended(), None, t)
    assert bridge.stdin.written[said:] == [companion.SCREEN_DARK]


def test_no_screen_off_from_windows_while_managed(tmp_path, monkeypatch):
    # scrcpy switches the panel on again when it ends: while ScreenBridge runs
    # the phone's sleep, windows do not ask for "turn the screen off"
    a, fake, spawned = connected(tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr(ag.sessions, "scrcpy_args", lambda *args, **kw: asked.append(kw["screen_off"]) or ["x"])
    monkeypatch.setattr(ag.sessions, "mirror_args", lambda *args, **kw: asked.append(kw["screen_off"]) or ["x"])
    monkeypatch.setattr(ag.sessions, "screen", lambda: (1.0, None))
    monkeypatch.setattr(ag.sessions, "new_display", lambda *args, **kw: (None, None))
    monkeypatch.setattr(ag.sessions, "scrcpy_env", lambda *args, **kw: {})
    monkeypatch.setattr(ag.adbmod, "tool", lambda name: "/fake/" + name)
    monkeypatch.setattr(a, "own_window_for", lambda codec: False)
    monkeypatch.setattr(a, "stream_settings", lambda pid: {})

    class Launcher:
        @staticmethod
        def new(flags):
            return Launcher()

        def set_environ(self, env):
            pass

        def spawnv(self, argv):
            raise ag.GLib.Error("not in the tests")
    monkeypatch.setattr(ag.Gio, "SubprocessLauncher", Launcher)
    pid, serial = "aq1serial", "192.168.1.5:4000"
    a.settings["screen_off"] = True
    app = ag.Session(pid, "com.x", "X", serial)
    mirror = ag.Session(pid, sessions.SCREEN, "Phone", serial)
    a.spawn(app)
    a.spawn(mirror)
    assert asked == [True, True]                                 # not managed: as the setting says
    a.screens[pid] = {"proc": FakeProc(), "serial": serial, "stdin": None, "ready": True}
    a.spawn(app)
    a.spawn(mirror)
    assert asked[2:] == [False, False]


def test_sending_never_replaces_a_file_on_the_phone(tmp_path):
    """adb push writes over a file of that name, and a phone has no Undo."""
    import subprocess
    from kitephone import library
    phone = tmp_path / "it's a phone"
    phone.mkdir()
    pushed = []

    class Phone:
        """Its shell is a real one here."""

        def run(self, *args, serial=None, timeout=20, binary=False):
            if args[0] == "push":
                pushed.append(args[2])
                return 0, "", ""
            if args[1] == "am":
                return 0, "", ""
            done = subprocess.run(["sh", "-c", " ".join(args[1:])], capture_output=True, text=True)
            return done.returncode, done.stdout, done.stderr

    lib = library.Library(Phone(), "s", "p")
    for n in ("photo.jpg", "photo (2).jpg", "folder"):
        (phone / n).write_text("theirs")
    for name in ("photo.jpg", "new one.jpg", "folder", "$(reboot) `x`.txt"):
        here = tmp_path / "here" / name
        here.parent.mkdir(exist_ok=True)
        here.write_text("mine")
        assert lib.push(str(here), str(phone))
    assert [os.path.basename(p) for p in pushed] == ["photo (3).jpg", "new one.jpg", "folder (2)", "$(reboot) `x`.txt"]
    assert all(os.path.dirname(p) == str(phone) for p in pushed)
    gone = LibAdb(runs={("shell",): (1, "", "error: device offline")})
    assert library.Library(gone, "s", "p").push(str(here)) is False
    assert not [c for c in gone.calls if c[0] == "push"]
