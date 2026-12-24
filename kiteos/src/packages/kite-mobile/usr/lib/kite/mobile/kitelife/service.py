"""The life cycle of apps, inside kite-powerd: one process looks after the idle
timeline, sleep and the apps. attach(daemon) is called by kiteshell/powerd.py
when this package is there; everything hangs on events, and nothing here waits
for anybody on the main loop but the compositor, half a second at most.

What comes in: the compositor (which windows are in sight, the screen on or
off), the kernel (control groups that come, go, stop or thaw; memory running
short; processes that end), PipeWire (asked once when an app is about to be
paused), the session bus (calls to a paused app; org.kiteos.Life1). What goes
out: a 1 or a 0 in a cgroup.freeze file, and signals for the screens.

docs/BACKGROUND.md describes the interface and the reasons."""
import json
import os
import signal
import time

from gi.repository import Gio, GLib

from . import activity, buswatch, cgroups, device, policy, windows
from .names import Names
from .sleeper import Sleeper
from .usage import SYSTEM, Ledger

NAME, PATH = "org.kiteos.Life1", "/org/kiteos/Life1"
SAMPLE = 3                      # seconds over which a transfer is measured
AGAIN = 15                      # a transfer, a camera: looked at again this often while it goes on
PWDUMP = os.environ.get("KITE_PWDUMP", "pw-dump")
PACTL = os.environ.get("KITE_PACTL", "pactl")
HOST = "apphost"                # kiteshell's scope for the apps that share one process
STALL = b"some 100000 2000000\0"        # memory: work stood still for 100 ms within 2 s (no rights needed for 2 s)
END_GRACE_MS = 2000
SAVE_EVERY, KEEP_EVERY = 1800, 60

XML = """
<node><interface name="org.kiteos.Life1">
  <method name="ListApps"><arg type="aa{sv}" name="apps" direction="out"/></method>
  <method name="GetApp"><arg type="s" name="app" direction="in"/><arg type="a{sv}" name="info" direction="out"/></method>
  <method name="SetPolicy"><arg type="s" name="app" direction="in"/><arg type="s" name="policy" direction="in"/></method>
  <method name="Thaw"><arg type="s" name="app" direction="in"/></method>
  <method name="Stop"><arg type="s" name="app" direction="in"/></method>
  <method name="Forget"><arg type="s" name="app" direction="in"/></method>
  <method name="CloseAll"/>
  <method name="SetUnsaved"><arg type="b" name="unsaved" direction="in"/></method>
  <method name="RequestBackground"><arg type="s" name="app" direction="in"/><arg type="s" name="policy" direction="in"/>
    <arg type="b" name="asked" direction="out"/></method>
  <method name="SetSetting"><arg type="s" name="name" direction="in"/><arg type="v" name="value" direction="in"/></method>
  <method name="CheckNow"/>
  <method name="KeptAwake"><arg type="a(sss)" name="holders" direction="out"/></method>
  <method name="Usage"><arg type="u" name="hours" direction="in"/><arg type="a{sv}" name="usage" direction="out"/></method>
  <method name="LastNight"><arg type="a{sv}" name="night" direction="out"/></method>
  <method name="WakeFor"><arg type="s" name="app" direction="in"/><arg type="t" name="unix_time" direction="in"/>
    <arg type="s" name="reason" direction="in"/><arg type="u" name="cookie" direction="out"/></method>
  <method name="ReleaseWake"><arg type="u" name="cookie" direction="in"/></method>
  <signal name="AppsChanged"><arg type="as" name="apps"/></signal>
  <signal name="Ended"><arg type="s" name="app"/><arg type="s" name="why"/></signal>
  <signal name="AskBackground"><arg type="s" name="app"/><arg type="s" name="policy"/></signal>
  <signal name="WakeDue"><arg type="u" name="cookie"/></signal>
  <property name="Running" type="a(sss)" access="read"/>
  <property name="Awake" type="a(sss)" access="read"/>
  <property name="SleepState" type="s" access="read"/>
  <property name="NextCheckIn" type="t" access="read"/>
  <property name="Settings" type="a{sv}" access="read"/>
  <property name="MemoryFree" type="t" access="read"/>
  <property name="MemoryTotal" type="t" access="read"/>
</interface></node>
"""
INTERFACE = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
SETTINGS = {"pause": True, "checkins": "normal", "charging": True}


def log(text):
    print("kite-life: %s" % text, flush=True)


DEBUG = bool(os.environ.get("KITE_LIFE_DEBUG"))


def debug(text):
    if DEBUG:
        log("%.1f %s" % (time.monotonic(), text))


def variant(value):
    """A Python value as the a{sv} side of the interface wants it."""
    if isinstance(value, bool):
        return GLib.Variant("b", value)
    if isinstance(value, int):
        return GLib.Variant("t", max(0, value))
    if isinstance(value, float):
        return GLib.Variant("d", value)
    if isinstance(value, str):
        return GLib.Variant("s", value)
    if isinstance(value, dict):
        return GLib.Variant("a{sv}", {str(k): variant(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        value = list(value)
        if all(isinstance(v, str) for v in value):
            return GLib.Variant("as", value)
        if all(isinstance(v, int) for v in value):
            return GLib.Variant("au", value)
        return GLib.Variant("av", [variant(v) for v in value])
    raise ValueError("cannot send %r" % (value,))


class App:
    """One systemd scope and what runs in it: mostly one app, but KiteOS's own
    small apps share one, and so do a browser and its web apps."""

    def __init__(self, key, base, clock):
        self.cg = cgroups.Group(key, base)
        self.key = key
        self.name = cgroups.app_id(key) or os.path.basename(key)
        self.lead = self.name           # whose time and processor use this is: the one shown last
        self.windows = {}               # window id -> app id
        self.titles = {}                # window id -> (what the window calls its app, title)
        self.had_window = False
        self.shown = False
        self.left = clock
        self.left_cpu = None            # (when, processor seconds used) as it went off the screen
        self.grace = 0.0
        self.paused = False
        self.checking = False
        self.ending = False
        self.reasons = {}               # why it runs in the background -> pids that end it, or []
        self.stuck = False              # could not be paused: not worth staying awake for
        self.unsaved = set()            # bus connections with unsaved work
        self.sample = None
        self.share = 0.0                # of a processor, in the seconds before it was paused
        self.scores = {}                # pid -> its own out-of-memory score
        self.turn = 0                   # goes up when a decision under way no longer counts
        self.timer = 0
        self.sources = []
        self.cpu = self.cg.cpu_seconds()
        self.booked_to = self.lead
        self.oom_kills = 0


class Life:
    def __init__(self, daemon=None, base=None):
        self.daemon = daemon
        self.bus = daemon.session if daemon else None
        self.system = daemon.system if daemon else None
        self.base = base or cgroups.app_slice()
        self.clock = time.monotonic
        self.names = Names()
        self.apps = {}                  # unit key -> App
        self.closed = {}                # app id -> when it was ended to save memory
        self.policies, self.asked, self.settings = {}, set(), dict(SETTINGS)
        self.screen = True
        self.home = False               # Home covers the apps
        self.views = frozenset()        # the windows in sight, if the screen is on and Home is not over them
        self.chips = None               # what Task view was told; None: no kite-mobile-motion
        self.watches, self.sources = [], []
        self.monitor = None
        self.monitor_source = 0
        self.listen_due = 0
        self.pids_on_bus = {}           # bus name -> pid
        self.name_watch = {}
        self.told = {}
        self.moving = False
        self.short = False              # of memory, when last looked at
        self.sound = None               # `pactl subscribe`, only while something plays unseen
        self.sound_due = 0
        self.dirty, self.dirty_timer = set(), 0
        self.view_timer = 0
        self.ledger = Ledger()
        self.all_cpu = device.cpu_seconds()
        self.saved_at = self.kept_at = self.clock()
        self.sleeper = Sleeper(self)
        self.reader = None
        self.stopped = False
        self.registration = 0

    # ------------------------------------------------------------ files --
    @staticmethod
    def conf_path():
        return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite", "life.json")

    @staticmethod
    def ledger_path():
        return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "kite",
                            "life-usage.json")

    @staticmethod
    def kept_path():
        return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "kite", "life-usage.json")

    @staticmethod
    def read_json(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    @staticmethod
    def write_json(path, data):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(path + ".new", path)
        except OSError as e:
            log("%s: %s" % (path, e))

    def load(self):
        conf = self.read_json(self.conf_path())
        conf = conf if isinstance(conf, dict) else {}
        apps = conf.get("apps")
        self.policies = {str(a): p for a, p in (apps.items() if isinstance(apps, dict) else ()) if p in policy.POLICIES}
        self.asked = {a for a in conf.get("asked") or () if isinstance(a, str)} \
            if isinstance(conf.get("asked"), list) else set()
        for name, default in SETTINGS.items():
            if type(conf.get(name)) is type(default) and self.valid(name, conf[name]):
                self.settings[name] = conf[name]
        paths = [p for p in (self.kept_path(), self.ledger_path()) if os.path.exists(p)]
        if paths:
            self.ledger.load(self.read_json(max(paths, key=lambda p: os.stat(p).st_mtime)), time.time())

    @staticmethod
    def valid(name, value):
        return name in SETTINGS and type(value) is type(SETTINGS[name]) and (name != "checkins"
                                                                            or value in policy.MODES)

    def save_conf(self):
        self.write_json(self.conf_path(), dict(self.settings, apps=self.policies, asked=sorted(self.asked)))

    def save_ledger(self, always=False):
        """To the flash seldom; to memory, for after a crash, once a minute at most
        (and only when something was booked)."""
        now = self.clock()
        if always or now - self.saved_at >= SAVE_EVERY:
            self.saved_at = self.kept_at = now
            self.write_json(self.ledger_path(), self.ledger.saved())
        elif now - self.kept_at >= KEEP_EVERY:
            self.kept_at = now
            self.write_json(self.kept_path(), self.ledger.saved())

    # ------------------------------------------------------------ start --
    def start(self):
        """After a crash of the one before: everything runs again first."""
        freed = cgroups.thaw_all(self.base)
        if freed:
            log("%d app(s) left paused by an earlier run: let go" % freed)
        self.load()
        self.registration = self.bus.register_object(PATH, INTERFACE, self.on_call, self.on_get, None)
        if self.daemon:
            self.daemon.request_name(NAME)
        try:
            self.watcher = cgroups.Watcher(self.base, self.look_at_units, self.on_cgroup)
            self.add_source(self.watcher.fd, GLib.IOCondition.IN, lambda *_a: (self.watcher.ready(), True)[1])
        except OSError as e:
            log("the kernel tells nothing of control groups (%s): no app is paused" % e)
            self.watcher = None
            return
        self.look_at_units()
        self.watch_compositor()
        self.watch_memory()
        self.watch_reader()
        self.sleeper.start()
        self.set_touch()
        self.booked()
        log("running: %d app(s)" % len(self.apps))

    def add_source(self, fd, condition, callback, priority=GLib.PRIORITY_DEFAULT):
        source = GLib.unix_fd_add_full(priority, fd, condition, callback)
        self.sources.append(source)
        return source

    def stop(self):
        """Signed out, stopped or replaced: nothing stays paused behind us."""
        if self.stopped:
            return
        self.stopped = True
        cgroups.thaw_all(self.base)
        device.set_touch(True)
        self.booked()
        self.save_ledger(always=True)
        for app in self.apps.values():
            self.drop_timers(app)
        for source in self.sources:
            GLib.source_remove(source)
        self.sources = []
        for watch in self.watches:
            watch.close()
        self.close_monitor()
        if self.sound is not None:
            self.sound.force_exit()
        self.sleeper.stop()

    def watch_compositor(self):
        try:
            from kiteshell import wf
        except ImportError:
            return
        self.wf = wf
        self.watches = [
            wf.Watch(self.on_window, ["view-mapped", "view-unmapped", "view-focused", "view-minimized",
                                      "view-set-output", "view-workspace-changed", "view-app-id-changed",
                                      "view-geometry-changed", "wset-workspace-changed", "output-wset-changed"]),
            wf.Watch(self.on_screen, method="kite-rest/watch"), wf.Watch(self.on_hang, method="kite-hang/watch"),
            wf.Watch(self.on_motion, method="kite-mobile/watch")]
        try:
            self.on_motion(dict(wf.call("kite-mobile/state", timeout=0.5), event="mobile", what="state"))
        except (wf.Error, TypeError, ValueError):
            pass                                # not the phone's compositor plug-in: nothing covers the apps
        self.look_at_windows()

    def watch_reader(self):
        """A screen reader asks every app questions and waits for the answers:
        with one running, nothing is paused."""
        source = Gio.SettingsSchemaSource.get_default()
        schema = source and source.lookup("org.gnome.desktop.a11y.applications", True)
        if schema and schema.has_key("screen-reader-enabled"):
            self.reader = Gio.Settings.new("org.gnome.desktop.a11y.applications")
            self.reader.connect("changed::screen-reader-enabled", lambda *_a: self.pausing_changed())

    def pausing(self):
        return self.settings["pause"] and not (self.reader and self.reader.get_boolean("screen-reader-enabled"))

    def pausing_changed(self):
        for app in list(self.apps.values()):
            if not self.pausing():
                self.thaw(app, 0)
            self.review(app)

    # ------------------------------------------------------- what exists --
    def look_at_units(self):
        """Scopes came or went."""
        keys = set(cgroups.units(self.base))
        for key in sorted(keys - set(self.apps)):
            if not (key.rsplit("/", 1)[-1].startswith("app-") and key.endswith(".scope")):
                continue                # services: only once one of them shows a window
            app = self.add(key)
            # The same app started again: many hand over to the one that runs
            # and wait for its answer (every Chromium does, on a socket of its own).
            for other in list(self.apps.values()):
                if other is not app and policy.owner(other.name) == policy.owner(app.name) and other.paused:
                    self.thaw(other)
        for key in [k for k in self.apps if k not in keys]:
            self.gone(self.apps[key])
        if self.watcher:
            for folder in {os.path.dirname(k) for k in keys if "/" in k}:
                self.watcher.watch_folder(os.path.join(self.base, folder))

    def add(self, key):
        app = self.apps[key] = App(key, self.base, self.clock())
        app.lead = app.name if app.name == HOST else self.names.find(app.name)
        if self.watcher:
            self.watcher.follow(key)
        if self.closed.pop(app.lead, None):
            self.changed(app.lead)
        self.review(app)
        self.changed(app.lead)
        return app

    def gone(self, app):
        self.drop_timers(app)
        app.turn += 1
        self.apps.pop(app.key, None)
        self.booked()
        if self.short:
            self.make_room()
        if self.watcher:
            self.watcher.forget(app.key)
        self.changed(*self.members(app))
        self.sleeper.look()

    def members(self, app):
        """The app ids a unit stands for."""
        if app.windows:
            return sorted(set(app.windows.values()))
        return [app.lead]

    def policy_of(self, app):
        chosen = [self.policies.get(policy.owner(m)) for m in self.members(app)]
        if not any(chosen):
            return None
        return policy.strongest(chosen)

    def on_cgroup(self, key):
        """The kernel: a group stopped, was let go, or is empty."""
        app = self.apps.get(key)
        if app is None:
            return
        events = app.cg.events()
        if app.paused and not app.cg.asked_to_freeze():
            self.let_go(app, "from outside")
        if events.get("populated") is False and app.cg.oom_kills() > app.oom_kills:
            self.note_ended(app)

    # ------------------------------------------------------- the windows --
    def on_window(self, event):
        view = event.get("view") if isinstance(event, dict) else None
        kind = event.get("event") if isinstance(event, dict) else None
        if isinstance(view, dict) and kind in ("view-focused", "view-mapped", "view-minimized") \
                and not view.get("minimized") and view.get("role") == "toplevel":
            app = self.app_of_pid(view.get("pid"))
            if app is not None:                         # first of all, before anything else is looked at
                self.thaw(app)
        if kind == "view-geometry-changed" and self.chips is not None:
            return                                      # on a phone's screen no size hides or shows a window
        if not self.view_timer:
            self.view_timer = GLib.timeout_add(60, self.look_at_windows)

    def app_of_pid(self, pid, new=True):
        key = cgroups.key_of_pid(pid, self.base) if isinstance(pid, int) and pid > 1 else None
        if key is None or key == cgroups.key_of_pid(os.getpid(), self.base):
            return None
        if key not in self.apps and new and os.path.isdir(os.path.join(self.base, key)):
            return self.add(key)
        return self.apps.get(key)

    def look_at_windows(self):
        self.view_timer = 0
        try:
            views = self.wf.call("window-rules/list-views", timeout=0.5)
            outputs = self.wf.call("window-rules/list-outputs", timeout=0.5)
        except self.wf.Error:                   # it is busy: what is in sight must not stay wrong
            if not self.stopped:
                self.view_timer = GLib.timeout_add(1000, self.look_at_windows)
            return False
        self.set_windows(views, outputs)
        return False

    def set_windows(self, views, outputs):
        rows = windows.order(views)
        seen = windows.shown(rows, outputs)
        found, titles = {}, {}
        for view in rows:
            app = self.app_of_pid(view.get("pid"))
            if app is not None:
                name = self.names.find(view.get("app-id")) or app.lead
                found.setdefault(app.key, {})[view["id"]] = name
                titles.setdefault(app.key, {})[view["id"]] = (view.get("app-id") or "", view.get("title") or "")
        self.views, fresh = seen, []
        for app in list(self.apps.values()):
            before = app.windows
            app.windows, app.titles = found.get(app.key, {}), titles.get(app.key, {})
            if app.windows and not app.had_window:
                app.had_window, app.left = True, self.clock()
                fresh.append(app)
            if before != app.windows:
                self.changed(*(set(before.values()) | set(app.windows.values()) | {app.lead}))
        self.set_shown()
        for app in fresh:
            self.review(app)            # one that opened behind another was never in sight

    def set_shown(self):
        machine = getattr(self.daemon, "machine", None)
        visible = self.screen and not self.home and not (machine is not None and machine.locked)
        moved = False
        self.moving = True                      # one booking at the end, for all of it
        try:
            for app in list(self.apps.values()):
                shown = [n for v, n in app.windows.items() if v in self.views] if visible else []
                if shown and app.lead != shown[0]:
                    app.lead, moved = shown[0], True
                if bool(shown) == app.shown:
                    continue
                moved = True
                debug("%s %s" % (app.key, "in sight" if shown else "off the screen"))
                app.shown = bool(shown)
                app.turn += 1
                app.sample = None
                if app.shown:
                    self.thaw(app, 0)
                    self.set_reasons(app, {})
                else:
                    app.left, app.left_cpu = self.clock(), (self.clock(), app.cg.cpu_seconds())
                self.review(app)
                self.changed(*self.members(app))
        finally:
            self.moving = False
        if moved:
            self.booked()
            self.rescore()
            if visible:
                self.make_room()                # before it is short: an app has just been opened
                GLib.timeout_add(1000, self.look_for_locks)

    def on_screen(self, event):
        if isinstance(event, dict) and event.get("event") == "kite-rest/screen":
            self.set_screen(bool(event.get("on")))

    def set_screen(self, on):
        if on == self.screen:
            return
        self.screen = on
        level = device.battery()[0]
        if on:
            self.ledger.screen_on(time.time(), level)
        else:
            self.ledger.screen_off(time.time(), level)
        self.set_touch()
        self.set_shown()
        if not on:                              # decided by the time the phone wants to sleep
            for app in list(self.apps.values()):
                app.left = min(app.left, self.clock() - policy.LEAVE + policy.SLEEP_AFTER)
                self.review(app)
        self.booked()
        self.sleeper.set_screen(on)

    def set_touch(self):
        device.set_touch(self.screen)

    def on_motion(self, event):
        """The phone's gestures (kite-mobile-motion, docs/MOTION.md)."""
        if not isinstance(event, dict) or event.get("event") != "mobile":
            return
        what, name = event.get("what"), self.names.find(event.get("app_id"))
        if self.chips is None:
            self.chips = {}
        if what == "state":
            home = event.get("base") == "home"
            if home != self.home:
                self.home = home
                self.set_shown()
        elif what == "closing":                 # its card was thrown away: it has to hear of it
            for app in self.find(name):
                self.thaw(app)
        elif what == "kept-closed":
            self.do_Forget(None, None, name)

    def tell_task_view(self):
        """One word at the card of each app."""
        chips = {}
        for app in self.apps.values():
            word = ("" if app.shown else "Paused" if app.paused else "Playing" if "sound" in app.reasons
                    else "Running" if app.reasons else "")
            if word:
                chips.update({said: word for said, _title in app.titles.values()})
        if self.chips is not None and chips != self.chips:
            self.chips = chips
            self.ask_motion("chips", chips=chips)

    def ask_motion(self, method, **data):
        if self.chips is not None:
            try:
                self.wf.call("kite-mobile/" + method, data, timeout=0.5)
            except self.wf.Error as e:
                log("%s: %s" % (method, e))

    def on_hang(self, event):
        """The compositor found a program that does not answer. A paused one was
        used without being let go first; one that runs may be waiting for a
        paused one in a way nobody foresaw: let them all go on for a while."""
        view = event.get("view") if isinstance(event, dict) else None
        if not isinstance(view, dict) or event.get("state") not in ("hung", "close-asked"):
            return
        app = self.app_of_pid(view.get("pid"), new=False)
        if app is not None and app.paused:
            log("%s was used while paused: let go" % app.name)
            self.thaw(app)
        elif event["state"] == "hung" and any(a.paused for a in self.apps.values()):
            log("%s does not answer: every paused app goes on for a while" % view.get("app-id"))
            for other in list(self.apps.values()):
                self.thaw(other)

    def look_for_locks(self):
        """Does somebody wait for a file that a paused app has locked?"""
        pids = {}
        for app in self.apps.values():
            if app.paused:
                pids.update(dict.fromkeys(app.cg.pids(), app))
        for pid in activity.lock_holders(pids) if pids else ():
            log("%s holds a lock somebody waits for: let go" % pids[pid].name)
            self.thaw(pids[pid])
        return False

    # ------------------------------------------------- may it be paused? --
    def facts(self, app):
        return policy.Facts(shown=app.shown, left=app.left, had_window=app.had_window, policy=self.policy_of(app),
                            checking=app.checking, grace=app.grace, shared_host=app.name == HOST and not app.windows)

    def drop_timers(self, app):
        if app.timer:
            GLib.source_remove(app.timer)
            app.timer = 0
        for source in app.sources:
            GLib.source_remove(source)
        app.sources = []

    def later(self, app, seconds):
        if app.timer:
            GLib.source_remove(app.timer)

        def due():
            app.timer = 0
            self.review(app)
            return False
        app.timer = GLib.timeout_add(max(1, int(seconds * 1000)), due)

    def review(self, app):
        """Is it time to pause APP? Called after anything that may matter."""
        if app.timer:
            GLib.source_remove(app.timer)
            app.timer = 0
        if self.stopped or app.paused or app.ending or app.key not in self.apps:
            return
        if not self.pausing():
            self.set_reasons(app, {})
            return
        now = self.clock()
        what, value = policy.verdict(self.facts(app), now)
        if what == "run":
            self.set_reasons(app, {value: []} if value in ("always", "check-in") else {})
        elif what == "wait":
            if value - now <= SAMPLE + 0.1 and app.sample is None:
                app.sample = (now, activity.moved(app.cg.pids()))
            self.later(app, value - now if app.sample else value - now - SAMPLE)
        else:
            self.inspect(app)

    def inspect(self, app):
        """Its time is up: is it still doing something?"""
        turn, now = app.turn, self.clock()
        pids = app.cg.pids()
        found, servers = activity.look(pids)
        reading = (now, activity.moved(pids))
        if app.sample and now - app.sample[0] >= 1 and "command" not in found \
                and activity.transferring(app.sample[1], reading[1], now - app.sample[0]):
            found["transfer"] = []
        app.sample = reading
        for hold in self.holds():
            if self.hold_app(hold) is app:
                found["hold:" + (hold.reason or "It asked to go on")] = []
        self.move_servers(servers)

        def heard(streams):
            if turn != app.turn or app.key not in self.apps or self.stopped or app.shown:
                return
            if streams is None:                         # the sound server is busy: ask again
                self.later(app, policy.GRACE)
                return
            for kind, pid, name, _title in streams:
                if self.stream_app(pid, name) is app:
                    found[kind] = []
            if {"sound", "record"} & (set(found) | set(app.reasons)):
                found.pop("transfer", None)     # a player reads its file: until just now, perhaps
            if found:
                self.set_reasons(app, found)
                if set(found) & {"transfer", "screen"}:
                    self.later(app, AGAIN)
            elif app.reasons:
                # It has just ended. Not at once: the next song, the next file.
                self.set_reasons(app, {})
                app.grace = self.clock() + policy.GRACE
                self.review(app)
            else:
                self.pause(app)
        self.ask_streams(heard)

    def set_reasons(self, app, found):
        """Why it goes on in the background, and what will tell us that it ended."""
        if app.reasons == found:
            return
        debug("%s: %s" % (app.key, ", ".join(found) or "no reason to run"))
        app.reasons = found
        for source in app.sources:
            GLib.source_remove(source)
        app.sources = []
        for pid in [p for pids in found.values() for p in pids]:
            try:
                fd = os.pidfd_open(pid)
            except OSError:
                self.later(app, 1)
                continue
            app.sources.append(GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, fd, GLib.IOCondition.IN,
                                                     self.process_ended, app, os.fdopen(fd, "rb", 0)))
        self.follow_sound()
        self.booked()
        self.changed(*self.members(app))
        self.rescore()
        self.sleeper.look()

    def process_ended(self, _fd, _condition, app, holder):
        this = GLib.main_current_source().get_id()
        for source in app.sources:
            if source != this:
                GLib.source_remove(source)
        app.sources = []
        app.reasons = {reason: [] for reason in app.reasons}    # what goes on is watched anew
        holder.close()
        app.sample = None
        self.later(app, 1)
        return False

    # ------------------------------------------------------------ sound --
    def ask_streams(self, answer):
        """answer([streams]) or answer(None) when PipeWire does not say."""
        try:
            dump = Gio.Subprocess.new([PWDUMP], Gio.SubprocessFlags.STDOUT_PIPE
                                      | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            answer([])                  # no PipeWire here: nothing plays through it
            return
        late = GLib.timeout_add(3000, lambda: (dump.force_exit(), False)[1])

        def done(process, result):
            GLib.source_remove(late) if process.get_if_exited() else None
            try:
                _ok, out, _err = process.communicate_utf8_finish(result)
            except GLib.Error:
                out = None
            if not process.get_if_exited():
                answer(None)
            else:
                answer(activity.streams(out or "") if process.get_exit_status() == 0 else [])
        dump.communicate_utf8_async(None, None, done)

    def stream_app(self, pid, name):
        app = self.app_of_pid(pid, new=False) if pid else None
        if app is None and name:
            for other in self.apps.values():
                if name in (other.name, other.lead):
                    return other
        return app

    def follow_sound(self):
        """While an app plays unseen, and only then: hear when that changes."""
        playing = any(set(a.reasons) & {"sound", "record"} for a in self.apps.values()) or self.sleeper.sound
        if not playing and self.sound is not None:
            process, self.sound = self.sound, None
            process.force_exit()
        elif playing and self.sound is None:
            try:
                launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE
                                                      | Gio.SubprocessFlags.STDERR_SILENCE)
                launcher.setenv("LC_ALL", "C", True)            # its lines are translated
                self.sound = launcher.spawnv([PACTL, "subscribe"])
            except GLib.Error:
                GLib.timeout_add_seconds(AGAIN, self.sound_changed)
                return
            stream = Gio.DataInputStream.new(self.sound.get_stdout_pipe())
            stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.sound_line, self.sound)

    def sound_line(self, stream, result, process):
        try:
            line, _size = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if process is not self.sound or self.stopped:
            return
        if line is None:                # the sound server went: whatever played has stopped, or is asked again
            self.sound = None
            GLib.timeout_add_seconds(5, self.sound_changed)
            return
        if ("sink-input" in line or "source-output" in line) and not self.sound_due:
            self.sound_due = GLib.timeout_add(500, self.sound_changed)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, self.sound_line, process)

    def sound_changed(self):
        self.sound_due = 0
        if not self.stopped:
            for app in list(self.apps.values()):
                if set(app.reasons) & {"sound", "record"}:
                    self.review(app)
            self.sleeper.sound_changed()
            self.follow_sound()
        return False

    # ------------------------------------------------- who asked to go on --
    def holds(self):
        registry = getattr(self.daemon, "registry", None)
        return [h for h in registry.holds.values() if h.kind != "wake"] if registry else []

    def hold_app(self, hold):
        app = self.app_of_pid(self.pids_on_bus.get(hold.sender), new=False)
        if app is None:
            app = self.stream_app(None, hold.app_id)
        return app

    def holds_changed(self):
        """kite-powerd's list of holds changed."""
        for hold in self.holds():
            if hold.sender and hold.sender not in self.pids_on_bus:
                self.ask_pid(hold.sender, self.holds_changed)
                return
        for app in list(self.apps.values()):
            if any(r.startswith("hold:") for r in app.reasons) or any(self.hold_app(h) is app for h in self.holds()):
                if app.paused:
                    self.thaw(app, 0)
                self.review(app)
        self.sleeper.look()

    def ask_pid(self, name, then):
        def answered(bus, result):
            try:
                self.pids_on_bus[name] = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                self.pids_on_bus[name] = 0
            then()
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                      "GetConnectionUnixProcessID", GLib.Variant("(s)", (name,)), GLib.VariantType.new("(u)"),
                      Gio.DBusCallFlags.NONE, 3000, None, answered)

    def move_servers(self, pids):
        """A server that an app left behind for others gets a scope of its own."""
        for pid in pids:
            unit = "kite-server-%d.scope" % pid
            props = [("PIDs", GLib.Variant("au", [pid])), ("Slice", GLib.Variant("s", "app.slice")),
                     ("CollectMode", GLib.Variant("s", "inactive-or-failed"))]
            self.bus.call("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
                          "StartTransientUnit", GLib.Variant("(ssa(sv)a(sa(sv)))", (unit, "fail", props, [])), None,
                          Gio.DBusCallFlags.NONE, 5000, None, None)

    # -------------------------------------------------- pause and let go --
    def pause(self, app):
        """Hear who calls it first, then stop it."""
        turn = app.turn

        def named(names):
            if turn != app.turn or app.shown or app.key not in self.apps or self.stopped or not self.pausing():
                return
            if names is None or not self.listen(names):
                log("the bus does not tell who calls %s: not paused" % app.name)
                app.stuck = True
                self.later(app, 60)
                return
            now = self.clock()
            if app.left_cpu is not None and now > app.left_cpu[0]:
                app.share = max(0.0, app.cg.cpu_seconds() - app.left_cpu[1]) / (now - app.left_cpu[0])
            app.paused, app.stuck = True, False
            app.sample = None
            if not app.cg.freeze():
                app.paused, app.stuck = False, True
                log("%s cannot be paused" % app.name)
                return
            debug("%s pauses" % app.key)
            self.booked()
            self.rescore()
            self.changed(*self.members(app))
            self.sleeper.look()
        self.names_of(app, named)

    def thaw(self, app, grace=policy.GRACE):
        """Let APP go on at once; it is not paused again for GRACE seconds."""
        app.grace = max(app.grace, self.clock() + grace)
        if app.cg.asked_to_freeze():
            app.cg.thaw()
        if app.paused:
            self.let_go(app)

    def let_go(self, app, how=""):
        debug("%s goes on %s" % (app.key, how))
        app.paused = False
        app.turn += 1
        app.sample = None
        app.left_cpu = None
        if how:
            app.grace = self.clock() + policy.GRACE
        self.unscore(app)
        self.booked()
        self.changed(*self.members(app))
        self.review(app)
        if self.monitor is not None and not self.listen_due and not self.stopped:
            self.listen_due = GLib.timeout_add(1000, self.listen_to_fewer)

    def listen_to_fewer(self):
        """An open app is called often: do not wake up for it."""
        self.listen_due = 0
        if not any(a.paused for a in self.apps.values()):
            self.close_monitor()
        elif not self.stopped:
            self.names_of(None, lambda names: names is not None and self.listen(names))
        return False

    def names_of(self, app, answer):
        """The bus connections of every paused app and of APP: answer(names)."""
        def finish():                           # as things stand when the bus has answered
            pids = {p for a in self.apps.values() if a.paused or a is app for p in a.cg.pids()}
            answer({n for n, p in self.pids_on_bus.items() if n.startswith(":") and p in pids})

        def listed(bus, result):
            try:
                names = [n for n in bus.call_finish(result).unpack()[0] if n.startswith(":")]
            except GLib.Error:
                answer(None)
                return
            for old in [n for n in self.pids_on_bus if n not in names]:
                del self.pids_on_bus[old]
            missing = [n for n in names if n not in self.pids_on_bus]
            if not missing:
                finish()
                return
            left = [len(missing)]

            def one():
                left[0] -= 1
                if left[0] == 0:
                    finish()
            for name in missing:
                self.ask_pid(name, one)
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None,
                      GLib.VariantType.new("(as)"), Gio.DBusCallFlags.NONE, 3000, None, listed)

    def listen(self, names):
        if self.monitor is not None and names <= self.monitor.names and self.monitor.names <= names:
            return True
        if not names:
            self.close_monitor()
            return True
        try:
            fresh = buswatch.Monitor(names)
        except OSError as e:
            log("listening on the bus: %s" % e)
            return False
        self.on_called(None, None)              # what the old one still has
        self.close_monitor()
        self.monitor = fresh
        self.monitor_source = GLib.unix_fd_add_full(
            GLib.PRIORITY_HIGH, fresh.fileno(), GLib.IOCondition.IN | GLib.IOCondition.HUP, self.on_called)
        return True

    def close_monitor(self):
        if self.monitor_source:
            GLib.source_remove(self.monitor_source)
            self.monitor_source = 0
        if self.monitor is not None:
            self.monitor.close()
            self.monitor = None

    def on_called(self, _fd, _condition):
        """Somebody called a paused app."""
        if self.monitor is None:
            return False
        try:
            calls = self.monitor.called()
        except OSError as e:
            log("the bus stopped telling who is called (%s): all apps go on" % e)
            self.monitor_source = 0
            self.close_monitor()
            for app in list(self.apps.values()):
                self.thaw(app)
            return False
        for name in {n for n, _sender in calls}:
            if name in self.pids_on_bus:
                self.thaw_pid(self.pids_on_bus[name])
            else:
                self.ask_pid(name, lambda name=name: self.thaw_pid(self.pids_on_bus.pop(name, 0)))
        return True

    def thaw_pid(self, pid):
        app = self.app_of_pid(pid, new=False)
        if app is not None and not app.shown:
            self.thaw(app)

    # ----------------------------------------------------------- memory --
    def watch_memory(self):
        """The kernel says when work stands still for want of memory; between
        two such messages nothing runs here."""
        try:
            self.pressure = os.open(cgroups.PROC + "/pressure/memory", os.O_RDWR | os.O_NONBLOCK)
            os.write(self.pressure, STALL)
        except OSError as e:
            log("the kernel does not report memory pressure (%s): it ends apps itself, by our scores" % e)
            return
        self.add_source(self.pressure, GLib.IOCondition.PRI | GLib.IOCondition.ERR, self.on_pressure,
                        GLib.PRIORITY_HIGH)

    def on_pressure(self, _fd, condition):
        if condition & GLib.IOCondition.ERR:
            return False
        self.make_room()
        return True

    def resting(self):
        return policy.ending_order([policy.Resting(a.key, a.left, self.policy_of(a) or policy.PAUSED, bool(a.unsaved))
                                    for a in self.apps.values() if a.paused and not a.ending])

    def make_room(self):
        mem = cgroups.meminfo()
        need = policy.shortage(mem.get("MemTotal", 0), mem.get("MemAvailable", 0), mem.get("SwapTotal", 0),
                               mem.get("SwapFree", 0))
        self.short = need is not None           # then asked again as soon as this one has gone
        if need is None or any(a.ending for a in self.apps.values()):
            return
        order = self.resting()
        if order:
            app = self.apps[order[0]]
            log("memory is %s: %s ends" % (need, app.name))
            self.note_ended(app)
            self.end(app, at_once=need == "very low")

    def note_ended(self, app):
        for view, (said, title) in sorted(app.titles.items()):
            self.ask_motion("keep", app_id=said, title=title, words="Closed to save memory",
                            image=self.names.icon(app.windows.get(view, "")))
        for name in self.members(app):
            self.closed[name] = int(time.time())
            self.bus.emit_signal(None, PATH, NAME, "Ended", GLib.Variant("(ss)", (name, "memory")))

    def end(self, app, at_once=False):
        """End an app: asked first, so that a browser keeps its tabs, then made to."""
        app.ending = True
        app.turn += 1
        if at_once:
            app.cg.kill()
            return
        app.cg.signal(signal.SIGTERM)
        app.cg.thaw()
        app.paused = False
        GLib.timeout_add(END_GRACE_MS, lambda: (app.key in self.apps and app.cg.kill(), False)[1])

    def rescore(self):
        """The kernel ends the process with the highest score when we were not
        quick enough: let it choose as we would."""
        scores = policy.oom_scores(self.resting())
        for app in self.apps.values():
            want = scores.get(app.key) or (policy.OOM_BACKGROUND if app.reasons and not app.shown else None)
            if want is None:
                self.unscore(app)
                continue
            for pid in app.cg.pids():
                path = "%s/%d/oom_score_adj" % (cgroups.PROC, pid)
                now = cgroups.read(path).strip()
                if now.lstrip("-").isdigit() and int(now) != want:
                    app.scores.setdefault(pid, int(now))
                    cgroups.write(path, "%d" % max(want, app.scores[pid]))

    @staticmethod
    def unscore(app):
        for pid, score in app.scores.items():
            cgroups.write("%s/%d/oom_score_adj" % (cgroups.PROC, pid), "%d" % score)
        app.scores = {}

    # ------------------------------------------------------- accounting --
    def booked(self):
        """Something has just changed: book the time until now, which belongs to
        how things stood at the last call."""
        if self.moving:
            return
        used, resting, back = {}, {}, []
        for app in self.apps.values():
            now = app.cg.cpu_seconds()
            used[app.booked_to] = used.get(app.booked_to, 0.0) + max(0.0, now - app.cpu)
            app.cpu, app.booked_to = max(now, app.cpu), app.lead
            app.oom_kills = app.cg.oom_kills()
            if app.paused:
                resting[app.lead] = app.share
            elif not app.shown and app.reasons:
                back.append(app.lead)
        total = device.cpu_seconds()
        level, full, charging = device.battery()
        if full:
            self.ledger.full = full
        self.ledger.book(time.time(), device.boot_clock(), level, charging, self.screen, self.sleeper.asleep,
                         [a.lead for a in self.apps.values() if a.shown], back, used,
                         max(0.0, total - self.all_cpu), resting)
        self.all_cpu = total
        self.save_ledger()

    # ------------------------------------------------------- to the bus --
    def changed(self, *names):
        self.dirty.update(n for n in names if n)
        if not self.dirty_timer and not self.stopped:
            self.dirty_timer = GLib.timeout_add(50, self.tell)

    def tell(self):
        self.dirty_timer = 0
        names, self.dirty = sorted(self.dirty), set()
        if names:
            self.bus.emit_signal(None, PATH, NAME, "AppsChanged", GLib.Variant("(as)", (names,)))
        self.tell_properties("Running", "Awake", "SleepState", "NextCheckIn")
        self.tell_task_view()
        return False

    def tell_properties(self, *names):
        values = {}
        for name in names:
            value = self.property(name)
            key = value.print_(False)
            if self.told.get(name) != key:
                self.told[name] = key
                values[name] = value
        if values and self.bus is not None:
            self.bus.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                 GLib.Variant("(sa{sv}as)", (NAME, values, [])))

    @staticmethod
    def words(reason):
        return reason[5:] if reason.startswith("hold:") else activity.TEXT.get(reason, reason)

    def running(self):
        """[(app, reason, words)] of what goes on in the background, for the shade."""
        out = []
        for app in self.apps.values():
            if not app.shown and not app.paused:
                out += [(app.lead, r.split(":")[0], self.words(r)) for r in list(app.reasons)[:1]]
        return sorted(out)

    def info(self, name):
        app = next((a for a in self.apps.values() if name in self.members(a) or name in (a.name, a.lead)), None)
        setting = self.policies.get(policy.owner(name))
        out = {"id": name, "policy": setting or policy.PAUSED, "chosen": setting is not None,
               "shared-with": policy.browser_of(name) or "", "state": "closed", "reasons": [], "memory": 0}
        if app is None:
            if name in self.closed:
                out.update(state="ended", since=self.closed[name])
            return out
        shown = app.shown and (name == app.lead or name not in self.members(app))
        state = ("ending" if app.ending else "open" if shown else "paused" if app.paused else "checking"
                 if app.checking else "running" if app.reasons or app.shown else "leaving" if app.had_window
                 else "helper")
        out.update({"state": state, "reasons": [self.words(r) for r in app.reasons], "unit": app.key,
                    "memory": app.cg.memory(), "windows": [v for v, n in app.windows.items() if n == name],
                    "together": [m for m in self.members(app) if m != name], "unsaved": bool(app.unsaved),
                    "since": int(time.time() - (self.clock() - app.left)) if not app.shown else int(time.time())})
        return out

    def property(self, name):
        if name == "Running":
            return GLib.Variant("a(sss)", self.running())
        if name == "Awake":
            return GLib.Variant("a(sss)", self.sleeper.holders())
        if name == "SleepState":
            return GLib.Variant("s", self.sleeper.rule.state())
        if name == "NextCheckIn":
            return GLib.Variant("t", int(self.sleeper.next_checkin() or 0))
        if name == "Settings":
            return GLib.Variant("a{sv}", {k: variant(v) for k, v in self.settings.items()})
        mem = cgroups.meminfo()
        return GLib.Variant("t", mem.get("MemAvailable" if name == "MemoryFree" else "MemTotal", 0))

    def on_get(self, _bus, _sender, _path, _interface, name):
        return self.property(name)

    def on_call(self, _bus, sender, _path, _interface, method, params, invocation):
        try:
            answer = getattr(self, "do_" + method)(sender, invocation, *params.unpack())
        except (KeyError, ValueError, TypeError) as e:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", str(e))
        except Exception as e:                  # noqa: BLE001 - nobody is left waiting
            log("%s: %r" % (method, e))
            invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(e))
        else:
            if answer is not invocation:        # else it is answered later
                invocation.return_value(answer)

    def find(self, name):
        return [a for a in self.apps.values() if policy.owner(name) in [policy.owner(m) for m in self.members(a)]
                or name in (a.name, a.lead)]

    def do_ListApps(self, _sender, _call):
        names = {m for a in self.apps.values() for m in self.members(a) if m != HOST} | set(self.closed)
        rows = [{k: variant(v) for k, v in self.info(n).items()} for n in sorted(names)]
        return GLib.Variant("(aa{sv})", (rows,))

    def do_GetApp(self, _sender, _call, name):
        return GLib.Variant("(a{sv})", ({k: variant(v) for k, v in self.info(name).items()},))

    def do_SetPolicy(self, _sender, _call, name, choice):
        if not name or len(name) > 200 or choice not in policy.POLICIES + ("",):
            raise ValueError("policy is paused, checkin, always or nothing")
        name = policy.owner(name)
        if choice:
            self.policies[name] = choice
        else:
            self.policies.pop(name, None)
        self.asked.add(name)
        self.save_conf()
        for app in self.find(name):
            if app.paused and choice == policy.ALWAYS:
                self.thaw(app, 0)
            self.review(app)
        self.changed(name)
        self.sleeper.look()

    def do_Thaw(self, _sender, _call, name):
        for app in self.find(name):
            self.thaw(app)

    def do_Stop(self, _sender, _call, name):
        for app in self.find(name):
            if len(self.members(app)) == 1:
                self.end(app)
                continue
            self.close_windows(app, name)       # it shares its process with others
        self.do_Forget(None, None, name)

    def close_windows(self, app, name=None):
        self.thaw(app)
        for view, member in app.windows.items():
            if name in (None, member):
                try:
                    self.wf.call("window-rules/close-view", {"id": view}, timeout=0.5)
                except self.wf.Error as e:
                    log("%s: %s" % (member, e))

    def do_Forget(self, _sender, _call, name):
        if self.closed.pop(name, None):
            self.changed(name)

    def do_CloseAll(self, _sender, _call):
        """As if each window were closed by hand: one with unsaved work may ask."""
        self.changed(*self.closed)
        self.closed.clear()
        for app in list(self.apps.values()):
            if app.windows and self.policy_of(app) != policy.ALWAYS and not app.reasons:
                self.close_windows(app)

    def do_SetUnsaved(self, sender, call, unsaved):
        def known():
            app = self.app_of_pid(self.pids_on_bus.get(sender), new=False)
            if app is not None:
                (app.unsaved.add if unsaved else app.unsaved.discard)(sender)
                if unsaved:
                    self.follow_name(sender)
            call.return_value(None)
        self.ask_pid(sender, known)
        return call

    def follow_name(self, sender):
        """What a program said counts until it leaves the bus."""
        def left(_bus, _name):
            Gio.bus_unwatch_name(self.name_watch.pop(sender))
            self.sleeper.drop_wakes(sender)
            for app in self.apps.values():
                app.unsaved.discard(sender)
        if sender not in self.name_watch:
            self.name_watch[sender] = Gio.bus_watch_name_on_connection(self.bus, sender, Gio.BusNameWatcherFlags.NONE,
                                                                       None, left)

    def follow_wakes(self, sender):
        self.follow_name(sender)
        if sender not in self.pids_on_bus:
            self.ask_pid(sender, lambda: None)

    def do_RequestBackground(self, _sender, _call, name, choice):
        if choice not in (policy.CHECKIN, policy.ALWAYS):
            raise ValueError("policy is checkin or always")
        name = policy.owner(name)
        ask = name not in self.asked and name not in self.policies
        if ask:
            self.asked.add(name)
            self.save_conf()
            self.bus.emit_signal(None, PATH, NAME, "AskBackground", GLib.Variant("(ss)", (name, choice)))
        return GLib.Variant("(b)", (ask,))

    def do_SetSetting(self, _sender, _call, name, value):
        if not self.valid(name, value):
            raise ValueError("no such setting, or not a value for it")
        self.settings[name] = value
        self.save_conf()
        self.tell_properties("Settings", "NextCheckIn")
        self.pausing_changed()
        self.sleeper.settings_changed()

    def do_CheckNow(self, _sender, _call):
        self.sleeper.check_in()

    def do_KeptAwake(self, _sender, call):
        self.sleeper.gather(lambda: call.return_value(GLib.Variant("(a(sss))", (self.sleeper.holders(),))))
        return call

    def do_Usage(self, _sender, _call, hours):
        self.booked()
        report = self.ledger.report(time.time(), hours)
        apps = [{"app": a, "open": r[0], "background": r[1], "cpu-open": r[2], "cpu-background": r[3],
                 "percent": r[4]} for a, r in report["apps"].items() if a != HOST]
        apps.sort(key=lambda a: -a["percent"])
        out = {"totals": report["totals"], "saved": float(report["saved"]), "apps": apps, "system": SYSTEM,
               "levels": [{"time": int(t), "percent": float(p)} for t, p in report["levels"]]}
        return GLib.Variant("(a{sv})", ({k: variant(v) for k, v in out.items()},))

    def do_LastNight(self, _sender, _call):
        night = self.ledger.last_night(time.time())
        out = {}
        if night:
            parts = [{"from": int(a), "to": int(b), "why": w, "app": n} for a, b, w, n in night["parts"]]
            woke = {}
            for part in parts:
                woke[part["why"]] = woke.get(part["why"], 0) + 1
            out = {"from": int(night["from"]), "to": int(night["to"]), "parts": parts, "woke": woke,
                   "asleep": float(sum(p["to"] - p["from"] for p in parts))}
            if night["level"] is not None and night["end"] is not None:
                out["used"] = float(max(0.0, night["level"] - night["end"]))
        return GLib.Variant("(a{sv})", ({k: variant(v) for k, v in out.items()},))

    def do_WakeFor(self, sender, _call, name, when, reason):
        cookie = self.sleeper.wake_for(sender, name, when, reason)
        return GLib.Variant("(u)", (cookie,))

    def do_ReleaseWake(self, sender, _call, cookie):
        self.sleeper.release_wake(sender, cookie)


def attach(daemon):
    """kite-powerd is up: look after the apps as well. None when it cannot."""
    if not os.path.isdir(cgroups.app_slice()):
        log("no control groups of our own: apps are not paused")
        return None
    life = Life(daemon)
    try:
        life.start()
    except Exception:
        life.stop()
        raise
    return life
