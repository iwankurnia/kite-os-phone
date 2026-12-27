"""The rules, with no clock, bus or file of their own, so tests can feed them
anything: may this app be paused, when is the next check-in, may the phone
sleep, which app ends first when memory runs out.

Times are seconds. The first two take unix time where they meet the wall
clock (check-ins), a clock that stands still while the phone sleeps
(CLOCK_MONOTONIC) otherwise."""
import math
import re

LEAVE = 10              # an app off the screen this long is paused
GRACE = 10              # one let run again for a call or a reply gets this long
SLEEP_AFTER = 5         # the screen has been off this long
SETTLE = 2              # after the last thing that kept the phone awake ended
ALARM_LEAD = 10         # the clock chip wakes the phone so long before an alarm: storage, sound and screen are there in time
AFTER_WAKE = {"power key": 5, "modem": 5, "network": 2, "check-in": 1, "alarm": ALARM_LEAD + 15, "charger": 3}
AFTER_WAKE_OTHER = 5    # nobody knows what for: perhaps a call
SOON = 20               # no sleep when something is due this soon (more than ALARM_LEAD, or it would sleep again before the alarm)
RING_STARTS = 20        # s: from an alarm's time until its ring holds the phone awake itself, on a slow processor
CLOCK_WAIT = 300        # s after a start without anybody who knows the time (the battery was empty, the clock chip has forgotten it)
RADIO_STARTS = 180      # s that a modem may take to start; then there is none

PAUSED, CHECKIN, ALWAYS = "paused", "checkin", "always"
POLICIES = (PAUSED, CHECKIN, ALWAYS)

BROWSERS = {"brave": "brave-browser", "chrome": "google-chrome", "chromium": "chromium", "msedge": "microsoft-edge"}
_WEB_APP = re.compile(r"^(brave|chrome|chromium|msedge)-[a-z0-9._]+(__[^-]*)?-.+$")


def browser_of(app):
    """The browser a web app belongs to, or None. Brave gives a web app's
    window and launcher the name brave-<32 letters>-<profile>, and one opened
    by its address brave-<host>__<path>-<profile>. KiteOS's own browser calls
    them kite-webapp-<name>."""
    app = (app or "").lower()
    if app.startswith(("kite-webapp-", "org.kiteos.browser.app-", "org.kiteos.browser.webapps")):
        return "org.kiteos.Browser"
    if app in BROWSERS.values() or app.startswith(("brave-browser", "google-chrome-", "microsoft-edge-")):
        return None
    m = _WEB_APP.match(app)
    return BROWSERS[m.group(1)] if m else None


def owner(app):
    """Whose background setting APP follows: a web app's is its browser's."""
    return browser_of(app) or app


def strongest(policies):
    """Apps in one process run or rest together: the most awake one decides."""
    known = [p for p in policies if p in POLICIES]
    return max(known, key=POLICIES.index) if known else PAUSED


# ------------------------------------------------------------ one app group --
class Facts:
    """What is known of a group (one systemd scope) when it is looked at."""
    __slots__ = ("shown", "left", "had_window", "policy", "reasons", "checking", "grace", "shared_host", "connected")

    def __init__(self, shown=False, left=None, had_window=True, policy=None, reasons=(), checking=False, grace=0.0,
                 shared_host=False, connected=False):
        self.shown, self.left, self.had_window = shown, left, had_window
        self.policy, self.reasons, self.checking, self.grace = policy, tuple(reasons), checking, grace
        self.shared_host, self.connected = shared_host, connected


def verdict(f, now):
    """("run", why), ("wait", until) or ("pause", None).

    A group that never had a window is a helper (a tray program, a service an
    app started) and is left alone unless someone chose for it; KiteOS's own
    app host with no window open ends by itself."""
    if f.shown:
        return "run", "open"
    if not f.had_window and f.policy is None:
        return "run", "helper"
    if f.policy == ALWAYS:
        return "run", "always"
    if f.checking:
        return "run", "check-in"
    if f.connected:
        return "run", "connected"           # (a web app in it stays connected; that keeps no phone awake)
    if f.shared_host:
        return "run", "helper"
    if f.reasons:
        return "run", f.reasons[0]
    until = max((f.left if f.left is not None else now) + LEAVE, f.grace)
    if now < until:
        return "wait", until
    return "pause", None


# ---------------------------------------------------------------- check-ins --
MODES = ("often", "normal", "rarely", "never")
GRID = 900
SAVER_GAP = 3600
GROWING = (900, 900, 1800, 3600)
RIDE = 300              # another wake this soon before a check-in serves it as well


def gap(mode, dark_checks=0, saver=False):
    """Seconds between check-ins, or None for none. DARK_CHECKS: how many there
    were since the screen went off. Battery saver only ever makes it longer."""
    if mode == "never":
        return None
    if mode == "rarely":
        return 7200
    value = 900 if mode == "often" else GROWING[min(max(0, dark_checks), len(GROWING) - 1)]
    return max(value, SAVER_GAP) if saver else value


def next_checkin(last, mode, dark_checks=0, saver=False, now=None):
    """Unix time of the next check-in: the first point of the quarter-hour grid
    that every waiting job shares (kiteshell.checkin) at least the gap after the
    LAST one, never in the past. None when there are none."""
    wait = gap(mode, dark_checks, saver)
    return None if wait is None else on_grid(last, wait, now)


def on_grid(last, wait, now=None):
    """The first of the shared quarter hours at least WAIT s after LAST (about), never in the past."""
    due = math.ceil((last + wait) / GRID) * GRID
    if due - last > wait + GRID * 0.75:         # the last one ran a little after its grid point
        due -= GRID
    if now is not None and due < now:
        due = now
    return due


def rides_along(now, last, due, mode, saver=False, person=False):
    """The phone is awake anyway: do the check-in that is due later now? Yes when
    it is nearly due, or when somebody has just switched the screen on (PERSON);
    never sooner after the LAST one than the shortest gap that was chosen."""
    if due is None:
        return False
    return (person or now >= due - RIDE) and now - last >= gap(mode, 0, saver) - RIDE


# -------------------------------------------------------------------- sleep --
def wake_at(events):
    """(unix time, kind) the clock chip is set to for EVENTS, [(unix time, kind)]; (None, "") for none."""
    return min(((when - ALARM_LEAD if kind == "alarm" else when, kind) for when, kind in events), default=(None, ""))


def radio_busy(states, daemon):
    """Is the modem on its way to where calls come in? STATES: ModemManager's (MMModemState) of each modem;
    DAEMON: does a program run that is to give it one. Not while it only looks for a network: that may take for
    ever, and the modem wakes the phone when it has found one."""
    return any(s in (0, 1, 3, 4, 5) for s in states) or daemon and not states


class Sleep:
    """When the phone may sleep. Methods return the seconds until it wants to
    look again, 0 for "sleep now", None for "nothing to do until something
    changes"."""

    def __init__(self):
        self.screen = True
        self.allowed = None             # logind's CanSuspend; None: not asked yet
        self.charging = False
        self.holders = ()               # (kind, app, text), what keeps the phone awake
        self.checking = False
        self.due = None                 # unix time of the next alarm or check-in
        self.not_before = 0.0           # monotonic
        self.failures = 0
        self.going = False

    def state(self):
        if self.going:
            return "asleep"
        if self.screen:
            return "awake"
        if self.allowed is False:
            return "off"
        if self.charging:
            return "charging"
        if self.holders:
            return "held"
        return "checking" if self.checking else "waiting"

    def set_screen(self, on, now):
        if on != self.screen:
            self.screen = on
            self.failures = 0
            self.not_before = now + SLEEP_AFTER

    def set_holders(self, holders, now):
        holders = tuple(holders)
        if self.holders and not holders:
            self.not_before = max(self.not_before, now + SETTLE)
        self.holders = holders

    def set_charging(self, charging, now):
        if self.charging and not charging:
            self.not_before = max(self.not_before, now + SLEEP_AFTER)
        if charging != self.charging:
            self.failures = 0
        self.charging = charging

    def woke(self, why, now, slept):
        """Back from a sleep, or from one that did not happen (SLEPT False:
        something came while the phone fell asleep, or a driver refused)."""
        self.going = False
        if slept:
            self.failures = 0
            self.not_before = now + AFTER_WAKE.get(why, AFTER_WAKE_OTHER)
        else:
            self.failures += 1
            self.not_before = now + min(600, 5 * 2 ** (self.failures - 1))

    def wait(self, now, wall):
        if self.going or self.screen or self.allowed is False or self.charging or self.holders or self.checking:
            return None
        if self.due is not None and self.due - wall < SOON:
            return max(0.5, self.due - wall + 0.5)
        return max(0.0, self.not_before - now)


# ------------------------------------------------------------------- memory --
LOW = 0.10              # of all memory still available: end one paused app, gently
VERY_LOW = 0.05         # ... at once
SWAP_LOW = 0.10         # compressed swap nearly full: then act at twice LOW


def shortage(total, available, swap_total=0, swap_free=0):
    """None, "low" or "very low", from /proc/meminfo's numbers (any unit)."""
    if total <= 0:
        return None
    share = available / total
    swap_full = swap_total > 0 and swap_free / swap_total < SWAP_LOW
    if share < VERY_LOW or (swap_full and share < LOW):
        return "very low"
    if share < LOW or (swap_full and share < 2 * LOW):
        return "low"
    return None


class Resting:
    """A paused group as the memory rules see it."""
    __slots__ = ("key", "left", "policy", "unsaved")

    def __init__(self, key, left, policy=PAUSED, unsaved=False):
        self.key, self.left, self.policy, self.unsaved = key, left, policy, unsaved


def ending_order(resting):
    """Keys of the paused groups, first to end first: the one left longest ago;
    then those that check for messages (an ended app gets none); one with
    work that is not saved last of all."""
    return [r.key for r in sorted(resting, key=lambda r: (r.unsaved, r.policy != PAUSED, r.left))]


OOM_OPEN = None         # the open app keeps what it has (200, a browser's tabs 300)
OOM_BACKGROUND = 400    # runs in the background
OOM_FIRST, OOM_LAST = 950, 600


def oom_scores(order):
    """{key: oom_score_adj} for the paused groups in ending ORDER, so that the
    kernel, should it have to choose before we do, chooses the same one."""
    step = min(50, (OOM_FIRST - OOM_LAST) // max(1, len(order)))
    return {key: max(OOM_LAST, OOM_FIRST - i * step) for i, key in enumerate(order)}
