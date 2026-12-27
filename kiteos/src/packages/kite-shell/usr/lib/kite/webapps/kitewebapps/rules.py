"""When a web app is looked at in the background, and when such a check is
over. Rules only: no clock of its own, no GTK, no browser, so the tests (and
KiteOS on the phone) use them as they are.

One waker for all apps, never two checks at once, a limit in time, and one
that was cut off is made again (the lessons of Firefox OS, docs/WEBAPPS.md).
"""
from . import store

SLACK = 60                      # s: a check that began a little after the moment does not push the next one a whole step on
SOON = 12                       # s after waking up or coming online: the network's names, the clock
MINIMUM, QUIET = 20, 10         # s a check takes at least, and how long nothing may have happened
WAITING = 10                    # s: a question that hangs so long waits for news (long polling)
STALL = 30                      # s: the page itself, a script or a style that brings nothing for so long is given up
OPEN, TALKS = 30, 60            # s that an open connection gets to bring what is new; and one that has said something
REGULAR = 2                     # so many like it before, at the same pace: a sign of life of the connection, no news
OFTEN, SMALL = 3, 2048          # the same address again and again with little in it: asking for news
FAILS = 3                       # so many in a row are told, once
REPEAT = 1                      # a check that was cut off is made again so often

# why there is no check now
WINDOW, OFFLINE, SIGN_IN, METERED, KEYRING, SAVER, NO_BROWSER = (
    "window", "offline", "sign-in", "metered", "keyring", "saver", "no-browser")
# how one ended
OK, LIMIT, UNREACHABLE, SIGNED_OUT, CUT, BROKEN, OPENED = (
    "ok", "limit", "unreachable", "signed-out", "cut", "broken", "opened")          # (and OFFLINE, of a connection)
BAD = (UNREACHABLE, SIGNED_OUT)


class Now:
    """What the desktop knows of the moment."""

    __slots__ = ("window", "online", "portal", "metered", "locked", "saving", "browser")

    def __init__(self, window=False, online=True, portal=False, metered=False, locked=False, saving=False, browser=True):
        self.window, self.online, self.portal, self.metered = window, online, portal, metered
        self.locked, self.saving, self.browser = locked, saving, browser


def reason(app, now, asked=False):
    """Why APP cannot be looked at NOW, or None. ASKED: a person pressed the button: then only what makes it impossible."""
    if not now.browser:
        return NO_BROWSER
    if now.window:
        return WINDOW
    if now.portal:
        return SIGN_IN
    if not now.online:
        return OFFLINE
    if now.locked:
        return KEYRING
    if asked:
        return None
    if now.metered and not app["metered"]:
        return METERED
    if now.saving and saver(app) == "off":
        return SAVER
    return None


def interval(app, saving=False):
    """Seconds between two checks."""
    return app["every"] * 60 * (2 if saving else 1)


def saver(app):
    """What APP does in Battery saver: as the person chose, else what suits it (a connection costs all the time)."""
    return app["saver"] or ("off" if app["background"] == store.ALWAYS else "rare")


def due(app, age, saving=False):
    """(seconds until the earliest time of the next check, how much later it may still be), for kiteshell.checkin, AGE
    seconds after the round of the last one began. Ages, no times of day: a clock may be set."""
    step = interval(app, saving)
    return max(0, step - min(SLACK, step // 5) - max(0, age)), max(SLACK, step // 3) if step > 300 else SLACK


def is_due(app, age, saving=False):
    return app["background"] == store.TIMES and due(app, age, saving)[0] <= 1


USUAL = 25                      # s a check is taken to last before one has been made
REST_MAINS, REST_BATTERY = store.RESTS      # rounds rest at least so many times as long as the last one took


def rest(took, on_battery):
    """Seconds without a browser after a round that took TOOK: on battery one runs a quarter of the time at most."""
    return took * (REST_BATTERY if on_battery else REST_MAINS)


def usual(state, took):
    """What a check of the app takes, with one more that took TOOK."""
    return round((state["usual"] * 2 + took) / 3 if state["usual"] else took, 1)


def pace(app, others, on_battery):
    """(how long a round takes, how long it really is between two looks at APP), in seconds. OTHERS: [(app, usual)] of
    all apps that are looked at now and then, APP among them."""
    sizes = [(interval(a), u or USUAL) for a, u in others if a["background"] == store.TIMES]
    own = interval(app)
    if not sizes:
        return USUAL, own
    cycle = min(step for step, _u in sizes)
    for _again in range(50):                    # in each turn of the fastest, the others are there as often as they come due
        took = sum(u * min(1.0, cycle / step) for step, u in sizes)
        longer = max(cycle, took + rest(took, on_battery))
        if longer - cycle < 1:
            break
        cycle = longer
    return took, max(own, cycle)


def may_say_signed_out(state, app, when):
    """Is "wants you to sign in again" true, and news? Only of an app where somebody is known to have been signed in, not
    in its first minutes, and once a day at most."""
    today = state["told_out"] and 0 <= when - state["told_out"] < 86400
    return bool((state["proved"] or state["inside"]) and when - app["created"] > 300 and not today)


def after(state, result, when):
    """The state after a check that ended with RESULT, and whether the person is told now (three in a row, once)."""
    failed = state["failed"] + 1 if result in BAD else 0 if result in (OK, LIMIT) else state["failed"]
    tell = failed >= FAILS and not state["told"]
    told = state["told"] or tell if failed else False
    return dict(state, failed=failed, told=told, result=result, running=""), tell


# --------------------------------------------------------- is it quiet? --
class Quiet:
    """Has the page nothing more to do? Fed with its requests, connections and messages; times in seconds, any clock.

    A page is quiet when for QUIET s nothing began, arrived or ended that could be news. Never before MINIMUM s, nor
    while the page, its scripts and styles still arrive, however slowly. An open connection (a chat's) gets OPEN s to say
    something, and TALKS s when it does. What does not count is what only waits for news or keeps a connection alive: a
    question that hangs for WAITING s, a small answer from an address asked OFTEN times already, and small pieces of the
    same size at the same pace (pings)."""

    LOADS = ("Document", "Script", "Stylesheet")
    STREAMS = ("EventSource", "WebSocket")
    ASKS = ("XHR", "Fetch")

    def __init__(self, start, longest):
        self.start, self.last, self.end, self.least = start, start, start + longest, start + MINIMUM
        self.open = {}                          # id -> [when it began, key, kind, when something last came, has it answered]
        self.streams = {}                       # id -> when it was opened
        self.seen = {}                          # key -> how often its answer was small
        self.beats = {}                         # (id, about its size) -> [how often, when, the pause before]
        self.bytes = 0

    @staticmethod
    def key(method, url):
        return method + " " + url.split("#")[0].split("?")[0]

    def begin(self, ident, method, url, when, kind="Fetch"):
        if kind in self.STREAMS:
            return self.connect(ident, when)
        if kind in ("Ping", "CSPViolationReport", "Preflight") or url.startswith(("data:", "blob:")):
            return None
        key = self.key(method, url)
        if len(self.open) < 5000:
            self.open[ident] = [when, key, kind, when, False]
        if self.seen.get(key, 0) < OFTEN:
            self.last = when
        return None

    def connect(self, ident, when):
        """A connection that stays open: a WebSocket, an event stream."""
        if len(self.streams) < 500:
            self.streams.setdefault(ident, when)
        self.least = max(self.least, when + OPEN)
        self.last = when

    def part(self, ident, size, when):
        """A piece of an answer, or a frame of a connection, has come."""
        news = not self.is_regular(ident, size, when)
        if ident in self.streams:
            self.bytes += max(0, int(size))
            if news:
                self.last = when
                self.least = max(self.least, self.streams[ident] + TALKS)
            return
        request = self.open.get(ident)
        if request is not None:
            request[4] = True
            if size <= SMALL and request[2] in self.ASKS and self.seen.get(request[1], 0) >= OFTEN:
                return                          # the same small question once more
            if news or request[2] in self.LOADS:
                request[3] = self.last = when

    def is_regular(self, ident, size, when):
        """The same as before, as long after it as the one before: a ping."""
        if size > SMALL or len(self.beats) > 5000:
            return False
        beat = self.beats.setdefault((ident, size // 8), [0, when, 0.0])
        times, before, pause = beat
        now = when - before
        even = times < 2 or abs(now - pause) <= max(1.0, pause / 2)
        beat[:] = [times + 1 if even else 1, when, now]
        return times >= REGULAR and even

    def done(self, ident, when, size=0):
        began = self.open.pop(ident, None)
        if self.streams.pop(ident, None) is not None or began is None:
            return
        self.bytes += max(0, int(size))
        key = began[1]
        if size > SMALL:
            self.seen.pop(key, None)
        elif len(self.seen) < 5000:
            self.seen[key] = self.seen.get(key, 0) + 1
        if began[2] in self.LOADS or size > SMALL or self.seen.get(key, 0) <= OFTEN and when - began[0] < WAITING:
            self.last = when

    def message(self, when):
        self.last = when

    def until(self, request):
        """How long an open REQUEST is worth waiting for."""
        began, key, kind, last, answered = request
        if kind in self.LOADS:
            return last + STALL
        if kind in self.ASKS and not answered:
            return began if self.seen.get(key, 0) >= OFTEN else began + WAITING
        return last + WAITING

    def left_at_all(self, when):
        return self.end - when

    def left(self, when):
        """Seconds until it is worth asking again; 0: it is over."""
        if when >= self.end:
            return 0
        ready = max([self.least, self.last + QUIET] + [self.until(r) for r in self.open.values()])
        return max(0, min(ready, self.end) - when)


# --------------------------------------------------------- is it there? --
def closed_with(state, title):
    """The state of an app whose window was closed: TITLE, its last one, says what the person had left unread. Without
    one (None), or when it counts on its icon only, nobody knows, and the next number is only taken down."""
    count = count_of(title)
    return dict(state, count=-1 if title is None or state["on_icon"] and not count else count)


def count_of(title):
    """How many unread a title names at its beginning: "(3) Chat", "Inbox (12) - Mail"; 0 without one. A year is none."""
    import re
    title = (title or "").strip()[:80]
    found = re.match(r"\((\d{1,4})\+?\)", title) or re.match(r"[^\W\d]+ \((\d{1,4})\+?\)\s*[-–—|·•]", title)
    count = int(found.group(1)) if found else 0
    return 0 if 1900 <= count < 2100 else count


# ----------------------------------------------------------- messages --
class Messages:
    """What of a site's messages is passed on. A site may greet with the same words at each start ("You have 3 new
    messages"): the second time that goes to the list only. And no site can cover the screen with them."""

    MANY, PER = 20, 60              # so many in so many seconds
    GREETING = 20                   # s after the start

    def __init__(self, start, greeted=()):
        self.start, self.before, self.now, self.times = start, set(greeted), [], []

    def take(self, words, when):
        """"show", "quiet" or "drop" for a message whose words (tag, title, body) are WORDS."""
        self.times = [t for t in self.times if when - t < self.PER]
        if len(self.times) >= self.MANY:
            return "drop"
        self.times.append(when)
        key = fingerprint(words)
        if when - self.start <= self.GREETING:
            if key not in self.now:
                self.now.append(key)
            if key in self.before:
                return "quiet"
        return "show"

    def greeted(self):
        return self.now[-30:]


def fingerprint(words):
    import hashlib
    return hashlib.sha256("\0".join(map(str, words)).encode("utf-8", "replace")).hexdigest()[:16]


SIGN_IN_WORDS = ("login", "log-in", "log_in", "signin", "sign-in", "sign_in", "sso", "oauth", "oauth2", "auth",
                 "authenticate", "authorize", "anmelden")


def looks_signed_out(start, end):
    """Does a page that began at START and came to END ask who one is? By its address only."""
    from urllib.parse import urlsplit
    try:
        a, b = urlsplit(start), urlsplit(end)
    except ValueError:
        return False
    if a.path.rstrip("/") == b.path.rstrip("/") and a.hostname == b.hostname:
        return False
    first = (b.hostname or "").split(".")[0].lower()
    parts = [p.lower() for p in b.path.split("/") if p][:4]
    if a.hostname == b.hostname:                # (an app whose own address is account.example.org)
        first = ""
        parts = [p for p in parts if p not in [q.lower() for q in a.path.split("/")]]
    return first in ("login", "accounts", "account", "auth", "signin", "sso", "id") or any(
        p.split(".")[0].split(";")[0] in SIGN_IN_WORDS for p in parts)
