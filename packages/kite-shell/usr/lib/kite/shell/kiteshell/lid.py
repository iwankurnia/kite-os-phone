"""The built-in screen with the lid closed and another screen in use, and
never a computer without a picture. Part of kite-shell.

logind leaves a laptop awake when its lid is closed while another screen is
attached (HandleLidSwitchDocked=ignore), but the closed built-in screen would
stay part of the desktop: windows, Start and the taskbar could land on a
screen nobody sees. In 1.x xfsettingsd switched it off; here:

* lid closed, and another screen is on: the built-in screen is switched off
  (`kite-shell-config set output:NAME mode off`, the same way Settings >
  Display changes a screen), so everything moves to the screens in use. One
  that showed the built-in screen's picture (Duplicate) gets its own first;
* lid opened, or the last other screen goes: both are as they were;
* lid closed and no other screen: nothing here; logind puts the computer to
  sleep as before.

And on every computer, lid or not: when the last screen with a picture of its
own goes (a cable pulled, a dock left behind) while the one that is still
there was switched off ("Only the second screen") or showed the lost screen's
picture, nothing would be on: the compositor carries on with a screen nobody
can see. Then

* the screen that is there is switched on, the built-in one before others,
  also at the start of a session;
* when the screen it was chosen with comes back, on any connector, the choice
  is back too, as Windows does; with another screen the desktop extends. A
  choice made meanwhile (kitesettings/arrange.py) ends that.

What counts is which screens SHOULD have a picture (their `mode` setting), not
which are lit: one that the idle timer or a cast darkened comes back by
itself.

Two screens in use touch, the second on the side it was put last (Settings >
Display): also after another scale or rotation, on another connector, or when
the settings of one had it at a place that belongs to another. Screens
arranged by hand are left alone while they touch on that side.

The built-in screen is the one whose connector is eDP, LVDS or DSI (what the
kernel calls a laptop's panel), so nothing is assumed about the computer.
Notes: ~/.local/state/kite/lid-output.json (what the closed lid switched off)
and only-screen.json (a screen that is off by choice, and with which others),
so the next session knows too.

Events only: UPower's LidIsClosed property (PropertiesChanged; logind's own
LidClosed property sends no change signal) and GDK's monitor-added/removed.
Costs nothing while idle; one wlr-randr per lid or screen change, and one
kite-shell-config more with a second screen or a note.
"""
import json
import os
import subprocess
import sys

from gi.repository import GLib

from kitesettings import randr

INTERNAL = ("eDP", "LVDS", "DSI")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     "kite", "lid-output.json")
ONLY = os.path.join(os.path.dirname(STATE), "only-screen.json")
SETTLE_MS = 400                 # a dock brings several screens at once
AGAIN_MS = (400, 1500, 5000)    # looks after a change made here, or a command that failed
BUSY = 8                        # changes made here within CALM_S: more would only flicker
CALM_S = 10


def log(text):
    print("kiteshell.lid: %s" % text, flush=True)


# ---------------------------------------------------------------- logic

def is_internal(name, internal=None):
    """eDP-1, LVDS-1, DSI-1 ... (KITE_LID_INTERNAL names one for tests)."""
    override = internal if internal is not None else os.environ.get("KITE_LID_INTERNAL")
    if override:
        return name in override.split(",")
    return name.split("-")[0] in INTERNAL


def dark(value):
    """A `mode` setting that gives a screen no picture of its own."""
    value = (value or "").strip()
    return value == "off" or value.startswith("mirror")


class Look:
    """One look at the screens. SCREENS: parse_outputs(), without a cast's;
    MODES, PLACES: {name: the person's `mode`, `position`}; KEPT: {name: the
    mode a screen had before it was switched off}. FAILED: nothing is lit
    though nobody is idle, so a screen that should have a picture and has
    none will not get one. SIDES: {screen: the side of the first screen it
    was put on}, SIDE for one not seen yet that has no place. decide()
    fills `changes`, [(name, key, value or None)] in the order they are to be
    made, and changes the two notes."""

    def __init__(self, screens, modes, places, closed, lid=None, only=None, kept=None, internal=None, failed=False,
                 sides=None, side="right"):
        self.screens = {s["name"]: s for s in screens}
        self.modes = dict(modes)
        self.places = dict(places)
        self.closed = closed
        self.lid = lid
        self.only = only
        self.kept = kept or {}
        self.failed = failed
        self.sides, self.side = sides or {}, side
        self.builtin = next((n for n in self.screens if is_internal(n, internal)), None)
        self.changes = []
        self.said = []

    def own(self, name):
        """Has NAME a picture of its own (or will have, once it is awake)?"""
        return name in self.screens and not dark(self.modes.get(name))

    def mode(self, name, value):
        if (self.modes.get(name) or None) != (value or None):
            self.changes.append((name, "mode", value))
            self.modes[name] = value

    def decide(self):
        if self.screens:
            self.lid_rule()
            self.picture_rule()
            if not self.changes:
                self.place_rule()
        return self

    def lid_rule(self):
        name = self.builtin
        if name is None:
            return
        beside = [n for n in self.screens if n != name]
        copies = [n for n in beside if (self.modes.get(n) or "").split() == ["mirror", name]]
        note = self.lid if self.lid and self.lid.get("name") == name else None
        if self.closed and self.screens[name]["enabled"] and \
                (copies or any(self.own(n) and self.screens[n]["enabled"] for n in beside)):
            had = self.modes.get(name)
            if not had and note and not dark(note.get("had")):
                had = note.get("had")            # Extend was chosen with the lid closed: its mode is still wanted
            if note and note.get("again"):       # the last try got half way: these were copies then
                copies += [n for n in note.get("copies") or [] if n in beside and n not in copies and self.own(n)]
            for n in copies:
                self.mode(n, None)               # its own picture before the other one goes
            self.mode(name, "off")
            self.lid = {"name": name, "had": had, "copies": copies}
            self.said.append("lid closed with another screen: %s off" % name)
        elif note and (self.modes.get(name) or "").strip() != "off" and not note.get("again"):
            self.lid = None                      # switched on by somebody else
        elif note and not (self.closed and any(self.own(n) for n in beside)):
            if (self.modes.get(name) or "").strip() == "off":
                self.mode(name, note.get("had"))
            for n in note.get("copies") or []:   # also one that is away: the setting is its connector's
                if not self.modes.get(n):
                    self.mode(n, "mirror %s" % name)
            self.lid = None
            self.said.append("%s back on" % name)

    def picture_rule(self):
        """Never without a picture; and the choice that led there, kept."""
        pictured = [n for n in self.screens if self.own(n) and not (self.failed and not self.screens[n]["enabled"])]
        note = self.only
        if not pictured:
            name = self.builtin or next((n for n in self.screens if not self.own(n)), next(iter(self.screens)))
            same = note if note and note.get("name") == name else None
            had = same.get("had") if same and same.get("on") else self.modes.get(name)
            self.mode(name, self.kept.get(name))
            self.only = {"name": name, "had": had, "screens": (same or {}).get("screens") or [], "on": True,
                         "set": self.modes.get(name)}
            self.said.append("no other screen is left: %s on" % name)
            return
        if self.lid:
            return                               # off by the lid, not by choice
        if note and note.get("on"):
            name = note.get("name")
            if name not in self.screens or (self.modes.get(name) or None) != (note.get("set") or None):
                self.only = None                 # something else was chosen since
                return
            again = next((n for n in pictured if n != name and self.screens[n]["enabled"]       # it does light up
                          and self.screens[n]["screen"] in (note.get("screens") or [])), None)
            if again and dark(note.get("had")):
                self.mode(name, "off" if note["had"].strip() == "off" else "mirror %s" % again)
                self.said.append("the screen is back: %s %s" % (name, self.modes[name]))
                self.only = None                 # noted again below, as it is now
            else:
                return
        found = [n for n in self.screens if not self.own(n)]
        name = self.builtin if self.builtin in found else None if self.own(self.builtin) else found[0] if found else None
        if name is None:
            self.only = None
            return
        source = (self.modes[name].split() + [""])[1]
        others = [source] if source in pictured else pictured
        self.only = {"name": name, "had": self.modes[name], "on": False,
                     "screens": [self.screens[n]["screen"] for n in others]}

    def place_rule(self):
        """The screens in use touch. The second one is on the side of the
        first that was chosen for it; without a choice they stay where they
        are, unless they overlap or there is a gap. (One without a place is
        put to the right of all by the compositor.)"""
        lit = [dict(s, known=s["screen"] in self.sides) for n, s in self.screens.items()
               if s["enabled"] and self.own(n) and s.get("box")]
        if len(lit) < 2:
            return
        # A side is one of the built-in screen: it says nothing while that is off.
        away = self.builtin is not None and self.builtin not in [s["name"] for s in lit]
        if away:
            lit = [dict(s, known=False) for s in lit]
        order = randr.in_order(lit)
        if self.builtin:
            order.sort(key=lambda s: s["name"] != self.builtin)
        boxes = {s["name"]: s["box"] for s in order}
        first, second = list(boxes)[:2]
        want = self.sides.get(order[1]["screen"]) if order[1]["known"] else None
        if want is None and self.builtin and not away and len(boxes) == 2 and not self.places.get(second):
            want = self.side                    # a screen not seen before, and nobody has placed it
        alone = not want and self.loose(first, boxes)
        if alone:                               # the first one shrank, say: the nearest comes to it
            x, y = middle(boxes[first])
            second = min(list(boxes)[1:], key=lambda n: abs(middle(boxes[n])[0] - x) + abs(middle(boxes[n])[1] - y))
        a, b = boxes[first], boxes[second]
        if randr.side_of(a, b) != want if want else alone or self.loose(second, boxes):
            where = want or (self.side if randr.overlap(a, b) else randr.side_by_middles(a, b))
            one, two = randr.places(a[2:], b[2:], where)
            for n, (x, y) in ((first, one), (second, two)):
                boxes[n] = (x, y) + boxes[n][2:]
                if self.places.get(n) != "%d,%d" % (x, y):
                    self.changes.append((n, "position", "%d,%d" % (x, y)))
            self.said.append("%s put %s %s" % (second, where, first))
        for n in boxes:
            if n not in (first, second) and self.places.get(n) and self.loose(n, boxes):
                self.changes.append((n, "position", None))
                self.said.append("%s put at the end" % n)

    @staticmethod
    def loose(name, boxes):
        """On top of another screen, or beside none?"""
        others = [b for n, b in boxes.items() if n != name]
        return any(randr.overlap(boxes[name], b) for b in others) or \
            all(randr.side_of(boxes[name], b) is None for b in others)


def middle(box):
    return box[0] + box[2] / 2.0, box[1] + box[3] / 2.0


def parse_outputs(text):
    """name, enabled, which screen it is and its box (x, y, width, height on
    the desktop, or None) from `wlr-randr --json`."""
    try:
        items = [o for o in json.loads(text) if isinstance(o, dict)]
        outputs = randr.parse_json(json.dumps(items))
    except (ValueError, TypeError, AttributeError):
        return []
    found = []
    for out in outputs:
        box = randr.box(out)
        found.append({"name": out["name"], "enabled": out["enabled"], "screen": randr.screen_id(out),
                      "box": box if box[2] and box[3] else None})
    return found


def read_state(path=None):
    try:
        with open(path or STATE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) and isinstance(data.get("name"), str) and data["name"] else None
    except (OSError, ValueError):
        return None


def write_state(data, path=None):
    path = path or STATE
    if data is None:
        try:
            os.unlink(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def own_choices(listing, key):
    """{output: the person's KEY for it} from `kite-shell-config list`
    ("[section]" blocks of "key = value" lines); "" is the shell's own."""
    section, found = "", {}
    for line in listing.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif "=" in line and (section.startswith("output:") or section == "kite-shell"):
            k, value = (s.strip() for s in line.split("=", 1))
            if k == key and value:
                found[section.partition(":")[2]] = value
    return found


def keep(data, path=None):
    """write_state() that never stops what comes after it: a picture matters
    more than its note."""
    try:
        write_state(data, path)
    except (OSError, TypeError, ValueError) as e:
        log("%s: %s" % (type(e).__name__, e))


AWAKE = ("active", "dimmed", "locked")


def power_state():
    """kite-powerd's State: active, dimmed, locked, screen-off or asleep;
    None when it does not answer."""
    try:
        from gi.repository import Gio
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return bus.call_sync("org.kiteos.Power1", "/org/kiteos/Power1", "org.freedesktop.DBus.Properties", "Get",
                             GLib.Variant("(ss)", ("org.kiteos.Power1", "State")), GLib.VariantType.new("(v)"),
                             Gio.DBusCallFlags.NO_AUTO_START, 500, None).unpack()[0]
    except Exception:                            # noqa: BLE001  no such daemon
        return None


def cast_screens():
    """The names of the screens a cast made: not this module's business."""
    try:
        from . import castui
        return set(castui.cast_outputs(castui.read_state()))
    except Exception:                            # noqa: BLE001
        return set()


def place_cast(screens, cast):
    """A cast's screen beside the others again, when one of them moved, was
    turned or got another size and it lies on top of one or beside none."""
    boxes = {s["name"]: s["box"] for s in screens if s["enabled"] and s.get("box")}
    for name in cast:
        others = [b for n, b in boxes.items() if n not in cast]
        if name in boxes and others and Look.loose(name, dict({name: boxes[name]}, **{
                n: b for n, b in boxes.items() if n not in cast})):
            x, y, w, _h = max(others, key=lambda b: b[0] + b[2])
            code, _ = run(["wlr-randr", "--output", name, "--pos", "%d,%d" % (x + w, y)])
            log("%s, a cast's screen, put at the end%s" % (name, "" if code == 0 else " FAILED"))


def kept_modes():
    """{name: the mode it had before Settings or Super+P switched it off}."""
    from kitesettings import util
    return {n: m for n, m in util.read_display_off().items() if isinstance(m, str) and m.strip() and not dark(m)}


def chosen_sides(listing):
    """What Settings and Super+P wrote down, as Look() takes it."""
    from kitesettings import arrange, util
    last = own_choices(listing, arrange.SIDE[1]).get("")
    return {"sides": util.read_places(), "side": last if last in randr.SIDES else "right"}


# ---------------------------------------------------------------- the part

def run(cmd):
    try:
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=5)
        return done.returncode, done.stdout
    except (OSError, subprocess.SubprocessError) as e:
        log("%s: %s" % (cmd[0], e))
        return 1, ""


def setting(name, key, value):
    """Output NAME's KEY (None: KiteOS's own value); True when it is set."""
    if value:
        return run(["kite-shell-config", "set", "output:" + name, key, value])[0] == 0
    return run(["kite-shell-config", "unset", "output:" + name, key])[0] == 0


class Lid:
    def __init__(self, app):
        self.app = app
        self.client = None
        self.handlers = []
        self.monitors = None
        self.power = None            # the bus and the subscription to kite-powerd's State
        self.pending = 0
        self.ready = False           # UPower has said whether there is a lid
        self.tries = 0
        self.made = []               # when changes were made here, for BUSY
        self.unlit = 0               # looks in a row that found nothing lit and nobody idle

    def start(self):
        from gi.repository import Gdk
        display = Gdk.Display.get_default()
        if display is not None:
            self.monitors = display
            self.handlers.append(display.connect("monitor-added", lambda _d, m: (self.follow(m), self.changed())))
            self.handlers.append(display.connect("monitor-removed", lambda *_a: self.changed()))
            for i in range(display.get_n_monitors()):
                self.follow(display.get_monitor(i))
        try:
            import gi
            gi.require_version("UPowerGlib", "1.0")
            from gi.repository import UPowerGlib
            UPowerGlib.Client.new_async(None, self.on_client)
        except (ImportError, ValueError, AttributeError) as e:
            log("no UPower library (%s)" % e)
            self.begin()
        return self

    def follow(self, monitor):
        """Turned, scaled or moved: they may no longer touch. (The handler
        goes with the monitor.)"""
        if monitor is not None:
            monitor.connect("notify::geometry", lambda *_a: self.changed())

    def on_client(self, _source, result):
        try:
            client = UPowerGlib_finish(result)
        except GLib.Error as e:
            log("UPower: %s" % e.message)
            self.begin()
            return
        if client.get_lid_is_present():
            self.client = client
            self.handlers.append(client.connect("notify::lid-is-closed", lambda *_a: self.changed()))
            self.watch_power()
        self.begin()

    def watch_power(self):
        """The lid may close while everything is dark for idling: then
        nothing is done until the screens are lit again (a key of another
        keyboard), and that is no monitor's event."""
        try:
            from gi.repository import Gio
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            self.power = (bus, bus.signal_subscribe(
                "org.kiteos.Power1", "org.freedesktop.DBus.Properties", "PropertiesChanged", "/org/kiteos/Power1",
                None, Gio.DBusSignalFlags.NONE, lambda *a: self.on_power(a[5].unpack()[1].get("State"))))
        except GLib.Error as e:
            log("the power service: %s" % e.message)

    def on_power(self, state):
        if state in AWAKE and self.closed():
            self.changed()

    def begin(self):
        """The lid is known (or there is none): the first look, which also
        undoes what a session that ended with the lid closed left behind."""
        self.ready = True
        self.changed()

    def stop(self):
        for h in self.handlers:
            for obj in (self.client, self.monitors):
                try:
                    if obj is not None and obj.handler_is_connected(h):
                        obj.disconnect(h)
                except Exception:
                    pass
        self.handlers = []
        if self.power is not None:
            self.power[0].signal_unsubscribe(self.power[1])
            self.power = None

    def closed(self):
        return bool(self.client.get_lid_is_closed()) if self.client is not None else False

    def changed(self):
        self.tries = 0
        self.later(SETTLE_MS)

    def later(self, ms):
        """Settle first; one look for all that happens meanwhile."""
        if not self.ready:
            return
        if self.pending:
            GLib.source_remove(self.pending)
        self.pending = GLib.timeout_add(ms, self.apply)

    def again(self):
        """Look once more: after a change made here (no screen may come or go
        with it, so nothing else would say so) or a command that failed."""
        if self.tries < len(AGAIN_MS):
            self.later(AGAIN_MS[self.tries])
            self.tries += 1

    def busy(self):
        """More changes in CALM_S than any plugging needs: wait, rather than
        have the screens flicker."""
        now = GLib.get_monotonic_time() / 1e6
        self.made = [t for t in self.made if now - t < CALM_S]
        return len(self.made) >= BUSY

    def apply(self):
        self.pending = 0
        code, text = run(["wlr-randr", "--json"])
        cast = cast_screens()
        everything = parse_outputs(text) if code == 0 else []
        screens = [s for s in everything if s["name"] not in cast]
        lid, only = read_state(), read_state(ONLY)
        if not screens:
            self.again()                         # the compositor did not answer
            return GLib.SOURCE_REMOVE
        if len(screens) == 1 and screens[0]["enabled"] and not lid and not only:
            place_cast(everything, cast)
            return GLib.SOURCE_REMOVE            # the usual case: one wlr-randr and no more
        code, listing = run(["kite-shell-config", "list"])
        if code != 0:
            self.again()
            return GLib.SOURCE_REMOVE
        modes = own_choices(listing, "mode")
        unlit = not any(o["enabled"] for o in screens) and any(dark(modes.get(o["name"])) for o in screens)
        self.unlit = self.unlit + 1 if unlit and not cast and power_state() in AWAKE else 0
        try:
            found = Look(screens, modes, own_choices(listing, "position"), self.closed(), lid, only, kept_modes(),
                         failed=self.unlit > 1, **chosen_sides(listing)).decide()
        except Exception as e:                   # noqa: BLE001  a note somebody else wrote: without them
            log("%s: %s" % (type(e).__name__, e))
            keep(None)
            keep(None, ONLY)
            self.again()
            return GLib.SOURCE_REMOVE
        if found.changes and self.busy():
            log("too many changes: waiting")
            self.later(CALM_S * 1000)
            return GLib.SOURCE_REMOVE
        if found.lid != lid:
            keep(found.lid)
        if found.only != only:
            keep(found.only, ONLY)
        good = True
        for name, key, value in found.changes:
            good = setting(name, key, value) and good
        if not good:                             # the next look starts from the same facts
            keep(dict(found.lid or lid, again=True) if found.lid or lid else None)
            keep(only, ONLY)
        if found.changes:
            self.made.append(GLib.get_monotonic_time() / 1e6)
            log("; ".join(found.said) + ("" if good else " FAILED"))
            if found.only and found.only.get("on"):
                self.dark_again()
        if found.changes or self.unlit:
            self.again()
        else:
            place_cast(everything, cast)
        return GLib.SOURCE_REMOVE

    def dark_again(self):
        """The screen in use went while everything was dark for idling (some
        monitors drop off the cable when they sleep): the one switched on
        instead need not shine in an empty room. Any key or touch wakes it."""
        if power_state() == "screen-off":
            GLib.timeout_add(1500, self.screen_off)

    @staticmethod
    def screen_off():
        if power_state() != "screen-off":        # somebody is back
            return GLib.SOURCE_REMOVE
        from . import wf
        try:
            wf.call("kite-power-key/screen-off")
        except wf.Error as e:
            log("screen off: %s" % e)
        return GLib.SOURCE_REMOVE


def UPowerGlib_finish(result):
    from gi.repository import UPowerGlib
    return UPowerGlib.Client.new_finish(result)


_part = None


def lid_closed():
    """Is the lid closed, as far as the running part knows?"""
    return _part is not None and _part.closed()


def look_again():
    """Something was chosen that may move no screen (main loop only)."""
    if _part is not None:
        _part.changed()


def start(app):
    global _part
    _part = Lid(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("lid"))
