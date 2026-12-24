"""What happens when nobody is there, as one state machine: the idle timeline
of kite-powerd (kiteshell/powerd.py). Pure logic: no GLib, no D-Bus, no
clock of its own, so tests feed it events and look at what it asks for.

The timeline, from the moment the compositor says the seat is idle:

    active -> dimmed (on battery only) -> locked -> screen off -> asleep

Each stage has its own time from the start of idleness (the Plan, from
~/.config/kite/idle.conf through kiteshell/idlepolicy.py): DIM_ON_BATTERY
(120 s: the screen goes to 30 %), LOCK_AFTER (600 s, 300 s in Battery saver
and Balanced), the screen-off time (the compositor's own [idle]
dpms_timeout does that; the machine only knows when, for its State) and
SLEEP_ON_BATTERY / SLEEP_PLUGGED_IN (1800 s / never: hibernate where it
works, else suspend). The order is whatever the times make it: a screen
that goes off before the lock is fine.

Events (each method returns the actions it leads to, a list of tuples):

    idle(now, idle_for)         the compositor: nobody has touched anything
                                for IDLE_FOR seconds
    active(now)                 the compositor: someone is back
    set_plan(plan, now)         idle.conf or the power mode changed
    set_battery(on, now)        the charger was plugged in or out
    set_holds(screen, awake, now)
                                an app keeps the screen on (KeepScreenOn,
                                org.freedesktop.ScreenSaver) or the
                                computer awake (StayAwake)
    set_locked(locked, now)     the lock screen came or went
    set_lid(closed, now)        the lid moved
    prepare_sleep(going, now)   logind: the computer is about to sleep /
                                has woken
    sleep_blocked(now)          the sleep asked for did not happen (a
                                program holds a logind inhibitor, a player
                                plays): try again RETRY s later if still idle
    tick(now)                   the timer asked for came due

Actions:

    ("dim",) ("undim",)         lower the screen to 30 % / put it back
    ("lock",)                   start the lock screen (kite-lock)
    ("sleep",)                  sleep now, unless a logind inhibitor or a
                                playing player says no (the glue checks)
    ("lock-before-sleep",)      PrepareForSleep(true): lock, then let the
                                sleep go on (the glue holds logind's delay)
    ("resumed",)                PrepareForSleep(false): take the delay again
    ("dpms", seconds)           give the compositor this screen-off time
                                (-1 never); only when idle.conf keeps one
                                per power source and it changed
    ("watch", seconds|None)     ask the compositor to say "idle" after this
                                many seconds (the first stage), or nothing
    ("inhibit", bool)           hold the compositor's idle inhibitor (an app
                                keeps the screen on): no dim, lock or screen
                                off, and the compositor's own timer stops
    ("timer", seconds|None)     call tick() again in this many seconds
    ("state", name)             the published State changed

Times are seconds on a clock that stops while the computer sleeps
(CLOCK_MONOTONIC, Python's time.monotonic), so the time asleep never counts
as idle. Fixes against the old swayidle set-up (kite-idle, whose timeouts
were fixed at sign-in and each fired once): a charger pulled out while the
computer has long been idle now sleeps it (after GRACE), new times from
Settings and a power-mode change count at once, a sleep a playing player
held off is tried again once it has stopped (RETRY), and a computer woken
without anyone touching it (a network or USB wake) goes back to sleep after
its sleep time instead of staying up until someone does.
"""

GRACE = 60          # a stage that a change made overdue waits this long (someone may be there)
RETRY = 600         # a sleep held off is tried again this much later, while still idle
STATES = ("active", "dimmed", "locked", "screen-off", "asleep")


class Plan:
    """The times in force (seconds, 0 never) and whether this is the live
    session. SCREEN_* are the per-source screen-off times (None: the
    compositor's one time, SCREEN_DEFAULT, applies to both; -1 or 0 never)."""

    __slots__ = ("lock", "dim", "sleep_battery", "sleep_plugged", "screen_battery", "screen_plugged",
                 "screen_default", "live")

    def __init__(self, lock=600, dim=120, sleep_battery=1800, sleep_plugged=0, screen_battery=None,
                 screen_plugged=None, screen_default=None, live=False):
        self.lock = max(0, int(lock or 0))
        self.dim = max(0, int(dim or 0))
        self.sleep_battery = max(0, int(sleep_battery or 0))
        self.sleep_plugged = max(0, int(sleep_plugged or 0))
        self.screen_battery = None if screen_battery is None else int(screen_battery)
        self.screen_plugged = None if screen_plugged is None else int(screen_plugged)
        self.screen_default = None if screen_default is None else int(screen_default)
        self.live = bool(live)
        if self.live:                       # nobody knows the password; an install must not stop
            self.lock = self.sleep_battery = self.sleep_plugged = 0

    def __eq__(self, other):
        return isinstance(other, Plan) and all(getattr(self, k) == getattr(other, k) for k in self.__slots__)

    def __ne__(self, other):
        return not self == other

    def __repr__(self):
        return "Plan(%s)" % ", ".join("%s=%r" % (k, getattr(self, k)) for k in self.__slots__)

    def as_dict(self):
        return {k: getattr(self, k) for k in self.__slots__}

    def sleep_after(self, on_battery):
        return self.sleep_battery if on_battery else self.sleep_plugged

    def per_source(self):
        return not (self.screen_battery is None and self.screen_plugged is None)

    def dpms(self, on_battery):
        """The compositor's dpms_timeout for the power source in force (-1
        never), or None when idle.conf keeps no time per source (its one time
        stays) or in the live session (kite-shell-config keeps it on)."""
        if self.live or not self.per_source():
            return None
        value = self.screen_battery if on_battery else self.screen_plugged
        if value is None:
            return None
        return value if value > 0 else -1

    def screen_off(self, on_battery):
        """Seconds of idleness before the screen goes off (0 never or unknown)."""
        value = self.dpms(on_battery)
        if value is None:
            value = self.screen_default if not self.live else -1
        return value if value and value > 0 else 0

    def threshold(self):
        """When the compositor must first say "idle": the earliest stage that
        can happen (any power source), or None when none can."""
        times = [t for t in (self.dim, self.lock, self.sleep_battery, self.sleep_plugged,
                             self.screen_off(True), self.screen_off(False)) if t and t > 0]
        return min(times) if times else None


def make_plan(conf, power_state="", live=False, screen_default=None):
    """A Plan from idlepolicy.settings() (CONF), /run/kite/power and the live
    flag; SCREEN_DEFAULT is the compositor's own dpms_timeout."""
    from . import idlepolicy
    return Plan(lock=idlepolicy.lock_after(conf, power_state), dim=conf.get("DIM_ON_BATTERY") or 0,
                sleep_battery=conf.get("SLEEP_ON_BATTERY") or 0, sleep_plugged=conf.get("SLEEP_PLUGGED_IN") or 0,
                screen_battery=conf.get("SCREEN_OFF_ON_BATTERY"), screen_plugged=conf.get("SCREEN_OFF_PLUGGED_IN"),
                screen_default=screen_default, live=live)


class Machine:
    def __init__(self, plan=None, on_battery=False, dpms_now=None):
        self.plan = plan or Plan()
        self.on_battery = bool(on_battery)
        self.idle_since = None          # monotonic seconds when idleness began; None while active
        self.dimmed = False             # the screen is dimmed now
        self.dim_done = False           # this idle stretch has had its dim (an undim keeps it)
        self.lock_asked = False
        self.sleep_asked = False
        self.screen_reached = False
        self.retry_at = None
        self.floor = None               # no stage before this (GRACE after a change)
        self.locked = False
        self.asleep = False
        self.lid_closed = False
        self.hold_screen = False
        self.hold_awake = False
        self.dpms_applied = dpms_now    # what the compositor has now (None: unknown)
        self.watching = None
        self.inhibiting = False
        self.published = None

    # ------------------------------------------------------------ queries --
    def state(self):
        if self.asleep:
            return "asleep"
        if self.screen_reached:
            return "screen-off"
        if self.locked:
            return "locked"
        if self.dimmed:
            return "dimmed"
        return "active"

    def deadlines(self):
        """{stage: monotonic time} of the stages still to come in this idle
        stretch (empty while active or asleep)."""
        if self.idle_since is None or self.asleep:
            return {}
        p, start, out = self.plan, self.idle_since, {}
        if p.dim and self.on_battery and not self.dim_done and not self.hold_screen:
            out["dim"] = start + p.dim
        if p.lock and not self.locked and not self.lock_asked and not self.hold_screen:
            out["lock"] = start + p.lock
        screen = p.screen_off(self.on_battery)
        if screen and not self.screen_reached and not self.hold_screen:
            out["screen"] = start + screen
        wanted = p.sleep_after(self.on_battery)
        if wanted and not self.sleep_asked and not self.hold_screen and not self.hold_awake:
            out["sleep"] = self.retry_at if self.retry_at is not None else start + wanted
        if self.floor is not None:
            out = {k: max(v, self.floor) for k, v in out.items()}
        return out

    # ------------------------------------------------------------- events --
    def start(self, now):
        """The first actions: the compositor's threshold, the screen-off time."""
        return self._step(now)

    def idle(self, now, idle_for):
        if self.idle_since is None and not self.asleep:
            self.idle_since = now - max(0, idle_for or 0)
        return self._step(now)

    def active(self, now):
        out = []
        self.idle_since = None
        self.dim_done = self.lock_asked = self.sleep_asked = self.screen_reached = False
        self.retry_at = self.floor = None
        if self.dimmed:
            self.dimmed = False
            out.append(("undim",))
        return out + self._step(now)

    def set_plan(self, plan, now):
        if plan == self.plan:
            return self._step(now)
        self.plan = plan
        if self.dimmed and not plan.dim:
            self.dimmed = False
            return [("undim",)] + self._changed(now)
        return self._changed(now)

    def set_battery(self, on_battery, now, first=False):
        """FIRST: UPower's first answer, which only corrects the guess made from
        /sys at start (no charger moved: no grace)."""
        on_battery = bool(on_battery)
        if on_battery == self.on_battery:
            return self._step(now)
        self.on_battery = on_battery
        out = []
        if not on_battery and self.dimmed:          # the dim is for battery only (and someone is there)
            self.dimmed = False
            out.append(("undim",))
        return out + (self._step(now) if first else self._changed(now))

    def set_holds(self, screen, awake, now):
        screen, awake = bool(screen), bool(awake)
        if (screen, awake) == (self.hold_screen, self.hold_awake):
            return self._step(now)
        self.hold_screen, self.hold_awake = screen, awake
        out = []
        if screen and self.dimmed:
            self.dimmed = False
            out.append(("undim",))
        return out + self._changed(now)

    def set_locked(self, locked, now):
        locked = bool(locked)
        if locked == self.locked:
            return self._step(now)
        self.locked = locked
        if not locked:
            self.lock_asked = False
        return self._step(now)

    def set_lid(self, closed, now):
        closed = bool(closed)
        was, self.lid_closed = self.lid_closed, closed
        if was and not closed and self.dimmed:      # the lid opened: someone is there
            self.dimmed = False
            return [("undim",)] + self._step(now)
        return self._step(now)

    def prepare_sleep(self, going, now):
        if going:
            self.asleep = True
            out = [] if self.plan.live else [("lock-before-sleep",)]
            return out + self._step(now)
        self.asleep = False
        if self.idle_since is not None:
            # Woken, nobody has touched anything yet: a fresh idle stretch
            # (the compositor would only tell us of input, not of the wake).
            self.idle_since = now
            self.dim_done = self.dimmed
            self.lock_asked = self.sleep_asked = self.screen_reached = False
            self.retry_at = self.floor = None
        return [("resumed",)] + self._step(now)

    def sleep_blocked(self, now):
        if self.idle_since is not None and not self.asleep:
            self.sleep_asked = False
            self.retry_at = now + RETRY
        return self._step(now)

    def tick(self, now):
        return self._step(now)

    # ----------------------------------------------------------- the core --
    def _changed(self, now):
        """A change while idle: what it made overdue waits GRACE seconds."""
        if self.idle_since is not None and not self.asleep:
            self.floor = now + GRACE
        return self._step(now)

    def _step(self, now):
        out = []
        threshold = self.plan.threshold()
        if threshold != self.watching:
            self.watching = threshold
            out.append(("watch", threshold))
        if self.hold_screen != self.inhibiting:
            self.inhibiting = self.hold_screen
            out.append(("inhibit", self.inhibiting))
        dpms = self.plan.dpms(self.on_battery)
        if dpms is not None and dpms != self.dpms_applied:
            self.dpms_applied = dpms
            out.append(("dpms", dpms))
        due = self.deadlines()
        for stage in ("dim", "lock", "screen", "sleep"):
            if stage not in due or due[stage] > now:
                continue
            if stage == "dim":
                self.dim_done = self.dimmed = True
                out.append(("dim",))
            elif stage == "lock":
                self.lock_asked = True
                out.append(("lock",))
            elif stage == "screen":
                self.screen_reached = True
            else:
                self.sleep_asked = True
                self.retry_at = None
                out.append(("sleep",))
        later = [t for t in self.deadlines().values() if t > now]
        out.append(("timer", (min(later) - now) if later else None))
        state = self.state()
        if state != self.published:
            self.published = state
            out.append(("state", state))
        return out
