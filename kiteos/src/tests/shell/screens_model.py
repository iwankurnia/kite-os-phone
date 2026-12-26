"""A computer with screens for tests: kiteshell/lid.py, kitesettings/arrange.py
and kiteshell/project.py (the real code) against a model of what Wayfire 0.9
does with screens (src/core/output-layout.cpp), with virtual time and GDK's
monitor events. Not a test by itself.

    w = World(tmp_path, monkeypatch, {"eDP-1": {}, "HDMI-A-1": MSI})
    w.sign_in(); w.choose("second-only"); w.unplug("HDMI-A-1"); w.seen()

A screen that is `off` is dark; one that mirrors is lit only while the screen
it copies is there, on, and shows its own picture; the idle timer darkens all
of them without changing a setting; one in `broken` never lights up. Every
command takes `cmd_ms`, and while Super+P's thread (or Settings) waits for one
the shell's main loop goes on: lid.py looks in the middle of their changes, and
`inject = (N, call)` does something before the Nth command.
"""
import json

from kiteshell import lid, project
from kitesettings import arrange, randr, util

SELF, NONE, IDLE, MIRROR = "self", "none", "idle", "mirror"
MSI = {"make": "Microstep", "model": "MSI MP223", "serial": "PB1"}
DELL = {"make": "Dell", "model": "U2419H", "serial": "9"}
EPSON = {"make": "Epson", "model": "Projector", "serial": "7"}
LAPTOP, MONITOR = (1536, 960), (1920, 1080)     # on the desktop: the laptop at 125 %


class World:
    def __init__(self, tmp_path, monkeypatch, screens, cmd_ms=60, closed=False):
        self.tmp = tmp_path
        self.now, self.queue, self.ids = 0, [], 0
        self.conf = {}                          # (section, key) -> value: shell.ini
        self.off = {}                           # display-off.json
        self.plugged, self.source = {}, {}
        self.closed, self.cmd_ms = closed, cmd_ms
        self.part, self.monitors = None, set()
        self.dark_since, self.dark = None, []   # spells without any picture, in ms
        self.writes = 0
        self.fail = []                          # commands (their second word) that fail once
        self.asked = []
        self.broken = set()                     # screens that never light up
        self.power = "active"                   # kite-powerd's State
        self.size = {}                          # {name: (width, height)} of screens of another size
        self.seen_sides = {}                    # screen-places.json
        self.came = []                          # see boxes()
        self.inject, self.count, self.looking = None, 0, False
        w = self
        look = getattr(lid.Lid.apply, "real", lid.Lid.apply)

        def apply(part):                        # lid.py's own commands hold the main loop
            w.looking = True
            try:
                return look(part)
            finally:
                w.looking = False
        apply.real = look
        monkeypatch.setattr(lid.Lid, "apply", apply)
        monkeypatch.delenv("KITE_LID_INTERNAL", raising=False)
        monkeypatch.setattr(lid, "STATE", str(tmp_path / "lid.json"))
        monkeypatch.setattr(lid, "ONLY", str(tmp_path / "only.json"))
        monkeypatch.setattr(lid, "run", self.command)
        monkeypatch.setattr(lid, "cast_screens", lambda: {n for n in w.plugged if n.startswith("HEADLESS")})
        monkeypatch.setattr(lid, "lid_closed", lambda: w.closed)
        monkeypatch.setattr(lid, "power_state", lambda: w.power)
        from kiteshell import wf
        monkeypatch.setattr(wf, "order", lambda _name: w.idle() or True)      # kite-power-key/screen-off
        monkeypatch.setattr(lid, "GLib", type("GLib", (), {
            "SOURCE_REMOVE": False, "timeout_add": staticmethod(self.timeout_add),
            "source_remove": staticmethod(self.source_remove),
            "get_monotonic_time": staticmethod(lambda: w.now * 1000)}))
        monkeypatch.setattr(util, "wf_get", lambda s, k, default=None: (w.spend(), w.conf.get((s, k), default))[1])
        monkeypatch.setattr(util, "wf_set", lambda s, k, v: w.set((s, k), str(v)))
        monkeypatch.setattr(util, "wf_unset", lambda s, k: w.set((s, k), None))
        monkeypatch.setattr(util, "read_display_off", lambda: dict(w.off))
        monkeypatch.setattr(util, "write_display_off", lambda d: setattr(w, "off", dict(d)))
        monkeypatch.setattr(util, "read_places", lambda: dict(w.seen_sides))
        monkeypatch.setattr(util, "write_places", lambda d: setattr(w, "seen_sides", dict(d)))
        monkeypatch.setattr(randr, "read_outputs", self.read_outputs)
        monkeypatch.setattr(arrange.time, "sleep", lambda s: w.run_until(w.now + int(s * 1000)))
        from kiteshell import castui
        monkeypatch.setattr(castui, "cast_outputs", lambda _d: {n: "TV" for n in w.plugged if n.startswith("HEADLESS")})
        for name, ident in screens.items():
            self.plugged = dict({name: ident}, **self.plugged)      # the newest first, as wlr-randr lists them
        self.reconfigure()

    # ---- time
    def timeout_add(self, ms, call):
        self.ids += 1
        self.queue.append((self.now + ms, self.ids, call))
        return self.ids

    def source_remove(self, ident):
        self.queue = [e for e in self.queue if e[1] != ident]

    def spend(self):
        if self.looking:
            self.now += self.cmd_ms
            self.check()
            return
        self.count += 1
        if self.inject and self.count >= self.inject[0]:
            call, self.inject = self.inject[1], None
            call()
        self.run_until(self.now + self.cmd_ms)

    def run_until(self, end):
        for _ in range(400):
            due = sorted((e for e in self.queue if e[0] <= end), key=lambda e: e[:2])
            if not due:
                break
            self.queue.remove(due[0])
            self.now = max(self.now, due[0][0])
            due[0][2]()
        else:
            raise AssertionError("it never settles")
        self.now = max(self.now, end)
        self.check()

    def rest(self, ms=12000):
        self.run_until(self.now + ms)

    # ---- the compositor
    def mode(self, name):
        return self.conf.get(("output:" + name, "mode")) or "auto"

    def reconfigure(self):
        """A setting changed or a screen came: every screen as its setting
        says (which also wakes the ones the idle timer darkened)."""
        for name in self.plugged:
            mode = self.mode(name)
            self.source[name] = NONE if mode == "off" else MIRROR if mode.startswith("mirror") else SELF
        self.events()

    def lit(self, name):
        if name in self.broken:
            return False
        if self.source.get(name) == MIRROR:
            return self.source.get(self.mode(name).split()[1]) == SELF
        return self.source.get(name) == SELF

    def events(self):
        self.source = {n: s for n, s in self.source.items() if n in self.plugged}
        new = {n for n, s in self.source.items() if s in (SELF, IDLE)} or {"NOOP-1"}
        old, self.monitors = self.monitors, new
        if self.part is not None:
            for _ in new ^ old:
                self.part.changed()
        self.check()

    def seen(self):
        """The screens a person can see something on: not one under a closed lid."""
        return sorted(n for n in self.plugged if self.lit(n) and not (self.closed and lid.is_internal(n)))

    def check(self):
        dark = bool(self.plugged) and not self.seen()
        if dark and self.dark_since is None:
            self.dark_since = self.now
        elif not dark and self.dark_since is not None:
            self.dark.append(self.now - self.dark_since)
            self.dark_since = None

    def sized(self, name):
        return self.size.get(name) or (LAPTOP if lid.is_internal(name) else MONITOR)

    def boxes(self):
        """{name: (x, y, width, height)} of the screens with their own picture:
        at their place, or right of the others when they have none (wlroots'
        output_layout_reconfigure)."""
        # in the order they came on, the oldest at the left
        own = [n for n in self.came if self.source.get(n) == SELF]
        own += [n for n in reversed(list(self.plugged)) if self.source.get(n) == SELF and n not in own]
        self.came = own
        found, x, y = {}, 0, 0
        for name in own:
            place = self.conf.get(("output:" + name, "position"))
            if place:
                found[name] = tuple(int(v) for v in place.split(",")) + self.sized(name)
        if found:
            x, y = max((a + w, b) for a, b, w, _h in found.values())
        for name in own:
            if name not in found:
                found[name] = (x, y) + self.sized(name)
                x += self.sized(name)[0]
        return found

    def overlap(self):
        boxes = list(self.boxes().values())
        return any(randr.overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])

    def apart(self):
        """Is there a screen that touches none? (The pointer could not get there.)"""
        boxes = self.boxes()
        return len(boxes) > 1 and any(lid.Look.loose(n, boxes) for n in boxes)

    def where(self):
        """The side of the first screen the second is on."""
        first, second = self.card()["pair"]
        return randr.side_of(randr.box(first), randr.box(second))

    def resize(self, name, size, rest=True):
        """Another scale or rotation, set by somebody else (auto-rotate)."""
        self.size[name] = size
        if self.part is not None:
            self.part.changed()                 # notify::geometry
        if rest:
            self.rest()

    # ---- the programs
    def set(self, key, value):
        self.spend()
        old = self.conf.get(key)
        if value is None:
            self.conf.pop(key, None)
        else:
            self.conf[key] = value
        self.writes += 1
        if old != value and key[0].startswith("output:"):
            self.reconfigure()
        return True

    def items(self):
        boxes = self.boxes()
        return [dict(ident, name=n, enabled=self.lit(n), position=dict(zip("xy", boxes.get(n, (0, 0)))),
                     scale=1.0, modes=[{"width": self.sized(n)[0], "height": self.sized(n)[1], "refresh": 60.0,
                                        "preferred": True, "current": self.lit(n)}]) for n, ident in self.plugged.items()]

    def read_outputs(self):
        self.spend()
        return randr.parse_json(json.dumps(self.items()))

    def command(self, cmd):
        self.spend()
        self.asked.append(" ".join(cmd[:2]))
        if cmd[1] in self.fail:
            self.fail.remove(cmd[1])
            return 1, ""
        if cmd[0] == "wlr-randr":
            return 0, json.dumps(self.items())
        if cmd[1] == "list":
            return 0, "".join("[%s]\n%s = %s\n" % (s, k, v) for (s, k), v in self.conf.items())
        self.set((cmd[2], cmd[3]), cmd[4] if cmd[1] == "set" else None)
        return 0, ""

    # ---- the person
    def sign_in(self):
        """A new session: what the shell had in memory is gone."""
        self.queue = []
        self.part = lid.Lid(None)
        self.part.closed = lambda: self.closed
        self.part.begin()
        self.rest()

    def sign_out(self):
        self.queue, self.part = [], None

    def plug(self, name, ident, rest=True):
        self.plugged = dict({name: ident}, **self.plugged)
        self.reconfigure()
        if rest:
            self.rest()

    def unplug(self, name, rest=True):
        del self.plugged[name]
        self.events()
        if rest:
            self.rest()

    def lid(self, closed, rest=True):
        self.closed = closed
        self.check()
        self.part.changed()
        if rest:
            self.rest()

    def idle(self):
        self.power = "screen-off"
        self.source = {n: IDLE if s == SELF else s for n, s in self.source.items()}
        self.events()

    def wake(self):
        self.power = "active"
        self.source = {n: SELF if s == IDLE else s for n, s in self.source.items()}
        self.part.on_power("active")            # no event of a monitor
        self.rest()

    def card(self):
        return project.look()

    def choose(self, choice, rest=True):
        """Super+P, CHOICE, Enter; what use() returns, for go_back()."""
        card, self.count = self.card(), 0
        if choice in randr.SIDES:               # the picture in Settings > Display
            first, second = card["pair"]
            before = arrange.apply(*arrange.plan(first, second, choice, card["settings"]))
        else:
            before = project.use(card, choice)
        if self.part is not None:
            self.part.changed()                 # Project.chosen()
        if rest:
            self.rest()
        return before

    def modes(self):
        return {s[len("output:"):]: v for (s, k), v in self.conf.items() if k == "mode"}
