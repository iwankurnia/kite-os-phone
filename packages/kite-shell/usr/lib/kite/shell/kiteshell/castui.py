"""Cast: this computer's screen on a wireless display (Miracast: a TV, a
dongle, a Windows PC's Wireless Display app), as Windows 11's Cast. This is
the shell's side; the work is done by the engine, a process of its own:

    /usr/lib/kite/shell/kite-cast          (KITE_CAST_ENGINE for tests)

It is spoken to in JSON lines, commands on its stdin and events on its stdout
(the spec: docs/cast in the hand-off):

    {"cmd": "scan"} / {"cmd": "stop-scan"}
    {"cmd": "connect", "id": ID, "mode": "duplicate|extend|second"}
    {"cmd": "mode", "mode": ...}        while casting: only the capture restarts
    {"cmd": "disconnect"} / {"cmd": "quit"}     (EOF on stdin: disconnect and quit)

    {"event": "ready", "supported": true|false, "reason": "no-p2p|no-wifi|wifi-off|no-nm"}
    {"event": "displays", "list": [{"id", "name"}]}     the whole list, each change
    {"event": "state", "state": "idle|connecting|negotiating|casting|disconnecting",
     "id", "name", "mode", "size", "error"}
    {"event": "screen", "output": "HEADLESS-1" | null}

What the shell shows:
  - Quick settings' Cast tile, only where NetworkManager has a Wi-Fi Direct
    (wifi-p2p) device (has_p2p): a click opens the Cast page, or disconnects
    while casting (the tile is on then and named after the display); its ›
    opens the page. The page (kiteshell/quick.py, CastPage): the displays
    found, "Searching for displays…", a hint after HINT_S seconds with none,
    a click on a display connects ("Connecting…", then "Connected" and
    Disconnect), the three projection modes, "More display settings".
  - Super+K (`kite-shell-action cast`, wayfire.ini): Quick settings on the
    Cast page.
  - The tray, while casting: a cast sign at its front (Sign), "Casting to
    NAME", a click opens the Cast page; it moves with the tray to the tablet
    layout's status bar.
  - Settings > Display: "Connect to a wireless display", and the cast screen
    named after its display (cast_outputs, from the engine's state file).

The projection mode: one chosen on the page before connecting is used for the
next connection; otherwise the one last used with that display (kept in
shell.ini, `kite-shell cast_modes`: "ID=mode,ID=mode", newest first, at most
REMEMBERED), else Duplicate, as Windows.

Life of the engine (Controller): started when the Cast page opens (or
Super+K), told to scan; told to stop scanning when the page closes, and ended
when the page is closed and nothing is being cast ("quit"; SIGTERM after
QUIT_WAIT_S, SIGKILL KILL_WAIT_S later). One stuck in "disconnecting" for
DISCONNECT_LIMIT_S is ended the same way (the engine's own deadline is
shorter; this is the shell's net). Whenever it ends, `kite-cast --restore`
undoes what its state file ($XDG_RUNTIME_DIR/kite/cast.json) still lists;
only once that has finished does a notification say that casting stopped,
and only what is true (screens back, or "sign out and in" when the restore
failed). At shell start a file left by a crash is restored the same way
(start()). An engine that finds another still holding the cast says
"busy" and ends: the page says so and tries again after BUSY_RETRY_S, with
no crash handling.

Costs while idle: nothing runs, no timer, no process; the module only
registers the `cast` action. While the Cast page is open: the engine process
(it does the Wi-Fi Direct search) and one HINT_S one-shot timer. While
casting: the engine (and what it runs), nothing here but its events.
"""
import json
import os

ENGINE = os.environ.get("KITE_CAST_ENGINE", "/usr/lib/kite/shell/kite-cast")
STATE_NAME = "cast.json"
TITLE = "Cast"
ICON = "kite-cast-symbolic"
DISPLAY_ICON = "video-display-symbolic"
MODES = ("duplicate", "extend", "second")
DEFAULT_MODE = "duplicate"
MODE_NAMES = {"duplicate": "Duplicate", "extend": "Extend", "second": "Second screen only"}
MODE_EXPLAIN = {"duplicate": "The same picture on both screens",
                "extend": "The display becomes a second screen",
                "second": "Only the display shows a picture"}
MODE_ICONS = {"duplicate": "kite-cast-duplicate-symbolic", "extend": "kite-cast-extend-symbolic",
              "second": "kite-cast-second-symbolic"}
STATES = ("idle", "connecting", "negotiating", "casting", "disconnecting")
BUSY = ("connecting", "negotiating", "casting", "disconnecting")
HINT_S = 20                     # seconds of searching with nothing found before the hint
QUIT_WAIT_S = 5                 # the engine's time to end after "quit" before it is told to (SIGTERM)
KILL_WAIT_S = 3                 # after SIGTERM, before SIGKILL
DISCONNECT_LIMIT_S = 10         # "disconnecting" this long: the engine is stuck (its own deadline is 5 s)
BUSY_RETRY_S = 2                # another engine still holds the cast: try again this much later
BUSY_TRIES = 5
RESTART_GAP_S = 30              # an engine that ended sooner after its start is not started again
MODES_KEY = "cast_modes"        # shell.ini, [kite-shell]
REMEMBERED = 16

SEARCHING = "Searching for displays…"
HINT = "Make sure your display is on and set to receive. It is often called Screen mirroring."
REASONS = {
    "no-p2p": "This computer cannot cast: its Wi-Fi does not support Wi-Fi Direct.",
    "no-wifi": "This computer cannot cast: it has no Wi-Fi.",
    "wifi-off": "Wi-Fi is off. Turn it on to find displays.",
    "no-nm": "The network service is not running.",
    "no-engine": "Casting is not installed.",
    "failed": "Casting is not working right now. Close this page and try again.",
    "busy": "Cast is still finishing the last connection. Try again in a moment.",
}
STOPPED = "Casting stopped"
ENDED = "Casting ended unexpectedly. Your screens are back as they were."
ENDED_UNSURE = "Casting ended unexpectedly. If a screen stays dark, sign out and in again."


def log(text):
    print("kiteshell.castui: %s" % text, flush=True)


# ------------------------------------------------------------ the protocol --
def command(cmd, **args):
    """One command line for the engine's stdin."""
    out = {"cmd": cmd}
    out.update({k: v for k, v in args.items() if v is not None})
    return json.dumps(out, ensure_ascii=False) + "\n"


def parse_event(line):
    """An event dict from one line of the engine's stdout, or None for
    anything that is not one (a stray print, half a line)."""
    try:
        ev = json.loads(line)
    except (TypeError, ValueError):
        return None
    if not isinstance(ev, dict) or not isinstance(ev.get("event"), str):
        return None
    return ev


def clean_displays(found):
    """The engine's display list as [{"id", "name"}], sorted by name; entries
    without an id dropped, a missing name is the id, no id twice."""
    out, seen = [], set()
    for d in found if isinstance(found, list) else []:
        if not isinstance(d, dict):
            continue
        ident = d.get("id")
        if not isinstance(ident, str) or not ident or ident in seen:
            continue
        seen.add(ident)
        name = d.get("name")
        out.append({"id": ident, "name": name.strip() if isinstance(name, str) and name.strip() else ident})
    return sorted(out, key=lambda d: (d["name"].casefold(), d["id"]))


class Model:
    """What the engine last said."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.ready = False
        self.supported = None           # True / False once "ready" came
        self.reason = None
        self.displays = []
        self.state = "idle"
        self.id = self.name = self.mode = self.size = None
        self.error = None
        self.error_id = None            # the display the error belongs to
        self.screen = None

    def snapshot(self):
        return (self.ready, self.supported, self.reason, tuple((d["id"], d["name"]) for d in self.displays),
                self.state, self.id, self.name, self.mode, self.size, self.error, self.error_id, self.screen)

    def apply(self, ev):
        """Take one event in; True when anything changed."""
        before = self.snapshot()
        kind = ev.get("event")
        if kind == "ready":
            self.ready = True
            self.supported = bool(ev.get("supported"))
            self.reason = None if self.supported else (ev.get("reason") or "no-p2p")
        elif kind == "displays":
            self.displays = clean_displays(ev.get("list"))
        elif kind == "state":
            state = ev.get("state")
            if state not in STATES:
                return False
            self.state = state
            for key in ("id", "name", "mode", "size"):
                value = ev.get(key)
                setattr(self, key, value if isinstance(value, str) and value else None)
            if self.mode not in MODES:
                self.mode = None
            error = ev.get("error")
            if isinstance(error, str) and error.strip():
                self.error, self.error_id = error.strip(), self.id
            elif state != "idle":
                self.error = self.error_id = None
            if state == "idle":
                self.screen = None
        elif kind == "screen":
            output = ev.get("output")
            self.screen = output if isinstance(output, str) and output else None
        return self.snapshot() != before

    @property
    def busy(self):
        return self.state in BUSY

    @property
    def casting(self):
        return self.state == "casting"


# ------------------------------------------------------------ what is shown --
def display_list(model):
    """The rows of the page: the display in use first, then the others by
    name; the one in use is listed even when the search no longer sees it."""
    found = list(model.displays)
    if model.busy and model.id:
        mine = [d for d in found if d["id"] == model.id]
        rest = [d for d in found if d["id"] != model.id]
        return (mine or [{"id": model.id, "name": model.name or model.id}]) + rest
    return found


def display_subtitle(display_id, model):
    """(text, is it an error) under a display's name."""
    if model.busy and display_id == model.id:
        return {"connecting": "Connecting…", "negotiating": "Connecting…", "casting": "Connected",
                "disconnecting": "Disconnecting…"}[model.state], False
    if model.error and display_id == model.error_id:
        return "Could not connect", True
    return "", False


def tile_view(model):
    """(icon, text, on) of the Cast tile."""
    if model.casting:
        return ICON, model.name or TITLE, True
    if model.busy:
        return ICON, "Connecting…" if model.state != "disconnecting" else TITLE, True
    return ICON, TITLE, False


def tile_tip(model):
    if model.casting:
        return "Casting to %s" % (model.name or "a display")
    return None


def sign_tip(model):
    return "Casting to %s" % (model.name or "a display")


def reason_text(reason):
    return REASONS.get(reason) or REASONS["no-p2p"]


def page_view(model, precheck=None, searching=False, hint_due=False, failed=False):
    """What the Cast page shows, as a dict:
        message      a sentence in place of the list ("" for none)
        wifi_button  a "Turn on Wi-Fi" button under it
        displays     the rows (display_list)
        searching    the "Searching for displays…" line with its spinner
        hint         the hint after HINT_S seconds with nothing found ("" for none)
        modes        the projection modes are offered
    PRECHECK: why casting cannot work, as the shell sees it before asking
    the engine (p2p_reason); FAILED: the engine ended and was not started again."""
    reason = precheck or ("failed" if failed else None) or (model.reason if model.supported is False else None)
    if reason and not model.busy:
        return {"message": reason_text(reason), "wifi_button": reason == "wifi-off", "displays": [],
                "searching": False, "hint": "", "modes": False}
    rows = display_list(model)
    looking = bool(searching and not model.busy)
    return {"message": "", "wifi_button": False, "displays": rows, "searching": looking,
            "hint": HINT if looking and hint_due and not rows else "", "modes": True}


def p2p_reason(nm_running, has_wifi, has_p2p_device, wifi_on):
    """Why casting cannot work, from what NetworkManager shows, or None."""
    if not nm_running:
        return "no-nm"
    if not has_p2p_device:
        return "no-p2p" if has_wifi else "no-wifi"
    if not wifi_on:
        return "wifi-off"
    return None


def p2p_devices(devices, NM):
    """NetworkManager's Wi-Fi Direct devices (wifi-p2p) among DEVICES."""
    kind = getattr(getattr(NM, "DeviceType", None), "WIFI_P2P", None)
    if kind is None:
        return []
    return [d for d in devices or [] if d.get_device_type() == kind]


# ------------------------------------------------------- the mode memory --
def parse_modes(value):
    """shell.ini's cast_modes as an ordered list of (id, mode), newest first."""
    out, seen = [], set()
    for part in (value or "").split(","):
        ident, sep, mode = part.strip().rpartition("=")
        if sep and ident and mode in MODES and ident not in seen:
            seen.add(ident)
            out.append((ident, mode))
    return out


def format_modes(pairs):
    return ",".join("%s=%s" % (i, m) for i, m in pairs[:REMEMBERED])


def remember(value, ident, mode):
    """The new cast_modes value with IDENT's MODE first."""
    pairs = [(i, m) for i, m in parse_modes(value) if i != ident]
    if ident and "=" not in ident and "," not in ident and mode in MODES:
        pairs.insert(0, (ident, mode))
    return format_modes(pairs)


def remembered(value, ident):
    return dict(parse_modes(value)).get(ident)


def connect_mode(pending, value, ident):
    """The mode a connection to IDENT starts in: the one chosen on the page
    before connecting, else the one last used with it, else Duplicate."""
    return pending or remembered(value, ident) or DEFAULT_MODE


# ----------------------------------------------------- the engine's state file --
def state_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(runtime, "kite", STATE_NAME)


def read_state(path=None):
    """The engine's restore/state file as a dict ({} when there is none)."""
    try:
        with open(path or state_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def cast_outputs(data):
    """{output name: display name} for the screens the engine made, from
    its state file's "outputs" (names, or objects with a "name" or "output"),
    named after the display it casts to ("name" or "display")."""
    display = None
    for key in ("name", "display", "display_name"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            display = value.strip()
            break
        if isinstance(value, dict) and isinstance(value.get("name"), str):
            display = value["name"].strip()
            break
    outputs = data.get("outputs")
    if isinstance(outputs, dict):
        outputs = [dict(v, name=k) if isinstance(v, dict) else k for k, v in outputs.items()]
    found = {}
    for item in outputs if isinstance(outputs, list) else []:
        name = item if isinstance(item, str) else None
        own = None
        if isinstance(item, dict):
            name = item.get("output") or item.get("name")
            own = item.get("display") or item.get("display_name")
        if isinstance(name, str) and name:
            found[name] = (own if isinstance(own, str) and own.strip() else display) or "Wireless display"
    return found


# ------------------------------------------------------------- the engine --
class Controller:
    """The engine's life and what it said, for the page, the tile and the
    sign. ENGINE: its path; NOTIFY(title, body): a notification;
    SAVE_MODES(value): write cast_modes; MODES_VALUE(): read it."""

    def __init__(self, engine=None, notify=None, save_modes=None, modes_value=None):
        self.engine = engine or ENGINE
        self.notify = notify or (lambda title, body: None)
        self.save_modes = save_modes or (lambda value: None)
        self.modes_value = modes_value or (lambda: None)
        self.model = Model()
        self.listeners = []
        self.proc = None
        self.stdin = None
        self.reader = None
        self.cancel = None
        self.viewing = False            # the Cast page is open
        self.scanning = False           # "scan" sent and not taken back
        self.quitting = False           # we asked it to end
        self.started = 0.0
        self.failed = False             # it ended and was not started again
        self.pending_mode = None        # chosen on the page before connecting
        self.asked_mode = None          # sent, not yet confirmed by a state event
        self.after_idle = None          # a display to connect to once the last one is let go
        self.stopping = False           # "disconnect" sent by us
        self.hint_due = False
        self.hint_timer = 0
        self.quit_timer = 0
        self.disconnect_timer = 0       # the safety net for a stuck "disconnecting"
        self.busy_timer = 0             # the retry after "busy"
        self.busy_tries = 0

    # ---- listeners ----
    def listen(self, callback):
        if callback not in self.listeners:
            self.listeners.append(callback)

    def unlisten(self, callback):
        if callback in self.listeners:
            self.listeners.remove(callback)

    def tell(self):
        for callback in list(self.listeners):
            try:
                callback()
            except Exception as e:                      # a listener must not stop the others
                log("%s: %s" % (type(e).__name__, e))

    # ---- what the page asks ----
    @property
    def running(self):
        return self.proc is not None

    @property
    def searching(self):
        return bool(self.viewing and self.scanning and self.running and self.model.supported is not False
                    and not self.model.busy)

    def shown_mode(self):
        """The projection mode the page marks."""
        if self.model.busy:
            return self.asked_mode or self.model.mode or DEFAULT_MODE
        return self.pending_mode or DEFAULT_MODE

    def view(self, on, precheck=None):
        """The Cast page opened (ON) or closed. PRECHECK: why casting cannot
        work (p2p_reason): then no engine is started for it."""
        if on:
            self.viewing = True
            if precheck:
                self.stop_scan()
                if not self.model.busy:
                    self.quit()
                self.tell()
                return
            self.failed = False
            self.busy_tries = 0
            if self.ensure():
                self.scan()
        else:
            self.viewing = False
            self.stop_busy_retry()
            self.stop_scan()
            if not self.model.busy and self.after_idle is None:
                self.quit()
        self.tell()

    def scan(self):
        if self.send("scan"):
            self.scanning = True
            self.start_hint()

    def stop_scan(self):
        self.stop_hint()
        if self.scanning:
            self.scanning = False
            self.send("stop-scan")

    def connect(self, ident):
        model = self.model
        if model.busy:
            if ident == model.id:
                return
            self.after_idle = ident                     # the one in use is let go first
            self.disconnect()
            return
        if not self.ensure():
            return
        mode = connect_mode(self.pending_mode, self.modes_value(), ident)
        self.pending_mode = None
        self.asked_mode = mode
        self.stopping = False
        name = next((d["name"] for d in model.displays if d["id"] == ident), ident)
        self.stop_hint()
        self.send("connect", id=ident, mode=mode)
        # shown at once; the engine's own "state" follows
        model.apply({"event": "state", "state": "connecting", "id": ident, "name": name, "mode": mode})
        self.tell()

    def disconnect(self):
        if self.model.busy and self.model.state != "disconnecting":
            self.stopping = True
            self.send("disconnect")
            self.model.apply({"event": "state", "state": "disconnecting", "id": self.model.id,
                              "name": self.model.name, "mode": self.model.mode, "size": self.model.size})
            self.watch_disconnect()
            self.tell()

    def choose_mode(self, mode):
        if mode not in MODES:
            return
        if self.model.busy:
            if mode == self.shown_mode():
                return
            self.asked_mode = mode
            if self.model.casting:
                self.send("mode", mode=mode)
            elif self.model.state in ("connecting", "negotiating"):
                self.send("mode", mode=mode)
        else:
            self.pending_mode = mode
        self.tell()

    # ---- the hint ----
    def start_hint(self):
        from gi.repository import GLib
        self.stop_hint()
        self.hint_timer = GLib.timeout_add_seconds(HINT_S, self.on_hint)

    def stop_hint(self):
        if self.hint_timer:
            from gi.repository import GLib
            GLib.source_remove(self.hint_timer)
            self.hint_timer = 0
        self.hint_due = False

    def on_hint(self):
        self.hint_timer = 0
        self.hint_due = True
        self.tell()
        return False

    # ---- the process ----
    def ensure(self):
        """The engine running (started now if need be). False when it cannot be."""
        if self.proc is not None and not self.quitting:
            return True
        if self.proc is not None:                       # still ending: let it, start anew
            self.forget_process()
        from gi.repository import Gio, GLib
        import time
        if not os.access(self.engine, os.X_OK):
            self.model.reset()
            self.model.ready, self.model.supported, self.model.reason = True, False, "no-engine"
            return False
        try:
            proc = Gio.Subprocess.new([self.engine], Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error as e:
            log("cannot start the engine: %s" % e.message)
            self.failed = True
            return False
        self.model.reset()
        self.proc = proc
        self.quitting = False
        self.started = time.monotonic()
        self.stdin = proc.get_stdin_pipe()
        self.cancel = Gio.Cancellable()
        self.reader = Gio.DataInputStream.new(proc.get_stdout_pipe())
        self.read_next()
        proc.wait_async(None, self.on_exit)
        return True

    def send(self, cmd, **args):
        if self.stdin is None:
            return False
        from gi.repository import GLib
        try:
            self.stdin.write_all(command(cmd, **args).encode("utf-8"), None)
            self.stdin.flush(None)
            return True
        except GLib.Error as e:
            log("engine: %s" % e.message)
            return False

    def read_next(self):
        from gi.repository import GLib
        self.reader.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self.on_line, self.reader)

    def on_line(self, stream, result, reader):
        from gi.repository import GLib
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            return                                      # cancelled, or the pipe went: on_exit follows
        except UnicodeDecodeError:
            line = ""
        if reader is not self.reader:
            return
        if line is None:
            return                                      # EOF: on_exit follows
        ev = parse_event(line)
        if ev is not None:
            self.on_event(ev)
        if reader is self.reader:
            self.read_next()

    def on_event(self, ev):
        model = self.model
        was, was_name = model.state, model.name
        if not model.apply(ev):
            return
        if ev.get("event") == "ready" and model.supported:
            self.busy_tries = 0
        if ev.get("event") == "state":
            self.watch_disconnect()
            if model.mode:
                self.asked_mode = None
            if model.casting and model.id and model.mode:
                value = self.modes_value()
                if remembered(value, model.id) != model.mode or parse_modes(value)[:1] != [(model.id, model.mode)]:
                    self.save_modes(remember(value, model.id, model.mode))
            if model.state == "idle" and was in BUSY:
                self.ended(was, was_name)
        if ev.get("event") == "displays" and model.displays:
            self.hint_due = False
        self.tell()

    def ended(self, was, name):
        """A cast (or a try) ended: say so when nobody is looking, connect
        the next display, or end the engine."""
        model = self.model
        asked = self.stopping
        self.stopping = False
        self.asked_mode = None
        if not self.viewing and was != "disconnecting":
            if model.error:
                self.notify(STOPPED if was == "casting" else "Could not cast", model.error)
            elif was == "casting" and not asked:
                self.notify(STOPPED, "%s is no longer showing your screen." % (name or "The display"))
        nxt, self.after_idle = self.after_idle, None
        if nxt is not None:
            from gi.repository import GLib
            GLib.idle_add(lambda: (self.connect(nxt), False)[1])
            return
        if self.viewing:
            if self.scanning:
                self.start_hint()
        else:
            self.quit()

    def quit(self):
        """End the engine kindly: "quit", stdin closed, then a signal if it
        does not go within QUIT_WAIT_S."""
        if self.proc is None or self.quitting:
            return
        from gi.repository import GLib
        self.quitting = True
        self.scanning = False
        self.stop_hint()
        self.send("quit")
        try:
            self.stdin.close(None)
        except GLib.Error:
            pass
        self.stdin = None
        proc = self.proc
        self.quit_timer = GLib.timeout_add_seconds(QUIT_WAIT_S, self.on_quit_due, proc)

    def on_quit_due(self, proc):
        self.quit_timer = 0
        if proc.get_identifier() is not None:           # still running
            self.terminate(proc, "did not end after quit")
        return False

    def terminate(self, proc, why):
        """SIGTERM, then SIGKILL if it is still there KILL_WAIT_S later; its
        end then takes the usual way (on_exit: the restore)."""
        from gi.repository import GLib
        log("the engine %s: told to end" % why)
        proc.send_signal(15)
        GLib.timeout_add_seconds(KILL_WAIT_S, self.on_kill_due, proc)

    @staticmethod
    def on_kill_due(proc):
        if proc.get_identifier() is not None:
            log("the engine did not end after SIGTERM: killed")
            proc.force_exit()
        return False

    def watch_disconnect(self):
        """While "disconnecting": a timer that ends a stuck engine (the
        engine's own deadline is shorter; this is the shell's net)."""
        from gi.repository import GLib
        stuck = self.model.state == "disconnecting" and self.proc is not None
        if stuck and not self.disconnect_timer:
            self.disconnect_timer = GLib.timeout_add_seconds(DISCONNECT_LIMIT_S, self.on_disconnect_due, self.proc)
        elif not stuck and self.disconnect_timer:
            GLib.source_remove(self.disconnect_timer)
            self.disconnect_timer = 0

    def on_disconnect_due(self, proc):
        self.disconnect_timer = 0
        if proc is self.proc and self.model.state == "disconnecting":
            self.terminate(proc, "stayed disconnecting for %d s" % DISCONNECT_LIMIT_S)
        return False

    def stop_busy_retry(self):
        if self.busy_timer:
            from gi.repository import GLib
            GLib.source_remove(self.busy_timer)
            self.busy_timer = 0

    def on_busy_retry(self):
        self.busy_timer = 0
        if self.viewing and self.proc is None and self.busy_tries < BUSY_TRIES:
            self.busy_tries += 1
            if self.ensure():
                self.scan()
            self.tell()
        return False

    def forget_process(self):
        # (a quit timer stays: it checks that its own process is still there)
        if self.cancel is not None:
            self.cancel.cancel()
        self.proc = self.stdin = self.reader = self.cancel = None
        self.quit_timer = 0
        if self.disconnect_timer:
            from gi.repository import GLib
            GLib.source_remove(self.disconnect_timer)
            self.disconnect_timer = 0

    def on_exit(self, proc, result):
        import time
        try:
            proc.wait_finish(result)
        except Exception:
            pass
        if proc is not self.proc:
            restore(engine=self.engine)                 # an older engine, already forgotten
            return
        asked = self.quitting
        model = self.model
        was, error = model.state, model.error
        self.forget_process()
        self.quitting = False
        self.scanning = False
        self.stop_hint()
        if model.supported is False and model.reason == "busy":
            # Another engine still holds the cast (the last one finishing): not
            # a crash, nothing of ours to undo; the page says so and tries again.
            log("another engine still holds the cast: trying again in %d s" % BUSY_RETRY_S)
            model.reset()
            model.ready, model.supported, model.reason = True, False, "busy"
            self.stop_busy_retry()
            if self.viewing:
                from gi.repository import GLib
                self.busy_timer = GLib.timeout_add_seconds(BUSY_RETRY_S, self.on_busy_retry)
            self.tell()
            return
        unexpected = not asked and was in ("connecting", "negotiating", "casting")
        if not asked:
            log("the engine ended (%s)" % (proc.get_exit_status() if proc.get_if_exited()
                                           else "signal %d" % proc.get_term_sig()))

        def restored(ok):
            # said only once the restore has ended, and only what is true
            if not ok:
                self.notify(STOPPED, ENDED_UNSURE)
            elif unexpected:
                self.notify(STOPPED, ENDED if was == "casting" else error or ENDED)
        restore(engine=self.engine, done=restored)
        model.reset()
        self.asked_mode = None
        self.after_idle = None
        if self.viewing and not asked:
            if time.monotonic() - self.started >= RESTART_GAP_S and self.ensure():
                self.scan()
            else:
                self.failed = True
        self.tell()

    def shutdown(self):
        """The shell is ending: the engine ends with it (EOF on its stdin)."""
        self.viewing = False
        self.quit()


def restore(path=None, engine=None, done=None):
    """`kite-cast --restore` when the engine's state file is there (it undoes
    what the file lists and removes it; running it twice is harmless).
    True when it was started. DONE(ok), when given, is called once it has
    ended: ok when it ended well and the file is gone (also when there was
    nothing to undo)."""
    path = path or state_path()
    finish = done or (lambda ok: None)
    if not os.path.exists(path):
        finish(True)
        return False
    engine = engine or ENGINE
    if not os.access(engine, os.X_OK):
        log("%s is left, and there is no %s to undo it" % (path, engine))
        finish(False)
        return False
    from gi.repository import Gio, GLib
    try:
        proc = Gio.Subprocess.new([engine, "--restore"], Gio.SubprocessFlags.NONE)
    except GLib.Error as e:
        log("restore: %s" % e.message)
        finish(False)
        return False

    def ended(p, result):
        try:
            p.wait_finish(result)
            ok = p.get_if_exited() and p.get_exit_status() == 0
        except GLib.Error:
            ok = False
        ok = bool(ok) and not os.path.exists(path)
        if not ok:
            log("restore: %s --restore did not put everything back" % engine)
        finish(ok)
    proc.wait_async(None, ended)
    log("undoing what the last cast left (%s --restore)" % engine)
    return True


# ------------------------------------------------------- the shell's parts --
_controller = None
_app = None


def controller():
    """The shell's one Controller (made on first use; it starts nothing)."""
    global _controller
    if _controller is None:
        _controller = Controller(notify=notify, save_modes=save_modes, modes_value=modes_value)
    return _controller


def modes_value():
    from . import shellconf
    return shellconf.get(MODES_KEY)


def save_modes(value):
    from gi.repository import Gio, GLib
    try:
        Gio.Subprocess.new(["kite-shell-config", "set", "kite-shell", MODES_KEY, value],
                           Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error as e:
        log("cast_modes: %s" % e.message)


def notify(title, body):
    """Through the shell's own notification server, so Do not disturb applies."""
    if _app is None:
        return
    from gi.repository import Gio, GLib
    bus = _app.get_dbus_connection()
    if bus is None:
        return
    hints = {"urgency": GLib.Variant("y", 1), "category": GLib.Variant("s", "device")}
    bus.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
             "Notify", GLib.Variant("(susssasa{sv}i)", (TITLE, 0, ICON, title, body, [], hints, -1)),
             GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, None)


def open_page(app):
    """Super+K / `kite-shell-action cast`: Quick settings on the Cast page
    (closed again when it already shows it)."""
    from . import quick
    quick.show_cast(app)


class Sign:
    """The tray's cast sign while casting. TRAY: kiteshell.tray.Tray."""

    def __init__(self, tray):
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        self.tray = tray
        self.widget = Gtk.Button()
        self.widget.set_valign(Gtk.Align.CENTER)
        self.widget.set_no_show_all(True)
        for cls in ("tray-item", "cast-sign"):
            self.widget.get_style_context().add_class(cls)
        self.image = Gtk.Image.new_from_icon_name(ICON, Gtk.IconSize.MENU)
        self.image.set_pixel_size(tray.icon_size)
        self.widget.add(self.image)
        self.image.show()
        self.widget.connect("clicked", lambda _b: open_page(tray.app))
        self.on = False
        self.tip = None
        controller().listen(self.update)
        self.update()

    def set_icon_size(self, px):
        self.image.set_pixel_size(px)

    def update(self):
        from . import popup
        model = controller().model
        on = model.casting
        tip = sign_tip(model) if on else None
        if tip != self.tip:
            self.tip = tip
            popup.set_tip(self.widget, tip)
        if on != self.on:
            self.on = on
            self.widget.set_visible(on)
            self.tray.relayout()


def start(app):
    """The `cast` action (Super+K), and what a crashed cast left undone."""
    global _app
    from gi.repository import Gio
    _app = app
    action = Gio.SimpleAction.new("cast", None)

    def activate(*_a):
        try:
            open_page(app)
        except Exception as e:
            log("%s: %s" % (type(e).__name__, e))
    action.connect("activate", activate)
    app.add_action(action)
    restore()                                           # no engine runs yet: any file is a leftover
    return controller()


def stop(_app):
    if _controller is not None:
        _controller.shutdown()
