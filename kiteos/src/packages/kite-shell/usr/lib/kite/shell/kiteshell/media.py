"""Volume and screen brightness: the one place in the shell that reads and
sets them.

    from kiteshell import media
    vol = media.volume()          # one object for the whole process
    vol.available                 # False without a sound server (or pactl)
    vol.percent                   # 0-100
    vol.muted, vol.mic_muted
    vol.set_percent(40); vol.step(-5); vol.toggle_mute(); vol.toggle_mic_mute()
    handler = vol.connect("changed", callback)     # callback(obj)
    vol.disconnect(handler)                        # do this when you go off screen

    light = media.brightness()    # the same shape; `available` is False on a
                                  # computer without a backlight, `muted` and
                                  # `mic_muted` are always False

Volume goes through `pactl` (PipeWire's pulse server). Brightness is read from
/sys/class/backlight and set through logind's SetBrightness (no permission on
the file needed), else by writing the file (a udev rule makes it group-writable;
a test directory is always written), else with `brightnessctl`.

Battery: nothing here runs on a timer. Outside changes are heard by events,
and only while somebody is connected to `changed`: one `pactl subscribe`
process for the volume, one file monitor (inotify) for the brightness. When
the last listener disconnects, the process is stopped and the monitor
cancelled. Connect while you are on screen, disconnect when you leave.

Other parts of the shell that follow the sound server share that one process
rather than starting their own (the "microphone in use" sign,
kiteshell/privacy.py):

    handle = vol.watch_events(callback)   # callback(event, facility) for each
                                          # line ("new", "source-output");
                                          # ("gone", "server") when the server
                                          # went, ("new", "server") when it
                                          # is followed (again)
    vol.unwatch_events(handle)

KITE_BACKLIGHT_DIR points tests at a fake /sys/class/backlight.
"""
import atexit
import os
import re
import shutil
import subprocess

from gi.repository import Gio, GLib, GObject

READ_TIMEOUT_S = 2      # a sound server that does not answer must not hold the shell
BACKLIGHT_DIR = "/sys/class/backlight"
# Which backlight to use when a computer has several: the kernel's own order
# of preference (systemd and brightnessctl use the same).
BACKLIGHT_TYPES = ("firmware", "platform", "raw")
SETTLE_MS = 40          # several events for one change (sink + server + card) become one read
OWN_SET_MS = 300        # a read this soon after our own change may still show the old value
RETRY_MS = 2000         # the sound server went away: look once more, then wait to be asked
RETRY_MAX_MS = 60000    # ... but while watch_events() hooks follow it, keep looking, doubling up to this


# ------------------------------------------------------------ pure logic --

def clamp(n, low=0, high=100):
    try:
        n = int(round(float(n)))
    except (TypeError, ValueError):
        return low
    return max(low, min(high, n))


def parse_volume(text):
    """The loudest channel's percentage in `pactl get-sink-volume`'s printout
    ("Volume: front-left: 26214 /  40% / -23.88 dB, ..."), or None."""
    found = [int(p) for p in re.findall(r"/\s*(\d+)%", text or "")]
    if not found:
        return None
    return max(found)


def parse_mute(text):
    """`pactl get-sink-mute`'s printout ("Mute: yes"): True, False or None."""
    m = re.search(r"Mute:\s*(\w+)", text or "")
    if not m:
        return None
    return m.group(1).lower() in ("yes", "true", "1")


def parse_event(line):
    """A line of `pactl subscribe` ("Event 'change' on sink #53"):
    (what happened, on what) or None."""
    m = re.match(r"\s*Event '([\w-]+)' on ([\w-]+)", line or "")
    return (m.group(1), m.group(2)) if m else None


def event_matters(line):
    """Does this `pactl subscribe` line mean the volume, a mute or the default
    device may have changed?"""
    event = parse_event(line)
    return bool(event) and event[1] in ("sink", "source", "server")


def parse_channels(text):
    """[("front-left", 60), ...] of `pactl get-sink-volume`."""
    return [(name, int(pc)) for name, pc in re.findall(r"([a-z][a-z0-9-]*): +\d+ +/ +(\d+)%", (text or "").split("\x1e")[0])]


def parse_state(text):
    """The printout of STATE_SCRIPT: {'percent', 'muted', 'mic_muted'}, or None
    when there is no sink to read (no sound server)."""
    parts = (text or "").split("\x1e")
    percent = parse_volume(parts[0])
    if percent is None:
        return None
    muted = parse_mute(parts[1]) if len(parts) > 1 else None
    mic = parse_mute(parts[2]) if len(parts) > 2 else None
    return {"percent": clamp(percent), "muted": bool(muted), "mic_muted": bool(mic)}


def stepped(percent, delta):
    """PERCENT moved by DELTA, landing on a multiple of |DELTA| (so 43 % and
    +5 give 45 %, not 48 %), inside 0-100."""
    size = abs(int(delta)) or 1
    if delta > 0:
        return clamp((percent // size + 1) * size)
    return clamp(-((-percent) // size + 1) * size)


def pick_backlight(devices):
    """DEVICES: [(name, type)]. The one to use: firmware before platform
    before raw, then by name; None when there is none."""
    def rank(dev):
        kind = dev[1] if dev[1] in BACKLIGHT_TYPES else None
        return (BACKLIGHT_TYPES.index(kind) if kind else len(BACKLIGHT_TYPES), dev[0])
    ranked = sorted(devices, key=rank)
    return ranked[0][0] if ranked else None


def to_percent(raw, top):
    if top <= 0:
        return 0
    return clamp(100.0 * raw / top)


def to_raw(percent, top):
    """The value to write for PERCENT; never 0, which turns many panels off."""
    return max(1, min(top, int(round(top * clamp(percent) / 100.0))))


def read_number(path):
    try:
        with open(path) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def find_backlight(folder=None):
    """(directory of the backlight to use, its max_brightness) or (None, 0)."""
    folder = folder or os.environ.get("KITE_BACKLIGHT_DIR") or BACKLIGHT_DIR
    devices = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None, 0
    for name in names:
        top = read_number(os.path.join(folder, name, "max_brightness"))
        if not top or top <= 0 or read_number(os.path.join(folder, name, "brightness")) is None:
            continue
        try:
            with open(os.path.join(folder, name, "type")) as f:
                kind = f.read().strip()
        except OSError:
            kind = ""
        devices.append((name, kind))
    name = pick_backlight(devices)
    if name is None:
        return None, 0
    return os.path.join(folder, name), read_number(os.path.join(folder, name, "max_brightness"))


# --------------------------------------------------------------- objects --

class _Level(GObject.Object):
    """What volume and brightness share: the properties, the `changed` signal
    and the count of who listens to it."""

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    available = GObject.Property(type=bool, default=False)
    percent = GObject.Property(type=int, default=0, minimum=0, maximum=100)
    muted = GObject.Property(type=bool, default=False)
    mic_muted = GObject.Property(type=bool, default=False)

    def __init__(self):
        super().__init__()
        self._listeners = set()

    # Counting the listeners: every part of the shell is Python and connects
    # through these, so this is where "somebody is listening" is known.
    def connect(self, signal, *args, **kwargs):
        handler = super().connect(signal, *args, **kwargs)
        self._listening(signal, handler)
        return handler

    def connect_after(self, signal, *args, **kwargs):
        handler = super().connect_after(signal, *args, **kwargs)
        self._listening(signal, handler)
        return handler

    def disconnect(self, handler):
        super().disconnect(handler)
        self._stopped_listening(handler)

    def handler_disconnect(self, handler):
        super().handler_disconnect(handler)
        self._stopped_listening(handler)

    def _listening(self, signal, handler):
        if signal.split("::")[0] != "changed":
            return
        first = not self._listeners
        self._listeners.add(handler)
        if first:
            self._watch()

    def _stopped_listening(self, handler):
        if handler in self._listeners:
            self._listeners.discard(handler)
            if not self._listeners:
                self._unwatch()

    def _apply(self, **values):
        """Set the properties; emit `changed` once if any of them moved."""
        moved = False
        for name, value in values.items():
            if self.get_property(name) != value:
                self.set_property(name, value)
                moved = True
        if moved:
            self.emit("changed")
        return moved

    # for the subclasses
    def _watch(self):
        pass

    def _unwatch(self):
        pass

    def _usable(self):
        """Bring the state up to date if nothing kept it so; is there
        anything to set?"""
        return self.available

    def _set(self, n):
        pass

    def set_percent(self, n):
        if self._usable():
            self._set(clamp(n))

    def step(self, delta):
        if self._usable():
            self._set(stepped(self.percent, delta))

    def toggle_mute(self):
        pass

    def toggle_mic_mute(self):
        pass


# One sh for the three questions: one process to wait for, three short pactl runs.
STATE_SCRIPT = ("pactl get-sink-volume @DEFAULT_SINK@; printf '\\036'; "
                "pactl get-sink-mute @DEFAULT_SINK@; printf '\\036'; "
                "pactl get-source-mute @DEFAULT_SOURCE@")


class Volume(_Level):
    def __init__(self):
        super().__init__()
        self._pactl = shutil.which("pactl")
        self._sub = None            # the `pactl subscribe` process
        self._lines = None
        self._cancel = None
        self._settle = 0
        self._retry = 0
        self._retried = False
        self._backoff = RETRY_MS    # the next wait before looking for the server again (watch_events)
        self._fresh = False         # read since the listening began: events keep it right
        self._set_at = 0            # when we last set something ourselves (monotonic, µs)
        self._event_hooks = {}      # watch_events() handle -> callback(event, facility)
        self._channels, self._balance = [], 0.0         # as last read; the balance of a silent one is what it was before
        self.refresh()

    # ---- reading ----
    def _launcher(self, flags):
        launcher = Gio.SubprocessLauncher.new(flags)
        launcher.setenv("LC_ALL", "C", True)       # the printouts are parsed
        return launcher

    def refresh(self):
        """Read the state now (about 10 ms; used when nobody listens, so
        nothing kept it up to date)."""
        if not self._pactl:
            return self._apply(available=False)
        if self._settle:                        # this read makes the one that was due needless
            GLib.source_remove(self._settle)
            self._settle = 0
        try:
            out = subprocess.run(["sh", "-c", STATE_SCRIPT], env=dict(os.environ, LC_ALL="C"),
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=READ_TIMEOUT_S, text=True).stdout
        except (OSError, subprocess.SubprocessError):
            return self._apply(available=False)
        return self._take(out)

    def _refresh_async(self):
        self._settle = 0
        if not self._pactl:
            return False
        try:
            proc = self._launcher(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE) \
                .spawnv(["sh", "-c", STATE_SCRIPT])
        except GLib.Error:
            self._apply(available=False)
            return False

        def done(p, result):
            try:
                _ok, out, _err = p.communicate_utf8_finish(result)
            except GLib.Error:
                out = ""
            state = parse_state(out)
            ours = {"percent": self.percent, "muted": self.muted, "mic_muted": self.mic_muted}
            if state is not None and self.available and state != ours \
                    and GLib.get_monotonic_time() - self._set_at < OWN_SET_MS * 1000:
                # We set a value a moment ago and this may have been read
                # before the server took it: look again rather than jump back.
                if self._listeners and not self._settle:
                    self._settle = GLib.timeout_add(OWN_SET_MS, self._refresh_async)
                return
            self._take(out)

        proc.communicate_utf8_async(None, None, done)
        return False

    def _take(self, text):
        state = parse_state(text)
        if state is None:
            return self._apply(available=False)
        if self._sub is not None:
            self._fresh = True
        from kitesettings import pactl
        self._channels = parse_channels(text)
        if any(pc for _name, pc in self._channels):
            self._balance = pactl.balance(self._channels)
        return self._apply(available=True, **state)

    # ---- sharing the events ----
    def watch_events(self, callback):
        """CALLBACK(event, facility) for every line of the `pactl subscribe`
        this object runs; it keeps that process running as a `changed`
        listener does. Returns a handle for unwatch_events()."""
        handle = object()
        self._event_hooks[handle] = callback
        first = not self._listeners
        self._listeners.add(handle)
        if first:
            self._watch()
        elif self._sub is None:
            self._retried = False
            self._subscribe()
        return handle

    def unwatch_events(self, handle):
        if self._event_hooks.pop(handle, None) is not None:
            self._stopped_listening(handle)

    def _tell(self, event, facility):
        for callback in list(self._event_hooks.values()):
            try:
                callback(event, facility)
            except Exception as e:
                print("kiteshell.media: %s: %s" % (type(e).__name__, e), flush=True)

    # ---- listening ----
    def _watch(self):
        self._retried = False
        self._subscribe()
        # Read what it is now, in a moment: a caller that sets a value right
        # after connecting reads it at once, and that read replaces this one.
        if not self._settle:
            self._settle = GLib.timeout_add(SETTLE_MS, self._refresh_async)

    def _subscribe(self):
        if self._sub is not None or not self._pactl or not self._listeners:
            return
        self._fresh = False
        try:
            self._sub = self._launcher(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE) \
                .spawnv([self._pactl, "subscribe"])
        except GLib.Error:
            self._sub = None
            return
        self._cancel = Gio.Cancellable()
        self._lines = Gio.DataInputStream.new(self._sub.get_stdout_pipe())
        self._lines.read_line_async(GLib.PRIORITY_DEFAULT, self._cancel, self._on_line, self._sub)
        self._tell("new", "server")

    def _on_line(self, stream, result, sub):
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if sub is not self._sub:
            return                              # an old process, already stopped
        if line is None:                        # the sound server went away
            self._stop_subscribe()
            self._apply(available=False)
            self._tell("gone", "server")
            self._retry_later()
            return
        self._retried = False
        self._backoff = RETRY_MS
        event = parse_event(line)
        if event is not None and self._event_hooks:
            self._tell(*event)
        if event_matters(line) and not self._settle:
            self._settle = GLib.timeout_add(SETTLE_MS, self._refresh_async)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, self._cancel, self._on_line, sub)

    def _retry_later(self):
        """Look for the server again in a while: once for `changed`
        listeners (they ask again when they need to), and on and on, each
        wait twice the last up to RETRY_MAX_MS, while watch_events() hooks
        need its events (nobody would ask for them)."""
        if not self._listeners or self._retry:
            return
        if self._event_hooks:
            delay = self._backoff
            self._backoff = min(self._backoff * 2, RETRY_MAX_MS)
        elif not self._retried:
            self._retried = True
            delay = RETRY_MS
        else:
            return
        self._retry = GLib.timeout_add(delay, self._again)

    def _again(self):
        self._retry = 0
        if self._listeners:
            self._subscribe()
            if self._sub is None:               # could not even start pactl
                self._retry_later()
                return False
            self._refresh_async()
        return False

    def _stop_subscribe(self):
        sub, self._sub, self._lines = self._sub, None, None
        self._fresh = False
        if self._cancel is not None:
            self._cancel.cancel()
            self._cancel = None
        if sub is not None:
            sub.force_exit()

    def _unwatch(self):
        for name in ("_settle", "_retry"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)
        self._stop_subscribe()

    # ---- setting ----
    def _run(self, *args):
        if not self._pactl:
            return False
        try:
            self._launcher(Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE) \
                .spawnv([self._pactl] + list(args))
        except GLib.Error:
            return False
        self._set_at = GLib.get_monotonic_time()
        return True

    def _usable(self):
        if self._sub is None or not self._fresh:    # nothing kept the state up to date
            self.refresh()
            if self.available and self._listeners and self._sub is None:
                self._retried = False               # the server is (back) there: listen again
                self._subscribe()
        return self.available

    def _set(self, n):
        n = clamp(n)                                    # never above 100 %
        values = ["%d%%" % n]
        if abs(self._balance) > 0.005:                  # each side its share: the balance of Settings > Sound stays
            from kitesettings import pactl
            values = ["%d%%" % v for v in pactl.balanced_volumes(self._channels, n, self._balance)]
        louder = n > self.percent
        if self._run("set-sink-volume", "@DEFAULT_SINK@", *values):
            self._apply(percent=n)
            if self.muted and louder and self._run("set-sink-mute", "@DEFAULT_SINK@", "0"):     # who makes it louder wants to hear
                self._apply(muted=False)

    def toggle_mute(self):
        if self._usable() and self._run("set-sink-mute", "@DEFAULT_SINK@", "0" if self.muted else "1"):
            self._apply(muted=not self.muted)

    def toggle_mic_mute(self):
        if self._usable() and self._run("set-source-mute", "@DEFAULT_SOURCE@",
                                        "0" if self.mic_muted else "1"):
            self._apply(mic_muted=not self.mic_muted)


class Brightness(_Level):
    def __init__(self):
        super().__init__()
        self._dir, self._top = find_backlight()
        self._monitors = []
        self._user_hooks = []
        self._tool = shutil.which("brightnessctl")
        self.refresh()

    def refresh(self):
        if self._dir is None:
            self._dir, self._top = find_backlight()
        raw = read_number(os.path.join(self._dir, "brightness")) if self._dir else None
        if raw is None or self._top <= 0:
            return self._apply(available=False)
        return self._apply(available=True, percent=to_percent(raw, self._top))

    def _usable(self):
        if not self._monitors:                  # nothing kept the state up to date
            self.refresh()
        return self.available

    def _watch(self):
        if self._dir is None:
            return
        # "brightness" changes when a program sets it, "actual_brightness"
        # when the firmware does (its own keys); both arrive as inotify events.
        for name in ("brightness", "actual_brightness"):
            path = os.path.join(self._dir, name)
            if not os.path.exists(path):
                continue
            try:
                monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            except GLib.Error:
                continue
            monitor.connect("changed", self._on_file)
            self._monitors.append(monitor)
        self.refresh()

    def _on_file(self, _monitor, _file, _other, event):
        if event in (Gio.FileMonitorEvent.CHANGED, Gio.FileMonitorEvent.CHANGES_DONE_HINT,
                     Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.ATTRIBUTE_CHANGED):
            self.refresh()

    def _unwatch(self):
        for monitor in self._monitors:
            monitor.cancel()
        self._monitors = []

    def _set(self, n):
        """Set the brightness to N per cent. The order (owner, 2026-12-04):
        logind's SetBrightness first (needs no permission on the file: on the
        Fujitsu tablet intel_backlight was root:root 0644 and a plain write
        was refused, so the value snapped back to 100 %), then a write to the
        file, then brightnessctl. A test folder (KITE_BACKLIGHT_DIR) is
        written directly. A refusal is logged and the real value re-read,
        never silent."""
        raw = to_raw(n, self._top)
        if self._use_logind():
            # shown at once, so that quick key presses add up; a refusal
            # falls back to the file and, failing that, snaps back with a log
            self._apply(percent=to_percent(raw, self._top))
            self._logind_set(os.path.basename(self._dir), raw,
                             lambda error: error and self._set_file(raw, error))
            return
        self._set_file(raw)

    @staticmethod
    def _use_logind():
        return not os.environ.get("KITE_BACKLIGHT_DIR") and os.environ.get("KITE_BRIGHTNESS_LOGIND") != "0"

    @staticmethod
    def _logind_set(name, raw, done):
        """org.freedesktop.login1.Session.SetBrightness("backlight", NAME,
        RAW) on this session ("auto"); DONE(error text or None)."""
        def finish(bus, result):
            try:
                bus.call_finish(result)
                done(None)
            except GLib.Error as e:
                done(e.message or "logind refused")

        def got(_source, result):
            try:
                bus = Gio.bus_get_finish(result)
            except GLib.Error as e:
                return done(e.message or "no system bus")
            bus.call("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                     "org.freedesktop.login1.Session", "SetBrightness",
                     GLib.Variant("(ssu)", ("backlight", name, int(raw))), None,
                     Gio.DBusCallFlags.NONE, 2000, None, finish)
        Gio.bus_get(Gio.BusType.SYSTEM, None, got)

    def _set_file(self, raw, reason=None):
        path = os.path.join(self._dir, "brightness")
        done = False
        if os.access(path, os.W_OK):
            try:
                with open(path, "w") as f:
                    f.write("%d\n" % raw)
                done = True
            except OSError as e:
                reason = reason or str(e)
        elif reason is None:
            reason = "%s is not writable" % path
        if not done and self._tool:
            try:
                Gio.Subprocess.new([self._tool, "-q", "-c", "backlight", "-d", os.path.basename(self._dir),
                                    "set", str(raw)],
                                   Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
                done = True
            except GLib.Error as e:
                reason = reason or e.message
        if done:
            self._apply(percent=to_percent(raw, self._top))
        else:
            print("kiteshell.media: brightness: could not set %d (%s); showing the real value" % (raw, reason))
            self.refresh()

    def step(self, delta):
        if self._usable():
            # Down stops at one step, not at a dark screen.
            n = max(stepped(self.percent, delta), min(abs(int(delta)) or 1, 5))
            # A backlight with few levels (10 or 15 on some computers): a step
            # smaller than one level still moves it by one.
            raw = to_raw(self.percent, self._top)
            if n != self.percent and to_raw(n, self._top) == raw:
                n = to_percent(max(1, raw + (1 if delta > 0 else -1)), self._top)
            self._set(n)
            self._told(n)

    # The owner's own changes (slider, brightness keys) are told to the
    # hooks (automatic brightness learns from them); set_auto is the
    # automatic change and is not.
    def add_user_hook(self, fn):
        self._user_hooks.append(fn)

    def _told(self, n):
        for fn in list(self._user_hooks):
            fn(n)

    def set_percent(self, n):
        if self._usable():
            n = clamp(n)
            self._set(n)
            self._told(n)

    def set_auto(self, n):
        if self._usable():
            self._set(clamp(n))


_volume = None
_brightness = None


def volume():
    global _volume
    if _volume is None:
        _volume = Volume()
    return _volume


def brightness():
    global _brightness
    if _brightness is None:
        _brightness = Brightness()
    return _brightness


def _shutdown():
    for obj in (_volume, _brightness):
        if obj is not None:
            obj._unwatch()


atexit.register(_shutdown)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        print("\n  python3 -m kiteshell.media            print the state once"
              "\n  python3 -m kiteshell.media --watch    and every change after it (Ctrl+C ends)")
        sys.exit(0)

    def show(obj, name):
        print("%s: available=%s percent=%d muted=%s mic_muted=%s"
              % (name, obj.available, obj.percent, obj.muted, obj.mic_muted), flush=True)

    show(volume(), "volume")
    show(brightness(), "brightness")
    if "--watch" in sys.argv[1:]:
        volume().connect("changed", show, "volume")
        brightness().connect("changed", show, "brightness")
        loop = GLib.MainLoop()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, loop.quit)
        try:
            loop.run()
        except KeyboardInterrupt:
            pass
