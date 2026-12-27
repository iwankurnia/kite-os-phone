"""Web apps in the background: whose turn it is at a check-in, one after the other, and that the browser lives while one
stays connected. The browser does the looking (kitebrowser/behind.py); the rules are the laptops' (kitewebapps.rules), the
waking up is sleeper.py's own: there is no second scheduler and no timer for each app (docs/WEBAPPS.md).

Costs: without an app that does something in the background, one watched folder."""
import math
import os
import sys
import time

from gi.repository import Gio, GLib

from . import policy

BROWSER = "org.kiteos.Browser"
PATH, INTERFACE = "/org/kiteos/Browser/WebApps", "org.kiteos.Browser.WebApps1"
START = 25                      # s after the sign-in before the first connection
BEGINS = 20                     # s the browser has to come up
BACK_OFF = (10, 60, 600, 1800)  # s before a browser that ended under a connection is started again
STEADY = 600                    # s: one that lived so long had not ended at once
ENDED = 1800                    # s: a person ended it: not back at once
WAYS = {policy.PAUSED: "off", policy.CHECKIN: "times", policy.ALWAYS: "always"}


def log(text):
    print("kite-life: web apps: %s" % text, flush=True)


def is_browser(names):
    """Is one of NAMES (an app group's) the browser or a web app in it?"""
    return any(policy.owner(name) == BROWSER for name in names)


def ident_of(name):
    return name[len("kite-webapp-"):] if (name or "").startswith("kite-webapp-") else None


class WebApps:
    def __init__(self, sleeper, clock=None):
        self.sleeper, self.life = sleeper, sleeper.life
        self.steady = clock or (lambda: time.clock_gettime(time.CLOCK_BOOTTIME))    # nobody can set it, and it goes on in sleep
        self.apps, self.looked, self.rested = [], {}, None
        self.queue, self.again, self.now, self.then, self.began = [], {}, None, None, 0
        self.monitor, self.reading, self.waiting = None, 0, 0
        self.broke, self.since, self.online, self.metered = 0, 0, True, False
        self.store = self.rules = None
        self.watch, self.missed = 0, []         # for the network's return, and who waits for it

    def start(self):
        library = os.environ.get("KITE_WEBAPPS_LIB", "/usr/lib/kite/webapps")
        if library not in sys.path:
            sys.path.append(library)
        try:
            from kitewebapps import rules, store
        except ImportError:
            return                                  # a KiteOS without them
        self.store, self.rules = store, rules
        try:
            os.makedirs(store.config_dir(), mode=0o700, exist_ok=True)
            self.monitor = Gio.File.new_for_path(store.config_dir()).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self.monitor.connect("changed", self._changed)
        except (OSError, GLib.Error) as why:
            log(why)
        self.read()
        self.connect_later(START)

    def stop(self):
        for timer in (self.reading, self.waiting):
            if timer:
                GLib.source_remove(timer)
        self.reading = self.waiting = 0
        if self.monitor is not None:
            self.monitor.cancel()
        if self.watch:
            self.life.system.signal_unsubscribe(self.watch)
            self.watch = 0

    def _changed(self, _monitor, file, _other, _event):
        if file.get_basename().endswith(".json") and not self.reading:
            self.reading = GLib.timeout_add(300, self._read_soon)

    def _read_soon(self):
        self.reading = 0
        before = {a["id"]: a["background"] for a in self.apps}
        self.read()
        self.sleeper.plan_checkin()
        now = {a["id"]: a["background"] for a in self.apps}
        if now != before:
            if "always" in now.values():
                self.connect_later(1)
            for app in self.life.find(BROWSER):
                self.life.review(app)               # (it may rest now, or no longer)
            self.life.changed(*("kite-webapp-" + i for i in {**before, **now}))
        return False

    def read(self):
        self.apps = [a for a in self.store.every_app() if a["background"] != self.store.OFF]

    # ---- when
    def saving(self):
        return self.sleeper.saver()

    def on_battery(self):
        return getattr(self.life.daemon, "power_state", "") in ("saving", "balanced", "")

    def step(self, app):
        """Seconds between two looks at APP: as somebody chose, never oftener than the phone's own check-ins, which grow
        rarer the longer the screen is off. One that stays connected is only looked at when the phone has slept."""
        gap = policy.gap(self.life.settings["checkins"], self.sleeper.dark_checks, self.saving())
        if gap is None:
            return None
        if app["background"] == self.store.ALWAYS:
            return None if self.life.screen else gap
        return max(self.rules.interval(app, self.saving()), gap)

    def age(self, app):
        """Seconds since it was looked at last. The state on the disk says a time of day, which may be one to come (the clock
        was wrong): then it counts from now."""
        when = self.store.state(app["id"])["when"] or app["created"]
        if self.looked.get(app["id"], (None, 0))[0] != when:
            self.looked[app["id"]] = when, self.steady() - max(0, time.time() - when)
        return self.steady() - self.looked[app["id"]][1]

    def rest(self):
        """A round is followed by a rest that goes by how long it took."""
        if self.rested is None:
            return 0
        over, took = self.rested
        return max(0, over + self.rules.rest(took, self.on_battery()) - self.steady())

    def allowed(self, app):
        """What can be known before the network is there: Battery saver."""
        return self.rules.reason(app, self.rules.Now(saving=self.saving())) is None

    def next(self):
        """Unix time of the next look at any of them, on the quarter hours all else uses; None."""
        if self.busy or not self.apps:
            return None
        now, times, rest = time.time(), [], self.rest()
        # (no quarter hour before the rest is over: the phone would wake for it and wait, asking every second)
        free = math.ceil((now + rest) / policy.GRID) * policy.GRID if rest else 0
        for app in self.apps:
            step = self.step(app)
            if step is not None and self.allowed(app):
                last = now - self.age(app)
                times.append(max(policy.on_grid(last, step, now), free))
        return min(times, default=None)

    def due(self, now=False):
        """NOW: a person wants to know: all of them. Else those that are looked at now, the one that has waited longest first. The phone is awake: one that is nearly due
        goes along, so that it need not wake it again."""
        if self.busy or not self.apps or self.rest() and not now:
            return []
        if now:
            return [a["id"] for a in self.apps]
        ages = {a["id"]: self.age(a) for a in self.apps}
        steps = {a["id"]: self.step(a) for a in self.apps}
        mine = [a for a in self.apps if steps[a["id"]] is not None and self.allowed(a) and ages[a["id"]] >= steps[a["id"]] * 0.75 - 60]
        return [a["id"] for a in sorted(mine, key=lambda a: -ages[a["id"]])]

    def claim(self, idents):
        """The phone stays awake for them from now on, also while the network is still on its way."""
        if idents:
            self.now = ""

    def no_network(self, idents):
        """None came. They count as looked at; when there is one again they are looked at soon (it says "connected" before it is)."""
        self.now = None
        for app in self.apps:
            if app["id"] in idents:
                self.looked[app["id"]] = self.store.state(app["id"])["when"] or app["created"], self.steady()
        if idents and not self.watch:
            def changed(*args):
                if args[5].unpack()[0] >= 60:
                    self.life.system.signal_unsubscribe(self.watch)
                    self.watch = 0
                    GLib.timeout_add_seconds(self.rules.SOON, lambda: self.back() and False)
            self.missed = list(idents)
            self.watch = self.life.system.signal_subscribe("org.freedesktop.NetworkManager", "org.freedesktop.NetworkManager", "StateChanged",
                                                           "/org/freedesktop/NetworkManager", None, Gio.DBusSignalFlags.NONE, changed)

    def back(self):
        there = {a["id"] for a in self.apps}
        idents, self.missed = [i for i in self.missed if i in there], []
        if idents and not self.busy and not self.life.stopped and not self.rest():
            self.round(idents, self.sleeper.web_checked)
            self.sleeper.look()

    @property
    def busy(self):
        return self.now is not None

    # ---- a round
    def round(self, idents, then, tell=False):
        """Look at IDENTS, one after the other; THEN() when all is over. TELL: a person asked."""
        self.queue, self.again, self.then, self.began = list(idents), {}, then, self.steady()
        self.now = ""
        log("looking at %s" % ", ".join(idents))
        for app in self.life.find(BROWSER):
            self.life.thaw(app, 0)

        def known(answer):
            self.metered = answer is not None and answer[0] in (1, 3)      # NM_METERED_YES, _GUESS_YES
            self._next(tell)
        self.sleeper.call(self.life.system, "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager", "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", ("org.freedesktop.NetworkManager", "Metered")), "(v)", known)

    def _next(self, tell):
        while self.queue:
            ident = self.queue.pop(0)
            app = self.store.load(ident)
            if app is not None:
                self.looked[ident] = self.store.state(ident)["when"] or app["created"], self.began
            if app is None or not tell and self.rules.reason(app, self.rules.Now(metered=self.metered, saving=self.saving())) is not None:
                continue
            self.now = ident
            self._ask("Check", GLib.Variant("(sb)", (ident, tell)), app["longest"] * 60 + 60, lambda answer, i=ident: self._over(i, answer, tell))
            return
        took, then = self.steady() - self.began, self.then
        self.now = self.then = None
        if not tell:
            self.rested = self.steady(), took
        log("done after %.0f s" % took)
        for app in self.life.find(BROWSER):
            app.grace, app.sample = 0.0, None
            self.life.review(app)
        if then:
            then()

    def _over(self, ident, answer, tell):
        """ANSWER: the result, or None when the browser has ended or does not answer: memory, mostly. Then once more, last."""
        if answer is None:
            self.store.note(ident, running="", result=self.rules.CUT)
            if self.again.get(ident, 0) < self.rules.REPEAT and not self.life.stopped:
                self.again[ident] = 1
                self.queue.append(ident)
        when = self.store.state(ident)["when"] or (self.store.load(ident) or {}).get("created", 0)
        self.looked[ident] = when, self.began       # the whole round counts from its beginning: one waking up, not one for each app
        self._next(tell)

    # ---- the browser
    def _ask(self, method, what, seconds, answer):
        """METHOD of the browser, which is started when it does not run. ANSWER(first value or None)."""
        def send(tries):
            def answered(bus, result):
                try:
                    found = bus.call_finish(result).unpack()
                except GLib.Error as why:
                    gone = why.matches(Gio.dbus_error_quark(), Gio.DBusError.SERVICE_UNKNOWN) or \
                        why.matches(Gio.dbus_error_quark(), Gio.DBusError.NAME_HAS_NO_OWNER)
                    if gone and not tries and self.launch():
                        return self._when_there(lambda there: send(1) if there else answer(None))
                    log("%s: %s" % (method, why.message))
                    return answer(None)
                return answer(found[0] if found else "")
            self.life.bus.call(BROWSER, PATH, INTERFACE, method, what, None, Gio.DBusCallFlags.NO_AUTO_START, int(seconds * 1000), None, answered)
        send(0)

    def _when_there(self, then):
        told = []

        def tell(there):
            if not told:
                told.append(True)
                Gio.bus_unwatch_name(watch)
                GLib.source_remove(timer) if there else None
                then(there)
            return False
        timer = GLib.timeout_add_seconds(BEGINS, tell, False)
        watch = Gio.bus_watch_name_on_connection(self.life.bus, BROWSER, Gio.BusNameWatcherFlags.NONE, lambda *_: GLib.idle_add(tell, True), None)

    def launch(self):
        """The browser without a window, as an app of its own like every other."""
        try:
            pid = GLib.spawn_async(["/usr/bin/kite-browser", "--background"], flags=GLib.SpawnFlags.DO_NOT_REAP_CHILD)[0]
        except GLib.Error as why:
            log(why.message)
            return False
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, lambda p, _status: GLib.spawn_close_pid(p))
        try:
            from kiteshell import appscope
            appscope.move(pid, BROWSER)
        except (ImportError, GLib.Error) as why:
            log("no scope: %s" % why)
        return True

    # ---- connections
    def wants_browser(self):
        """Does an app stay connected, so that the browser goes on behind everything else? (It keeps no phone awake.)"""
        return self.store is not None and any(a["background"] == self.store.ALWAYS and self.allowed(a) for a in self.apps)

    def connect_later(self, seconds):
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0
        if self.wants_browser() and not self.life.stopped:
            self.waiting = GLib.timeout_add_seconds(seconds, self._connect)

    def _connect(self):
        self.waiting = 0
        if self.wants_browser():
            self.since = self.steady()
            self._ask("Connect", None, 30, lambda _answer: None)
        return False

    def browser_gone(self, by_a_person=False):
        """It ended: crashed, for memory, or somebody stopped it."""
        if not self.wants_browser():
            return
        self.broke = 0 if self.steady() - self.since > STEADY else self.broke
        wait = ENDED if by_a_person else BACK_OFF[min(self.broke, len(BACK_OFF) - 1)]
        self.broke += 1
        self.connect_later(wait)

    # ---- Settings > Apps
    def way(self, name):
        """The background setting of web app NAME in kitelife's words, or None when it is none."""
        app = self.store.load(ident_of(name)) if self.store is not None and ident_of(name) else None
        return {v: k for k, v in WAYS.items()}[app["background"]] if app else None

    def set_way(self, name, choice):
        if self.way(name) is None:
            return False
        app = self.store.load(ident_of(name))
        self.store.change(app["id"], background=WAYS[choice or policy.PAUSED], notifications=app["notifications"] or choice in (policy.CHECKIN, policy.ALWAYS))
        return True


def running(webs):
    """For the shade: [(app, reason, words)] of those that stay connected."""
    if not webs.wants_browser():
        return []
    return [("kite-webapp-" + a["id"], "connected", "Stays connected") for a in webs.apps if a["background"] == webs.store.ALWAYS]
