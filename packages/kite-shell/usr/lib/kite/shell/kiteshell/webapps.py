"""Web apps in the background: when each is looked at, and which stay
connected. Part of kite-shell; the settings are made in the window Web Apps
(/usr/lib/kite/webapps, docs/WEBAPPS.md), the work is done by
`kite-webapp check ID` and `kite-webapp stay ID`, processes of their own.

One waker for all apps: a single shared check-in (checkin.py) for the next
moment, when whatever is due is looked at, one after the other, never two at
once. After a round no browser runs for at least as long as it took, on battery
three times as long. A check that was cut off (memory ran short) is made again,
once. Nothing
while offline, behind a network's sign-in page, on a connection paid by use
(unless the app may), in Battery saver for apps that shall not, or while the
app's window is open; after waking up and coming online soon, once. It never
wakes a sleeping computer and never keeps one awake.

The files say the rest: ~/.config/kite/webapps/ (an app was added, changed,
removed) and $XDG_RUNTIME_DIR/kite/webapps/ (a window has gone) are watched.

Costs: without an app that does something in the background, one file monitor.

Also here, for the taskbar, Task Manager and the notifications: whose window
or process is this (of_window, of_command).
"""
import os
import re
import sys

LIB = os.environ.get("KITE_WEBAPPS_LIB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "webapps")
SOON = 12                       # s after coming online or waking up
BETWEEN = 4                     # s between two connections that begin
SIGNED_IN = 25                  # s after the sign-in before the first: the desktop comes first
BACK_OFF = (10, 60, 600, 1800)  # s before a connection that broke is tried again
ENDED = 1800                    # s: a person ended it: not back at once
STEADY = 600                    # s: one that stood so long had not broken at once
LATE = 180                      # s: a check that is so late means the computer slept
JUST = 2                        # s: a connection that is only starting has no ears yet, and sees for itself how it is
UNLOCKED = 3                    # s after the keyring was opened

_WINDOW = re.compile(r"^[a-z]+-.*-(kite-webapp-[a-z0-9]{4,24})$", re.I)
_PROFILE = re.compile(r"--user-data-dir=.*?/kite/webapps/([a-z0-9]{4,24})/profile(?=\s|$)")


def log(text):
    print("kiteshell.webapps: %s" % text, flush=True)


def of_window(app_id):
    """The desktop id ("kite-webapp-ID") of a web app's window by the window's app id, or None."""
    found = _WINDOW.match(app_id or "")
    return found.group(1).lower() if found else None


def of_command(argv):
    """The desktop id of the web app a process with this command line works for, or None."""
    found = _PROFILE.search(" ".join(argv[:40]))        # (Brave writes its command line as one word)
    if found:
        return "kite-webapp-" + found.group(1)
    for i, word in enumerate(argv[:40]):
        if word.endswith("/kite-webapp") and argv[i + 1:i + 2] and argv[i + 1] in ("check", "stay", "open", "closed") \
                and re.fullmatch(r"[a-z0-9]{4,24}", (argv[i + 2:i + 3] or [""])[0]):
            return "kite-webapp-" + argv[i + 2]
    return None


def of_pid(pid):
    try:
        with open("/proc/%d/cmdline" % int(pid), "rb") as f:
            return of_command(f.read(65536).decode("utf-8", "replace").split("\0"))
    except (OSError, ValueError):
        return None


def engine():
    """The modules of /usr/lib/kite/webapps this needs (they need no GTK)."""
    if LIB not in sys.path:
        sys.path.append(LIB)
    from kitewebapps import lock, rules, store
    return lock, rules, store


def is_any():
    """Is there a web app at all? One folder is read."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    try:
        return any(n.endswith(".json") for n in os.listdir(os.path.join(base, "kite", "webapps")))
    except OSError:
        return False


def left_with(app_ids, title):
    """A window has closed (kiteshell/taskbar.py): a web app's last title says what the person has left unread."""
    ident = next((i for i in map(of_window, app_ids) if i), None)
    if ident is None:
        return
    store = engine()[2]
    try:
        store.write(os.path.join(store.run_dir(), ident[len(store.PREFIX):] + ".title"), title[:300])
    except OSError as e:
        log(e)


class Real:
    """What Keeper asks of the world; the tests have their own."""

    def __init__(self, status=None):
        from . import checkin
        self.status, self.scheduler = status, checkin.default()

    def now(self):
        """The time of day: only to know how old something is that was written down."""
        import time
        return time.time()

    def steady(self):
        """Seconds that nobody can set, and that go on while the computer sleeps."""
        import time
        return time.clock_gettime(time.CLOCK_BOOTTIME)

    def soon_after(self, seconds, window, callback):
        return self.scheduler.after(seconds, window, callback, name="web apps")

    def cancel(self, job):
        self.scheduler.cancel(job)

    def after(self, seconds, callback):
        from gi.repository import GLib
        return GLib.timeout_add_seconds(max(1, int(seconds)), lambda: (callback(), False)[1])

    def forget(self, timer):
        from gi.repository import GLib
        GLib.source_remove(timer)

    def start(self, argv, done):
        """Run ARGV; DONE(exit status, negative for a signal). Its pid, or 0."""
        from gi.repository import GLib
        try:
            pid = GLib.spawn_async(argv, flags=GLib.SpawnFlags.DO_NOT_REAP_CHILD)[0]
        except GLib.Error as e:
            log(e.message)
            return 0

        def over(_pid, status):
            try:
                code = os.waitstatus_to_exitcode(status)
            except ValueError:
                code = -1
            GLib.spawn_close_pid(_pid)
            done(code)
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, over)
        return pid

    def follow(self, pid, done):
        """DONE() when PID, a connection an earlier shell began, has ended."""
        from gi.repository import GLib
        try:
            fd = os.pidfd_open(pid)
        except OSError:
            return False

        def gone(*_):
            os.close(fd)
            done()
            return False
        GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, gone)
        return True

    def signal(self, pid, sig):
        try:
            os.kill(pid, sig)
        except OSError:
            pass

    def network(self):
        """(online, behind a sign-in page, metered), from what the shell knows already."""
        client = getattr(self.status, "client", None)
        if client is None:
            return True, False, False
        lock, _rules, _store = engine()
        from kitewebapps import moment
        try:
            return moment.from_properties({"State": int(client.get_state()), "Connectivity": int(client.get_connectivity()),
                                           "Metered": int(client.get_metered())})
        except (AttributeError, TypeError, ValueError):
            return True, False, False

    def saving(self):
        from . import checkin
        return checkin.read_power_state() == "saving"

    def on_battery(self):
        from . import checkin
        return checkin.read_power_state() in ("saving", "balanced")

    def browser(self):
        from kitewebapps import brave
        return brave.find() is not None


class Connection:
    """One app that stays connected, as far as this shell knows of it."""

    __slots__ = ("pid", "since", "broke", "timer", "record", "ours")

    def __init__(self):
        self.pid, self.since, self.broke, self.timer, self.record = 0, 0, 0, 0, None
        self.ours = False               # it ends because we asked it to


class Keeper:
    def __init__(self, world, early=False):
        """EARLY: the session has just begun."""
        self.world, self.early = world, early
        self.lock, self.rules, self.store = engine()
        self.apps = {}                  # id -> record, of those that do something in the background
        self.job = None                 # the next moment
        self.moment = 0
        self.queue, self.running, self.again = [], None, {}
        self.soon = 0                   # the timer of SOON
        self.looked = {}                # id -> (what its state says, when the round of its last check began, steady)
        self.not_before = {}            # id -> until when (steady), and why
        self.round = 0                  # when the round began
        self.began = False
        self.rested = None              # (when the last one was over, how long it took)
        self.connections = {}           # id -> Connection
        self.beginning = 0              # the timer between two connections
        self.online = self.known = None
        self.ended = False

    # ---- the apps ----
    def read(self):
        """The records have changed (or the shell has started)."""
        if self.ended:
            return
        self.apps = {i: a for i, a in ((i, self.store.load(i)) for i in self.store.ids())
                     if a and a["background"] != self.store.OFF}
        for ident in list(self.connections):
            link = self.connections[ident]
            app = self.apps.get(ident)
            if app is None or app["background"] != self.store.ALWAYS:
                self.drop(ident)
            elif link.pid and link.record is not None and link.record != self.matters(app):
                self.end(link)                          # begins again with the new settings when it has ended
        self.queue = [i for i in self.queue if i in self.apps]
        self.not_before = {i: w for i, w in self.not_before.items() if i in self.apps}
        self.looked = {i: w for i, w in self.looked.items() if i in self.apps}
        if self.known is None and self.apps:            # how it is now: changed() tells what is news by it
            self.known = self.world.network(), self.world.saving()
            self.online = self.known[0][0] and not self.known[0][1]
        self.plan()
        self.connect()

    @staticmethod
    def matters(app):
        """What a connection has to begin again for."""
        return app["url"], app["name"], app["icon"], app["notifications"]

    def of(self, background):
        return [a for a in self.apps.values() if a["background"] == background]

    def why_not(self, app):
        online, portal, metered = self.world.network()
        return self.rules.reason(app, self.rules.Now(
            window=self.lock.holder(app["id"]) == "window", online=online, portal=portal, metered=metered,
            saving=self.world.saving(), browser=self.world.browser()))

    # ---- now and then ----
    def plan(self):
        """The one moment for whichever app is next."""
        if self.job is not None:
            self.world.cancel(self.job)
            self.job = None
        if self.ended or self.running or self.queue:
            return
        saving, now = self.world.saving(), self.world.steady()
        times = []
        for app in self.of(self.store.TIMES):
            wait, window = self.rules.due(app, self.age(app), saving)
            times.append((max(wait, self.blocked(app["id"]) - now, self.rest()), window))
        if times:
            wait, window = min(times, key=lambda t: t[0] + t[1])
            self.moment = now + wait + window
            self.job = self.world.soon_after(wait, window, self.look)

    def age(self, app):
        """Seconds since the round of APP's last check began. The state on the disk says a time of day, and that may be
        one that is yet to come (the clock was wrong then, or was put back): from now on, then."""
        when = self.store.state(app["id"])["when"] or app["created"]
        if self.looked.get(app["id"], (None, 0))[0] != when:
            self.looked[app["id"]] = when, self.world.steady() - max(0, self.world.now() - when)
        return self.world.steady() - self.looked[app["id"]][1]

    def rest(self):
        """Seconds that no browser runs yet, whatever is due: a round is followed by a rest that goes by how long it took."""
        if self.rested is None:
            return 0
        over, took = self.rested
        return max(0, over + self.rules.rest(took, self.world.on_battery()) - self.world.steady())

    def blocked(self, ident):
        return self.not_before.get(ident, (0, ""))[0]

    def due(self):
        """Those whose time has come, the one that has waited longest first."""
        now, saving = self.world.steady(), self.world.saving()
        ages = {a["id"]: self.age(a) for a in self.of(self.store.TIMES)}
        return sorted((a for a in self.of(self.store.TIMES) if self.rules.is_due(a, ages[a["id"]], saving) and self.blocked(a["id"]) <= now),
                      key=lambda a: -ages[a["id"]])

    def look(self):
        """Its moment has come (checkin's job; False: it is set again by plan())."""
        self.job = None
        if self.moment and self.world.steady() - self.moment > LATE:
            self.later()                        # just woken up: the network is not there yet, whatever it says
        else:
            self.go()
        return False

    def later(self):
        self.moment = 0
        if not self.soon and not self.ended:
            self.soon = self.world.after(SOON, self.go)

    def go(self):
        self.soon = 0
        if self.ended or self.running or self.queue:
            return
        if self.rest():
            self.plan()                         # (the network is back, say: in the middle of the rest)
            return
        for app in self.due():
            why = self.why_not(app)
            if why is None:
                self.queue.append(app["id"])
            else:
                self.put_off(app, why)          # (changed() forgets it when that is over)
        self.again, self.round = {}, self.world.steady()
        self.began = bool(self.queue)
        self.next()

    def put_off(self, app, why=""):
        """Not now: at its next moment."""
        self.not_before[app["id"]] = self.world.steady() + self.rules.interval(app) - self.rules.SLACK, why

    def next(self):
        self.running = None
        while self.queue and not self.ended:
            ident = self.queue.pop(0)
            if ident not in self.apps:
                continue
            if self.world.start([self.store.PROGRAM, "check", ident], lambda code, i=ident: self.over(i, code)):
                self.running = ident
                return
            self.put_off(self.apps[ident])
        if self.began:                          # a round is over
            now, self.began = self.world.steady(), False
            self.rested = now, now - self.round
        self.plan()

    def over(self, ident, code):
        app = self.apps.get(ident)
        if app is not None and not self.ended:
            state = self.store.state(ident)
            if state["running"] == "check":     # it could not say how it ended: it was cut off
                self.store.note(ident, running="", result=self.rules.CUT)
                if self.again.get(ident, 0) < self.rules.REPEAT:
                    self.again[ident] = self.again.get(ident, 0) + 1
                    self.queue.append(ident)
                else:
                    self.put_off(app)
            elif code == 3:                     # the keyring is locked, mostly: unlocked() forgets it
                self.put_off(app, self.rules.KEYRING)
            else:
                # The whole round counts from its beginning: the next one is one waking up again, not one for each app.
                self.looked[ident] = state["when"] or app["created"], self.round
        self.next()

    # ---- the world has changed ----
    def changed(self):
        """The network, the charger ... (quick.Status tells)."""
        if self.ended or not self.apps:
            return
        known = self.world.network(), self.world.saving()
        if known == self.known:
            return                              # (the volume, the battery's level)
        self.known = known
        online, portal, _metered = known[0]
        online = online and not portal
        was, self.online = self.online, online
        if online is not was and was is not None:
            for link in self.connections.values():
                if link.pid and self.world.steady() - link.since > JUST:        # SIGUSR1: look whether the site is there; SIGUSR2: there is no network
                    self.world.signal(link.pid, 10 if online else 12)
        self.free(back=online and was is False)
        self.connect()

    def free(self, *also, back=False):
        """What was put off for a reason that is over is looked at soon; a connection that waited to be tried again too.
        ALSO: reasons that are over and that why_not() does not know."""
        over = [i for i, (_until, why) in self.not_before.items() if i in self.apps and why and
                (why in also or why != self.rules.KEYRING and self.why_not(self.apps[i]) != why)]
        for ident in over:
            del self.not_before[ident]
        if over or back or self.due():          # (after Battery saver the step is shorter again)
            self.later()
        else:
            self.plan()
        if back or also:
            for link in self.connections.values():
                self.calm(link)

    def unlocked(self):
        """The keyring has been opened (or something else about it has changed)."""
        if any(why == self.rules.KEYRING for _until, why in self.not_before.values()) or \
                any(link.timer for link in self.connections.values()):
            self.free(self.rules.KEYRING)
            self.connect()

    def woke(self):
        """The computer has slept: what stood is asked whether it still does, what waited is tried soon."""
        if self.ended or not self.apps:
            return
        for link in self.connections.values():
            self.calm(link)
            if link.pid and self.online and self.world.steady() - link.since > JUST:
                self.world.signal(link.pid, 10)
        self.connect()

    def window_gone(self):
        """A window has opened or gone (the files in the runtime folder)."""
        for link in self.connections.values():
            self.calm(link)
        self.plan()
        self.connect()

    # ---- connected ----
    def connect(self):
        """Begin the next connection that should stand and does not, and end those that should not."""
        if self.ended:
            return
        wanted = None
        for app in self.of(self.store.ALWAYS):
            link = self.connections.setdefault(app["id"], Connection())
            why = self.why_not(app)
            if link.pid:
                if why in (self.rules.METERED, self.rules.SAVER, self.rules.NO_BROWSER):
                    self.end(link)
                continue
            who, pid = self.lock.read(app["id"])
            if who == "stay":                   # an earlier shell began it
                if self.world.follow(pid, lambda i=app["id"]: self.fell(i, 0)):
                    link.pid, link.since = pid, self.world.steady()
                    link.record = self.matters(app)
                continue
            if why is None and not link.timer and wanted is None:
                wanted = app
        if wanted is not None and not self.beginning:
            self.beginning = self.world.after(SIGNED_IN if self.early else BETWEEN, lambda: self.begin(wanted["id"]))
            self.early = False

    def begin(self, ident):
        self.beginning = 0
        app, link = self.apps.get(ident), self.connections.get(ident)
        if self.ended:
            return
        if app is None or link is None or link.pid or self.why_not(app) is not None:
            self.connect()                      # another one's turn
            return
        link.record, link.since, link.ours = self.matters(app), self.world.steady(), False
        link.pid = self.world.start([self.store.PROGRAM, "stay", ident], lambda code: self.fell(ident, code))
        if not link.pid:
            self.fell(ident, 4)
        else:
            self.connect()                      # the next one, in a moment

    def end(self, link):
        """Ask a connection to end; it is not a person who does."""
        if not link.ours:
            link.ours = True
            self.world.signal(link.pid, 15)

    def fell(self, ident, code):
        """A connection has ended. 0: it was asked to: by us, or its window opens, or a person ended it in Task Manager, and
        then it stays ended for a while; 3: not now."""
        link = self.connections.get(ident)
        if link is None:
            return
        link.pid = 0
        if self.ended or ident not in self.apps:
            return
        ours, link.ours = link.ours, False
        if ours:
            self.connect()                      # (as soon as nothing stands in its way: changed() asks again)
            return
        link.broke = 0 if self.world.steady() - link.since > STEADY else link.broke
        wait = ENDED if code == 0 else BACK_OFF[2] if code == 3 else BACK_OFF[min(link.broke, len(BACK_OFF) - 1)]
        link.broke += code != 0

        def try_again():
            link.timer = 0
            self.connect()
        self.calm(link)
        link.timer = self.world.after(wait, try_again)

    def calm(self, link):
        if link.timer:
            self.world.forget(link.timer)
            link.timer = 0

    def drop(self, ident):
        link = self.connections.pop(ident)
        self.calm(link)
        if link.pid:
            self.world.signal(link.pid, 15)

    def stop(self):
        """The session (or the shell) ends: the connections too; a check that runs may finish."""
        self.ended = True
        if self.job is not None:
            self.world.cancel(self.job)
        for timer in (self.soon, self.beginning):
            if timer:
                self.world.forget(timer)
        for ident in list(self.connections):
            self.drop(ident)


# -------------------------------------------------------- in the shell --
_part = None


class Part:
    """The Keeper, once an app wants it, and the folders that say so."""

    def __init__(self, status):
        self.status, self.keeper, self.monitors, self.due, self.early = status, None, [], 0, True
        self.heard, self.keyring = [], 0
        _lock, _rules, self.store = engine()
        self.watch(self.store.config_dir(), self.records)
        self.records()

    def watch(self, folder, callback):
        from gi.repository import Gio, GLib
        try:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            monitor = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.NONE, None)
        except (OSError, GLib.Error) as e:
            log(e)
            return
        done = (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.CREATED,
                Gio.FileMonitorEvent.RENAMED)
        monitor.connect("changed", lambda _m, file, _o, event: event in done and
                        file.get_basename().endswith((".json", ".window")) and callback())
        self.monitors.append(monitor)

    def watch_power(self):
        """Battery saver switched on or off by hand: no charger says so."""
        from gi.repository import Gio, GLib

        from . import checkin
        if not os.path.isdir(os.path.dirname(checkin.POWER_STATE)):
            return
        try:
            monitor = Gio.File.new_for_path(checkin.POWER_STATE).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error as e:
            log(e.message)
            return
        monitor.connect("changed", lambda *_a: self.keeper is not None and self.keeper.changed())
        self.monitors.append(monitor)

    def listen(self):
        """Waking up (logind), and the keyring that is opened (it starts nothing: signals only)."""
        from gi.repository import Gio, GLib
        none = Gio.DBusSignalFlags.NONE
        for kind, name, interface, signal, heard in (
                (Gio.BusType.SYSTEM, "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep", self.on_sleep),
                (Gio.BusType.SESSION, "org.freedesktop.secrets", "org.freedesktop.Secret.Service", "CollectionChanged", self.on_keyring),
                (Gio.BusType.SESSION, "org.freedesktop.secrets", "org.freedesktop.DBus.Properties", "PropertiesChanged", self.on_keyring)):
            try:
                bus = Gio.bus_get_sync(kind, None)
                self.heard.append((bus, bus.signal_subscribe(name, interface, signal, None, None, none, heard)))
            except GLib.Error as e:
                log(e.message)

    def on_sleep(self, _bus, _sender, _path, _interface, _signal, params, *_data):
        if not params.unpack()[0]:
            from gi.repository import GLib
            GLib.timeout_add_seconds(SOON, lambda: (self.keeper.woke(), False)[1])

    def on_keyring(self, *_args):
        from gi.repository import GLib
        if not self.keyring:                    # (several signals for one opening)
            def now():
                self.keyring = 0
                self.keeper.unlocked()
                return False
            self.keyring = GLib.timeout_add_seconds(UNLOCKED, now)

    def records(self):
        """Read them again, a moment after the last change."""
        from gi.repository import GLib
        if not self.due:
            self.due = GLib.timeout_add(300, self.read)

    def tidy_pins(self):
        """The taskbar's pins of web apps that were removed go too."""
        from . import taskbar
        pins = taskbar.load_pins() or []
        there = {self.store.PREFIX + i + ".desktop" for i in self.store.ids()}
        left = [p for p in pins if not p.startswith(self.store.PREFIX) or p in there]
        if left != pins:
            try:
                taskbar.save_pins(left)
            except OSError as e:
                log(e)

    def read(self):
        self.due = 0
        self.tidy_pins()
        if self.keeper is None:
            early, self.early = self.early, False
            if not any((self.store.load(i) or {}).get("background", "off") != "off" for i in self.store.ids()):
                return False
            self.keeper = Keeper(Real(self.status), early)
            self.watch(self.store.run_dir(), self.windows)
            self.watch_power()
            self.listen()
            if self.status is not None:
                self.status.listen(self.keeper.changed)
            self.keeper.changed()
        self.keeper.read()
        return False

    def windows(self):
        self.keeper.window_gone()

    def stop(self):
        from gi.repository import GLib
        if self.due:
            GLib.source_remove(self.due)
            self.due = 0
        if self.keyring:
            GLib.source_remove(self.keyring)
        for bus, number in self.heard:
            bus.signal_unsubscribe(number)
        for monitor in self.monitors:
            monitor.cancel()
        if self.keeper is not None:
            if self.status is not None:
                self.status.unlisten(self.keeper.changed)
            self.keeper.stop()


def start(_app):
    global _part
    from . import quick
    _part = Part(quick.status())
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()
