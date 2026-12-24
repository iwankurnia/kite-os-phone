"""Who keeps the computer awake: the holds kite-powerd hands out. Pure logic
(no D-Bus here, kiteshell/powerd.py does the talking), so tests can add,
release and drop holds by hand.

Kinds of hold:

    screen    KeepScreenOn, org.freedesktop.ScreenSaver.Inhibit, the portal's
              "idle" flag: no dim, no lock, no screen off, no idle sleep
              (a video, a presentation, a call)
    awake     StayAwake: the screen may dim, lock and go dark, but the
              computer does not go to sleep for being idle (a copy, a
              download, a backup)
    suspend   the portal's "suspend" flag: as awake, and logind is told too
              (a weak sleep inhibitor where logind has them)
    wake      WakeAt: not a hold; a time at which the app wants a Wake
              signal, at the first shared check-in (kiteshell/checkin.py)
              in its window

Every hold belongs to the D-Bus connection that asked for it (SENDER): when
that connection goes (the app ended or crashed), its holds go with it, so
nothing keeps the computer awake for a program that is no longer there.
Cookies are numbers from 1 up, never 0 (the ScreenSaver interface's
"nothing"), not given again until the counter wraps round 2^32.
"""

KINDS = ("screen", "awake", "suspend", "wake")
MAX_COOKIE = 0xFFFFFFFF
MAX_PER_SENDER = 256            # a program asking in a loop cannot fill memory...
MAX_PER_APP = 32                # ...nor one app behind a shared caller (the portal is one sender for all)


class Hold:
    __slots__ = ("cookie", "kind", "app_id", "reason", "sender", "due", "window")

    def __init__(self, cookie, kind, app_id, reason, sender, due=0.0, window=0):
        self.cookie, self.kind, self.app_id, self.reason = cookie, kind, app_id, reason
        self.sender, self.due, self.window = sender, due, window

    def row(self):
        """(cookie, kind, app id, reason, due unix time or 0): ListHolders."""
        return (self.cookie, self.kind, self.app_id, self.reason, int(self.due or 0))

    def __repr__(self):
        return "Hold(%d, %s, %r, %r, %r)" % (self.cookie, self.kind, self.app_id, self.reason, self.sender)


class Full(Exception):
    pass


def clean(text, limit=200):
    """An app's name or reason, as shown in Settings: one line, not too long."""
    text = " ".join(str(text or "").split())
    return text[:limit]


class Registry:
    def __init__(self):
        self.holds = {}
        self.last = 0

    def _cookie(self):
        cookie = self.last
        for _ in range(len(self.holds) + 2):
            cookie = cookie + 1 if cookie < MAX_COOKIE else 1
            if cookie not in self.holds:
                self.last = cookie
                return cookie
        raise Full("no cookie left")

    def room(self, sender, app_id, count=1):
        """Raise Full unless COUNT more holds fit for SENDER and APP_ID."""
        app = clean(app_id, 100) or "an app"
        mine = [h for h in self.holds.values() if h.sender == sender]
        if len(mine) + count > MAX_PER_SENDER:
            raise Full("too many holds from %s" % sender)
        if sum(1 for h in mine if h.app_id == app) + count > MAX_PER_APP:
            raise Full("too many holds for %s" % app)

    def add(self, kind, app_id, reason, sender, due=0.0, window=0):
        if kind not in KINDS:
            raise ValueError("unknown kind %r" % kind)
        self.room(sender, app_id)
        hold = Hold(self._cookie(), kind, clean(app_id, 100) or "an app", clean(reason), sender, due, window)
        self.holds[hold.cookie] = hold
        return hold

    def add_all(self, kinds, app_id, reason, sender):
        """One hold per kind, all or none (the portal asks for several at once)."""
        for kind in kinds:
            if kind not in KINDS:
                raise ValueError("unknown kind %r" % kind)
        self.room(sender, app_id, len(kinds))
        return [self.add(kind, app_id, reason, sender) for kind in kinds]

    def restore(self, cookie, kind, app_id, reason, sender, due=0.0, window=0):
        """A hold carried over a daemon restart, with its own cookie (the app
        still has it). None when it does not fit."""
        if kind not in KINDS or not isinstance(cookie, int) or not 0 < cookie <= MAX_COOKIE or cookie in self.holds:
            return None
        hold = Hold(cookie, kind, clean(app_id, 100) or "an app", clean(reason), sender, due, window)
        self.holds[cookie] = hold
        self.last = max(self.last, cookie)
        return hold

    def saved(self):
        """The holds as plain data, for $XDG_RUNTIME_DIR (kite-powerd's restart)."""
        return [{"cookie": h.cookie, "kind": h.kind, "app_id": h.app_id, "reason": h.reason, "sender": h.sender,
                 "due": h.due, "window": h.window} for h in sorted(self.holds.values(), key=lambda h: h.cookie)]

    def get(self, cookie):
        return self.holds.get(cookie)

    def release(self, cookie, sender=None):
        """Drop COOKIE; with SENDER only if it is that connection's own (an app
        cannot end another's hold). The hold, or None."""
        hold = self.holds.get(cookie)
        if hold is None or (sender is not None and hold.sender != sender):
            return None
        return self.holds.pop(cookie)

    def vanished(self, sender):
        """SENDER left the bus: its holds, now dropped."""
        gone = [h for h in self.holds.values() if h.sender == sender]
        for hold in gone:
            del self.holds[hold.cookie]
        return gone

    def senders(self):
        return {h.sender for h in self.holds.values()}

    def screen_on(self):
        return any(h.kind == "screen" for h in self.holds.values())

    def stay_awake(self):
        return any(h.kind in ("awake", "suspend") for h in self.holds.values())

    def rows(self):
        """The holds and wake-ups, oldest first, for ListHolders and Settings."""
        return [h.row() for h in sorted(self.holds.values(), key=lambda h: h.cookie)]

    def shown(self):
        """What Settings lists: the holds that keep it awake (not wake times)."""
        return [h for h in sorted(self.holds.values(), key=lambda h: h.cookie) if h.kind != "wake"]

    def wakes(self):
        return [h for h in self.holds.values() if h.kind == "wake"]

    def due_wakes(self, now):
        """The wake times that have come (unix time NOW), dropped."""
        due = [h for h in self.wakes() if h.due <= now]
        for hold in due:
            del self.holds[hold.cookie]
        return sorted(due, key=lambda h: (h.due, h.cookie))


# ------------------------------------------------ carried over a restart --
def parse_saved(data, boot_id, now, max_age):
    """The holds worth restoring from kite-powerd's saved file (DATA, parsed
    JSON), as dicts, oldest first. Raises ValueError for anything that is not
    exactly what kite-powerd writes: wrong types, numbers that are not finite
    (json reads NaN and Infinity), another boot, a file from the future or
    older than MAX_AGE seconds (NOW and saved_at: CLOCK_MONOTONIC). Holds of
    portal requests are left out: the portal's request objects are its own,
    and after a restart the daemon cannot tell which it still has."""
    import math
    if not isinstance(data, dict):
        raise ValueError("not a dict")
    if data.get("boot_id") != boot_id or not boot_id:
        raise ValueError("another boot")
    saved_at = data.get("saved_at")
    if isinstance(saved_at, bool) or not isinstance(saved_at, (int, float)) or not math.isfinite(saved_at):
        raise ValueError("no saved_at")
    age = now - saved_at
    if not 0 <= age <= max_age:
        raise ValueError("too old (%.0f s)" % age)
    holds, requests = data.get("holds"), data.get("requests", {})
    if not isinstance(holds, list) or not isinstance(requests, dict):
        raise ValueError("holds or requests of the wrong type")
    portal = set()
    for cookies in requests.values():
        if not isinstance(cookies, list):
            raise ValueError("request cookies of the wrong type")
        portal.update(c for c in cookies if isinstance(c, int))
    out = []
    for item in holds:
        if not isinstance(item, dict):
            raise ValueError("a hold of the wrong type")
        cookie, kind, sender = item.get("cookie"), item.get("kind"), item.get("sender")
        if isinstance(cookie, bool) or not isinstance(cookie, int) or not 0 < cookie <= MAX_COOKIE:
            raise ValueError("bad cookie")
        if kind not in KINDS or not isinstance(sender, str) or not sender.startswith(":"):
            raise ValueError("bad kind or sender")
        if not isinstance(item.get("app_id"), str) or not isinstance(item.get("reason"), str):
            raise ValueError("bad app or reason")
        for key in ("due", "window"):
            value = item.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) \
                    or value < 0:
                raise ValueError("bad %s" % key)
        if cookie in portal:
            continue
        out.append(dict(item))
    return sorted(out, key=lambda h: h["cookie"])


# ------------------------------------------------- the interfaces' mapping --
PORTAL_LOGOUT, PORTAL_SWITCH, PORTAL_SUSPEND, PORTAL_IDLE = 1, 2, 4, 8


def portal_kinds(flags):
    """org.freedesktop.impl.portal.Inhibit's FLAGS as the holds to take:
    8 (idle) -> screen, 4 (suspend) -> suspend; 1 (logout) and 2 (user
    switch) are accepted and do nothing (no session manager here asks)."""
    kinds = []
    if flags & PORTAL_IDLE:
        kinds.append("screen")
    if flags & PORTAL_SUSPEND:
        kinds.append("suspend")
    return kinds


def logind_inhibit(kind, app_id, reason, block_weak=True):
    """The logind inhibitor mirroring a hold, as (what, who, why, mode), or
    None. Holds that stop idleness are "idle" in block mode (that never
    stops a shutdown, a restart or a chosen sleep), so systemd-inhibit
    --list shows them; a suspend hold is "sleep" in block-weak mode where
    logind has it (systemd 257 refuses Reboot and PowerOff under a strong
    sleep block even from root, so never "block" there), else nothing."""
    if kind in ("screen", "awake"):
        return ("idle", app_id, reason or "Keeping the computer awake", "block")
    if kind == "suspend" and block_weak:
        return ("sleep", app_id, reason or "Keeping the computer awake", "block-weak")
    return None
