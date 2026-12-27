"""The power button, while the session runs. Part of kite-shell.

Left to itself, logind switches the computer off the moment the power button
is pressed, and unsaved work is lost. In KiteOS 1.x xfce4-power-manager took
the button and asked (power-button-action 3); this does the same:

* the shell listens to the power key through the compositor: KiteOS's
  plug-in kite-power-key (`kite-power-key/watch`: the press with whether the
  screen was off, the release with how long it was held, also while the
  screen is locked or an app holds the shortcuts), or, without that plug-in,
  Wayfire's `command/register-binding` (the press only); and only once that
  worked
* takes logind's `handle-power-key` inhibitor, so logind leaves the button
  alone for as long as the shell runs. When the shell stops (or crashes) the
  inhibitor goes with it and logind's own behaviour is back: the login
  screen and a text console are as before.
* A press shows a card in the middle of the screen: Sleep, Hibernate (where
  it is set up), Shut down, Restart, and Sign out. Escape or a click beside
  it cancels.
* A press while the screen is dark only switches it on, locked or not
  (owner, 2026-12-12: with the touchscreen off on a dark screen the button
  may be the only way to wake it). With the screen locked and on, "Ask me"
  and "Lock" switch it off (a phone's power button). Without kite-power-key, "Ask me" sleeps there,
  as Windows does, since nobody can choose on the lock screen.
* "Lock and switch the screen off" locks (kite-lock) and then asks
  kite-power-key to switch every screen off; any key or the pointer brings
  it back (the touchscreen and pen are off while the screen is dark).
* Two presses within TWICE_MS and a hold of HOLD_MS can do something else
  (Settings: "When I press it twice", "When I hold it"), each only once this
  computer's button has shown it can: two presses that arrive within
  TWICE_MS of each other (POWER_TWICE_SEEN in buttons.conf), a press held
  HOLD_SEEN_MS or longer (POWER_HOLD_SEEN). Not every button can: ACPI's
  Power Button and intel-hid send down and up together (0 ms), and the
  owner's Fujitsu passes on at most one press every 1.8 s or so (2026-12-12,
  seen at the kernel). A single press waits TWICE_MS for a second one only
  where two presses have been seen and "twice" does something.
* Holding the button down for several seconds still switches the computer
  off: that is the firmware's, nothing here can stop it.

    kite-shell-action power-menu      the same card from anywhere

Settings > Battery chooses what a press, two presses and a hold do ("When I
press the power button": Ask me, Sleep, Hibernate, Shut down, Lock and switch
the screen off, Do nothing; the same for "When I press it twice" and "When I
hold it") and what closing the lid does ("When I close the lid": Sleep,
Hibernate, Shut down, Do nothing), in ~/.config/kite/buttons.conf
(POWER_BUTTON, POWER_TWICE, POWER_HOLD, LID_CLOSE), read when the button is
pressed or the lid closes. Sleep, the default for the lid, is
logind's own (HandleLidSwitch, as kite-system sets it up); for any other
choice the shell takes logind's `handle-lid-switch` inhibitor and does it
itself, except when another screen is in use (then the lid only switches
the built-in screen off, kiteshell/lid.py). If the shell stops, logind's own
behaviour is back.

The screen-off time for the power source in force ([idle] dpms_timeout,
from idle.conf's SCREEN_OFF_ON_BATTERY and SCREEN_OFF_PLUGGED_IN) is
kite-powerd's now, with the rest of what happens when nobody is there
(kiteshell/powerd.py).

Costs nothing while idle: one open socket to the compositor, one file
descriptor for the inhibitor, UPower's property signal (LidIsClosed) and an
inotify watch on buttons.conf; nothing runs until the button is pressed or
the lid moves. A
press starts at most one timer (the hold, or the wait for a second press),
gone within HOLD_MS.
"""
import os
import socket
import sys

from gi.repository import Gio, GLib

LOGIND = "org.freedesktop.login1"
LOGIND_PATH = "/org/freedesktop/login1"
LOGIND_IFACE = "org.freedesktop.login1.Manager"
LOCK_NAME = "org.kiteos.Lock"
KEY = os.environ.get("KITE_POWER_KEY", "KEY_POWER")

# (id, icon, label, command) in the order the card shows them (Windows'
# power menu: Sleep, Shut down, Restart; Hibernate after Sleep where it works).
CHOICES = (
    ("sleep", "weather-clear-night-symbolic", "Sleep", ["systemctl", "suspend"]),
    ("hibernate", "document-save-symbolic", "Hibernate", ["systemctl", "hibernate"]),
    ("poweroff", "system-shutdown-symbolic", "Shut down", ["systemctl", "poweroff"]),
    ("reboot", "system-reboot-symbolic", "Restart", ["systemctl", "reboot"]),
)


def log(text):
    print("kiteshell.power: %s" % text, flush=True)


# ---------------------------------------------------------------- logic

def choices(can):
    """The card's choices. CAN maps logind's answers ("CanSuspend" ...) to
    "yes", "no", "challenge", "na"; a choice logind says no to is left out,
    except Shut down, which is always offered."""
    ask = {"sleep": "CanSuspend", "hibernate": "CanHibernate", "poweroff": "CanPowerOff",
           "reboot": "CanReboot"}
    out = []
    for cid, icon, label, cmd in CHOICES:
        answer = can.get(ask[cid])
        if cid == "hibernate":
            ok = answer == "yes"               # only where it is really set up
        elif cid == "poweroff":
            ok = True
        else:
            ok = answer in (None, "yes", "challenge")
        if ok:
            out.append((cid, icon, label, cmd))
    return out


ACTIONS = ("sleep", "hibernate", "poweroff", "nothing")
TWICE_MS = 400              # a second press within this counts as two
HOLD_MS = 1500              # held this long it is a hold (before firmware cut-offs at 4 s)
HOLD_SEEN_MS = 25           # a press this long shows the button reports holds


def press_action(locked, dialog_open, choice="ask", screen_off=False, can_screen_off=False):
    """What the button does now: "menu", "sleep", "hibernate", "poweroff",
    "lock", "screen-off", "wake" or "nothing". CHOICE is Settings' answer
    for a press, two presses or a hold ("ask" shows the card, "lock" locks
    and switches the screen off). A dark screen (SCREEN_OFF) is only
    switched on ("wake"), locked or not. With the screen locked nobody can
    choose on the card: "ask" and "lock" switch it off, as a phone's button
    does. CAN_SCREEN_OFF: the
    compositor can do that (kite-power-key); without it, "ask" sleeps on the
    lock screen, as Windows does."""
    if dialog_open:
        return "nothing"
    if screen_off:
        return "wake"
    if choice in ACTIONS:
        return choice
    if locked:
        if can_screen_off:
            return "screen-off"
        return "sleep" if choice != "lock" else "nothing"
    if choice == "lock":
        return "lock"
    return "menu"


class Presses:
    """One press, two presses or a hold, from the button's press and release
    (kite-power-key) or its press alone (the key binding: release() comes
    straight after with held_ms -1). Logic only; PowerButton keeps the
    timers this asks for:

        press(wake_only, hold_on)  -> "wake", "twice", "start-hold" or "none"
        hold_ran_out()             -> "hold" or "none"     (after HOLD_MS)
        release(twice_on)          -> "single", "start-wait" or "none"
        wait_ran_out()             -> "single" or "none"   (after TWICE_MS)

    "wake": the press only switches the screen on (it was dark); its
    release does nothing and it is not the first of two."""

    def __init__(self):
        self.down = False
        self.done = False           # this press has done its part (twice, hold, wake)
        self.waiting = False        # a single press waits for a second

    def press(self, wake_only=False, hold_on=False):
        self.down = True
        self.done = False
        if wake_only:
            self.waiting = False
            self.done = True
            return "wake"
        if self.waiting:
            self.waiting = False
            self.done = True
            return "twice"
        return "start-hold" if hold_on else "none"

    def hold_ran_out(self):
        if self.down and not self.done:
            self.done = True
            return "hold"
        return "none"

    def release(self, twice_on=False):
        was_down, self.down = self.down, False
        if not was_down or self.done:
            return "none"
        if twice_on:
            self.waiting = True
            return "start-wait"
        return "single"

    def wait_ran_out(self):
        if self.waiting:
            self.waiting = False
            return "single"
        return "none"


def quick_second(gap_ms):
    """Did a press come soon enough after the one before to show that the
    button passes on two presses in a row? GAP_MS: between the two presses,
    None when there was no press before."""
    return gap_ms is not None and 0 <= gap_ms < TWICE_MS


def reports_holds(held_ms):
    """Does a press this long show that the button reports how long it is
    held? Drivers that send down and up together give 0 ms; -1 is no time
    at all (the key binding)."""
    return held_ms is not None and held_ms >= HOLD_SEEN_MS


def lid_action(choice, closed, docked):
    """What closing the lid does here: None (logind's own, or nothing to
    do) or one of "hibernate", "poweroff", "nothing". Sleep is left to
    logind; with another screen in use (DOCKED) the lid only switches the
    built-in screen off (lid.py)."""
    if not closed or docked or choice not in ACTIONS or choice == "sleep":
        return None
    return choice


def wants_lid(choice):
    """Does the shell take the lid from logind for this choice?"""
    return choice in ACTIONS and choice != "sleep"


def command(action, can_hibernate=None):
    """The systemctl command for an action; hibernation falls back to sleep
    where logind says it does not work."""
    if action == "hibernate" and can_hibernate == "yes":
        return ["systemctl", "hibernate"]
    if action in ("sleep", "hibernate"):
        return ["systemctl", "suspend"]
    if action == "poweroff":
        return ["systemctl", "poweroff"]
    return None


def screen_off_for(on_battery, times):
    """The compositor's dpms_timeout for the power source in force: kite-powerd
    applies it now; the rule lives in kiteshell/idlepolicy.py."""
    from . import idlepolicy
    return idlepolicy.screen_off_for(on_battery, times)


def choices_now():
    """Settings' choices: {"POWER_BUTTON", "POWER_TWICE", "POWER_HOLD",
    "LID_CLOSE", "POWER_TWICE_SEEN", "POWER_HOLD_SEEN"} (defaults when unset)."""
    try:
        from kitesettings import power as settings
        return settings.buttons()
    except Exception as e:
        log("buttons.conf: %s" % e)
        return {"POWER_BUTTON": "ask", "POWER_TWICE": "nothing", "POWER_HOLD": "nothing",
                "LID_CLOSE": "sleep", "POWER_TWICE_SEEN": False, "POWER_HOLD_SEEN": False}


def note_seen(what):
    """The button can do WHAT ("twice", "hold"): Settings shows its row."""
    try:
        from kitesettings import power as settings
        settings.set_seen(what)
    except Exception as e:
        log("buttons.conf: %s" % e)


def binding_request(key=KEY):
    return {"binding": key, "exec-always": True}


def is_our_event(event, binding_id):
    return (isinstance(event, dict) and event.get("event") == "command-binding"
            and event.get("binding-id") == binding_id)


def key_event(event, binding_id=None):
    """The compositor's event as ("press", screen_was_off) or ("release",
    held_ms), a list: a key binding's event is a press and its release at
    once (no time); anything else []."""
    if not isinstance(event, dict):
        return []
    name = event.get("event")
    if name == "kite-power-key/press":
        return [("press", bool(event.get("screen_was_off")))]
    if name == "kite-power-key/release":
        held = event.get("held_ms")
        return [("release", held if isinstance(held, int) else -1)]
    if binding_id is not None and is_our_event(event, binding_id):
        return [("press", False), ("release", -1)]
    return []


# ---------------------------------------------------------------- the compositor

class KeyWatch:
    """The power key, through the compositor's IPC: `callback(kind, value)`
    with ("press", screen_was_off) and ("release", held_ms). kite-power-key
    when it is loaded (`self.plugin`), else Wayfire's key binding (press
    only; release follows at once with -1). The watch or the binding lives
    as long as this connection: closing it (or the shell ending) gives the
    key back."""

    WAIT = 2.0                  # s for an answer

    def __init__(self, callback):
        self.callback = callback
        self.sock = None
        self.source = None
        self.binding = None
        self.plugin = False

    def connect(self):
        from . import wf
        path = wf.socket_path()
        if not path:
            raise OSError("no compositor socket")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.WAIT)
        wf.knock(self.sock, path, self.WAIT)
        return wf

    def start(self):
        wf = self.connect()
        wf._send(self.sock, "kite-power-key/watch", {})
        answer = wf._receive(self.sock)
        if isinstance(answer, dict) and answer.get("result") == "ok":
            self.plugin = True
        else:                                    # no kite-power-key: the key binding
            self.sock.close()
            wf = self.connect()
            wf._send(self.sock, "command/register-binding", binding_request())
            answer = wf._receive(self.sock)
            if not isinstance(answer, dict) or answer.get("result") != "ok" or "binding-id" not in answer:
                self.close()
                raise OSError("the compositor did not take %s: %s" % (KEY, answer))
            self.binding = answer["binding-id"]
        self.sock.settimeout(None)
        self.source = GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT,
                                        GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._ready)
        return self.binding

    def _ready(self, _fd, condition):
        from . import wf
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            self.source = None
            self.close()
            return False
        try:
            event = wf._receive(self.sock)
        except (OSError, ValueError):
            self.source = None
            self.close()
            return False
        for kind, value in key_event(event, self.binding):
            try:
                self.callback(kind, value)
            except Exception as e:
                log("%s: %s: %s" % (kind, type(e).__name__, e))
        return True

    def close(self):
        if self.source is not None:
            GLib.source_remove(self.source)
            self.source = None
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
        if hasattr(self, "on_closed") and callable(self.on_closed):
            self.on_closed()


# ---------------------------------------------------------------- the part

class PowerButton:
    def __init__(self, app):
        self.app = app
        self.keys = None
        self.inhibitor = None          # Gio.UnixFDList holding logind's fd
        self.lid_inhibitor = None      # the same for the lid, only while it is ours
        self.lid_asking = False
        self.dialog = None
        self.system = None
        self.upower = None
        self.upower_handler = 0
        self.lid_closed = None
        self.conf_monitor = None
        self.presses = Presses()
        self.hold_timer = 0
        self.wait_timer = 0
        self.last_press = None         # GLib monotonic time of the last press (µs)

    def start(self):
        action = Gio.SimpleAction.new("power-menu", None)
        action.connect("activate", lambda *_a: self.show_menu())
        self.app.add_action(action)
        try:
            self.system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error as e:
            log("no system bus (%s)" % e.message)
        self.watch_power()
        self.take_key()
        return self

    AGAIN_S, MOST = 5, 60               # a compositor that had no time to answer is asked again
    again = 0

    def take_key(self, tried=0):
        """From the compositor; once more when it was busy, or when the connection was cut: on a phone nobody else has the key."""
        self.again = 0
        keys = KeyWatch(self.key)
        try:
            keys.start()
        except (OSError, ValueError) as e:
            # Without the key the inhibitor would make the button do nothing.
            keys.close()
            if tried == 0:
                log("power key not taken, logind keeps it (%s)" % e)
            if isinstance(e, (TimeoutError, BlockingIOError)) and tried < self.MOST:
                self.again = GLib.timeout_add_seconds(self.AGAIN_S, lambda: self.take_key(tried + 1) and False)
            return
        if tried:
            log("power key taken at last")
        self.keys = keys
        keys.on_closed = self.lost
        self.inhibit()

    def lost(self):
        """The connection is gone: with the compositor, or cut while this program stood still."""
        self.keys = None
        self.release()
        if not self.again:
            self.again = GLib.timeout_add_seconds(self.AGAIN_S, lambda: self.take_key(1) and False)

    def stop(self):
        self.stop_timers()
        if self.again:
            GLib.source_remove(self.again)
            self.again = 0
        if self.keys is not None:
            keys, self.keys = self.keys, None
            keys.on_closed = None
            keys.close()
        self.release()
        self.release_lid()
        if self.conf_monitor is not None:
            self.conf_monitor.cancel()
            self.conf_monitor = None
        if self.upower is not None and self.upower_handler:
            self.upower.disconnect(self.upower_handler)
        self.upower = None
        if self.dialog is not None:
            self.dialog.close()

    # ---- UPower: the lid ----
    def watch_power(self):
        if self.system is None:
            return
        Gio.DBusProxy.new(self.system, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None,
                          "org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower",
                          None, self.on_upower)
        try:
            from kitesettings import power as settings
            path = settings.buttons_path()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.conf_monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.conf_monitor.connect("changed", lambda *_a: self.follow_lid_choice())
        except Exception as e:
            log("buttons.conf not watched (%s)" % e)

    def on_upower(self, _source, result):
        try:
            proxy = Gio.DBusProxy.new_finish(result)
        except GLib.Error as e:
            log("UPower: %s" % e.message)
            return
        if not proxy.get_name_owner():
            return
        self.upower = proxy
        self.upower_handler = proxy.connect("g-properties-changed", self.on_upower_changed)
        self.lid_closed = self.cached("LidIsClosed")
        self.follow_lid_choice()

    def cached(self, name):
        value = self.upower.get_cached_property(name) if self.upower is not None else None
        return bool(value.unpack()) if value is not None else None

    def on_upower_changed(self, _proxy, changed, _invalidated):
        changed = changed.unpack()
        if "LidIsClosed" in changed:
            closed = bool(changed["LidIsClosed"])
            was, self.lid_closed = self.lid_closed, closed
            if closed and not was:
                self.lid_shut()

    # ---- the lid ----
    def follow_lid_choice(self):
        lid_present = self.cached("LidIsPresent")
        want = bool(lid_present) and wants_lid(choices_now()["LID_CLOSE"])
        if want and self.lid_inhibitor is None and not self.lid_asking and self.system is not None:
            self.lid_asking = True
            self.system.call_with_unix_fd_list(
                LOGIND, LOGIND_PATH, LOGIND_IFACE, "Inhibit",
                GLib.Variant("(ssss)", ("handle-lid-switch", "KiteOS",
                                        "Closing the lid does what Settings says", "block")),
                GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, -1, None, None, self.on_lid_inhibited)
        elif not want:
            self.release_lid()

    def on_lid_inhibited(self, bus, result):
        self.lid_asking = False
        try:
            _value, fds = bus.call_with_unix_fd_list_finish(result)
        except GLib.Error as e:
            log("logind keeps the lid (%s)" % e.message)
            return
        self.lid_inhibitor = fds
        if not wants_lid(choices_now()["LID_CLOSE"]):       # changed back meanwhile
            self.release_lid()

    def release_lid(self):
        if self.lid_inhibitor is not None:
            for fd in self.lid_inhibitor.steal_fds():
                try:
                    os.close(fd)
                except OSError:
                    pass
            self.lid_inhibitor = None

    @staticmethod
    def docked():
        """Is another screen than the built-in one in use?"""
        from . import lid
        code, text = lid.run(["wlr-randr", "--json"])
        outputs = lid.parse_outputs(text) if code == 0 else []
        return any(o["enabled"] and not lid.is_internal(o["name"]) for o in outputs)

    def lid_shut(self):
        if self.lid_inhibitor is None:
            return                              # logind does it (Sleep), or the shell has no say
        what = lid_action(choices_now()["LID_CLOSE"], True, self.docked())
        if what is None or what == "nothing":
            log("lid closed: %s" % ("another screen is in use" if what is None else "nothing, as chosen"))
            return
        cmd = command(what, self.can().get("CanHibernate"))
        log("lid closed: %s" % " ".join(cmd))
        self.run(cmd)

    # ---- logind ----
    def inhibit(self):
        if self.system is None:
            return
        self.system.call_with_unix_fd_list(
            LOGIND, LOGIND_PATH, LOGIND_IFACE, "Inhibit",
            GLib.Variant("(ssss)", ("handle-power-key", "KiteOS",
                                    "The power button asks what to do", "block")),
            GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, -1, None, None,
            self.on_inhibited)

    def on_inhibited(self, bus, result):
        try:
            _value, fds = bus.call_with_unix_fd_list_finish(result)
        except GLib.Error as e:
            log("logind keeps the power button (%s)" % e.message)
            return
        if self.keys is None:            # stopped meanwhile
            for fd in fds.steal_fds():
                os.close(fd)
            return
        self.inhibitor = fds

    def release(self):
        if self.inhibitor is not None:
            for fd in self.inhibitor.steal_fds():
                try:
                    os.close(fd)
                except OSError:
                    pass
            self.inhibitor = None

    def can(self):
        answers = {}
        if self.system is None:
            return answers
        for name in ("CanSuspend", "CanHibernate", "CanPowerOff", "CanReboot"):
            try:
                reply = self.system.call_sync(LOGIND, LOGIND_PATH, LOGIND_IFACE, name, None,
                                              GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE,
                                              1000, None)
                answers[name] = reply.unpack()[0]
            except GLib.Error:
                pass
        return answers

    # ---- a press ----
    def locked(self):
        try:
            bus = self.app.get_dbus_connection()
            reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                  "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (LOCK_NAME,)),
                                  GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NONE, 1000, None)
            return reply.unpack()[0]
        except (GLib.Error, AttributeError):
            return False

    def can_screen_off(self):
        return self.keys is not None and self.keys.plugin

    def key(self, kind, value):
        """The compositor's ("press", screen_was_off) or ("release", held_ms)."""
        chosen = choices_now()
        twice_on = chosen["POWER_TWICE"] != "nothing" and chosen["POWER_TWICE_SEEN"]
        if kind == "press":
            now = GLib.get_monotonic_time()
            gap = (now - self.last_press) // 1000 if self.last_press is not None else None
            self.last_press = now
            if quick_second(gap) and not chosen["POWER_TWICE_SEEN"]:
                log("power button: it passes on two presses in a row (%d ms apart)" % gap)
                note_seen("twice")
            wake_only = bool(value)
            hold_on = chosen["POWER_HOLD"] != "nothing" and chosen["POWER_HOLD_SEEN"]
            step = self.presses.press(wake_only, hold_on)
            if step in ("wake", "twice"):
                self.stop_timers()
            if step == "wake":
                log("power button: the screen comes on")
            elif step == "twice":
                self.act(chosen["POWER_TWICE"], "pressed twice")
            elif step == "start-hold":
                self.hold_timer = GLib.timeout_add(HOLD_MS, self.hold_ran_out)
            return
        if reports_holds(value) and not chosen["POWER_HOLD_SEEN"]:
            log("power button: it reports holds (%d ms)" % value)
            note_seen("hold")
        if self.hold_timer:
            GLib.source_remove(self.hold_timer)
            self.hold_timer = 0
        step = self.presses.release(twice_on)
        if step == "start-wait":
            self.wait_timer = GLib.timeout_add(TWICE_MS, self.wait_ran_out)
        elif step == "single":
            self.act(chosen["POWER_BUTTON"], "pressed")

    def hold_ran_out(self):
        """Held, unless the release is known to the compositor already and only not here yet (a busy
        computer): it is asked for all it has first, as a hold may shut the computer down."""
        from . import wf
        self.hold_timer = 0

        def decide(_answer=None):
            if self.presses.hold_ran_out() == "hold":
                self.act(choices_now()["POWER_HOLD"], "held")
            return False

        def after_events(_answer):
            GLib.idle_add(decide)
        if not wf.order("kite-keyboard/state", then=lambda _a: wf.order("kite-keyboard/state", then=after_events) or decide()):
            decide()
        return False

    def wait_ran_out(self):
        self.wait_timer = 0
        if self.presses.wait_ran_out() == "single":
            self.act(choices_now()["POWER_BUTTON"], "pressed")
        return False

    def stop_timers(self):
        for name in ("hold_timer", "wait_timer"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)

    def pressed(self):
        """One press as before (tests, and kite-shell-action callers)."""
        self.act(choices_now()["POWER_BUTTON"], "pressed")

    def act(self, choice, how):
        what = press_action(self.locked(), self.dialog is not None and self.dialog.is_open(),
                            choice, False, self.can_screen_off())
        if what == "menu":
            self.show_menu()
        elif what == "lock":
            log("power button %s: lock, then the screen off" % how)
            self.lock_then_screen_off()
        elif what == "screen-off":
            log("power button %s: the screen off" % how)
            self.screen_off_now()
        elif what not in ("nothing", "wake"):
            cmd = command(what, self.can().get("CanHibernate") if what == "hibernate" else None)
            log("power button %s: %s" % (how, " ".join(cmd)))
            self.run(cmd)

    def screen_off_now(self):
        from . import wf
        if not wf.order("kite-power-key/screen-off"):
            log("screen off: no compositor")

    def lock_then_screen_off(self):
        """kite-lock returns once the lock screen covers everything (0), or
        1 when it could not lock: the screen goes off only after a 0."""
        try:
            pid, *_ = GLib.spawn_async(["kite-lock"], flags=GLib.SpawnFlags.SEARCH_PATH
                                       | GLib.SpawnFlags.DO_NOT_REAP_CHILD
                                       | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                                       | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        except GLib.Error as e:
            log("kite-lock: %s" % e.message)
            return

        def done(child, status):
            GLib.spawn_close_pid(child)
            if os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0:
                if self.can_screen_off():
                    self.screen_off_now()
            else:
                log("kite-lock did not lock (%s)" % status)

        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, done)

    @staticmethod
    def run(cmd):
        from . import sessionend
        if sessionend.takes(cmd):
            sessionend.start(cmd[1])
            return
        try:
            GLib.spawn_async(cmd, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                             | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        except GLib.Error as e:
            log("%s: %s" % (" ".join(cmd), e.message))

    def sign_out(self):
        # kite-shell-guard must not start the shell again as the session ends.
        from . import app as shell_app
        shell_app.mark_ending()
        try:
            from . import quick
            quick.sign_out()
            return
        except Exception as e:                 # the panel's part is missing: logind's way
            log("sign out: %s" % e)
        sid = os.environ.get("XDG_SESSION_ID")
        if sid:
            self.run(["loginctl", "terminate-session", sid])

    # ---- the card ----
    def show_menu(self):
        if self.dialog is not None and self.dialog.is_open():
            return
        from gi.repository import Gtk
        from . import sysdialog
        self.dialog = sysdialog.Dialog(self.app, "kite-power-dialog")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.pack_start(sysdialog.heading("Power", "Choose what the computer does now."), False, False, 0)
        row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        first = None
        for cid, icon, label, cmd in choices(self.can()):
            tile = self.tile(icon, label)
            tile.connect("clicked", lambda _b, c=cmd: self.choose(c))
            row.pack_start(tile, False, False, 0)
            if first is None:
                first = tile
        box.pack_start(row, False, False, 0)
        foot = Gtk.Box(spacing=8)
        out = sysdialog.button("Sign out")
        out.get_style_context().add_class("kite-dialog-link")
        out.connect("clicked", lambda *_a: (self.dialog.close(), self.sign_out()))
        foot.pack_start(out, False, False, 0)
        cancel = sysdialog.button("Cancel")
        cancel.connect("clicked", lambda *_a: self.dialog.close())
        foot.pack_end(cancel, False, False, 0)
        box.pack_start(foot, False, False, 0)
        self.dialog.set_content(box)
        self.dialog.present(focus=first)

    @staticmethod
    def tile(icon, label):
        from gi.repository import Gtk
        b = Gtk.Button()
        b.get_style_context().add_class("kite-power-tile")
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DND)
        image.set_pixel_size(24)               # a size Fluent draws (kiteshell/symbolsize.py)
        inner.pack_start(image, False, False, 0)
        inner.pack_start(Gtk.Label(label=label), False, False, 0)
        b.add(inner)
        return b

    def choose(self, cmd):
        if self.dialog is not None:
            self.dialog.close()
        self.run(cmd)


_part = None


def start(app):
    global _part
    _part = PowerButton(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("power"))
