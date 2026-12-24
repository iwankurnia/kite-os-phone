""""Updates are ready": one notification when new updates are waiting. Part
of kite-shell.

Only Debian's security fixes install by themselves (kite-system's
unattended-upgrades settings, on mains power); everything else waits for the
owner (owner, 2026-12-19): other Debian updates, Brave, VS Code, ONLYOFFICE,
any other repository, Flathub's apps and runtimes (owner, 2026-12-21: asked
once a day with the KiteOS release check), and a newer KiteOS release. Root
counts them after
every apt run into /var/lib/kite/updates.json (kite-system's
/usr/lib/kite/kite-updates-count); this module watches that one file with a
Gio file monitor (inotify: no timer, nothing while it does not change) and
shows one notification through the shell's own server, so Do not disturb and
Settings > Notifications ("Updates") apply as to any app:

    Updates are ready
    12 updates, including Brave, VS Code and GIMP. KiteOS 2.5.4 is out.

(at most NAMED names: Debian's known apps first, then Flathub's apps)

Clicking it opens App Centre's Updates page (kite-app-centre --page
updates). It is shown only when something new is waiting since the last
one: what was announced is kept in ~/.local/state/kite/updates-announced.json,
so a restart, a sign-in or apt's next run does not say the same again.
Security fixes alone never make it appear (they install by themselves), but
are counted in the number. Nothing when nothing waits; a card still on
screen goes when the updates have been installed. At sign-in it waits
START_DELAY seconds, so it does not join the desktop's start.

Costs: one inotify watch on /var/lib/kite while idle; reading a small file
after each apt run (twice a day, on mains power).
"""
import json
import os
import sys
import tempfile
import time

from gi.repository import Gio, GLib

STATE = os.environ.get("KITE_UPDATES_STATE", "/var/lib/kite/updates.json")
APP_NAME = "Updates"
ICON = "software-update-available-symbolic"
DESKTOP_ENTRY = "kite-apps"              # App Centre
NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
START_DELAY = 20                         # seconds after the shell starts
SETTLE_MS = 500                          # a burst of file events read once
FORGET_AFTER = 30 * 86400                # an announced update no longer waiting is forgotten after this
KEEP_IDS = 8                             # our notifications' ids remembered (their clicks open App Centre)
NAMED = 3                                # names in the text at most


def log(text):
    print("kiteshell.updates: %s" % text, flush=True)


def seen_path():
    home = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(home, "kite", "updates-announced.json")


# ---------------------------------------------------------------- logic

def kiteos_tag(state):
    """The newer KiteOS release waiting, as people say it ("2.5.4"), or ""."""
    k = state.get("kiteos") if isinstance(state, dict) else None
    if not isinstance(k, dict) or k.get("state") != "updates":
        return ""
    tag = str(k.get("tag") or "").strip()
    return tag[1:] if tag[:1] == "v" and tag[1:2].isdigit() else tag


def flatpak_packages(state):
    """The Flathub part's waiting apps and runtimes ([] without one)."""
    part = state.get("flatpak") if isinstance(state, dict) else None
    if not isinstance(part, dict):
        return []
    return [p for p in part.get("packages") or [] if isinstance(p, dict) and isinstance(p.get("ref"), str)]


def waiting(state):
    """What may be announced: a key per waiting update that does not install
    by itself ("deb:name=version", "flatpak:ref=commit"), and one for a
    newer KiteOS ("kiteos:2.5.4")."""
    out = set()
    if not isinstance(state, dict):
        return out
    for p in state.get("packages") or []:
        if isinstance(p, dict) and p.get("name") and not p.get("security"):
            out.add("deb:%s=%s" % (p["name"], p.get("version") or ""))
    for p in flatpak_packages(state):
        out.add("flatpak:%s=%s" % (p["ref"], p.get("commit") or p.get("version") or ""))
    tag = kiteos_tag(state)
    if tag or (isinstance(state.get("kiteos"), dict) and state["kiteos"].get("state") == "updates"):
        out.add("kiteos:%s" % (tag or "new"))
    return out


def names(items):
    """["Brave", "VS Code", "ONLYOFFICE"] -> "Brave, VS Code and ONLYOFFICE"."""
    items = [str(i) for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return "%s and %s" % (", ".join(items[:-1]), items[-1])


def message(state):
    """(title, body) for the notification, or None when nothing waits."""
    if not isinstance(state, dict):
        return None
    try:
        count = max(0, int(state.get("count") or 0))
    except (TypeError, ValueError):
        count = 0
    flatpaks = flatpak_packages(state)
    count += len(flatpaks)
    known = [n for n in state.get("notable") or [] if isinstance(n, str)]
    for p in flatpaks:
        name = p.get("name")
        if not p.get("runtime") and isinstance(name, str) and name and name not in known:
            known.append(name)
    known = known[:NAMED]
    tag = kiteos_tag(state)
    parts = []
    if count == 1:
        parts.append("1 update: %s." % known[0] if known else "1 update.")
    elif count > 1:
        parts.append("%d updates, including %s." % (count, names(known)) if known else "%d updates." % count)
    if tag:
        parts.append("KiteOS %s is out." % tag)
    elif waiting(state) & {"kiteos:new"}:
        parts.append("A new KiteOS is out.")
    if not parts:
        return None
    return "Updates are ready", " ".join(parts)


def decide(state, seen, now):
    """Is there something to announce? SEEN: {key: when it was announced}
    from the last time. Returns (announce, the new SEEN): announce when
    something waits that was never announced; SEEN keeps what waits now and,
    for FORGET_AFTER, what was announced and no longer waits (a list read
    half-way through an installation then does not announce it again)."""
    keys = waiting(state)
    seen = {k: v for k, v in (seen or {}).items() if isinstance(v, (int, float))}
    new = keys - set(seen)
    out = {k: v for k, v in seen.items() if k in keys or now - v < FORGET_AFTER}
    if new and message(state) is not None:
        for k in new:
            out[k] = int(now)
        return True, out
    return False, out


def load_json(path):
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_seen(path=None):
    data = load_json(path or seen_path())
    seen = data.get("announced") if isinstance(data.get("announced"), dict) else {}
    ids = [i for i in data.get("ids") or [] if isinstance(i, int) and i > 0]
    return seen, ids


def save_seen(seen, ids, path=None):
    path = path or seen_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".updates-announced.", dir=os.path.dirname(path))
        with os.fdopen(fd, "w") as f:
            json.dump({"announced": seen, "ids": ids[-KEEP_IDS:]}, f, indent=1, sort_keys=True)
        os.replace(tmp, path)
        return True
    except OSError as e:
        log("could not note what was announced: %s" % e)
        return False


# ---------------------------------------------------------------- the part

class Updates:
    def __init__(self, app):
        self.app = app
        self.monitor = None
        self.settle = 0
        self.first = 0
        self.signal = 0
        self.bus = None
        self.note_id = 0                 # the card of this session, replaced by the next one
        # Our cards' ids are trusted for this shell's lifetime only: after a
        # restart with an emptied list the notification server numbers from 1
        # again, and a saved id could then be another app's card (review
        # 2026-12-19). An old "Updates are ready" card in the list does not open
        # App Centre after a restart; a new one comes with the next change.
        self.seen, _saved_ids = load_seen()
        self.ids = []

    def start(self):
        folder = os.path.dirname(STATE)
        if not os.path.isdir(folder):
            # GLib would look at a missing folder every few seconds: without
            # kite-system there is nothing to count anyway.
            log("no %s, left out" % folder)
            return self
        self.monitor = Gio.File.new_for_path(STATE).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", self.on_changed)
        self.first = GLib.timeout_add_seconds(START_DELAY, self.on_first)
        return self

    def stop(self):
        for source in (self.settle, self.first):
            if source:
                GLib.source_remove(source)
        self.settle = self.first = 0
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None
        if self.signal and self.bus is not None:
            self.bus.signal_unsubscribe(self.signal)
            self.signal = 0

    def on_first(self):
        self.first = 0
        self.check()
        return False

    def on_changed(self, _monitor, _file, _other, event):
        if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                     Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED,
                     Gio.FileMonitorEvent.DELETED) and not self.settle and not self.first:
            self.settle = GLib.timeout_add(SETTLE_MS, self.on_settled)

    def on_settled(self):
        self.settle = 0
        self.check()
        return False

    def check(self):
        state = load_json(STATE)
        announce, seen = decide(state, self.seen, time.time())
        if not waiting(state):
            self.withdraw()
        if announce:
            self.show(*message(state))
        if seen != self.seen:
            self.seen = seen
            save_seen(self.seen, self.ids)

    # -- the notification, through org.freedesktop.Notifications (our own server)
    def session(self):
        bus = self.app.get_dbus_connection() if self.app is not None else None
        if bus is None:
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                return None
        if not self.signal:
            self.bus = bus
            self.signal = bus.signal_subscribe(None, NOTIFY, "ActionInvoked", NOTIFY_PATH, None,
                                               Gio.DBusSignalFlags.NONE, self.on_action)
        return bus

    def show(self, title, body):
        bus = self.session()
        if bus is None:
            return
        hints = {"category": GLib.Variant("s", "x-kite.updates"),
                 "desktop-entry": GLib.Variant("s", DESKTOP_ENTRY)}
        actions = ["default", "See updates", "open", "See updates"]
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (APP_NAME, self.note_id, ICON, title, body, actions, hints, -1)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.on_notified)
        log("announced: %s" % body)

    def on_notified(self, bus, result):
        try:
            self.note_id = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            log("notification: %s" % e.message)
            return
        if self.note_id and self.note_id not in self.ids:
            self.ids = (self.ids + [self.note_id])[-KEEP_IDS:]

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, action = params.unpack()
        if note in self.ids and action in ("default", "open"):
            open_updates()

    def withdraw(self):
        if not self.note_id or self.bus is None:
            return
        self.bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "CloseNotification", GLib.Variant("(u)", (self.note_id,)),
                      None, Gio.DBusCallFlags.NONE, -1, None, None)
        self.note_id = 0


def open_updates():
    """App Centre on its Updates page, in a scope of its own."""
    program = GLib.find_program_in_path("kite-app-centre")
    if not program:
        log("no kite-app-centre")
        return False
    try:
        started = GLib.spawn_async([program, "--page", "updates"], flags=GLib.SpawnFlags.DEFAULT)
        from . import appscope
        appscope.spawned(started, "kite-apps")
    except GLib.Error as e:
        log(e.message)
        return False
    return True


_part = None


def start(app):
    global _part
    _part = Updates(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("updates"))
