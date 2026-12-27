"""kite-powerd, the session's power policy daemon: what happens when nobody
is there, and who may keep the computer awake. Run by
/usr/lib/kite/shell/kite-powerd (which also starts it again after a crash);
no GTK, one resident process that sleeps until an event comes.

It owns the whole idle timeline as one state machine (kiteshell/powerpolicy.py:
active -> dimmed on battery -> locked -> screen off -> asleep) and feeds it
these events:

* the compositor's "idle for N seconds" / "back" (ext-idle-notify-v1, through
  its own Wayland connection: kiteshell/idlewl.py);
* the charger (UPower's OnBattery) and the lid (LidIsClosed);
* the lock screen coming and going (the name org.kiteos.Lock on the session bus);
* logind's PrepareForSleep, and its Lock signal for this session
  (`loginctl lock-session`), which starts kite-lock;
* the power mode (/run/kite/power) and ~/.config/kite/idle.conf (file
  monitors: Settings' changes count at once, no restart);
* apps that keep the screen on or the computer awake (below);
* the kernel, when programs wait for memory (kiteshell/memorder.py: the apps
  that have been out of sight the longest are then the first to be ended).

and carries out what the machine asks: dim the backlight to 30 % and put it
back ($XDG_RUNTIME_DIR/kite-idle-dim keeps what to put back, and tells
autobright that the screen is dimmed: kiteshell/autobright.py watches it),
start kite-lock, sleep (hibernate where logind says it works, else suspend;
not while a logind idle or sleep inhibitor blocks or an MPRIS player plays),
and give the compositor the screen-off time for the power source in force
([idle] dpms_timeout, when idle.conf keeps one per source; Wayfire's own
timer switches the screen off, so no fault in this daemon can keep it on).

Lock before sleep: it holds logind's "sleep" inhibitor in delay mode (never
block: systemd 257 refuses Reboot and PowerOff under a strong block, even
from root). On PrepareForSleep(true) it starts kite-lock, which returns once
the lock screen has reached every display (or 2 s after "locked" for a
display that is off: kitelock/covered.py), and only then lets go of the
delay; logind's InhibitDelayMaxSec is the limit. Taken again on waking.

Keep-alive API, org.kiteos.Power1 on the session bus (object /org/kiteos/Power1):

    KeepScreenOn(s app_id, s reason) -> u cookie   no dim, lock, screen off or idle sleep
    StayAwake(s app_id, s reason) -> u cookie      the screen may go dark and lock; no idle sleep
    WakeAt(s app_id, t unix_time, u window_s, s reason) -> u cookie
                                                   a Wake(u cookie) signal to the caller at the
                                                   first shared check-in (kiteshell/checkin.py)
                                                   at or after unix_time, within window_s; if the
                                                   time passed while the computer slept, on waking.
                                                   It does not wake a sleeping computer: an RTC
                                                   alarm needs root, which this daemon is not.
    Release(u cookie)
    ListHolders() -> a(ussst)                      (cookie, kind, app id, reason, due or 0)
    Reload()                                       read idle.conf again (it is also watched)
    properties State (s: active, dimmed, locked, screen-off, asleep), Holders
    (a(ussst)), OnBattery (b), Plan (a{si}: the times in force), all with
    PropertiesChanged: nobody needs to poll.

Every hold dies with the D-Bus connection that asked for it. KeepScreenOn and
StayAwake are also logind "idle" inhibitors (block mode, which never stops a
shutdown or a chosen sleep) under the app's name, so `systemd-inhibit
--list` shows them; KeepScreenOn holds the compositor's idle inhibitor too.

Also on the session bus, for apps that do not know KiteOS:
* org.freedesktop.ScreenSaver (/org/freedesktop/ScreenSaver and /ScreenSaver):
  Inhibit(s, s) -> u and UnInhibit(u) are KeepScreenOn and Release (Firefox,
  Chromium and Brave, Electron apps, mpv, VLC); GetActive (the screen is
  locked), Lock, GetActiveTime and SimulateUserActivity do little and no harm;
* org.freedesktop.impl.portal.Inhibit (bus name
  org.freedesktop.impl.portal.desktop.kitepower, portals/kite-power.portal):
  the portal's back end for sandboxed apps; flag 8 (idle) is KeepScreenOn,
  4 (suspend) a StayAwake that is also a logind "sleep" inhibitor in
  block-weak mode; 1 and 2 (logout, user switch) are accepted and do
  nothing. CreateMonitor sessions get StateChanged (screensaver-active =
  the screen is locked; session-state 1, running).

Restarts and sessions: the daemon connects to the compositor before it takes
any bus name, and never runs on in a Wayland session without it (no answer
within 5 s: status 4, which the guard waits for; gone, or not the compositor
the guard started with: status 0). A daemon with its compositor takes the
names over (ALLOW_REPLACEMENT | REPLACE_EXISTING): one left over from an
ended session ends on NameLost, and acts on nothing from then, instead of
keeping the next session's from running; one without a compositor never
replaces. After a crash the holds of callers still on the bus
come back with their cookies ($XDG_RUNTIME_DIR/kite/powerd-holds.json) if the
restart came within HOLDS_MAX_AGE (30 s) in the same boot; portal holds do
not (the portal's request objects are its own). A clean end removes the file.
The idle timeline is never carried over: after a restart it starts at
"active" (a lock may come up to LOCK_AFTER late after a rare crash).

On a phone, as a unit of the owner's systemd (KITE_POWERD_WAITS=1), it also runs
while nobody is signed in: after a restart, before the first PIN, and after
signing out. There is no compositor then and nothing to dim or lock, but the
holds, the clock chip and sleep are the same (WAITING; kitelife/front.py). The
session restarts the unit; when its compositor goes the daemon ends with
status 5 and systemd starts it again, waiting.

The live session (boot=live) never locks and never sleeps for being idle:
no lock before sleep, no lock on logind's request; only the dim stays.

Costs while idle: one sleeping process (Python, about 20 MB, most of it
shared with the shell's libraries), one Wayland connection, a few D-Bus
matches and file monitors; no timer while someone is using the computer.
While idle: one timer to the next stage (a handful of wake-ups per idle
stretch), and the compositor's own notification.
"""
import os
import subprocess
import sys
import time

from gi.repository import Gio, GLib

from . import checkin, idlepolicy, keepalive, memorder, powerpolicy, wf
from kitelock import covered

NAME = "org.kiteos.Power1"
PATH = "/org/kiteos/Power1"
SCREENSAVER = "org.freedesktop.ScreenSaver"
PORTAL_NAME = "org.freedesktop.impl.portal.desktop.kitepower"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
LOCK_NAME = "org.kiteos.Lock"
LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
UPOWER = ("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower")
LOCK = os.environ.get("KITE_LOCK", "/usr/bin/kite-lock")
SHELL_CONFIG = os.environ.get("KITE_SHELL_CONFIG", "kite-shell-config")
SYSTEMCTL = os.environ.get("KITE_SYSTEMCTL", "systemctl")      # tests: a stand-in that sleeps nothing
ALREADY = 3                     # exit status: another kite-powerd owns the name
NOT_ANSWERING = 4               # exit status: the compositor is there but did not answer (the guard waits)
HOLDS_MAX_AGE = 30.0            # seconds: holds carried over a restart only within this gap
GONE = 0                        # exit status: the compositor has gone (the session is over)
WAIT = 5                        # exit status: the same on a phone, to be started again for the sign-in screen

XML = """
<node>
  <interface name="org.kiteos.Power1">
    <method name="KeepScreenOn"><arg type="s" name="app_id" direction="in"/>
      <arg type="s" name="reason" direction="in"/><arg type="u" name="cookie" direction="out"/></method>
    <method name="StayAwake"><arg type="s" name="app_id" direction="in"/>
      <arg type="s" name="reason" direction="in"/><arg type="u" name="cookie" direction="out"/></method>
    <method name="WakeAt"><arg type="s" name="app_id" direction="in"/><arg type="t" name="unix_time" direction="in"/>
      <arg type="u" name="window_s" direction="in"/><arg type="s" name="reason" direction="in"/>
      <arg type="u" name="cookie" direction="out"/></method>
    <method name="Release"><arg type="u" name="cookie" direction="in"/></method>
    <method name="ListHolders"><arg type="a(ussst)" name="holders" direction="out"/></method>
    <method name="Reload"/>
    <signal name="Wake"><arg type="u" name="cookie"/></signal>
    <property name="State" type="s" access="read"/>
    <property name="Holders" type="a(ussst)" access="read"/>
    <property name="OnBattery" type="b" access="read"/>
    <property name="Plan" type="a{si}" access="read"/>
  </interface>
  <interface name="org.freedesktop.ScreenSaver">
    <method name="Inhibit"><arg type="s" name="application_name" direction="in"/>
      <arg type="s" name="reason_for_inhibit" direction="in"/><arg type="u" name="cookie" direction="out"/></method>
    <method name="UnInhibit"><arg type="u" name="cookie" direction="in"/></method>
    <method name="GetActive"><arg type="b" name="active" direction="out"/></method>
    <method name="GetActiveTime"><arg type="u" name="seconds" direction="out"/></method>
    <method name="SimulateUserActivity"/>
    <method name="Lock"/>
    <signal name="ActiveChanged"><arg type="b" name="active"/></signal>
  </interface>
  <interface name="org.freedesktop.impl.portal.Inhibit">
    <method name="Inhibit"><arg type="o" name="handle" direction="in"/><arg type="s" name="app_id" direction="in"/>
      <arg type="s" name="window" direction="in"/><arg type="u" name="flags" direction="in"/>
      <arg type="a{sv}" name="options" direction="in"/></method>
    <method name="CreateMonitor"><arg type="o" name="handle" direction="in"/>
      <arg type="o" name="session_handle" direction="in"/><arg type="s" name="app_id" direction="in"/>
      <arg type="s" name="window" direction="in"/><arg type="u" name="response" direction="out"/></method>
    <method name="QueryEndResponse"><arg type="o" name="session_handle" direction="in"/></method>
    <signal name="StateChanged"><arg type="o" name="session_handle"/><arg type="a{sv}" name="state"/></signal>
  </interface>
  <interface name="org.freedesktop.impl.portal.Request">
    <method name="Close"/>
  </interface>
  <interface name="org.freedesktop.impl.portal.Session">
    <method name="Close"/>
    <signal name="Closed"/>
    <property name="version" type="u" access="read"/>
  </interface>
</node>
"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)
IFACE = {i.name: i for i in NODE.interfaces}


def log(text):
    print("kite-powerd: %s" % text, file=sys.stderr, flush=True)


def backstop_ms(usec):
    """How long the delay before sleep is held at most: logind's
    InhibitDelayMaxUSec less half a second (it sleeps anyway at its limit),
    never more than 15 s (a lock screen slower than that is not waited for),
    never less than 1 s; 5 s when logind did not say."""
    try:
        ms = int(usec) // 1000 - 500
    except (TypeError, ValueError):
        return 5000
    return max(1000, min(15000, ms))


def runtime_dir():
    return os.environ.get("XDG_RUNTIME_DIR") or "/tmp"


def dim_state_path():
    """Written while the screen is dimmed for idleness ("folder before
    target"); autobright watches it. The same file kite-idle-sleep wrote."""
    return os.path.join(runtime_dir(), "kite-idle-dim")


compositor_there = idlepolicy.compositor_there


# ------------------------------------------------------------- the screen --
class Dimmer:
    """The idle dim on battery: the backlight to 30 % and back, as
    kite-idle-sleep did. What to put back is kept in a file, so a daemon
    started again after a crash still undims."""

    def __init__(self, state=None):
        self.state = state or dim_state_path()

    def backlight(self):
        from . import media
        folder, top = media.find_backlight()
        if not folder or top <= 0:
            return None, 0, None
        return folder, top, media.read_number(os.path.join(folder, "brightness"))

    @staticmethod
    def set_raw(folder, raw):
        try:
            with open(os.path.join(folder, "brightness"), "w") as f:
                f.write("%d\n" % raw)
            return True
        except OSError:
            pass
        try:
            return subprocess.run(["brightnessctl", "-q", "-c", "backlight", "-d", os.path.basename(folder),
                                   "set", str(raw)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def dim(self):
        folder, top, now = self.backlight()
        if folder is None or now is None:
            return False
        target = idlepolicy.dim_target(now, top)
        if target is None or not self.set_raw(folder, target):
            return False
        try:
            with open(self.state, "w") as f:
                f.write("%s %d %d\n" % (folder, now, target))
        except OSError as e:
            log("dim state: %s" % e)
        return True

    def undim(self):
        try:
            with open(self.state) as f:
                folder, before, target = f.read().split()
            os.unlink(self.state)
        except (OSError, ValueError):
            return False
        from . import media
        if media.read_number(os.path.join(folder, "brightness")) == int(target):   # nobody changed it
            return self.set_raw(folder, int(before))
        return False

    def dimmed(self):
        return os.path.exists(self.state)


# ------------------------------------------------------------- the daemon --
class Daemon:
    def __init__(self, session=None, system=None, wayland=True, scheduler=None, clock=time.monotonic):
        self.session = session
        self.system = system
        self.use_wayland = wayland
        self.clock = clock
        self.loop = None
        self.exit_status = 0
        self.registry = keepalive.Registry()
        self.scheduler = scheduler
        self.wake_jobs = {}             # cookie -> checkin job
        self.sender_watch = {}          # sender -> bus_watch id
        self.logind_fds = {}            # cookie -> fd of the logind inhibitor mirroring it
        self.requests = {}              # portal request path -> (sender, [cookies], registration id)
        self.monitors = {}              # portal session path -> (sender, registration id)
        self.registrations = []
        self.client = None
        self.wl_source = 0
        self.timer = 0
        self.delay_fd = -1
        self.delay_asking = False
        self.lock_pid = None
        self.delay_backstop = 0
        self.sleep_gen = 0
        self.lock_waiters = []
        self.locked_at = 0.0
        self.pending_watch = None
        self.stopping = False
        self.dimmer = Dimmer()
        self.live = idlepolicy.is_live(idlepolicy.read_cmdline())
        self.power_state = idlepolicy.read_power_state()
        self.upower = None
        self.monitors_fs = []
        self.reload_due = 0
        self.session_path = None
        self.machine = None
        self.block_weak = True
        self.life = None                # on a phone: apps and sleep (kite-mobile's kitelife)
        self.waiting = False            # nobody is signed in: only sleep is looked after
        self.pressure = None

    # ------------------------------------------------------------ start --
    def plan(self):
        if self.waiting:                # the sign-in screen goes dark by itself, and there is nothing to lock
            return powerpolicy.Plan(lock=0, dim=0, sleep_battery=0)
        conf = idlepolicy.settings()
        plan = powerpolicy.make_plan(conf, self.power_state, self.live, self.screen_default())
        if self.life is not None:       # a phone sleeps when its screen is off, not after a time of idleness
            plan.sleep_battery = plan.sleep_plugged = 0
        return plan

    def on_phone(self):
        """Is this a phone, with the package that looks after its sleep?"""
        folder = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile")
        if self.live or not os.path.isdir(os.path.join(folder, "kitelife")):
            return False
        if folder not in sys.path:
            sys.path.append(folder)
        try:
            import kitelife
            return kitelife.active()
        except Exception as e:
            log("no phone: %r" % e)
            return False

    def may_wait(self):
        return self.use_wayland and os.environ.get("KITE_POWERD_WAITS") == "1" and self.on_phone()

    def attach_life(self):
        """A phone (package kite-mobile): apps off the screen pause, and the
        phone sleeps (kitelife, docs/BACKGROUND.md there). In this process: it
        needs the holds, the power mode and logind's sleep that are here, and
        one daemon costs half of two."""
        if not self.on_phone():
            return
        try:
            from kitelife import service
            self.life = service.attach(self)
        except Exception as e:                  # the lock and the dim must work without it
            log("apps are not paused: %r" % e)
            try:
                from kitelife import cgroups
                cgroups.thaw_all()
            except Exception as again:
                log("apps are not let go: %r" % again)
        if self.life is not None:
            self.feed(self.machine.set_plan(self.plan(), self.clock()))
            self.feed_holds()

    @staticmethod
    def screen_default():
        """The compositor's own dpms_timeout (when idle.conf keeps no time per
        source), for the State only."""
        try:
            out = subprocess.run([SHELL_CONFIG, "get", "idle", "dpms_timeout"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5).stdout
            return int(float(out.decode().strip()))
        except (OSError, subprocess.SubprocessError, ValueError):
            return None

    def on_battery_now(self):
        """Before UPower answers: the sysfs power supplies."""
        supplies = []
        root = os.path.join(os.environ.get("KITE_SYS", "/sys"), "class", "power_supply")
        try:
            for name in os.listdir(root):
                def read(key, name=name):
                    try:
                        with open(os.path.join(root, name, key)) as f:
                            return f.read().strip()
                    except OSError:
                        return ""
                supplies.append((read("type"), read("online") == "1"))
        except OSError:
            pass
        return idlepolicy.power_source(None, supplies)

    def start(self):
        """Set everything up. None when running, else the exit status: GONE
        (the compositor has gone, or it is another session's), NOT_ANSWERING
        (it is there but did not answer: the guard waits and tries again),
        ALREADY (another kite-powerd keeps the name), 1 (the bus refused)."""
        if self.session is None:
            self.session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        # The compositor first: a daemon of a session that is ending must not
        # take the names and then live on without it.
        if self.use_wayland and os.environ.get("WAYLAND_DISPLAY"):
            status = self.connect_wayland()
            if status == GONE and self.may_wait():
                self.waiting = True
            elif status is not None:
                return status
        elif self.may_wait():
            self.waiting = True
        elif self.use_wayland and os.environ.get("KITE_POWERD_WAITS") == "1":
            return GONE                 # no phone: the session starts it
        elif self.use_wayland:
            log("not a Wayland session: no idle timeline, only the keep-alive service")
        self.register()
        got = self.request_name(NAME, required=True)
        if got is None:
            return 1
        if not got:
            return ALREADY
        self.session.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameLost",
                                      "/org/freedesktop/DBus", NAME, Gio.DBusSignalFlags.NONE, self.on_name_lost)
        self.request_name(SCREENSAVER)
        self.request_name(PORTAL_NAME)
        plan = self.plan()
        # what the compositor has now (Settings writes it too): no needless write
        self.machine = powerpolicy.Machine(plan, self.on_battery_now(), plan.screen_default)
        if self.scheduler is None:
            self.scheduler = checkin.Scheduler()
            self.scheduler.watched = True       # the daemon tells it of a wake itself
        address = os.environ.get("KITE_POWERD_SYSTEM_BUS", "")      # tests: "none", or a private bus
        if self.system is None and address != "none":
            try:
                if address:
                    self.system = Gio.DBusConnection.new_for_address_sync(
                        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                        | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
                else:
                    self.system = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            except GLib.Error as e:
                log("no system bus (%s): no sleep, lid or charger events" % e.message)
        if self.system is not None:
            self.watch_logind()
            self.watch_upower()
        self.watch_files()
        Gio.bus_watch_name_on_connection(self.session, LOCK_NAME, Gio.BusNameWatcherFlags.NONE,
                                         lambda *_a: self.feed(self.now_locked(), lock_changed=True),
                                         self.lock_gone)
        # The timeline always starts at "active" (an idle stretch is never
        # carried over a restart); a screen an earlier daemon dimmed is put back.
        if self.dimmer.dimmed():
            self.dimmer.undim()
        self.restore_holds()
        if self.client is not None and self.client.display:
            self.wl_source = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, self.client.fd(),
                                                   GLib.IOCondition.IN | GLib.IOCondition.HUP
                                                   | GLib.IOCondition.ERR, self.on_wayland)
        log("running: %s%s" % (self.describe(plan), ", live session" if self.live else
                               ", nobody is signed in" if self.waiting else ""))
        self.feed(self.machine.start(self.clock()))
        self.attach_life()
        if self.client is not None and self.life is None:       # (on a phone kitelife sees to the memory)
            memorder.recall()
            self.pressure = memorder.Pressure(self.short_of_memory)
        self.watchdog()
        return None

    @staticmethod
    def watchdog():
        """As a unit of systemd with WatchdogSec (on a phone): say now and then that
        the main loop still turns."""
        where, limit = os.environ.get("NOTIFY_SOCKET"), os.environ.get("WATCHDOG_USEC", "")
        if not where or not limit.isdigit():
            return

        def alive():
            import socket
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as s:
                    s.sendto(b"WATCHDOG=1", "\0" + where[1:] if where[0] == "@" else where)
            except OSError as e:
                log("watchdog: %s" % e)
            return True
        alive()
        GLib.timeout_add_seconds(max(1, int(limit) // 2000000), alive)

    def now_locked(self):
        self.locked_at = self.clock()
        return self.machine.set_locked(True, self.locked_at)

    def on_name_lost(self, *_args):
        log("another kite-powerd took over (a new session): ending")
        self.stopping = True                    # from now on: no dim, lock or sleep from this one
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.quit(ALREADY)

    def describe(self, plan):
        return "lock %s, dim %s, sleep %s on battery / %s plugged in, screen off %s" % tuple(
            ("%d s" % t if t and t > 0 else "never") for t in (
                plan.lock, plan.dim, plan.sleep_battery, plan.sleep_plugged,
                plan.screen_off(self.machine.on_battery if self.machine else False)))

    def register(self):
        for path, names in ((PATH, (NAME,)), ("/org/freedesktop/ScreenSaver", (SCREENSAVER,)),
                            ("/ScreenSaver", (SCREENSAVER,)), (PORTAL_PATH, ("org.freedesktop.impl.portal.Inhibit",))):
            for name in names:
                self.registrations.append(self.session.register_object(
                    path, IFACE[name], self.on_call, self.on_get, None))

    def name_flags(self):
        """A daemon of a Wayland session takes the names over from whoever has
        them (one left over from an ended session gives way), and can itself be
        replaced; one without a compositor (keep-alive only) never replaces."""
        if self.client is not None:
            return 7                    # ALLOW_REPLACEMENT | REPLACE_EXISTING | DO_NOT_QUEUE
        return 5                        # ALLOW_REPLACEMENT | DO_NOT_QUEUE

    def request_name(self, name, required=False):
        """True: ours. False: someone else keeps it. None: the bus refused or
        did not answer."""
        try:
            reply = self.session.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                           "RequestName", GLib.Variant("(su)", (name, self.name_flags())),
                                           GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000, None)
            got = reply.unpack()[0] in (1, 4)          # primary owner, or already ours
        except GLib.Error as e:
            log("%s: %s" % (name, e.message))
            return None
        if not got:
            log("%s is taken%s" % (name, ": another kite-powerd runs" if required else "; left to its owner"))
        return got

    # ---------------------------------------------------- the compositor --
    def connect_wayland(self):
        """None when connected (with or without the idle protocol), else the
        exit status: never run on in a Wayland session without the compositor,
        nor in another session's than the one the guard started for."""
        expected = os.environ.get("KITE_POWERD_COMPOSITOR")
        if expected is not None and expected != idlepolicy.compositor_id():
            log("the compositor is not the one this guard started with: that session is over")
            return GONE
        from . import idlewl
        self.client = idlewl.IdleClient(self.on_idled, self.on_resumed)
        if self.client.connect(timeout=5.0):
            return None
        if self.client.display:
            log("idle: %s; nothing dims, locks or sleeps for idleness" % self.client.error)
            return None
        self.client = None
        if compositor_there():
            log("the compositor did not answer; ending, to be started again later")
            return NOT_ANSWERING
        log("the compositor has gone: the session is over")
        return GONE

    def on_wayland(self, _fd, condition):
        if condition & (GLib.IOCondition.HUP | GLib.IOCondition.ERR) or not self.client.dispatch():
            self.wl_source = 0
            if compositor_there():
                log("the compositor connection broke (%s); ending, to be started again" % self.client.error)
                self.quit(1)
            else:
                log("the compositor has gone: the session is over")
                self.quit(WAIT if self.may_wait() else GONE)
            return False
        return True

    def on_idled(self, timeout):
        self.feed(self.machine.idle(self.clock(), timeout or 0))

    def on_resumed(self):
        self.feed(self.machine.active(self.clock()))
        if self.pending_watch is not None and self.client is not None and not self.stopping:
            seconds, self.pending_watch = self.pending_watch[0], None
            self.client.watch(seconds)

    # -------------------------------------------------- logind and UPower --
    def watch_logind(self):
        bus = self.system
        bus.signal_subscribe(LOGIND[0], LOGIND[2], "PrepareForSleep", LOGIND[1], None,
                             Gio.DBusSignalFlags.NONE, self.on_prepare_sleep)
        self.take_delay()
        try:
            reply = bus.call_sync(LOGIND[0], LOGIND[1], LOGIND[2], "GetSession", GLib.Variant("(s)", ("auto",)),
                                  GLib.VariantType.new("(o)"), Gio.DBusCallFlags.NONE, 3000, None)
            self.session_path = reply.unpack()[0]
        except GLib.Error:
            sid = os.environ.get("XDG_SESSION_ID")
            self.session_path = "/org/freedesktop/login1/session/%s" % sid if sid else None
        if self.session_path:
            bus.signal_subscribe(LOGIND[0], "org.freedesktop.login1.Session", "Lock", self.session_path, None,
                                 Gio.DBusSignalFlags.NONE, lambda *_a: self.lock("logind asked"))

    def take_delay(self):
        """logind's sleep inhibitor in delay mode: the lock screen is drawn
        before the computer sleeps. Not in the live session (no lock)."""
        if self.live or self.system is None or self.delay_fd >= 0 or self.delay_asking:
            return
        self.delay_asking = True
        self.system.call_with_unix_fd_list(
            LOGIND[0], LOGIND[1], LOGIND[2], "Inhibit",
            GLib.Variant("(ssss)", ("sleep", "KiteOS", "Lock the screen before sleep", "delay")),
            GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, -1, None, None, self.on_delay_taken)

    def on_delay_taken(self, bus, result):
        self.delay_asking = False
        try:
            value, fds = bus.call_with_unix_fd_list_finish(result)
            self.delay_fd = fds.get(value.unpack()[0])
        except GLib.Error as e:
            log("no delay inhibitor (%s): the lock screen may come after the sleep" % e.message)

    def release_delay(self, gen=None, fd=None):
        """Let go of the delay inhibitor; with GEN and FD only if it is still
        the one held for that sleep (not one taken again since)."""
        if gen is not None and (gen != self.sleep_gen or fd != self.delay_fd or not self.machine.asleep):
            return
        if self.delay_backstop:
            GLib.source_remove(self.delay_backstop)
            self.delay_backstop = 0
        if self.delay_fd >= 0:
            os.close(self.delay_fd)
            self.delay_fd = -1

    def on_prepare_sleep(self, _bus, _sender, _path, _iface, _signal, params, *_data):
        going = params.unpack()[0]
        if self.life is not None:
            self.life.sleeper.prepare_sleep(going)
        self.feed(self.machine.prepare_sleep(going, self.clock()))
        if not going and self.scheduler is not None:
            self.scheduler.check()                   # wake times that passed while asleep

    def lock_before_sleep(self):
        """PrepareForSleep(true): lock, and let go of the delay that was held
        for this sleep once the lock screen is drawn. A kite-lock that answers
        late (after the backstop, after waking) must not close the delay taken
        again on waking: the release is tied to this sleep and this fd."""
        self.sleep_gen += 1
        gen, fd = self.sleep_gen, self.delay_fd
        if self.waiting:                        # the sign-in screen is the lock
            self.release_delay(gen, fd)
            return
        if self.life is not None and self.lock_drawn():
            self.release_delay(gen, fd)         # a phone sleeps dozens of times under one lock screen
            return
        if fd < 0:
            self.lock("before sleep")
            return
        try:
            usec = self.system.call_sync(LOGIND[0], LOGIND[1], "org.freedesktop.DBus.Properties", "Get",
                                         GLib.Variant("(ss)", (LOGIND[2], "InhibitDelayMaxUSec")),
                                         GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NONE, 1000,
                                         None).unpack()[0]
        except (GLib.Error, TypeError, ValueError):
            usec = None
        limit = backstop_ms(usec)

        def finished(ok):
            log("lock screen %s before sleep" % ("drawn" if ok else "not drawn"))
            self.release_delay(gen, fd)

        def backstop():
            self.delay_backstop = 0
            if self.sleep_gen == gen and self.delay_fd == fd:
                log("the lock screen took too long; letting the sleep go on")
            self.release_delay(gen, fd)
            return False

        if self.spawn_lock(finished, at_once=True) is None:
            self.release_delay(gen, fd)
            return
        self.delay_backstop = GLib.timeout_add(limit, backstop)

    def lock_drawn(self):
        """The lock screen has been up long enough to be on the screen."""
        return self.machine.locked and self.lock_pid is None and self.clock() - self.locked_at > 3

    def watch_upower(self):
        Gio.DBusProxy.new(self.system, Gio.DBusProxyFlags.DO_NOT_AUTO_START, None, UPOWER[0], UPOWER[1], UPOWER[2],
                          None, self.on_upower)

    def on_upower(self, _source, result):
        try:
            proxy = Gio.DBusProxy.new_finish(result)
        except GLib.Error as e:
            log("UPower: %s" % e.message)
            return
        self.upower = proxy
        proxy.connect("g-properties-changed", self.on_upower_changed)
        if proxy.get_name_owner():
            self.on_upower_changed(proxy, None, None, first=True)

    def on_upower_changed(self, proxy, _changed, _invalidated, first=False):
        battery = proxy.get_cached_property("OnBattery")
        lid = proxy.get_cached_property("LidIsClosed")
        now = self.clock()
        if battery is not None:
            was = self.machine.on_battery
            self.feed(self.machine.set_battery(battery.unpack(), now, first=first))
            if was != self.machine.on_battery:
                self.changed("OnBattery")
                if self.life is not None:
                    self.life.booked()
                    self.life.sleeper.look()
        if lid is not None:
            self.feed(self.machine.set_lid(lid.unpack(), now))

    # ------------------------------------------------------ the settings --
    def watch_files(self):
        conf = idlepolicy.conf_path()
        try:
            os.makedirs(os.path.dirname(conf), exist_ok=True)
        except OSError:
            pass
        for path in (conf, os.environ.get("KITE_POWER_STATE", "/run/kite/power")):
            if not os.path.isdir(os.path.dirname(path)):
                continue
            try:
                monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
                monitor.connect("changed", lambda *_a: self.reload_soon())
                self.monitors_fs.append(monitor)
            except GLib.Error as e:
                log("%s not watched (%s)" % (path, e.message))

    def reload_soon(self):
        """A burst of file events (an atomic rename, Settings writing twice)
        is read once."""
        if not self.reload_due:
            self.reload_due = GLib.timeout_add(300, self.reload)

    def reload(self):
        self.reload_due = 0
        self.power_state = idlepolicy.read_power_state()
        if self.life is not None:
            self.life.sleeper.settings_changed()        # Battery saver spaces the check-ins out
        plan = self.plan()
        if plan.screen_default is not None:
            self.machine.dpms_applied = plan.screen_default     # Settings may have written it already
        if plan != self.machine.plan:
            log("new times: %s" % self.describe(plan))
            self.feed(self.machine.set_plan(plan, self.clock()))
            self.changed("Plan")
        return False

    # ---------------------------------------------------------- actions --
    def feed(self, actions, lock_changed=False):
        if self.stopping:                       # lost the names: the new daemon acts now
            return
        for action in actions:
            kind = action[0]
            try:
                getattr(self, "do_" + kind.replace("-", "_"))(*action[1:])
            except Exception as e:                  # one failed action must not end the daemon
                log("%s: %s" % (kind, e))
        if lock_changed:
            self.lock_changed()

    def do_dim(self):
        self.dimmer.dim()

    def do_undim(self):
        self.dimmer.undim()

    def do_lock(self):
        self.lock("idle")

    def do_lock_before_sleep(self):
        self.lock_before_sleep()

    def do_resumed(self):
        self.release_delay()
        self.take_delay()

    def do_sleep(self):
        self.try_sleep()

    def do_dpms(self, value):
        self.spawn([SHELL_CONFIG, "set", "idle", "dpms_timeout", str(int(value))])

    def do_watch(self, seconds):
        """A new first-stage time. A new notification counts from when it is
        made, so while idle (a charger plugged in flips the power mode and the
        lock default with it) the idle stretch goes on with the one it has,
        and the new one is made once someone is back."""
        if self.machine.idle_since is not None:
            self.pending_watch = (seconds,)
            return
        self.pending_watch = None
        if self.client is not None:
            self.client.watch(seconds)

    def do_inhibit(self, on):
        if self.client is not None and not self.client.inhibit(on) and on:
            log("the compositor cannot hold an idle inhibitor: its screen-off timer runs on")

    def do_timer(self, seconds):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if seconds is not None:
            self.timer = GLib.timeout_add(max(1, int(seconds * 1000) + 50), self.on_timer)

    def on_timer(self):
        self.timer = 0
        if self.stopping:
            return False
        self.feed(self.machine.tick(self.clock()))
        return False

    def do_state(self, _name):
        self.changed("State")

    def lock_gone(self, *_args):
        self.feed(self.machine.set_locked(False, self.clock()), lock_changed=True)
        if covered.left_locked():
            self.lock("the lock screen is gone, and the screen is still locked")

    def lock(self, why):
        if self.live or self.waiting:
            return
        log("lock (%s)" % why)
        self.spawn_lock()

    def spawn_lock(self, done=None, at_once=False):
        """Start kite-lock (or join the one already starting); DONE(ok) when
        it returns. One child watch per process, with a list of callers.
        AT_ONCE: it does not fade in (before sleep every moment counts)."""
        if done is not None:
            self.lock_waiters.append(done)
        if self.lock_pid is not None:
            return self.lock_pid
        try:
            env = ["%s=%s" % pair for pair in os.environ.items()] + (["KITE_LOCK_AT_ONCE=1"] if at_once else [])
            pid, *_ = GLib.spawn_async([LOCK], envp=env, flags=GLib.SpawnFlags.DO_NOT_REAP_CHILD
                                       | GLib.SpawnFlags.STDOUT_TO_DEV_NULL | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        except GLib.Error as e:
            log("kite-lock: %s" % e.message)
            if done is not None:
                self.lock_waiters.remove(done)
            return None
        self.lock_pid = pid

        def reap(child, status):
            GLib.spawn_close_pid(child)
            if self.lock_pid == child:
                self.lock_pid = None
            waiters, self.lock_waiters = self.lock_waiters, []
            ok = os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0
            for waiter in waiters:
                waiter(ok)

        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, reap)
        return pid

    @staticmethod
    def spawn(argv, done=None):
        try:
            flags = GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL | GLib.SpawnFlags.STDERR_TO_DEV_NULL
            if done:
                flags |= GLib.SpawnFlags.DO_NOT_REAP_CHILD
            pid, *_ = GLib.spawn_async(argv, flags=flags)
        except GLib.Error as e:
            log("%s: %s" % (argv[0], e.message))
            if done:
                done(False)
            return
        if done:
            def reap(child, status):
                GLib.spawn_close_pid(child)
                done(os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0)
            GLib.child_watch_add(GLib.PRIORITY_DEFAULT, pid, reap)

    # ------------------------------------------------------------ sleep --
    def try_sleep(self):
        """The sleep time came: not while a logind inhibitor blocks idle or
        sleep or a player plays; hibernate where it works, else suspend."""
        if self.system is None:
            return self.blocked("no system bus")
        why = self.sleep_blocker()
        if why:
            return self.blocked(why)
        can = {}
        for name in ("CanHibernate", "CanSuspend"):
            try:
                can[name] = self.system.call_sync(LOGIND[0], LOGIND[1], LOGIND[2], name, None,
                                                  GLib.VariantType.new("(s)"), Gio.DBusCallFlags.NONE, 3000,
                                                  None).unpack()[0]
            except GLib.Error:
                can[name] = None
        cmd = idlepolicy.sleep_command(can["CanHibernate"], can["CanSuspend"])
        if cmd is not None:
            cmd = [SYSTEMCTL] + cmd[1:]
        if cmd is None:
            return self.blocked("logind can neither hibernate nor suspend")
        log("idle %s: %s" % ("on battery" if self.machine.on_battery else "plugged in", " ".join(cmd[1:])))
        self.spawn(cmd, lambda ok: ok or self.blocked("%s failed" % " ".join(cmd)))

    def blocked(self, why):
        log("stays awake: %s" % why)
        self.feed(self.machine.sleep_blocked(self.clock()))

    def sleep_blocker(self):
        try:
            rows = self.system.call_sync(LOGIND[0], LOGIND[1], LOGIND[2], "ListInhibitors", None,
                                         GLib.VariantType.new("(a(ssssuu))"), Gio.DBusCallFlags.NONE, 3000,
                                         None).unpack()[0]
        except GLib.Error:
            rows = []
        if idlepolicy.blocking(rows):
            return "a program asked to stay awake"
        for name in self.playing():
            return "%s is playing" % name[len("org.mpris.MediaPlayer2."):]
        return None

    def playing(self, wait=1000):
        """The bus names of the players that play now, each asked for WAIT ms at most."""
        try:
            names = self.session.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                           "ListNames", None, GLib.VariantType.new("(as)"),
                                           Gio.DBusCallFlags.NONE, 2 * wait, None).unpack()[0]
        except GLib.Error:
            names = []
        for name in names:
            if not name.startswith("org.mpris.MediaPlayer2."):
                continue
            try:
                status = self.session.call_sync(
                    name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "Get",
                    GLib.Variant("(ss)", ("org.mpris.MediaPlayer2.Player", "PlaybackStatus")),
                    GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NONE, wait, None).unpack()[0]
            except GLib.Error:
                continue
            if status == "Playing":
                yield name

    # ------------------------------------------------------- memory is short --
    def short_of_memory(self):
        """Who is to be ended first, should it come to that (kiteshell/memorder.py)."""
        busy = []
        for name in {hold.sender for hold in self.registry.holds.values()} | set(self.playing(300)):
            try:
                busy.append(self.session.call_sync(
                    "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                    GLib.Variant("(s)", (name,)), GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 300,
                    None).unpack()[0])
            except GLib.Error:
                pass
        try:
            views = wf.call("window-rules/list-views", timeout=1.0)
            outputs = wf.call("window-rules/list-outputs", timeout=1.0)
        except wf.Error as e:
            log("memory is short, and the compositor does not answer: %s" % e)
            return
        raised = [n for n in memorder.apply(views, outputs, busy).values() if n]
        log("memory is short: %d apps out of sight would go first" % len(raised))

    # ---------------------------------------------------------- holders --
    def add_hold(self, kind, app_id, reason, sender, due=0.0, window=0):
        hold = self.registry.add(kind, app_id, reason, sender, due, window)
        self.watch_sender(sender)
        self.mirror(hold)
        self.holds_changed()
        log("%s: %s (%s), cookie %d" % (kind, hold.app_id, hold.reason or "no reason given", hold.cookie))
        return hold

    def drop_holds(self, holds, notify=True):
        for hold in holds:
            fd = self.logind_fds.pop(hold.cookie, None)
            if fd is not None and fd >= 0:
                os.close(fd)
            job = self.wake_jobs.pop(hold.cookie, None)
            if job is not None:
                self.scheduler.cancel(job)
        senders = self.registry.senders() | {s for s, _c, _r in self.requests.values()} | \
            {s for s, _r in self.monitors.values()}
        for sender in list(self.sender_watch):
            if sender not in senders:
                Gio.bus_unwatch_name(self.sender_watch.pop(sender))
        if holds and notify:
            self.holds_changed()

    def watch_sender(self, sender):
        if sender and sender not in self.sender_watch:
            self.sender_watch[sender] = Gio.bus_watch_name_on_connection(
                self.session, sender, Gio.BusNameWatcherFlags.NONE, None, self.on_sender_gone)

    def on_sender_gone(self, _bus, sender):
        holds = self.registry.vanished(sender)
        for path in [p for p, (s, _c, _r) in self.requests.items() if s == sender]:
            self.close_request(path)
        for path in [p for p, (s, _r) in self.monitors.items() if s == sender]:
            self.close_monitor(path)
        if holds:
            log("%s left the bus: %d hold(s) dropped" % (sender, len(holds)))
        self.drop_holds(holds)

    def mirror(self, hold):
        """The logind inhibitor that shows the hold to systemd-inhibit --list."""
        spec = keepalive.logind_inhibit(hold.kind, hold.app_id, hold.reason, self.block_weak)
        if spec is None or self.system is None:
            return
        cookie = hold.cookie
        self.logind_fds[cookie] = -1

        def taken(bus, result):
            try:
                value, fds = bus.call_with_unix_fd_list_finish(result)
                fd = fds.get(value.unpack()[0])
            except GLib.Error as e:
                if spec[3] == "block-weak":
                    self.block_weak = False         # an older logind: such holds stay KiteOS's own
                log("logind inhibitor for %s: %s" % (hold.app_id, e.message))
                return
            if self.logind_fds.get(cookie) == -1:
                self.logind_fds[cookie] = fd
            else:                                   # released meanwhile
                os.close(fd)

        self.system.call_with_unix_fd_list(LOGIND[0], LOGIND[1], LOGIND[2], "Inhibit", GLib.Variant("(ssss)", spec),
                                           GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, -1, None, None, taken)

    def feed_holds(self):
        """On a phone an app keeps the screen on while it can be seen."""
        screen = self.registry.screen_on() if self.life is None else any(
            h.kind == "screen" and self.life.keeps_screen_on(h) for h in self.registry.holds.values())
        self.feed(self.machine.set_holds(screen, self.registry.stay_awake(), self.clock()))

    def holds_changed(self):
        self.feed_holds()
        self.changed("Holders")
        self.save_holds()
        if self.life is not None:
            self.life.holds_changed()

    # ------------------------------------------- carried over a restart --
    @staticmethod
    def state_dir():
        return os.path.join(runtime_dir(), "kite")

    @staticmethod
    def boot_id():
        try:
            with open("/proc/sys/kernel/random/boot_id") as f:
                return f.read().strip()
        except OSError:
            return ""

    def write_json(self, name, data):
        """Atomically into $XDG_RUNTIME_DIR/kite (tmpfs: no disk write); None removes."""
        import json
        path = os.path.join(self.state_dir(), name)
        try:
            if data is None:
                if os.path.exists(path):
                    os.unlink(path)
                return
            os.makedirs(self.state_dir(), exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, path)
        except OSError as e:
            log("%s: %s" % (name, e))

    def save_holds(self):
        requests = {path: cookies for path, (_s, cookies, _r) in self.requests.items()}
        self.write_json("powerd-holds.json", {"boot_id": self.boot_id(), "saved_at": time.monotonic(),
                                              "holds": self.registry.saved(), "requests": requests}
                        if self.registry.holds or requests else None)

    def has_owner(self, name):
        try:
            return self.session.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                          "NameHasOwner", GLib.Variant("(s)", (name,)), GLib.VariantType.new("(b)"),
                                          Gio.DBusCallFlags.NONE, 2000, None).unpack()[0]
        except GLib.Error:
            return False

    def restore_holds(self):
        """The holds of the daemon before this one, when it ended (a crash) at
        most HOLDS_MAX_AGE seconds ago in this boot, for the callers still on
        the bus (a unique name is never given to another connection, so one
        that is still there is the app that asked). Portal holds are not
        restored. Anything odd in the file: it is removed and no hold comes
        back; the daemon never fails over a bad file."""
        import json
        path = os.path.join(self.state_dir(), "powerd-holds.json")
        if not os.path.exists(path):
            return
        restored = []
        try:
            with open(path) as f:
                data = json.load(f)
            items = keepalive.parse_saved(data, self.boot_id(), time.monotonic(), HOLDS_MAX_AGE)
            alive = {}
            for item in items:
                sender = item["sender"]
                if sender not in alive:
                    alive[sender] = self.has_owner(sender)
                if not alive[sender]:
                    continue
                hold = self.registry.restore(item["cookie"], item["kind"], item["app_id"], item["reason"],
                                             sender, float(item["due"]), int(item["window"]))
                if hold is None:
                    continue
                restored.append(hold)
                if hold.kind == "wake":
                    self.wake_at(hold.app_id, max(1, int(hold.due)), 0, hold.reason, sender, restore=hold)
                else:
                    self.mirror(hold)
                self.watch_sender(sender)
        except Exception as e:
            log("holds from before not carried over (%s); starting with none" % e)
            try:
                os.unlink(path)
            except OSError:
                pass
            for hold in restored:
                self.registry.release(hold.cookie)
            self.drop_holds(restored, notify=False)
            restored = []
        if restored:
            log("%d hold(s) carried over from before" % len(restored))
        self.holds_changed()                    # once, after all of them (and the file written whole)

    MAX_WAKE_AHEAD = 366 * 86400        # a year: anything later is a mistake (milliseconds sent as seconds)
    MAX_WINDOW = 7 * 86400

    def wake_at(self, app_id, when, window, reason, sender, restore=None):
        when, window = int(when), int(window)
        if not 0 < when <= time.time() + self.MAX_WAKE_AHEAD:
            raise ValueError("unix_time must be in seconds, at most a year ahead")
        if window > self.MAX_WINDOW:
            raise ValueError("window_s must be at most a week")
        grid = checkin.grid_for(idlepolicy.read_power_state())
        due = checkin.snap(float(when), window, grid)
        hold = restore if restore is not None else self.registry.add("wake", app_id, reason, sender, due, window)
        cookie = hold.cookie
        try:
            self.wake_jobs[cookie] = self.scheduler.at(float(when), window, lambda: self.fire_wake(cookie),
                                                       name="wake %d" % cookie)
        except Exception:
            self.registry.release(cookie)       # no job, no hold
            raise
        self.watch_sender(sender)
        if restore is not None:                 # restore_holds calls holds_changed once, at the end
            return hold
        self.holds_changed()
        log("wake: %s (%s) at %s, cookie %d" % (hold.app_id, hold.reason or "no reason given",
                                                time.strftime("%Y-%m-%d %H:%M", time.localtime(due)), cookie))
        return hold

    def fire_wake(self, cookie):
        self.wake_jobs.pop(cookie, None)
        hold = self.registry.release(cookie)
        if hold is None:
            return False
        try:
            self.session.emit_signal(hold.sender, PATH, NAME, "Wake", GLib.Variant("(u)", (cookie,)))
        except GLib.Error as e:
            log("Wake %d: %s" % (cookie, e.message))
        self.drop_holds([hold])
        return False

    # --------------------------------------------------------- D-Bus in --
    def on_call(self, bus, sender, path, iface, method, params, invocation):
        try:
            reply = self.answer(sender, path, iface, method, params.unpack())
        except keepalive.Full as e:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.LimitsExceeded", str(e))
            return
        except (ValueError, KeyError, OverflowError) as e:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", str(e))
            return
        except Exception as e:                       # never leave a caller waiting
            log("%s.%s: %s" % (iface, method, e))
            invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(e))
            return
        invocation.return_value(reply)

    def answer(self, sender, path, iface, method, args):
        if iface == NAME:
            if method == "KeepScreenOn":
                return GLib.Variant("(u)", (self.add_hold("screen", args[0], args[1], sender).cookie,))
            if method == "StayAwake":
                return GLib.Variant("(u)", (self.add_hold("awake", args[0], args[1], sender).cookie,))
            if method == "WakeAt":
                return GLib.Variant("(u)", (self.wake_at(args[0], args[1], args[2], args[3], sender).cookie,))
            if method == "Release":
                self.release(args[0], sender)
                return None
            if method == "ListHolders":
                return GLib.Variant("(a(ussst))", (self.registry.rows(),))
            if method == "Reload":
                self.reload()
                return None
        elif iface == SCREENSAVER:
            if method == "Inhibit":
                return GLib.Variant("(u)", (self.add_hold("screen", args[0], args[1], sender).cookie,))
            if method == "UnInhibit":
                self.release(args[0], sender)
                return None
            if method == "GetActive":
                return GLib.Variant("(b)", (bool(self.machine.locked),))
            if method == "GetActiveTime":
                return GLib.Variant("(u)", (0,))
            if method == "SimulateUserActivity":
                return None                         # the compositor alone knows of activity
            if method == "Lock":
                self.lock("an app asked")
                return None
        elif iface == "org.freedesktop.impl.portal.Inhibit":
            if method == "Inhibit":
                self.portal_inhibit(sender, *args)
                return None
            if method == "CreateMonitor":
                self.create_monitor(sender, args[1])
                return GLib.Variant("(u)", (0,))
            if method == "QueryEndResponse":
                return None
        elif iface == "org.freedesktop.impl.portal.Request" and method == "Close":
            self.close_request(path)
            return None
        elif iface == "org.freedesktop.impl.portal.Session" and method == "Close":
            self.close_monitor(path)
            return None
        raise KeyError("unknown method %s.%s" % (iface, method))

    def release(self, cookie, sender):
        hold = self.registry.release(cookie, sender)
        if hold is not None:
            log("released: %s, cookie %d" % (hold.app_id, cookie))
            self.drop_holds([hold])

    def on_get(self, _bus, _sender, path, iface, prop):
        if iface == "org.freedesktop.impl.portal.Session" and prop == "version":
            return GLib.Variant("u", 1)
        return self.property(prop)

    def property(self, prop):
        if prop == "State":
            return GLib.Variant("s", self.machine.state())
        if prop == "Holders":
            return GLib.Variant("a(ussst)", self.registry.rows())
        if prop == "OnBattery":
            return GLib.Variant("b", bool(self.machine.on_battery))
        if prop == "Plan":
            plan = self.machine.plan
            values = {"lock": plan.lock, "dim": plan.dim, "sleep_battery": plan.sleep_battery,
                      "sleep_plugged": plan.sleep_plugged, "screen_off": plan.screen_off(self.machine.on_battery),
                      "live": int(plan.live), "lock_before_sleep": int(not plan.live)}
            return GLib.Variant("a{si}", values)
        return None

    def changed(self, *props):
        if self.session is None or self.machine is None:
            return
        values = {p: self.property(p) for p in props}
        try:
            self.session.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                     GLib.Variant("(sa{sv}as)", (NAME, values, [])))
        except GLib.Error:
            pass

    # -------------------------------------------------------- the portal --
    def portal_inhibit(self, sender, handle, app_id, _window, flags, options, restore=None):
        reason = options.get("reason", "") if isinstance(options, dict) else ""
        app = app_id or "An app"
        if restore is None:
            holds = self.registry.add_all(keepalive.portal_kinds(flags), app, reason, sender)   # all or none
            for hold in holds:
                self.mirror(hold)
        else:
            holds = restore
        try:
            reg = self.session.register_object(handle, IFACE["org.freedesktop.impl.portal.Request"],
                                               self.on_call, None, None)
        except GLib.Error as e:
            log("portal request %s: %s" % (handle, e.message))
            reg = 0
        self.requests[handle] = (sender, [h.cookie for h in holds], reg)
        self.watch_sender(sender)
        if holds and restore is None:
            log("portal: %s (%s), cookies %s" % (app, reason or "no reason given",
                                                 ", ".join(str(h.cookie) for h in holds)))
            self.holds_changed()

    def close_request(self, path):
        entry = self.requests.pop(path, None)
        if entry is None:
            return
        sender, cookies, reg = entry
        if reg:
            self.session.unregister_object(reg)
        holds = [h for h in (self.registry.release(c) for c in cookies) if h is not None]
        self.drop_holds(holds)

    def create_monitor(self, sender, session_handle):
        try:
            reg = self.session.register_object(session_handle, IFACE["org.freedesktop.impl.portal.Session"],
                                               self.on_call, self.on_get, None)
        except GLib.Error as e:
            log("portal monitor %s: %s" % (session_handle, e.message))
            return
        self.monitors[session_handle] = (sender, reg)
        self.watch_sender(sender)
        GLib.idle_add(lambda: self.tell_monitor(session_handle) and False)

    def tell_monitor(self, path):
        entry = self.monitors.get(path)
        if entry is None:
            return
        state = {"screensaver-active": GLib.Variant("b", bool(self.machine.locked)),
                 "session-state": GLib.Variant("u", 1)}
        try:
            self.session.emit_signal(entry[0], PORTAL_PATH, "org.freedesktop.impl.portal.Inhibit", "StateChanged",
                                     GLib.Variant("(oa{sv})", (path, state)))
        except GLib.Error:
            pass

    def close_monitor(self, path):
        entry = self.monitors.pop(path, None)
        if entry is not None:
            try:
                self.session.emit_signal(entry[0], path, "org.freedesktop.impl.portal.Session", "Closed", None)
            except GLib.Error:
                pass
            self.session.unregister_object(entry[1])

    def lock_changed(self):
        locked = bool(self.machine.locked)
        if self.life is not None:
            self.life.set_shown()               # the lock screen covers the apps
        try:
            self.session.emit_signal(None, "/org/freedesktop/ScreenSaver", SCREENSAVER, "ActiveChanged",
                                     GLib.Variant("(b)", (locked,)))
        except GLib.Error:
            pass
        for path in list(self.monitors):
            self.tell_monitor(path)

    # -------------------------------------------------------------- run --
    def quit(self, status):
        self.exit_status = status
        if self.loop is not None:
            self.loop.quit()

    def stop(self):
        if self.life is not None:
            self.life.stop()
        if self.exit_status in (GONE, WAIT):
            # A clean end (signed out, stopped): nothing to carry over. Kept
            # for a restart after status 1 (HOLDS_MAX_AGE bounds it), and when
            # a newer daemon took over (the file is its own by now).
            self.write_json("powerd-holds.json", None)
        if self.dimmer.dimmed() and self.exit_status != ALREADY:
            self.dimmer.undim()
        for fd in list(self.logind_fds.values()):
            if fd is not None and fd >= 0:
                os.close(fd)
        self.logind_fds.clear()
        self.release_delay()
        if self.pressure is not None:
            self.pressure.close()
        if self.client is not None:
            self.client.close()

    def run(self):
        status = self.start()
        if status is not None:
            return status
        self.loop = GLib.MainLoop()
        for sig in (15, 2, 1):                       # SIGTERM, SIGINT, SIGHUP: a clean end
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: (self.quit(0), False)[1])
        self.loop.run()
        self.stop()
        return self.exit_status

