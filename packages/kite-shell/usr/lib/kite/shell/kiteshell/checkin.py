"""Shared check-ins: one schedule for background jobs, so that their wake-ups
line up instead of each waking the processor on its own (as Sailfish's
iphb does).

A job says the earliest time it may run and how much later it may still
run (its window). Its time is moved to the next point of a wall-clock grid
that every process shares, multiples of GRID seconds since the epoch (15
minutes; an hour in Battery saver, from /run/kite/power), as long as that
point is inside the window; otherwise it runs at the end of its window, never
later. Jobs in the shell, kite-powerd's WakeAt and any other process that
uses this module therefore come due at the same moments.

    from kiteshell import checkin
    job = checkin.after(120, 900, callback)        # in 2 to 17 minutes
    job = checkin.at(unix_time, 600, callback)
    job = checkin.every(3600, 900, callback)       # again after each run, while callback returns True
    checkin.cancel(job)

Wall-clock time, not GLib's monotonic clock: that one stops while the
computer sleeps, so a GLib timer of an hour set before a night asleep would
come due an hour after waking. Here the jobs are checked again when the
computer wakes (logind's PrepareForSleep), when Battery saver comes or goes,
and whenever the one timer fires. A clock that is set takes the jobs of after()
and every() with it (_clock_set); those of at() mean the clock's own time: put
back, the timer fires early, finds them not yet due and is set again.

`snap(earliest, window, grid)` is the rule alone, for anything that wants it.

Costs: one GLib timer per process (the next job's), timeout_add_seconds so
GLib can put it together with the process's other whole-second timers; one
D-Bus match on logind and one file monitor on /run/kite/power, made with the
first job. Nothing at all in a process that schedules no job.
"""
import math
import os
import time

GRID = 900                      # 15 minutes
GRID_SAVING = 3600              # Battery saver
POWER_STATE = os.environ.get("KITE_POWER_STATE", "/run/kite/power")
SLACK = 1                       # a job this close to its time runs now (whole-second timers)
LONGEST = 86400                 # the timer is set at most a day ahead, and set again then


def log(text):
    print("kiteshell.checkin: %s" % text, flush=True)


def grid_for(power_state):
    return GRID_SAVING if power_state == "saving" else GRID


def snap(earliest, window=0, grid=GRID):
    """The time a job given EARLIEST (unix time) and WINDOW (seconds it may
    wait) runs: the first grid point at or after EARLIEST, unless that is
    past EARLIEST + WINDOW, when it is EARLIEST + WINDOW."""
    window = max(0, window or 0)
    latest = earliest + window
    if grid <= 0:
        return earliest
    point = math.ceil(earliest / grid) * grid
    return point if point <= latest else latest


def read_power_state(path=None):
    try:
        with open(path or POWER_STATE) as f:
            return f.read().strip()
    except OSError:
        return ""


class Job:
    __slots__ = ("earliest", "window", "callback", "interval", "name", "due", "relative")

    def __init__(self, earliest, window, callback, interval=None, name=None, relative=False):
        self.relative = relative            # "in an hour", not "at three o'clock"
        self.earliest, self.window, self.callback = earliest, window, callback
        self.interval, self.name, self.due = interval, name or getattr(callback, "__name__", "job"), None

    def __repr__(self):
        return "Job(%s, due %s)" % (self.name, self.due)


class Scheduler:
    """The jobs of one process. CLOCK (unix time), ADD_TIMER(seconds, fn) ->
    id, REMOVE_TIMER(id) and POWER_STATE() are GLib's and the real ones
    unless a test gives its own; watch() adds the wake and Battery saver
    events (left out in tests)."""

    def __init__(self, clock=time.time, add_timer=None, remove_timer=None, power_state=read_power_state, steady=None):
        """STEADY: a clock nobody can set, which goes on while the computer sleeps (CLOCK_BOOTTIME; none in a test
        with a clock of its own). By it is seen that the time was set: "in an hour" then stays an hour."""
        if steady is None and clock is time.time:
            def steady():
                return time.clock_gettime(time.CLOCK_BOOTTIME)
        self.steady = steady
        self.apart = clock() - steady() if steady else 0
        self.watched = add_timer is not None        # a test's own timers: no real events
        if add_timer is None:
            from gi.repository import GLib
            add_timer, remove_timer = GLib.timeout_add_seconds, GLib.source_remove
        self.clock, self.add_timer, self.remove_timer = clock, add_timer, remove_timer
        self.power_state = power_state
        self.jobs = []
        self.timer = 0
        self.timer_due = None

    # ---- jobs ----
    def at(self, earliest, window, callback, name=None):
        return self._add(Job(float(earliest), window, callback, name=name))

    def after(self, seconds, window, callback, name=None):
        self._clock_set()
        return self._add(Job(float(self.clock() + max(0, seconds)), window, callback, name=name, relative=True))

    def every(self, interval, window, callback, name=None, first=None):
        """CALLBACK again INTERVAL s after each run (window WINDOW), while it
        returns True; the first run after FIRST s (default INTERVAL)."""
        self._clock_set()
        start = self.clock() + (interval if first is None else max(0, first))
        return self._add(Job(start, window, callback, interval=interval, name=name, relative=True))

    def cancel(self, job):
        if job in self.jobs:
            self.jobs.remove(job)
            self._arm()

    def pending(self):
        return list(self.jobs)

    def _add(self, job):
        self.jobs.append(job)
        if not self.watched:
            self.watch()
        self._arm()
        return job

    # ---- time ----
    def grid(self):
        return grid_for(self.power_state())

    def _clock_set(self):
        """Has somebody set the clock (by hand, from the network after a flat battery)? The jobs that run "in an hour"
        go with it; without that a clock put back a month kept them away for a month."""
        if not self.steady:
            return
        apart = self.clock() - self.steady()
        by, self.apart = apart - self.apart, apart
        if abs(by) > 5:
            for job in self.jobs:
                if job.relative:
                    job.earliest += by

    def _arm(self):
        self._clock_set()
        grid = self.grid()
        for job in self.jobs:
            job.due = snap(job.earliest, job.window, grid)
        nearest = min((j.due for j in self.jobs), default=None)
        if nearest == self.timer_due and self.timer:
            return
        if self.timer:
            self.remove_timer(self.timer)
            self.timer = 0
        self.timer_due = nearest
        if nearest is not None:
            delay = nearest - self.clock()
            delay = LONGEST if not delay < LONGEST else delay          # also inf and nan
            self.timer = self.add_timer(max(1, int(math.ceil(delay))), self._fired)

    def _fired(self):
        self.timer = 0
        self.timer_due = None
        self.check()
        return False

    def check(self):
        """Run every job whose time has come, then set the timer for the next
        (called by the timer, on waking and when the power mode changes)."""
        self._clock_set()
        now = self.clock()
        grid = self.grid()
        due = []
        for job in list(self.jobs):
            job.due = snap(job.earliest, job.window, grid)
            if job.due <= now + SLACK:
                due.append(job)
        for job in sorted(due, key=lambda j: j.due):
            if job not in self.jobs:            # cancelled by an earlier one
                continue
            self.jobs.remove(job)
            try:
                again = job.callback()
            except Exception as e:              # one job's fault must not stop the others
                log("%s: %s" % (job.name, e))
                again = False
            if job.interval and again:
                job.earliest = self.clock() + job.interval
                self.jobs.append(job)
        if self.timer:
            self.remove_timer(self.timer)
            self.timer = 0
            self.timer_due = None
        self._arm()

    # ---- events ----
    def watch(self):
        """The wake from sleep (logind) and Battery saver (/run/kite/power)."""
        self.watched = True
        try:
            from gi.repository import Gio, GLib
        except ImportError:
            return
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self._bus = bus
            bus.signal_subscribe("org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                                 "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, self._on_sleep)
        except GLib.Error as e:
            log("no system bus (%s): the jobs are checked by their timer only" % e.message)
        folder = os.path.dirname(POWER_STATE)
        if os.path.isdir(folder):
            try:
                self._monitor = Gio.File.new_for_path(POWER_STATE).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES,
                                                                                None)
                self._monitor.connect("changed", lambda *_a: self._arm())
            except GLib.Error:
                self._monitor = None


    def _on_sleep(self, _bus, _sender, _path, _iface, _signal, params, *_data):
        if not params.unpack()[0]:              # woken
            self.check()


_default = None


def default():
    """The process's own scheduler (GLib's timers and events)."""
    global _default
    if _default is None:
        _default = Scheduler()
    return _default


def at(earliest, window, callback, name=None):
    return default().at(earliest, window, callback, name)


def after(seconds, window, callback, name=None):
    return default().after(seconds, window, callback, name)


def every(interval, window, callback, name=None, first=None):
    return default().every(interval, window, callback, name, first)


def cancel(job):
    if _default is not None and job is not None:
        _default.cancel(job)
