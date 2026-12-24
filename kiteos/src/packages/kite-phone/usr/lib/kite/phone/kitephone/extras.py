"""What the phone shares with KiteOS beyond its apps' windows (owner,
2026-12-08), for the phone agent (agent.Agent takes these in):

- Its notifications, as KiteOS notifications. The companion (1.0.27+) is a
  notification listener; while the phone is connected the agent holds its
  events stream open (`adb exec-out content read --uri .../events`, one
  JSON line per notification posted or gone) and shows each through the
  shell's notification server. A click opens the app here; its buttons
  (those needing no typing) press the phone's; closing it here closes it on
  the phone; one gone on the phone goes here too. Those already in the
  phone's tray when it connects (companion 1.0.44+, marked "earlier"; owner,
  2026-12-15) go quietly into the notification list with the phone's own
  time (the shell's x-kite-quiet and x-kite-time hints): no cards.
- The clipboard, both ways. The companion's ClipBridge runs as adb's shell
  (only the app in front, or the shell, may read Android's clipboard) and
  says when the phone's clipboard changes; `wl-paste --watch` says when this
  computer's does. Text only. What one side was given is not sent back; a
  password manager's copy ("sensitive") stays here.
- Ring, vibrate or silent (a plain mute, not Do Not Disturb), set from the
  Phone app through the phone's shell (`cmd audio set-ringer-mode`).
- Managed sleep (owner, 2026-12-14; companion 1.0.41+): while the phone is
  linked it never really sleeps. The companion's ScreenBridge runs as adb's
  shell and turns every sleep Android would take (its screen timeout, the
  power button) into a locked phone with its panel off that stays awake, so
  the windows here keep working. To the owner it is the phone's usual sleep.

Battery: all of it waits for events. While the phone is connected there is
one idle `adb exec-out` for the companion's events (notifications, with the
"notifications" setting on, and each change of the ringer), one idle `adb
shell` with the bridge on the phone, and one idle `wl-paste --watch` here
(those two only with "clipboard" on), and one idle `adb shell` with
ScreenBridge (while the companion's service is on); nothing runs while no
phone is connected.
"""
import base64
import binascii
import hashlib
import os
import sys
import threading
from html import escape

from gi.repository import Gio, GLib

from . import companion, registry, sessions

NOTIFY = ("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications")
DISMISSED = 2               # NotificationClosed's reason when the person closed it
NOTES_KEPT = 200            # notifications remembered here (to update, close or answer them)
# a copy here waits for this long before it goes to the phone (several
# changes in a row, as some apps make, send only the last)
CLIP_SETTLE_MS = 150
# one line each time: "C <base64>" for text, "N" for nothing or a password
# manager's copy (CLIPBOARD_STATE sensitive), which stays here
WATCH_COMMAND = ('if [ "$CLIPBOARD_STATE" = data ]; then printf "C "; base64 -w 0; echo; else echo N; fi')
# ScreenBridge, when it ended by itself, is started again after this many seconds
STREAM_RESTART = 30
# END reaches ScreenBridge, which puts a dark phone to sleep for real; its adb
# is stopped this many seconds after
SCREEN_END_GRACE = 1.5


def picture_dir():
    base = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return os.path.join(base, "kite", "phone-notes")


def note_body(text):
    """A notification's words for the shell's body (it takes simple markup)."""
    return escape(text or "", quote=False)


def note_actions(event):
    """The shell's action list for a posted event: "default" (a click opens
    the app here), then its buttons by index."""
    out = ["default", "Open"]
    for a in event.get("actions") or []:
        out += ["press-%d" % a["index"], a["title"]]
    return out


class PhoneExtras:
    """Mixed into agent.Agent: notifications, clipboard and ringer."""

    def init_extras(self):
        self.companion_ok = set()     # phones whose companion is 1.0.27+ (this connection)
        self.events = {}              # phone id -> the companion's events stream
        self.notes = {}               # (phone id, key) -> notification id here
        self.note_info = {}           # notification id -> {"phone", "key", "package", "picture"}
        self.note_sub = []            # the shell's ActionInvoked / NotificationClosed subscriptions
        self.clips = {}               # phone id -> the clipboard bridge on the phone
        self.clip_watch = None        # wl-paste --watch, this computer's clipboard
        self.clip_last = None         # the text last shared (either way): not sent back
        self.clip_pending = None      # (text, GLib source) waiting to go to the phone
        self.ringer_known = {}        # phone id -> its ringer as the events stream last said
        self.volume_known = {}        # phone id -> (media volume, its max) as the events stream last said
        self.screens = {}             # phone id -> its ScreenBridge (managed sleep)
        self.dark = set()             # phones ScreenBridge has dark now

    # ------------------------------------------------------------ helpers
    @staticmethod
    def spawn_lines(argv, env, stdin=False):
        """A process whose output is read line by line (and, with STDIN,
        written to): (proc, its output as a Gio.DataInputStream)."""
        flags = Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
        if stdin:
            flags |= Gio.SubprocessFlags.STDIN_PIPE
        launcher = Gio.SubprocessLauncher.new(flags)
        launcher.set_environ(["%s=%s" % kv for kv in env.items()])
        proc = launcher.spawnv(argv)
        return proc, Gio.DataInputStream.new(proc.get_stdout_pipe())

    def read_lines(self, stream, on_line, on_end):
        """ON_LINE(text) for each line, ON_END() once the stream ends."""
        def got(src, res):
            try:
                line, _n = src.read_line_finish_utf8(res)
            except GLib.Error:
                line = None
            if line is None:
                on_end()
                return
            on_line(line)
            src.read_line_async(GLib.PRIORITY_DEFAULT, None, got)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, got)

    @staticmethod
    def stop_proc(entry):
        if entry:
            entry["stopping"] = True
            try:
                entry["proc"].send_signal(15)
            except (GLib.Error, AttributeError):
                pass

    # ----------------------------------------------------- the connection
    def extras_on(self, phone_id, serial):
        """The phone's companion is new enough and the phone is connected:
        what the settings ask for, now (main loop)."""
        if self.serial_of(phone_id) != serial:
            return
        self.companion_ok.add(phone_id)
        # the events stream runs while the phone is connected: the ringer
        # comes on it; notifications only with the listener allowed
        self.events_on(phone_id, serial)
        if self.settings.get("clipboard", True):
            self.clip_on(phone_id, serial)
        if phone_id in self.linked:
            self.screen_on(phone_id, serial)    # linked already (the connection moved); else link starts it

    def extras_moved(self, phone_id, serial):
        """The phone's connection moved to SERIAL: its streams that ran on
        the other one end (they start again on this one: extras_on)."""
        if (self.events.get(phone_id) or {}).get("serial") not in (None, serial):
            self.events_off(phone_id)
        if (self.clips.get(phone_id) or {}).get("serial") not in (None, serial):
            self.clip_off(phone_id)
        if (self.screens.get(phone_id) or {}).get("serial") not in (None, serial):
            self.screen_off(phone_id, let_go=False)     # the new connection's bridge takes over (extras_on)

    def extras_off(self, phone_id):
        """The phone went: its streams end (their adb ends with it anyway)."""
        self.companion_ok.discard(phone_id)
        self.ringer_known.pop(phone_id, None)
        self.volume_known.pop(phone_id, None)
        self.events_off(phone_id)
        self.clip_off(phone_id)
        self.screen_off(phone_id)

    def extras_setting(self, name, on):
        """A setting changed: at once, for the phones connected now."""
        for pid in list(self.live):
            serial = self.serial_of(pid)
            if not serial:
                continue
            if name == "notifications":
                threading.Thread(target=self.adb.run, args=("shell", *companion.listener_args(on)),
                                 kwargs={"serial": serial, "timeout": 15}, daemon=True).start()

            elif name == "clipboard" and pid in self.companion_ok:
                (self.clip_on(pid, serial) if on else self.clip_off(pid))
            elif name == "vibrate":
                self.renew_link(pid)        # the companion hears it with the next word

    # ------------------------------------------------------- notifications
    def events_on(self, phone_id, serial):
        if phone_id in self.events:
            return
        argv = [self.adb.path, "-s", serial, "exec-out", "content", "read", "--uri", companion.EVENTS_URI]
        try:
            proc, stream = self.spawn_lines(argv, self.adb.env)
        except GLib.Error:
            return
        entry = {"proc": proc, "serial": serial}
        self.events[phone_id] = entry
        self.watch_notes()
        self.read_lines(stream, lambda line: self.on_event(phone_id, line),
                        lambda: self.on_events_end(phone_id, entry))

    def events_off(self, phone_id):
        self.ringer_known.pop(phone_id, None)
        self.volume_known.pop(phone_id, None)
        self.stop_proc(self.events.pop(phone_id, None))

    def on_events_end(self, phone_id, entry):
        if self.events.get(phone_id) is entry and not entry.get("stopping"):
            del self.events[phone_id]
            # it ended by itself with the phone still there (the companion
            # was updated, a hiccup): again in a while, not in a loop
            def again():
                serial = self.serial_of(phone_id)
                if serial and phone_id in self.companion_ok:
                    self.events_on(phone_id, serial)
                return False
            GLib.timeout_add_seconds(30, again)

    def on_event(self, phone_id, line):
        event = companion.parse_event(line)
        if not event:
            return
        if event["type"] in ("hello", "ringer", "media"):
            self.ringer_now(phone_id, event["ringer"])
            self.volume_now(phone_id, event.get("volume"), event.get("volume_max"))
            return
        if event["type"] == "removed":
            nid = self.notes.pop((phone_id, event["key"]), None)
            if nid:
                self.close_note(nid)
            return
        self.show_note(phone_id, event)

    def show_note(self, phone_id, event):
        if not self.bus:
            return
        key = (phone_id, event["key"])
        replaces = self.notes.get(key, 0)
        icon = os.path.join(registry.icons_dir(phone_id), event["package"] + ".png")
        hints = {"category": GLib.Variant("s", "im.received")}
        entry = sessions.app_id(phone_id, event["package"])
        if os.path.isfile(sessions.desktop_path(phone_id, event["package"])):
            hints["desktop-entry"] = GLib.Variant("s", entry)
        picture = self.note_picture(phone_id, event)
        if picture:
            hints["image-path"] = GLib.Variant("s", picture)
        if event.get("earlier"):
            # already in the phone's tray when it connected: into the list
            # only, at the time it came to the phone
            hints["x-kite-quiet"] = GLib.Variant("b", True)
            if event.get("when", 0) > 0:
                hints["x-kite-time"] = GLib.Variant("d", event["when"] / 1000.0)
        summary = event["title"] or event["app"]
        args = GLib.Variant("(susssasa{sv}i)", (event["app"], replaces,
                                                 icon if os.path.isfile(icon) else "phone",
                                                 summary, note_body(event["text"]),
                                                 note_actions(event), hints, -1))

        def done(conn, res):
            try:
                nid = conn.call_finish(res).unpack()[0]
            except GLib.Error:
                return
            self.notes[key] = nid
            self.note_info[nid] = {"phone": phone_id, "key": event["key"], "package": event["package"],
                                   "picture": picture}
            self.trim_notes()
        self.bus.call(*NOTIFY, "Notify", args, GLib.VariantType.new("(u)"),
                      Gio.DBusCallFlags.NONE, 5000, None, done)

    def note_picture(self, phone_id, event):
        """The sender's picture (a contact's photo) as a file the shell can show."""
        if not event.get("picture"):
            return None
        try:
            png = base64.b64decode(event["picture"], validate=True)
        except (binascii.Error, ValueError):
            return None
        if not companion.good_png(png):
            return None
        folder = picture_dir()
        name = hashlib.sha1(("%s\0%s" % (phone_id, event["key"])).encode()).hexdigest() + ".png"
        path = os.path.join(folder, name)
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            with open(path + ".tmp", "wb") as f:
                f.write(png)
            os.replace(path + ".tmp", path)
        except OSError:
            return None
        return path

    def close_note(self, nid):
        if self.bus:
            self.bus.call(*NOTIFY, "CloseNotification", GLib.Variant("(u)", (nid,)), None,
                          Gio.DBusCallFlags.NONE, 5000, None, None)
        self.forget_note(nid)

    def forget_note(self, nid):
        info = self.note_info.pop(nid, None)
        if not info:
            return None
        if self.notes.get((info["phone"], info["key"])) == nid:
            del self.notes[(info["phone"], info["key"])]
        if info.get("picture"):
            try:
                os.unlink(info["picture"])
            except OSError:
                pass
        return info

    def forget_all_notes(self):
        for nid in list(self.note_info):
            self.forget_note(nid)
        self.notes.clear()

    def trim_notes(self):
        while len(self.note_info) > NOTES_KEPT:
            self.forget_note(next(iter(self.note_info)))

    def watch_notes(self):
        """Hear what is done with the phone's notifications here."""
        if self.note_sub or not self.bus:
            return
        for name in ("ActionInvoked", "NotificationClosed"):
            self.note_sub.append(self.bus.signal_subscribe(
                None, NOTIFY[2], name, NOTIFY[1], None, Gio.DBusSignalFlags.NONE, self.on_note_signal))
        # the shell started again: its ids start again too, and ours would
        # replace other apps' notifications (found 2026-12-08)
        self.note_sub.append(self.bus.signal_subscribe(
            "org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", "/org/freedesktop/DBus",
            NOTIFY[0], Gio.DBusSignalFlags.NONE, lambda *_a: self.forget_all_notes()))

    def on_note_signal(self, _conn, _sender, _path, _iface, name, params):
        values = params.unpack()
        nid = values[0]
        info = self.note_info.get(nid)
        if not info:
            return
        serial = self.serial_of(info["phone"])
        if name == "ActionInvoked":
            what = values[1]
            if what == "default":
                if info["package"] and any(a.get("package") == info["package"]
                                           for a in self.reg.apps(info["phone"])):
                    try:
                        self.m_LaunchApp(info["phone"], info["package"])
                    except Exception:
                        pass
            elif what.startswith("press-") and serial:
                args = companion.press_args(info["key"], int(what[6:]))
                threading.Thread(target=self.adb.run, args=("shell", *args),
                                 kwargs={"serial": serial, "timeout": 15}, daemon=True).start()
            return
        # closed: by the person (gone from the phone too), timed out (it
        # stays on the phone and in the list here), or by us
        reason = values[1]
        if reason == DISMISSED and serial:
            args = companion.dismiss_args(info["key"])
            threading.Thread(target=self.adb.run, args=("shell", *args),
                             kwargs={"serial": serial, "timeout": 15}, daemon=True).start()
        if reason == DISMISSED:
            self.forget_note(nid)

    # ----------------------------------------------------------- clipboard
    def clip_on(self, phone_id, serial):
        if phone_id in self.clips:
            return
        argv = [self.adb.path, "-s", serial, "shell", "-T", companion.CLIP_COMMAND]
        try:
            proc, stream = self.spawn_lines(argv, self.adb.env, stdin=True)
        except GLib.Error:
            return
        entry = {"proc": proc, "serial": serial, "stdin": proc.get_stdin_pipe(), "ready": False}
        self.clips[phone_id] = entry
        self.read_lines(stream, lambda line: self.on_clip_line(phone_id, entry, line),
                        lambda: self.on_clip_end(phone_id, entry))
        self.clip_watch_on()

    def clip_off(self, phone_id):
        self.stop_proc(self.clips.pop(phone_id, None))
        if not self.clips:
            self.clip_watch_off()

    def on_clip_end(self, phone_id, entry):
        if self.clips.get(phone_id) is entry and not entry.get("stopping"):
            del self.clips[phone_id]
            if not self.clips:
                self.clip_watch_off()

            def again():
                serial = self.serial_of(phone_id)
                if serial and phone_id in self.companion_ok and self.settings.get("clipboard", True):
                    self.clip_on(phone_id, serial)
                return False
            GLib.timeout_add_seconds(30, again)

    def on_clip_line(self, phone_id, entry, line):
        what = companion.parse_clip_line(line)
        if not what:
            return
        kind, value = what
        if kind == "ready":
            entry["ready"] = True
        elif kind == "clip" and value != self.clip_last:
            # the phone copied: here too
            self.clip_last = value
            self.set_local_clip(value)

    def set_local_clip(self, text):
        try:
            launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE |
                                                  Gio.SubprocessFlags.STDOUT_SILENCE |
                                                  Gio.SubprocessFlags.STDERR_SILENCE)
            proc = launcher.spawnv(["wl-copy", "--type", "text/plain;charset=utf-8"])
            proc.communicate_utf8_async(text, None, None, None)
        except GLib.Error:
            pass

    def clip_watch_on(self):
        """This computer's clipboard, while a phone shares it: wl-paste runs
        the little command each time it changes (only then)."""
        if self.clip_watch:
            return
        argv = ["wl-paste", "--no-newline", "--type", "text/plain;charset=utf-8", "--watch",
                "sh", "-c", WATCH_COMMAND]
        try:
            proc, stream = self.spawn_lines(argv, dict(os.environ))
        except GLib.Error:
            return
        entry = {"proc": proc, "first": True}
        self.clip_watch = entry
        self.read_lines(stream, lambda line: self.on_local_clip(entry, line),
                        lambda: self.on_watch_end(entry))

    def clip_watch_off(self):
        entry, self.clip_watch = self.clip_watch, None
        self.stop_proc(entry)
        if self.clip_pending:
            GLib.source_remove(self.clip_pending[1])
            self.clip_pending = None

    def on_watch_end(self, entry):
        if self.clip_watch is entry and not entry.get("stopping"):
            self.clip_watch = None

    def on_local_clip(self, entry, line):
        what = companion.parse_clip_line(line)
        if entry.pop("first", False):
            # what was copied before the phone connected: not sent (it
            # would overwrite what the phone has with something old)
            if what and what[0] == "clip":
                self.clip_last = self.clip_last or what[1]
            return
        if not what or what[0] != "clip" or what[1] == self.clip_last:
            return
        if self.clip_pending:
            GLib.source_remove(self.clip_pending[1])

        def send():
            text = self.clip_pending[0]
            self.clip_pending = None
            if text == self.clip_last:
                return False
            self.clip_last = text
            line = companion.clip_line(text)
            if not line:
                return False
            for c in self.clips.values():
                try:
                    c["stdin"].write_bytes(GLib.Bytes.new(line.encode("ascii")), None)
                    c["stdin"].flush(None)
                except GLib.Error:
                    pass
            return False
        self.clip_pending = (what[1], GLib.timeout_add(CLIP_SETTLE_MS, send))

    # -------------------------------------------------------- managed sleep
    def screen_on(self, phone_id, serial):
        """Managed sleep (owner, 2026-12-14): while the phone is linked it
        never really sleeps; ScreenBridge, one idle `adb shell` per phone,
        makes every sleep Android would take a locked phone with its panel
        off that stays awake. The phone goes dark as soon as the bridge is
        up (on_screen_line)."""
        if phone_id in self.screens:
            return
        argv = [self.adb.path, "-s", serial, "shell", "-T", companion.SCREEN_COMMAND]
        try:
            proc, stream = self.spawn_lines(argv, self.adb.env, stdin=True)
        except GLib.Error:
            return
        entry = {"proc": proc, "serial": serial, "stdin": proc.get_stdin_pipe(), "ready": False}
        self.screens[phone_id] = entry
        self.read_lines(stream, lambda line: self.on_screen_line(phone_id, entry, line),
                        lambda: self.on_screen_end(phone_id, entry))

    def screen_off(self, phone_id, let_go=True):
        """The phone is let go: END at once (a dark phone sleeps for real;
        on the way out adb is stopped soon after, so it is written now),
        then the bridge goes. LET_GO False: only the bridge goes (the
        connection moved; the next one's bridge carries on)."""
        if let_go:
            self.dark.discard(phone_id)
        entry = self.screens.pop(phone_id, None)
        if not entry:
            return
        entry["stopping"] = True
        if not let_go:
            self.stop_proc(entry)
            return
        self.screen_write(entry, companion.SCREEN_END)

        def stop():
            self.stop_proc(entry)
            return False
        GLib.timeout_add(int(SCREEN_END_GRACE * 1000), stop)

    @staticmethod
    def screen_write(entry, word):
        try:
            entry["stdin"].write_bytes(GLib.Bytes.new(word.encode("ascii")), None)
            entry["stdin"].flush(None)
        except (GLib.Error, AttributeError):
            pass

    def screen_say(self, phone_id, word):
        """DARK or LIGHT to the phone's ScreenBridge (none, or not ready
        yet: nothing)."""
        entry = self.screens.get(phone_id)
        if entry and entry["ready"]:
            self.screen_write(entry, word)

    def managed(self, phone_id):
        """ScreenBridge runs this phone's sleep now."""
        return phone_id in self.screens

    def on_screen_line(self, phone_id, entry, line):
        if self.screens.get(phone_id) is not entry:
            return
        what = companion.parse_screen_line(line)
        if not what:
            return
        kind, value = what
        if kind == "ready":
            entry["ready"] = True
            # a timeout held for windows opened before the bridge came: the
            # phone's own back (ScreenBridge keeps the app displays awake now)
            if phone_id in self.timeout_held:
                self.release_screen_timeout(phone_id, managed=True)
            # dark at once when the computer connects (owner, 2026-12-14),
            # unless its own screen is shown here
            if (phone_id, sessions.SCREEN) not in self.sessions:
                self.screen_say(phone_id, companion.SCREEN_DARK)
        elif kind == "dark" and phone_id not in self.dark:
            self.dark.add(phone_id)
            self.renew_link(phone_id)       # the companion holds the screen on only while it is dark
        elif kind == "light" and phone_id in self.dark:
            self.dark.discard(phone_id)
            self.renew_link(phone_id)
        elif kind == "error":
            print("kite-phoned: screen:", value, file=sys.stderr, flush=True)

    def on_screen_end(self, phone_id, entry):
        if self.screens.get(phone_id) is not entry or entry.get("stopping"):
            return
        # it ended by itself with the phone still there (the companion was
        # updated, a hiccup): not dark any more; again in a while, not in a loop
        del self.screens[phone_id]
        if phone_id in self.dark:
            self.dark.discard(phone_id)
            self.renew_link(phone_id)

        def again():
            serial = self.serial_of(phone_id)
            if serial and phone_id in self.companion_ok and phone_id in self.linked:
                self.screen_on(phone_id, serial)
            return False
        GLib.timeout_add_seconds(STREAM_RESTART, again)

    # --------------------------------------------------------------- ringer
    def ringer_now(self, phone_id, mode):
        """The phone said its ringer (changed there or from here): in the
        status the Phone app reads, at once."""
        if not mode:
            return
        self.ringer_known[phone_id] = mode
        known = self.status.get(phone_id)
        if known and known.get("phone") is not None and known["phone"].get("ringer") != mode:
            known["phone"]["ringer"] = mode
            self.changed()

    # --------------------------------------------------------------- media volume
    def volume_now(self, phone_id, level, top):
        """The phone said its media volume (owner, 2026-12-10: the volume from
        the Phone app): in the status the Phone app reads, at once."""
        if level is None or not top or top <= 0:
            return
        now = (min(max(level, 0), top), top)
        if self.volume_known.get(phone_id) == now:
            return
        self.volume_known[phone_id] = now
        self.changed()

    def m_SetVolume(self, phone_id, level):
        """The slider: the phone's media volume, now, while phone windows are
        open too (the level from before they opened comes back when they
        close)."""
        self.need_phone(phone_id)
        serial = self.serial_of(phone_id)
        if not serial:
            raise self.failure("NotConnected", "The phone is not connected.")
        known = self.volume_known.get(phone_id)
        if not known:
            raise self.failure("NoVolume", "The phone has not said its volume yet.")
        try:
            level = min(max(int(level), 0), known[1])
        except ValueError:
            raise self.failure("BadVolume", "A volume is a number.")
        self.volume_known[phone_id] = (level, known[1])

        def work():
            rc, out, _err = self.adb.run("shell", *companion.volume_args(level), serial=serial, timeout=15)
            if rc != 0 or "result=1" not in out:
                GLib.idle_add(lambda: (self.message("error", "The phone did not change its volume."), False)[1])
        threading.Thread(target=work, daemon=True).start()

    def m_SetRinger(self, phone_id, mode):
        self.need_phone(phone_id)
        serial = self.serial_of(phone_id)
        if not serial:
            raise self.failure("NotConnected", "The phone is not connected.")
        if mode not in companion.RINGER_MODES:
            raise self.failure("BadMode", "Ring, vibrate or silent.")

        def work():
            rc, out, err = self.adb.run("shell", *companion.ringer_args(mode), serial=serial, timeout=15)
            if rc != 0 or "rror" in out + err:
                GLib.idle_add(lambda: (self.message("error", "The phone did not change its ringer."), False)[1])
            # read the phone again, so the Phone app shows what it is now
            self.status_worker(phone_id, serial)
        self.status.get(phone_id, {}).pop("time", None)
        threading.Thread(target=work, daemon=True).start()
