"""Notifications: the shell is the session's org.freedesktop.Notifications
server (Desktop Notifications Specification 1.2).

Cards come up in the bottom right corner above the taskbar, the newest
lowest. Three are shown; more wait their turn (critical ones first). A card
stays 5 s (or as long as its sender asks); a critical one stays until it is
closed; while the pointer is on a card no card's time runs. A click on a card
invokes its "default" action and closes it, the small button closes it, and
its other actions are buttons. `replaces_id` changes a card in place.

For the rest of the shell (what the shell itself sends, through D-Bus or
Gio.Notification, is plain words: no markup in it, nothing to escape. Any other
program's body is markup, as the specification has it: names from outside are
escaped there):

    from kiteshell import notify
    notify.history()        newest first, at most 200: dicts with
                              id, app_name, app_icon (name, path or file://),
                              summary, body (plain text), markup (the body as
                              safe Pango markup), time (Unix time), actions
                              ([(key, label)], "default" first when there is
                              one, its label ""), image (a file path or None),
                              pixbuf (image-data as a GdkPixbuf at most 96 px,
                              or None), desktop_entry, urgency (0, 1, 2),
                              read (opened, or marked as read), opened (its
                              action was used)
    notify.mark_read(ids)   no longer unread; they stay in the history
    notify.dismiss(id)      out of the history; its card closes if it shows
    notify.clear_history()

The list is a history (owner, 2026-12-16: "keep notification until I clear or
delete"): a notification stays in it when it is opened, when its card goes and
when its sender withdraws it. Only the person takes one out: its x in the
list, a swipe sideways, or Clear all (and, past HISTORY_KEEP, the oldest one
makes room). The badges count the unread ones only (owner, the same day;
is_unread()): one is read once it was opened, or marked as read in the list.

The list outlives the shell (owner, 2026-12-15: "notification list should
preserve even when shell restart"): it is kept in
~/.local/state/kite/notification-list.json (only you can read it), written a
second after it changes (one write for a burst) and when the shell stops,
and read when the shell starts; numbering goes on from the highest id in it.
A notification's own picture sent as image-data is kept beside it in
~/.local/state/kite/notification-pictures/ while it is in the list.
    notify.invoke(id, key)  as if the action's button were pressed: the sender
                              hears ActionInvoked; its card closes and it stays
                              in the history, marked opened. "default" with no
                              such action, or on one opened before (its sender
                              has finished with it), starts the sender's app
                              when it named one.
    notify.connect_history_changed(callback)   callback(server); returns a
                              handler id for notify.server().disconnect()
    notify.server()         the GObject start(app) returns (None before), with
                              the same methods and the signal "history-changed"
    the application's stateful action "do-not-disturb" (boolean, so a switch
    can bind to "app.do-not-disturb"): while on, only critical notifications
    and answers to a button of the shell (category "x-kite.answer") come up; the others go straight to the history. It is remembered in
    ~/.config/kite/notifications.json.

Per app: ~/.config/kite/notifications.conf (kiteshell/notifyprefs.py) lists
every app that has sent a notification, each on or off (Settings >
Notifications). An app that is off is not shown at all, as in Windows: no
card and not in the history; the sender still gets an id and hears the
notification closed. The file is read at start and again when its Gio file
monitor says it changed; the shell writes it only when an app it has not
seen before sends its first notification.

Answering (the capability "inline-reply", as KDE has it; Chromium's web apps
and Telegram use it): a notification with the action "inline-reply" has a
Reply button on its card and in the list; what is typed goes to its sender as
the signal NotificationReplied. An app that has heard NotificationClosed takes
no answer any more, so such a notification, and only such a one, stays alive
for its sender when its card goes: it hears the end when it is answered,
opened, deleted or withdrawn (Notifications.alive). Every other sender hears
it when the card goes, as before. history() has "reply" ({"hint", "send"}: the
sender's words) while an answer would still arrive, else None;
notify.server().reply(id, text) sends one.

A burst (A2-20): when two or more notifications of one app would wait for a
place on screen, they wait as one card instead, "5 new notifications from
Chat", which grows as more come and opens the notification list when
clicked; each one is in the list on its own. The cards show the sending
app's icon (A5-27), from its desktop entry, its icon or its name.

A notification with the hint "x-kite-file" (a path; kite-screenshot sends
it) gets its actions "default"/"open" (open the file) and "folder" (show it
in Files) carried out by the shell itself, so they also work from the list
after the sender has gone (A1-25).

A notification with the hint "x-kite-quiet" (true) goes straight into the
list, as under Do not disturb: no card, no sound, and the sender hears it
closed as expired. "x-kite-time" (Unix seconds) says when it happened; the
list is kept newest first by that time. KiteOS Phone sends both for the
notifications already in the phone's tray when it connects (owner,
2026-12-15).

In the tablet layout (kiteshell/tabletlayout.py, owner 2026-12-13: "drop
from the top at the center, below date and time") the cards come down from
under the status bar at the top centre instead, the newest nearest it, as an
Android tablet's heads-up notifications: a swipe up puts a card away (it
stays in the list), a swipe sideways dismisses it (out of the list), a tap
opens it as before (TOP_SWIPE, swipe_outcome). While a shade is open the
cards are put away and new notifications go straight to the list (shade()),
as on Android: the list is on screen, a card would show them twice.
With Reduce motion (kiteshell/motion.py) cards fade in instead of sliding;
with taskbar auto-hide (kiteshell/autohide.py) they keep the bar's place
free below them and keep the bar up while they are on screen.

Battery: nothing runs while no card is on screen. The server is one name and
one object on the shell's own D-Bus connection; the cards' window exists only
while there are cards; each card has one timer, and none while the pointer
rests on a card.

    python3 -m kiteshell.notify       run it alone (testing), then e.g.
    notify-send -i dialog-information "Hello" "A <b>test</b>"
"""
import json
import re
import os
import sys
import time
from collections import deque
from html import escape
from html.parser import HTMLParser

from . import appscope, notifyprefs, webapps
from . import appicon
from . import feedback

PAUSES = os.path.isdir(os.path.join(os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile"), "kitelife"))
BUS_NAME = "org.freedesktop.Notifications"
OBJECT_PATH = "/org/freedesktop/Notifications"
SPEC_VERSION = "1.2"
CAPABILITIES = ("body", "body-markup", "actions", "icon-static", "persistence", "inline-reply")
SERVER_INFO = ("kite-shell", "KiteOS", "2.0", SPEC_VERSION)

SHOW_MAX = 3
HISTORY_KEEP = 200       # a history the person clears: room for days of them
DEFAULT_MS = 5000
MIN_MS = 1000
LOW, NORMAL, CRITICAL = 0, 1, 2
EXPIRED, DISMISSED, CLOSED, UNDEFINED = 1, 2, 3, 4      # NotificationClosed reasons

NAMESPACE = "kite-notify"
CARD_WIDTH = 360
GAP = 8                  # px between cards, and to the taskbar and the screen's edge
CARD_WIDE = 420          # px that a stack of cards takes with its room, when none has been seen yet
ROOM = 48                # px of clear window above and left of the stack: the room the
                         # cards' soft shadow needs (GTK draws a 24 px blur over 40 px wide;
                         # the taskbar and the screen's edge, GAP away, cut it below and
                         # on the right, as they do the panel's pop-ups)
IMAGE = 48
ANIMATE_MS = 150
BURST = 2                # this many of one app waiting become one summary card
TOP_SWIPE = 40           # px a card is swiped up or sideways before it goes when let go
FILE_HINT = "x-kite-file"
# Into the list without a card or a sound (owner, 2026-12-15: the phone's
# notifications that were already in its tray when it connected), and when it
# happened (Unix seconds; the sender's own time, so the list says "2 h ago")
REPLY = "inline-reply"    # the action of a message that takes an answer
# (boolean) Its sender keeps its numbers in a file and takes an answer also after it, or the whole
# computer, has started anew: the phone's calls and texts (kite-callsd)
LASTING_HINT = "x-kite-lasting"
QUIET_HINT = "x-kite-quiet"
# The address a web app's message leads to (kite-webapp): a click hands it to the launcher in desktop-entry
ADDRESS_HINT = "x-kite-address"
TIME_HINT = "x-kite-time"
MAX_IMAGE_BYTES = 16 * 1024 * 1024
WEB_ADDRESS = re.compile(r"https?://[^\s\x00-\x20\x7f]{1,2000}")
LINK_TAG = re.compile(r"</?a(\s[^>]*)?>")
SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
STATE_FILE = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                          "kite", "notifications.json")
_STATE_HOME = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "kite")
LIST_FILE = os.path.join(_STATE_HOME, "notification-list.json")
PICTURE_DIR = os.path.join(_STATE_HOME, "notification-pictures")
SAVE_MS = 1000           # the list is written this long after it last changed
SAVED = ("id", "app_name", "app_icon", "summary", "body", "markup", "time", "actions", "image",
         "desktop_entry", "urgency", "file", "address", "picture", "read", "opened", "resident", "private", "reply")


# ------------------------------------------------------------ pure logic --

class _Markup(HTMLParser):
    """The body's markup (the specification allows <b>, <i>, <u>, <a href>
    and <img>) as Pango markup a label accepts: unknown tags are dropped,
    their text kept, everything else escaped, open tags closed."""
    KEEP = ("b", "i", "u", "a")

    def __init__(self, plain=False):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.open = []
        self.plain = plain

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.out.append("\n")
        elif tag == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self.out.append(alt if self.plain else escape(alt, quote=False))
        elif tag in self.KEEP and not self.plain:
            if tag == "a":
                href = dict(attrs).get("href") or ""
                self.out.append('<a href="%s">' % escape(href, quote=True))
            else:
                self.out.append("<%s>" % tag)
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        if tag in ("br", "img"):
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.plain or tag not in self.open:
            return
        while self.open:                      # close what was opened inside it too
            last = self.open.pop()
            self.out.append("</%s>" % last)
            if last == tag:
                break

    def handle_data(self, data):
        self.out.append(data if self.plain else escape(data, quote=False))

    def result(self):
        self.close()
        while self.open:
            self.out.append("</%s>" % self.open.pop())
        return "".join(self.out).strip()


def clean_markup(body):
    """BODY as markup that is safe to give a label."""
    parser = _Markup()
    try:
        parser.feed(body or "")
        return parser.result()
    except Exception:                          # a body nobody can parse: show it as it is
        return escape(body or "", quote=False)


def plain_text(body):
    """BODY without its markup (for the history and for screen readers)."""
    parser = _Markup(plain=True)
    try:
        parser.feed(body or "")
        return parser.result()
    except Exception:
        return body or ""


def few_lines(text, most=4, wide=48):
    """(TEXT, lines a paragraph) for a label of at most MOST lines in all:
    Pango counts the lines of each paragraph by itself, so a text of a
    hundred short lines made a card taller than the screen. Paragraphs past
    MOST go on in the last one's line."""
    parts = [p for p in (text or "").split("\n") if p.strip()]
    parts = parts[:most - 1] + [" ".join(parts[most - 1:])] if len(parts) > most else parts
    long_ = sum(len(plain_text(p)) > wide for p in parts)
    spare = most - len(parts)
    return "\n".join(parts), 1 + spare // max(1, long_)       # (short ones wrap too beside a picture, or in large text)


def text_xalign(text):
    """0 for text that reads left to right, 1 for Arabic or Hebrew (the
    first letter with a direction decides), so it starts at its own edge
    (A2-28)."""
    import unicodedata
    for ch in text or "":
        kind = unicodedata.bidirectional(ch)
        if kind in ("R", "AL"):
            return 1.0
        if kind == "L":
            return 0.0
    return 0.0


def parse_actions(actions):
    """The Notify call's flat list [key, label, key, label ...]:
    (is there a "default" action, [(key, label)] of the others). Answering
    (REPLY) is not among them: it needs a field, not only a button."""
    pairs = [(actions[i], actions[i + 1]) for i in range(0, len(actions) - 1, 2)]
    has_default = any(key == "default" for key, _ in pairs)
    return has_default, [(key, label) for key, label in pairs if key not in ("default", REPLY) and label]


def timeout_ms(expire_timeout, urgency):
    """How long a card stays: milliseconds, or None for "until it is closed".
    The sender's -1 means "your default", 0 means never."""
    if urgency >= CRITICAL or expire_timeout == 0:
        return None
    if expire_timeout is None or expire_timeout < 0:
        return DEFAULT_MS
    return max(MIN_MS, int(expire_timeout))


def image_ok(width, height, rowstride, has_alpha, bits, channels, size):
    """Is an image-data hint what it says it is (and no larger than we take)?"""
    if bits != 8 or channels != (4 if has_alpha else 3):
        return False
    if width <= 0 or height <= 0 or rowstride < width * channels:
        return False
    need = (height - 1) * rowstride + width * channels
    return need <= size <= MAX_IMAGE_BYTES


def icon_path(text):
    """An app_icon or image-path that names a file: its path; else None (it
    is an icon name, or nothing)."""
    if not text:
        return None
    if text.startswith("file://"):
        from urllib.parse import unquote, urlparse
        return unquote(urlparse(text).path)
    if text.startswith("/"):
        return text
    return None


def is_unread(record):
    """Was this history record neither opened nor marked as read? (The badges
    count these.)"""
    return not record.get("read")


def finished(record):
    """Has its sender finished with this history record? It was opened and
    its sender told it closed, so its buttons reach nobody any more (marking
    it as read tells the sender nothing, so then they still do): not so for a
    resident one, nor for a file's, which the shell opens itself."""
    return bool(record.get("opened")) and not record.get("resident") and not record.get("file")


def temporary(path):
    """Is PATH in a folder whose files go away (the sender deletes its
    picture once the notification is closed, or it goes with the session)?"""
    roots = [os.environ.get("XDG_RUNTIME_DIR") or "/run/user", "/tmp", "/var/tmp"]
    path = os.path.normpath(path or "")
    return any(path.startswith(root.rstrip("/") + "/") for root in roots)


_icon_cache = {}


def app_gicon(app_name="", desktop_entry="", app_icon=""):
    """The sending app's icon as a Gio.Icon (A5-27): from its desktop entry,
    its own icon (a name the theme has, or a file), or the desktop entry
    whose name is the app's name; None when nothing is found. Kept per app."""
    key = (app_name or "", desktop_entry or "", app_icon or "")
    if key in _icon_cache:
        return _icon_cache[key]
    from gi.repository import Gio, Gtk
    found = None
    entry = (desktop_entry or "").strip()
    if entry:
        try:
            info = Gio.DesktopAppInfo.new(entry if entry.endswith(".desktop") else entry + ".desktop")
        except TypeError:
            info = None
        found = appicon.of(info)
    if found is None and app_icon:
        path = icon_path(app_icon)
        if path is not None:
            if os.path.isfile(path):
                found = Gio.FileIcon.new(Gio.File.new_for_path(path))
        elif Gtk.IconTheme.get_default().has_icon(app_icon):
            found = Gio.ThemedIcon.new(app_icon)
    name = (app_name or "").strip()
    if found is None and name:
        try:
            groups = Gio.DesktopAppInfo.search(name) or []
        except Exception:
            groups = []
        wanted = name.casefold()
        for group in groups[:2]:
            for desktop_id in group:
                try:
                    info = Gio.DesktopAppInfo.new(desktop_id)
                except TypeError:
                    info = None
                if info is None:
                    continue
                names = {(info.get_display_name() or "").casefold(), (info.get_name() or "").casefold(),
                         desktop_id[:-8].casefold().rsplit(".", 1)[-1]}
                if wanted in names and info.get_icon() is not None:
                    found = appicon.of(info)
                    break
            if found is not None:
                break
    _icon_cache[key] = found
    return found


# How the browsers behind web apps call themselves (webapps.py)
BROWSER = re.compile(r"\b(brave|chromium|chrome|microsoft-edge|vivaldi)\b", re.I)


def as_web_app(note, app):
    """NOTE as the message of the web app APP ({"id", "name", "url"}): its browser sent it, calls itself Brave, and
    begins the text with the site's address."""
    note.app, note.desktop_entry, note.icon = app["name"], "kite-webapp-" + app["id"], ""
    first, _, rest = note.body.partition("\n")
    if plain_text(first).strip() == app["url"].split("/")[2]:
        note.body = rest.strip()
    note.actions = [word for pair in zip(note.actions[::2], note.actions[1::2]) if pair[0] != "settings" for word in pair]


def launch(info, address, context):
    """Start INFO, a message's app, at the message's ADDRESS when it has one (a web app's launcher takes it)."""
    if address:
        info.launch_uris([address], context)
    else:
        info.launch([], context)


ANSWER = "x-kite.answer"


class Note:
    """One notification as the server keeps it."""

    def __init__(self, app="", summary="", body="", icon="", actions=(), urgency=NORMAL,
                 expire=-1, image=None, image_path="", desktop_entry="", resident=False,
                 transient=False, tag="", value=None, when=None, file="", quiet=False, category="",
                 sender="", reply_hint="", reply_send="", lasting=False, address=""):
        self.id = 0
        self.app = app
        self.summary = summary
        self.body = body
        self.icon = icon                      # app_icon: a name, a path or a file:// address
        self.actions = list(actions)
        self.urgency = urgency
        self.expire = expire
        self.image = image                    # image-data, already checked: a tuple for the UI
        self.image_path = image_path
        self.desktop_entry = desktop_entry
        self.resident = resident
        self.transient = transient
        self.tag = tag                        # senders' "same subject" hint: the newer replaces the older
        self.value = value                    # 0-100: a bar under the text
        self.file = file                      # x-kite-file: the shell opens it itself
        self.address = address if WEB_ADDRESS.fullmatch(address) else ""    # x-kite-address
        self.quiet = quiet                    # x-kite-quiet: the list only, no card
        self.category = category
        self.sender = sender                  # its name on the bus
        # {"hint", "send"}: it takes an answer (the empty field's words, the button's); else None. "lasting": also
        # when its sender has started anew (LASTING_HINT)
        self.reply = {"hint": reply_hint, "send": reply_send} if REPLY in self.actions[::2] else None
        if lasting and self.reply is not None:
            self.reply["lasting"] = True
        # an alarm or a call: its sender rings until the card is answered or closed
        self.ringing = urgency >= CRITICAL and category.startswith(("x-kite.clock", "call"))
        self.answer = category == ANSWER      # to what was pressed a moment ago: Do not disturb is not meant for it
        self.count = 0                        # > 0: a summary card for this many (a burst)
        self.members = []                     # the ids a summary card stands for
        self.time = time.time() if when is None else when

    @property
    def timeout(self):
        return timeout_ms(self.expire, self.urgency)

    private = False                           # x-kite-private: its words are not for a locked screen

    def record(self):
        """What the history keeps (see history() in the module's text)."""
        has_default, others = parse_actions(self.actions)
        return {**({"private": True} if self.private else {}), "id": self.id, "app_name": self.app, "app_icon": self.icon,
                "summary": self.summary, "body": plain_text(self.body),
                "markup": clean_markup(self.body), "time": self.time,
                "actions": ([("default", "")] if has_default else []) + others,
                "image": self.image_path or None, "pixbuf": None,
                "desktop_entry": self.desktop_entry, "urgency": self.urgency,
                "file": self.file, "address": self.address, "resident": self.resident, "read": False, "opened": False,
                "category": self.category,
                "reply": self.reply, "sender": self.sender,
                # the names of the first version, kept for whoever reads them
                "app": self.app, "icon": self.image_path or self.icon}


# KiteOS's own senders that give feedbackd their own event (kiteshell/feedback.py):
# the battery warnings, the Clock's ring, a screenshot
OWN_FEEDBACK = ("Battery", "Clock", "Screenshot")


def feedback_event(what, note):
    """feedbackd's event for a notification Store.add() took as WHAT, or None:
    a card that comes up (shown, waiting, folded into a summary) is
    "notification-new-generic"; one held back by Do not disturb or sent
    quietly, or a card changed in place, gives nothing, as no card comes up."""
    if what not in ("shown", "queued", "summarised") or note.app in OWN_FEEDBACK:
        return None
    return "notification-new-generic"


def burst_key(note):
    """Which notifications count as one app's for a burst."""
    return (note.desktop_entry or note.app or "").strip().lower()


def summary_text(count, app):
    """A burst card's title: "5 new notifications from Chat"."""
    app = (app or "").strip()
    if app:
        return "%d new notifications from %s" % (count, app)
    return "%d new notifications" % count


class Store:
    """Which notifications are on screen, which wait, and the history. No GTK
    here: the server asks, the cards follow."""

    def __init__(self, show_max=SHOW_MAX, keep=HISTORY_KEEP, burst=BURST):
        self.show_max = show_max
        self.burst = burst
        self.shown = []                       # oldest first; drawn top to bottom
        self.waiting = []
        self.past = deque(maxlen=keep)        # records, newest first
        self.dnd = False
        self.full = False                     # cards are leaving for want of room: none comes up from the queue
        self.last_id = 0
        self.absorbed = []                    # ids the last add() folded into a summary
        self.summary = None                   # the summary card the last add() changed

    def begin_ids(self, now=None):
        """Numbers go on from the seconds since 2025. With an empty list they began at 1 again at each sign-in, and a program that
        still held number 3 of the last session took a click on somebody else's number 3 for its own."""
        self.last_id = max(self.last_id, int((time.time() if now is None else now) - 1735689600) & 0x7FFFFFFF)

    def new_id(self):
        self.last_id = self.last_id % 0xFFFFFFFF + 1         # never 0
        return self.last_id

    def find(self, note_id):
        for note in self.shown + self.waiting:
            if note.id == note_id:
                return note
        return None

    def add(self, note, replaces_id=0):
        """Take NOTE in. Returns what became of it: 'replaced' (changed a card
        in place), 'shown', 'queued' or 'silent' (do not disturb, or a quiet
        one: the history only)."""
        old = self.find(replaces_id) if replaces_id else None
        if old is None and note.tag:
            old = next((n for n in self.shown + self.waiting
                        if n.tag == note.tag and n.app == note.app), None)
        if old is not None:
            note.id = old.id
            for group in (self.shown, self.waiting):
                if old in group:
                    group[group.index(old)] = note
            self.record(note)
            return "replaced" if note in self.shown else "queued"
        if not replaces_id and note.quiet:
            # sent again quietly by a sender that lost our id (KiteOS Phone
            # after a sign-out, while the list was kept): the row it already
            # has, not a second one
            body = plain_text(note.body)
            same = next((r for r in self.past if r.get("app_name") == note.app
                         and r.get("summary") == note.summary and r.get("body") == body), None)
            if same is not None:
                replaces_id = same["id"]
        past = self.past_record(replaces_id) if replaces_id else None
        if replaces_id and (past is None or past.get("app_name") == note.app):
            note.id = replaces_id             # the specification: answer with the same id
            self.last_id = max(self.last_id, replaces_id)
        else:
            # no id asked for, or one that is now another app's notification
            # in the list (the sender kept it from before the shell started
            # again, and the numbers began anew): a new one, so the other
            # notification stays in the list (found 2026-12-08)
            note.id = self.new_id()
        self.record(note)
        if (note.quiet or self.dnd and not note.answer) and note.urgency < CRITICAL:
            return "silent"
        if len(self.shown) < self.show_max:
            self.shown.append(note)
            return "shown"
        if note.urgency < CRITICAL and self.burst:
            folded = self.fold(note)
            if folded:
                return folded
        if note.urgency >= CRITICAL:          # ahead of the ordinary ones that wait
            pos = next((i for i, n in enumerate(self.waiting) if n.urgency < CRITICAL),
                       len(self.waiting))
            self.waiting.insert(pos, note)
        else:
            self.waiting.append(note)
        return "queued"

    def fold(self, note):
        """A burst (A2-20): NOTE would wait while others of its app wait (or
        a summary of them is up): they become one summary card. Returns
        'summarised' (a summary on screen changed), 'queued' (folded into
        one that waits) or None (not a burst)."""
        self.absorbed, self.summary = [], None
        key = burst_key(note)
        if not key:
            return None
        summary = next((n for n in self.shown + self.waiting if n.count and burst_key(n) == key), None)
        if summary is None:
            same = [n for n in self.waiting if not n.count and n.urgency < CRITICAL and burst_key(n) == key]
            if len(same) + 1 < self.burst:
                return None
            summary = Note(app=note.app, icon=note.icon, desktop_entry=note.desktop_entry, transient=True)
            summary.id = self.new_id()
            where = self.waiting.index(same[0])
            for n in same:
                self.waiting.remove(n)
                summary.members.append(n.id)
                self.absorbed.append(n.id)
            self.waiting.insert(min(where, len(self.waiting)), summary)
        summary.members.append(note.id)
        self.absorbed.append(note.id)
        summary.count = len(summary.members)
        summary.summary = summary_text(summary.count, note.app)
        summary.body = note.summary or plain_text(note.body)
        summary.time = note.time
        self.summary = summary
        return "summarised" if summary in self.shown else "queued"

    def first_to_go(self):
        """The note that leaves the screen (it stays in the list) while they
        are too tall together: the oldest ordinary one, else the oldest;
        never the newest (None: there is only that)."""
        if len(self.shown) < 2:
            return None
        older = self.shown[:-1]
        return next((n for n in older if n.urgency < CRITICAL), older[0])

    def close(self, note_id):
        """Take a notification off the screen (or out of the queue):
        (the note or None, the notes that now move from the queue to the screen)."""
        note = self.find(note_id)
        if note is None:
            return None, []
        if note in self.waiting:
            self.waiting.remove(note)
            return note, []
        self.shown.remove(note)
        promoted = []
        while self.waiting and len(self.shown) < self.show_max and not self.full:
            nxt = self.waiting.pop(0)
            self.shown.append(nxt)
            promoted.append(nxt)
        return note, promoted

    def record(self, note):
        """Into the history, newest first by time: a notification that
        happened earlier (x-kite-time) goes below the newer ones."""
        if note.transient:
            return
        rec = note.record()
        if note.quiet:
            # the same one sent again (KiteOS Phone connecting again): read it stays
            old = self.past_record(note.id)
            rec["read"] = bool(old and old.get("read") and old.get("summary") == rec["summary"]
                               and old.get("body") == rec["body"])
        self.forget(note.id)
        at = next((i for i, r in enumerate(self.past) if r.get("time", 0) <= rec["time"]), len(self.past))
        if len(self.past) == self.past.maxlen:
            if at == len(self.past):
                return                        # older than all that is kept
            self.past.pop()
        self.past.insert(at, rec)

    def forget_many(self, ids):
        ids = set(ids)
        kept = [r for r in self.past if r["id"] not in ids]
        changed = len(kept) != len(self.past)
        self.past = deque(kept, maxlen=self.past.maxlen)
        return changed

    def forget(self, note_id):
        kept = [r for r in self.past if r["id"] != note_id]
        changed = len(kept) != len(self.past)
        self.past = deque(kept, maxlen=self.past.maxlen)
        return changed

    def past_record(self, note_id):
        """The history's record of NOTE_ID (the store's own dict) or None."""
        return next((r for r in self.past if r["id"] == note_id), None)

    def mark_opened(self, note_id):
        """NOTE_ID was opened: it stays in the history, read. Whether that
        changed anything."""
        rec = self.past_record(note_id)
        if rec is None or rec.get("opened"):
            return False
        rec["opened"] = rec["read"] = True
        return True

    def mark_read(self, ids):
        """IDS are read; whether that changed anything."""
        ids = set(ids)
        unread = [r for r in self.past if r["id"] in ids and is_unread(r)]
        for rec in unread:
            rec["read"] = True
        return bool(unread)

    def clear(self):
        self.past.clear()

    def restore(self, records):
        """The list as saved (newest first): taken in, and new ids go on
        from the highest of them so that none is given twice."""
        self.past = deque(records[:self.past.maxlen], maxlen=self.past.maxlen)
        self.last_id = max([self.last_id] + [r["id"] for r in self.past])

    def history(self):
        return [dict(r) for r in self.past]


def load_dnd(path=STATE_FILE):
    try:
        with open(path) as f:
            return bool(json.load(f).get("do-not-disturb", False))
    except (OSError, ValueError, AttributeError):
        return False


def save_dnd(on, path=STATE_FILE):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w") as f:
            json.dump({"do-not-disturb": bool(on)}, f)
        os.replace(path + ".tmp", path)
    except OSError as e:
        print("kiteshell.notify: cannot save: %s" % e, file=sys.stderr)


def saved_form(record):
    """A history record as the list file keeps it (no pixbuf; its picture
    is the file "picture" names)."""
    out = {key: record.get(key) for key in SAVED if record.get(key) not in (None, "")}
    out["actions"] = [list(pair) for pair in record.get("actions") or []]
    if not (record.get("reply") or {}).get("lasting"):
        out.pop("reply", None)                      # nobody will be there to take an answer
    return out


def from_saved(item):
    """A record of the list file as the history has it, or None for one
    that is not one."""
    if not isinstance(item, dict):
        return None
    note_id = item.get("id")
    if not isinstance(note_id, int) or isinstance(note_id, bool) or not 0 < note_id <= 0xFFFFFFFF:
        return None

    def text(key):
        value = item.get(key)
        return value if isinstance(value, str) else ""
    reply = item.get("reply")
    reply = {"hint": str(reply.get("hint") or ""), "send": str(reply.get("send") or ""), "lasting": True} \
        if isinstance(reply, dict) and reply.get("lasting") is True else None
    actions = []
    for pair in item.get("actions") or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(v, str) for v in pair):
            actions.append((pair[0], pair[1]))
    when = item.get("time")
    urgency = item.get("urgency")
    rec = {"id": note_id, "app_name": text("app_name"), "app_icon": text("app_icon"),
           "summary": text("summary"), "body": text("body"),
           "markup": text("markup") or escape(text("body"), quote=False),
           "time": float(when) if isinstance(when, (int, float)) and not isinstance(when, bool) else 0.0,
           "actions": actions, "image": text("image") or None, "pixbuf": None,
           "desktop_entry": text("desktop_entry"),
           "urgency": urgency if urgency in (LOW, NORMAL, CRITICAL) else NORMAL,
           "file": text("file"), "picture": text("picture"),
           "address": text("address") if WEB_ADDRESS.fullmatch(text("address")) else "",
           "read": item.get("read") is True, "opened": item.get("opened") is True,
           "resident": item.get("resident") is True}
    if item.get("private") is True:
        rec["private"] = True
    if reply:
        rec["reply"] = reply
    rec["app"], rec["icon"] = rec["app_name"], rec["image"] or rec["app_icon"]
    return rec


def load_list(path=LIST_FILE, keep=HISTORY_KEEP):
    """The saved list, newest first ([] when there is none or it cannot
    be read)."""
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    items = data.get("notes") if isinstance(data, dict) else None
    out, seen = [], set()
    for item in items if isinstance(items, list) else []:
        rec = from_saved(item)
        if rec is not None and rec["id"] not in seen:
            seen.add(rec["id"])
            out.append(rec)
    return out[:keep]


def save_list(records, path=LIST_FILE):
    """Write RECORDS (the history, newest first), readable by the user alone."""
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"version": 1, "notes": [saved_form(r) for r in records]}, f)
        os.replace(tmp, path)
        return True
    except OSError as e:
        print("kiteshell.notify: cannot save the list: %s" % e, file=sys.stderr)
        return False


def tidy_pictures(records, folder=PICTURE_DIR):
    """Remove the kept pictures no record in the list names any more."""
    wanted = {r.get("picture") for r in records if r.get("picture")}
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        path = os.path.join(folder, name)
        if path not in wanted and name.endswith(".png"):
            try:
                os.unlink(path)
            except OSError:
                pass


# ---------------------------------------------------------------- server --

INTERFACE_XML = """
<node>
  <interface name="org.freedesktop.Notifications">
    <method name="Notify">
      <arg type="s" name="app_name" direction="in"/>
      <arg type="u" name="replaces_id" direction="in"/>
      <arg type="s" name="app_icon" direction="in"/>
      <arg type="s" name="summary" direction="in"/>
      <arg type="s" name="body" direction="in"/>
      <arg type="as" name="actions" direction="in"/>
      <arg type="a{sv}" name="hints" direction="in"/>
      <arg type="i" name="expire_timeout" direction="in"/>
      <arg type="u" name="id" direction="out"/>
    </method>
    <method name="CloseNotification">
      <arg type="u" name="id" direction="in"/>
    </method>
    <method name="GetCapabilities">
      <arg type="as" name="capabilities" direction="out"/>
    </method>
    <method name="GetServerInformation">
      <arg type="s" name="name" direction="out"/>
      <arg type="s" name="vendor" direction="out"/>
      <arg type="s" name="version" direction="out"/>
      <arg type="s" name="spec_version" direction="out"/>
    </method>
    <signal name="NotificationClosed">
      <arg type="u" name="id"/>
      <arg type="u" name="reason"/>
    </signal>
    <signal name="ActionInvoked">
      <arg type="u" name="id"/>
      <arg type="s" name="action_key"/>
    </signal>
    <signal name="NotificationReplied">
      <arg type="u" name="id"/>
      <arg type="s" name="text"/>
    </signal>
  </interface>
</node>
"""

_server = None
_css_loaded = False


def swipe_outcome(dx, dy, at_top, width=CARD_WIDTH):
    """What a card swiped by (DX, DY) px does when let go: "away" (closed,
    kept in the list: up, the tablet layout's cards only), "dismiss" (out of
    the list: sideways, a third of its width), or None (it comes back)."""
    if abs(dx) >= max(TOP_SWIPE, width / 3.0) and abs(dx) > abs(dy):
        return "dismiss"
    if at_top and dy <= -TOP_SWIPE and abs(dy) >= abs(dx):
        return "away"
    return None


def at_top():
    """Do the cards come down from the top (the tablet layout)?"""
    try:
        from . import tabletlayout
        return tabletlayout.active()
    except Exception:
        return False


def fullscreen_in_front():
    """Is the window in front full screen? (False when the compositor
    cannot say.)"""
    try:
        from . import wf
        front = wf.views()
    except Exception:
        return False
    return bool(front) and bool(front[0].get("fullscreen")) and not front[0].get("minimized")


def server():
    return _server


def history():
    return _server.history() if _server is not None else []


def dismiss(note_id):
    if _server is not None:
        _server.dismiss(note_id)


def mark_read(ids):
    if _server is not None:
        _server.mark_read(ids)


def clear_history():
    if _server is not None:
        _server.clear_history()


def invoke(note_id, key="default"):
    if _server is not None:
        _server.invoke(note_id, key)


def connect_history_changed(callback):
    """CALLBACK(server) after every change of the history; a handler id, or
    0 before start(app)."""
    if _server is None:
        return 0
    return _server.connect("history-changed", callback)


def _make_server(app):
    """The GTK half, built on first use so that the data code above can be
    imported (and tested) without a screen."""
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, GtkLayerShell, Pango
    import cairo

    def load_css():
        """The shell loads notify.css too; twice is harmless."""
        global _css_loaded
        if _css_loaded:
            return
        _css_loaded = True
        path = os.path.join(SHARE, "notify.css")
        if not os.path.exists(path):
            return
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except GLib.Error as e:
            print("kiteshell.notify: %s" % e.message, file=sys.stderr)
            return
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def hint(hints, *names):
        """The first of NAMES in the a{sv} HINTS, as a GVariant, or None."""
        for name in names:
            value = hints.lookup_value(name, None)
            if value is not None:
                return value
        return None

    def hint_text(hints, *names):
        value = hint(hints, *names)
        return value.get_string() if value is not None and value.is_of_type(GLib.VariantType("s")) else ""

    def hint_bool(hints, name):
        value = hint(hints, name)
        if value is None:
            return False
        if value.is_of_type(GLib.VariantType("b")):
            return value.get_boolean()
        try:
            return bool(value.unpack())
        except Exception:
            return False

    def hint_number(hints, name):
        value = hint(hints, name)
        if value is None:
            return None
        try:
            return int(value.unpack())
        except (TypeError, ValueError):
            return None

    def hint_time(hints):
        """x-kite-time as Unix seconds, or None (no hint, nonsense, or later
        than now: then it is now)."""
        value = hint(hints, TIME_HINT)
        try:
            when = float(value.unpack()) if value is not None else None
        except (TypeError, ValueError):
            return None
        if when is None or when != when or when <= 0:
            return None
        return min(when, time.time())

    def hint_image(hints):
        """image-data (iiibiiay): the fields with the pixels as GLib.Bytes, or
        None. The pixels are not copied into Python."""
        value = hint(hints, "image-data", "image_data", "icon_data")
        if value is None or not value.is_of_type(GLib.VariantType("(iiibiiay)")):
            return None
        width, height, rowstride = (value.get_child_value(i).get_int32() for i in range(3))
        has_alpha = value.get_child_value(3).get_boolean()
        bits, channels = (value.get_child_value(i).get_int32() for i in (4, 5))
        data = value.get_child_value(6).get_data_as_bytes()
        if not image_ok(width, height, rowstride, has_alpha, bits, channels, data.get_size()):
            return None
        return (data, has_alpha, bits, width, height, rowstride)

    def fit(pixbuf, size):
        """PIXBUF scaled down to fit SIZE x SIZE (never up)."""
        w, h = pixbuf.get_width(), pixbuf.get_height()
        if w <= size and h <= size:
            return pixbuf
        ratio = min(size / w, size / h)
        return pixbuf.scale_simple(max(1, int(w * ratio)), max(1, int(h * ratio)),
                                   GdkPixbuf.InterpType.BILINEAR)

    def history_pixbuf(image):
        """An image-data hint as a small pixbuf of its own for the history
        (the sender's pixels are not kept)."""
        data, has_alpha, bits, width, height, rowstride = image
        try:
            pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(data, GdkPixbuf.Colorspace.RGB, has_alpha,
                                                     bits, width, height, rowstride)
        except (GLib.Error, TypeError):
            return None
        small = fit(pixbuf, 2 * IMAGE)
        return small.copy() if small is pixbuf else small

    def passing_pixbuf(image_path):
        """The picture of a notification whose file will not stay (a phone
        contact's photo goes when the notification closes), small, for the
        history; None for a file that stays, or no picture."""
        path = icon_path(image_path)
        if path is None or not temporary(path) or not os.path.isfile(path):
            return None
        try:
            return GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 2 * IMAGE, 2 * IMAGE, True)
        except GLib.Error:
            return None

    class Buttons(Gtk.Box):
        """A card's buttons: their words end in "…" rather than make the card
        wider than CARD_WIDTH."""

        def do_get_preferred_width(self):
            least, natural = Gtk.Box.do_get_preferred_width(self)
            return least, max(least, min(natural, CARD_WIDTH - 2 * 14))

    class Card:
        """One notification on screen."""

        def __init__(self, owner, note):
            self.owner = owner
            self.note = note
            self.timer = 0
            self.deadline = 0.0
            self.left = None                  # ms left while paused
            from . import motion
            self.revealer = Gtk.Revealer(transition_type=motion.revealer(Gtk.RevealerTransitionType.SLIDE_UP),
                                         transition_duration=ANIMATE_MS)
            self.event = Gtk.EventBox()
            self.event.set_visible_window(False)
            self.event.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
                                  | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
            self.event.connect("enter-notify-event", self.on_enter)
            self.event.connect("leave-notify-event", self.on_leave)
            self.event.connect("button-release-event", self.on_click)
            self.revealer.add(self.event)
            self.answer = None                # the field, while an answer is typed
            self.swiped = False
            self.swipe = Gtk.GestureDrag.new(self.event)
            self.swipe.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            self.swipe.connect("drag-begin", self.on_swipe_begin)
            self.swipe.connect("drag-update", self.on_swipe_update)
            self.swipe.connect("drag-end", self.on_swipe_end)
            self.fill()

        # ---- what it shows ----
        def picture(self, scale):
            """The large picture: image-data, image-path, else the app's icon."""
            note = self.note
            pixbuf = None
            if note.image is not None:
                data, has_alpha, bits, width, height, rowstride = note.image
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(data, GdkPixbuf.Colorspace.RGB, has_alpha,
                                                             bits, width, height, rowstride)
                except (GLib.Error, TypeError):
                    pixbuf = None
            if note.count:
                return None                   # a burst card: the app's icon in its head is enough
            for source in (note.image_path, note.icon):
                if pixbuf is not None or not source:
                    continue
                path = icon_path(source)
                if path is not None:
                    try:
                        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, IMAGE * scale, IMAGE * scale, True)
                    except GLib.Error:
                        pixbuf = None
                elif Gtk.IconTheme.get_default().has_icon(source):
                    image = Gtk.Image.new_from_icon_name(source, Gtk.IconSize.DIALOG)
                    image.set_pixel_size(IMAGE if not source.endswith("-symbolic") else 32)
                    return image
            if pixbuf is None:
                return None
            pixbuf = fit(pixbuf, IMAGE * scale)
            return Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None))

        def fill(self):
            note = self.note
            typed = self.answer.entry.get_text() if self.answer is not None else None
            had = typed is not None and self.owner.win is not None and self.owner.win.is_active()
            self.answer = None
            old = self.event.get_child()
            if old is not None:
                self.event.remove(old)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            card.set_size_request(CARD_WIDTH, -1)
            ctx = card.get_style_context()
            ctx.add_class("card")
            if note.urgency >= CRITICAL:
                ctx.add_class("critical")

            # Who it is from, and the button that closes it.
            info = None
            if note.desktop_entry:
                try:
                    info = Gio.DesktopAppInfo.new(note.desktop_entry + ".desktop")
                except TypeError:
                    info = None
            head = Gtk.Box(spacing=8)
            head.get_style_context().add_class("head")
            gicon = app_gicon(note.app, note.desktop_entry, note.icon)
            small = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.MENU) if gicon is not None else \
                Gtk.Image.new_from_icon_name("preferences-system-notifications-symbolic", Gtk.IconSize.MENU)
            small.set_pixel_size(16)
            small.get_style_context().add_class("app-icon")
            head.pack_start(small, False, False, 0)
            name = note.app or (info.get_display_name() if info is not None else "") or "Notification"
            # A long app name is cut, never widens the card (A2-8): a small
            # natural width, the card's fixed one decides.
            who = Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END, max_width_chars=1)
            who.get_style_context().add_class("app")
            from . import tips
            tips.when_cut(who, who)
            head.pack_start(who, True, True, 0)
            close = Gtk.Button(relief=Gtk.ReliefStyle.NONE, valign=Gtk.Align.CENTER, can_focus=False)
            close.add(Gtk.Image.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU))
            close.get_style_context().add_class("close")
            close.set_tooltip_text("Close")
            close.connect("clicked", lambda *_: self.owner.close(note.id, DISMISSED))
            head.pack_end(close, False, False, 0)
            card.pack_start(head, False, False, 0)

            body = Gtk.Box(spacing=12)
            picture = self.picture(self.revealer.get_scale_factor())
            if picture is not None:
                picture.set_valign(Gtk.Align.START)
                body.pack_start(picture, False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
            width = CARD_WIDTH - 2 * 14 - (IMAGE + 12 if picture is not None else 0)
            if note.summary:
                summary = self.label(note.summary, 2, width)
                summary.set_xalign(text_xalign(note.summary))
                summary.get_style_context().add_class("summary")
                text.pack_start(summary, False, False, 0)
            if note.body:
                markup, lines = few_lines(clean_markup(note.body))
                words = self.label("", lines, width)
                try:
                    # Pango checks it; links are the label's own, unknown to Pango.
                    Pango.parse_markup(LINK_TAG.sub("", markup), -1, "\0")
                    words.set_markup(markup)
                except GLib.Error:
                    words.set_text(plain_text(note.body))
                words.set_xalign(text_xalign(plain_text(note.body)))
                words.get_style_context().add_class("body")
                words.connect("activate-link", self.on_link)
                text.pack_start(words, False, False, 0)
            body.pack_start(text, True, True, 0)
            card.pack_start(body, False, False, 0)

            if note.value is not None:
                bar = Gtk.ProgressBar(fraction=max(0, min(100, note.value)) / 100.0)
                card.pack_start(bar, False, False, 0)

            _default, others = parse_actions(note.actions)
            self.row = None
            if others or note.reply is not None:
                row = self.row = Buttons(spacing=8, halign=Gtk.Align.END)
                row.get_style_context().add_class("actions")
                if note.reply is not None:
                    button = Gtk.Button(label="Reply", can_focus=False)
                    button.get_style_context().add_class("pill")
                    button.get_style_context().add_class("action")
                    # (after the click: the button is hidden by it, and the card took the rest for a click of its own)
                    button.connect("clicked", lambda _b: GLib.idle_add(self.start_reply, self.owner.drafts.get(note.id, "")))
                    row.pack_start(button, False, False, 0)
                for key, text_ in others:
                    button = Gtk.Button(can_focus=False)
                    lab = Gtk.Label(label=text_, ellipsize=Pango.EllipsizeMode.END, max_width_chars=16)
                    button.add(lab)
                    tips.when_cut(button, lab)
                    button.get_style_context().add_class("pill")
                    button.get_style_context().add_class("action")
                    button.connect("clicked", lambda _b, k=key: self.owner.invoke(note.id, k))
                    row.pack_start(button, False, False, 0)
                card.pack_start(row, False, False, 0)
            card.show_all()
            self.event.add(card)
            self.card = card
            if typed is not None:
                if note.reply is not None:
                    # The next message came while the answer to the last is typed. The keyboard only if the card
                    # still had it: somebody may be typing elsewhere by now, a password even.
                    self.start_reply(typed, had)
                else:
                    self.owner.typing(False)

        # ---- an answer ----
        def start_reply(self, text="", keys=True):
            """The field in the buttons' place, with the keyboard (KEYS). No
            time runs for this card until it is sent or given up."""
            from . import replybox
            note = self.note
            if self.answer is not None or self.owner.cards.get(note.id) is not self:
                return
            self.stop_timer()
            self.answer = replybox.make(note.reply, note.summary, text, lambda said: self.owner.reply(note.id, said),
                                        self.stop_reply)
            self.row.hide()
            self.card.pack_start(self.answer, False, False, 0)
            self.answer.show_all()
            if keys:
                self.owner.typing(True)
                self.answer.entry.grab_focus_without_selecting()

        def stop_reply(self):
            """Given up (Escape): the buttons again."""
            answer, self.answer = self.answer, None
            if answer is None:
                return
            self.owner.drafts.pop(self.note.id, None)
            answer.destroy()
            self.row.show()
            self.owner.typing(False)
            self.start_timer()

        @staticmethod
        def label(text, lines, width):
            from . import tips
            lab = tips.long_words(Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, lines=lines))
            # A wrapping label asks for the width of its whole text unless it
            # is told how wide it will be.
            lab.set_size_request(width, -1)
            lab.set_max_width_chars(1)
            return lab

        def on_link(self, _label, uri):
            try:
                # The app opening it runs in a scope of its own (kiteshell.appscope).
                Gio.AppInfo.launch_default_for_uri(uri, appscope.launch_context())
            except GLib.Error as e:
                print("kiteshell.notify: %s" % e.message, file=sys.stderr)
            return True

        # ---- its time ----
        def start_timer(self, ms=None):
            self.stop_timer()
            ms = self.note.timeout if ms is None else ms
            if ms is None or self.answer is not None:
                return
            if self.owner.paused:
                self.left = ms
                return
            self.deadline = time.monotonic() + ms / 1000.0
            self.timer = GLib.timeout_add(ms, self.on_time)

        def stop_timer(self):
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0
            self.left = None

        def pause(self):
            if self.timer:
                left = max(0, int((self.deadline - time.monotonic()) * 1000))
                self.stop_timer()
                self.left = left

        def resume(self):
            if self.left is not None:
                left, self.left = self.left, None
                self.start_timer(max(MIN_MS, left))

        def on_time(self):
            self.timer = 0
            self.owner.close(self.note.id, EXPIRED)
            return False

        # ---- the pointer ----
        def on_enter(self, _w, event):
            if event.detail != Gdk.NotifyType.INFERIOR:
                self.owner.pause(True)
            return False

        def on_leave(self, _w, event):
            if event.detail != Gdk.NotifyType.INFERIOR:
                self.owner.pause(False)
            return False

        # ---- a finger swipes it away (the tablet layout's cards up, any sideways) ----
        def on_swipe_begin(self, _g, _x, _y):
            self.swiped = False

        def on_swipe_update(self, gesture, dx, dy):
            if not self.swiped:
                if max(abs(dx), abs(dy)) < 12:
                    return
                if abs(dy) > abs(dx) and (dy > 0 or not at_top()):
                    return                          # down (or up at the bottom): not a swipe
                self.swiped = True
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                self.owner.pause(True)
            child = self.event.get_child()
            if child is None:
                return
            width = max(1, child.get_allocated_width())
            if abs(dx) >= abs(dy):
                child.set_margin_start(int(max(0, dx)))
                child.set_margin_end(int(max(0, -dx)))
                child.set_opacity(max(0.15, 1.0 - abs(dx) / float(width)))
            else:
                child.set_opacity(max(0.15, 1.0 + dy / float(TOP_SWIPE * 3)))

        def on_swipe_end(self, _g, dx, dy):
            if not self.swiped:
                return
            self.owner.pause(False)
            child = self.event.get_child()
            outcome = swipe_outcome(dx, dy, at_top(),
                                    child.get_allocated_width() if child is not None else CARD_WIDTH)
            if outcome == "dismiss":
                self.owner.dismiss(self.note.id)
            elif outcome == "away":
                self.owner.close(self.note.id, EXPIRED)     # off the screen, still in the list
            elif child is not None:
                child.set_margin_start(0)
                child.set_margin_end(0)
                child.set_opacity(1.0)

        def on_click(self, _w, event):
            if self.swiped:
                self.swiped = False
                return True                         # the end of a swipe, not a click
            under = Gtk.get_event_widget(event)
            while under is not None and under is not self.event:
                if isinstance(under, (Gtk.Button, Gtk.Entry)):
                    return True                     # GTK hands a button's click on: "Mute" also opened the app
                under = under.get_parent()
            if self.answer is not None and event.button == 1:
                self.owner.typing(True)
                self.answer.entry.grab_focus_without_selecting()
                return True                         # beside the field: go on typing
            if event.button == 1:
                self.owner.invoke(self.note.id, "default")
            elif event.button in (2, 3):
                self.owner.close(self.note.id, DISMISSED)
            return True

    class Notifications(GObject.Object):
        __gsignals__ = {"history-changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

        def __init__(self, application):
            super().__init__()
            self.app = application
            self.store = Store()
            self.store.begin_ids()
            self.store.dnd = load_dnd()
            self.save_due = 0
            self.restore_list()
            self.connect("history-changed", lambda *_a: self.save_soon())
            self.apps = notifyprefs.read()          # per app on/off (notifications.conf)
            self.off = notifyprefs.switched_off(self.apps)
            self.apps_monitor = None
            self.watch_apps()
            self.cards = {}                   # id -> Card
            self.win = None
            self.room = 0                     # what a card at the right takes (step_aside)
            self.top = False                  # the cards come down from the top (the tablet layout)
            self.shading = False              # a full-screen shade is open: no cards (shade())
            self.box = None
            self.paused = False               # no card's time runs (hovered or suppressed)
            self.hovered = False              # the pointer is on a card
            self.suppressed = False           # a panel pop-up is open: cards wait unseen
            self.hide_due = 0
            self.connection = None
            self.registration = 0
            self.owner_id = 0
            self.alive = {}                   # id -> its sender: the card has gone, an answer still arrives
            self.senders = {}                 # sender -> the watch that says when it leaves the bus
            self.drafts = {}                  # id -> an answer begun on a card that went
            self.browsers = {}                # sender -> the web app its browser runs for, or ""
            self.connect("history-changed", lambda *_a: self.sweep())
            action = Gio.SimpleAction.new_stateful("do-not-disturb", None,
                                                   GLib.Variant.new_boolean(self.store.dnd))
            action.connect("activate", lambda a, _p: a.change_state(
                GLib.Variant.new_boolean(not a.get_state().get_boolean())))
            action.connect("change-state", self.on_dnd)
            application.add_action(action)
            self.serve()

        # ---- apps switched off ----
        def watch_apps(self):
            try:
                self.apps_monitor = Gio.File.new_for_path(notifyprefs.path()).monitor_file(
                    Gio.FileMonitorFlags.NONE, None)
                self.apps_monitor.set_rate_limit(200)
                self.apps_monitor.connect("changed", self.on_apps_file)
            except GLib.Error as e:
                print("kiteshell.notify: %s" % e.message, file=sys.stderr)

        def on_apps_file(self, _monitor, _file, _other, event):
            if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                         Gio.FileMonitorEvent.DELETED, Gio.FileMonitorEvent.MOVED_IN,
                         Gio.FileMonitorEvent.RENAMED):
                self.apps = notifyprefs.read()
                self.off = notifyprefs.switched_off(self.apps)

        def remember_app(self, name, icon):
            """A new app goes into notifications.conf (switched on), so
            Settings can list it."""
            apps, changed = notifyprefs.remember(self.apps, name, icon)
            if not changed:
                return
            self.apps = apps
            try:
                notifyprefs.write(apps)
            except OSError as e:
                print("kiteshell.notify: cannot save %s: %s" % (notifyprefs.path(), e), file=sys.stderr)

        # ---- D-Bus ----
        def serve(self):
            self.connection = self.app.get_dbus_connection() or Gio.bus_get_sync(Gio.BusType.SESSION, None)
            node = Gio.DBusNodeInfo.new_for_xml(INTERFACE_XML)
            self.registration = self.connection.register_object(
                OBJECT_PATH, node.interfaces[0], self.on_call, None, None)
            self.owner_id = Gio.bus_own_name_on_connection(
                self.connection, BUS_NAME, Gio.BusNameOwnerFlags.REPLACE, None,
                lambda *_: print("kiteshell.notify: another program holds %s; notifications "
                                 "go to it until it leaves" % BUS_NAME, file=sys.stderr))

        # ---- the list outlives the shell ----
        def restore_list(self):
            records = load_list()
            for rec in records:
                if rec.get("picture"):
                    try:
                        rec["pixbuf"] = GdkPixbuf.Pixbuf.new_from_file(rec["picture"])
                    except GLib.Error:
                        rec["picture"] = ""
            self.store.restore(records)
            self.store.begin_ids()

        def save_soon(self):
            if not self.save_due:
                self.save_due = GLib.timeout_add(SAVE_MS, self.save_now)

        def save_now(self):
            if self.save_due:
                GLib.source_remove(self.save_due)
                self.save_due = 0
            records = list(self.store.past)
            for rec in records:
                # image-data kept as a picture file while the note is listed
                if rec.get("pixbuf") is not None and not rec.get("picture"):
                    path = os.path.join(PICTURE_DIR, "%d-%d.png" % (rec["id"], int(rec["time"] * 1000)))
                    try:
                        os.makedirs(PICTURE_DIR, mode=0o700, exist_ok=True)
                        rec["pixbuf"].savev(path, "png", [], [])
                        os.chmod(path, 0o600)
                        rec["picture"] = path
                    except (GLib.Error, OSError) as e:
                        print("kiteshell.notify: cannot keep a picture: %s" % e, file=sys.stderr)
            if save_list(records):
                tidy_pictures(records)
            return False

        def stop(self):
            if self.save_due:
                self.save_now()
            if self.apps_monitor is not None:
                self.apps_monitor.cancel()
                self.apps_monitor = None
            if self.owner_id:
                Gio.bus_unown_name(self.owner_id)
                self.owner_id = 0
            if self.registration and self.connection is not None:
                self.connection.unregister_object(self.registration)
                self.registration = 0
            for card in self.cards.values():
                card.stop_timer()
            for watch in self.senders.values():
                Gio.bus_unwatch_name(watch)
            self.senders, self.alive = {}, {}
            if self.hide_due:
                GLib.source_remove(self.hide_due)
                self.hide_due = 0
            win, self.win, self.box = self.win, None, None
            self.cards = {}
            if win is not None:
                win.destroy()

        def on_call(self, _conn, sender, _path, _iface, method, params, invocation):
            try:
                if method == "Notify":
                    invocation.return_value(GLib.Variant("(u)", (self.notify(params, sender),)))
                elif method == "CloseNotification":
                    note_id = params.get_child_value(0).get_uint32()
                    self.close(note_id, CLOSED)
                    self.end(note_id, CLOSED)
                    invocation.return_value(None)
                elif method == "GetCapabilities":
                    invocation.return_value(GLib.Variant("(as)", (list(CAPABILITIES),)))
                elif method == "GetServerInformation":
                    invocation.return_value(GLib.Variant("(ssss)", SERVER_INFO))
                else:
                    invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)
            except Exception as e:             # one bad notification must not end the shell
                print("kiteshell.notify: %s: %s: %s" % (method, type(e).__name__, e), file=sys.stderr)
                invocation.return_dbus_error("org.freedesktop.DBus.Error.Failed", str(e))

        def is_there(self, name):
            if not name:
                return False
            try:
                return self.connection.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                                                 GLib.Variant("(s)", (name,)), None, Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
            except GLib.Error:
                return False

        def sender_of(self, note_id):
            """Its name on the bus, or "" when the list no longer knows it."""
            note = self.store.find(note_id)
            return getattr(note, "sender", "") or (self.store.past_record(note_id) or {}).get("sender") or ""

        def emit_dbus(self, name, variant, to=None):
            """To everybody on the bus, as the specification has it, or only TO one."""
            if self.connection is None:
                return
            if PAUSES and name in ("ActionInvoked", "NotificationReplied"):
                # A phone pauses apps, and what is said to everybody on the bus
                # wakes none of them (kitelife, org.kiteos.Life1).
                self.connection.call("org.kiteos.Life1", "/org/kiteos/Life1", "org.kiteos.Life1", "ThawSender",
                                     GLib.Variant("(s)", (self.sender_of(variant.unpack()[0]),)), None,
                                     Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)
            try:
                self.connection.emit_signal(to, OBJECT_PATH, BUS_NAME, name, variant)
            except GLib.Error as e:
                print("kiteshell.notify: %s" % e.message, file=sys.stderr)

        # ---- answers ----
        def keep_alive(self, note_id):
            """The card of NOTE_ID has gone or never came up. True when its
            sender is not told yet, because it takes an answer from the list; or, where the list is what people
            tap for hours (a phone), what it opens: GApplication forgets a notification it has heard the end of,
            and with it the conversation or the page a tap leads to (Do not disturb, a quiet one)."""
            rec = self.store.past_record(note_id)
            if rec is None or not (rec.get("reply") or PAUSES and rec.get("actions")) or not rec.get("sender") or finished(rec):
                return False
            sender = self.alive[note_id] = rec["sender"]
            if sender not in self.senders:
                self.senders[sender] = Gio.bus_watch_name_on_connection(
                    self.connection, sender, Gio.BusNameWatcherFlags.NONE, None, self.sender_gone)
            return True

        def end(self, note_id, reason=None):
            """Over for its sender too, if it was kept alive; it is told REASON."""
            sender = self.alive.pop(note_id, None)
            if sender is None:
                return
            if sender not in self.alive.values():
                Gio.bus_unwatch_name(self.senders.pop(sender))
            if reason is not None:
                self.emit_closed(note_id, reason)

        def sweep(self):
            """What is no longer in the list is over for its sender."""
            kept = {r["id"] for r in self.store.past}
            for note_id in [i for i in self.alive if i not in kept]:
                self.end(note_id, DISMISSED)
            for note_id in [i for i in self.drafts if i not in kept]:
                del self.drafts[note_id]

        def sender_gone(self, _bus, name):
            """The app ended: nobody takes an answer any more (the list shows no Reply)."""
            gone = [i for i, sender in self.alive.items() if sender == name]
            for note_id in gone:
                self.end(note_id)
            if gone:
                self.emit("history-changed")

        def takes_answer(self, note_id):
            note = self.store.find(note_id)
            if note is not None and not PAUSES:
                return note.reply is not None
            reply = (self.store.past_record(note_id) or {}).get("reply")
            return bool(reply and (note_id in self.alive or reply.get("lasting")))

        def reply(self, note_id, text):
            """TEXT to the sender of NOTE_ID, as an answer; whether it went."""
            text = (text or "").strip()
            if not text or not self.takes_answer(note_id):
                return False
            self.drafts.pop(note_id, None)
            note = self.store.find(note_id)
            rec = self.store.past_record(note_id) or {}
            # what somebody wrote is for the app that asked alone
            to = rec.get("sender") or getattr(note, "sender", "") or None
            if (rec.get("reply") or {}).get("lasting") and not self.is_there(to):
                to = None                   # it has another name since: it hears it as everybody does
            self.emit_dbus("NotificationReplied", GLib.Variant("(us)", (note_id, text)), to)
            if note is not None and note.resident and note_id in self.cards:
                self.cards[note_id].stop_reply()
            elif not rec.get("resident"):
                card = self.cards.get(note_id)
                if card is not None and card.answer is not None:
                    card.answer.entry.set_text("")          # sent: no draft of it is kept (close)
                self.close(note_id, DISMISSED)
                self.end(note_id, DISMISSED)
            self.opened(note_id)
            return True

        def typing(self, on):
            """The cards' window has the keyboard while an answer is typed, and
            only then: a card never takes it from the app in front. Asked for
            firmly once, then a click elsewhere takes it away again."""
            win = self.win
            if win is None or not GtkLayerShell.is_supported():
                return
            win.set_accept_focus(bool(on))
            modes = GtkLayerShell.KeyboardMode
            if not on:
                GtkLayerShell.set_keyboard_mode(win, modes.NONE)
                return
            if win.is_active():
                return
            GtkLayerShell.set_keyboard_mode(win, modes.EXCLUSIVE)

            def over(*_a):
                win.disconnect(got)
                GLib.source_remove(late)
                if any(card.answer is not None for card in self.cards.values()):
                    GtkLayerShell.set_keyboard_mode(win, modes.ON_DEMAND)
            got = win.connect("notify::is-active", over)
            late = GLib.timeout_add(1000, over)

        def notify(self, params, sender=""):
            app_name, replaces_id, app_icon, summary, body = (params.get_child_value(i) for i in range(5))
            actions = params.get_child_value(5).get_strv()
            hints = params.get_child_value(6)
            urgency = hint_number(hints, "urgency")
            body = body.get_string().strip()
            if sender and self.connection is not None and sender == self.connection.get_unique_name():
                body = escape(body, quote=False)        # the shell's own: plain words, names from outside among them
            note = Note(app=app_name.get_string(), summary=summary.get_string().strip(),
                        body=body, icon=app_icon.get_string(), actions=actions,
                        urgency=NORMAL if urgency is None else max(LOW, min(CRITICAL, urgency)),
                        expire=params.get_child_value(7).get_int32(),
                        image=hint_image(hints),
                        image_path=hint_text(hints, "image-path", "image_path"),
                        desktop_entry=hint_text(hints, "desktop-entry"),
                        resident=hint_bool(hints, "resident"), transient=hint_bool(hints, "transient"),
                        tag=hint_text(hints, "x-canonical-private-synchronous", "x-dunst-stack-tag"),
                        value=hint_number(hints, "value"), file=hint_text(hints, FILE_HINT),
                        quiet=hint_bool(hints, QUIET_HINT), when=hint_time(hints),
                        category=hint_text(hints, "category"), sender=sender or "",
                        reply_hint=hint_text(hints, "x-kde-reply-placeholder-text"),
                        reply_send=hint_text(hints, "x-kde-reply-submit-button-text"), lasting=hint_bool(hints, LASTING_HINT),
                        address=hint_text(hints, ADDRESS_HINT))
            note.private = hint_bool(hints, "x-kite-private")
            web = self.web_app(note, sender)
            if web:
                as_web_app(note, web)
            key = notifyprefs.app_key(note.app, note.desktop_entry)
            if key:
                self.remember_app(key, note.icon if note.icon and "/" not in note.icon else note.desktop_entry)
            if web and not web["notifications"]:
                return self.not_shown(replaces_id)      # switched off in Web Apps while its window is open
            if key in self.off and not note.ringing:
                return self.not_shown(replaces_id)      # switched off in Settings
            what = self.store.add(note, replaces_id.get_uint32())
            self.end(note.id)                   # (changed by its sender while it was only in the list: it is up again)
            if PAUSES:
                # Here one is up until it is read, for hours maybe: whether its sender is still there is followed from now on
                self.keep_alive(note.id)
            rec = self.store.past_record(note.id)
            if rec is not None:
                rec["pixbuf"] = history_pixbuf(note.image) if note.image is not None else \
                    passing_pixbuf(note.image_path)
            if what == "replaced":
                card = self.cards.get(note.id)
                if card is not None:
                    card.note = note
                    card.fill()
                    card.start_timer()
                else:
                    self.put(note)
            elif what == "shown":
                self.put(note)
            elif what == "summarised":
                summary = self.store.summary
                card = self.cards.get(summary.id) if summary is not None else None
                if card is not None:
                    card.note = summary
                    card.fill()
                    card.start_timer()
            elif what == "silent" and not self.keep_alive(note.id):
                # Do not disturb or a quiet one: kept in the history, and over for the sender.
                GLib.idle_add(self.emit_closed, note.id, EXPIRED)
            if what in ("summarised", "queued"):
                # Folded into a burst card: over for the sender (as with Do
                # not disturb); it is in the list.
                for note_id in self.store.absorbed:
                    if not self.keep_alive(note_id):
                        GLib.idle_add(self.emit_closed, note_id, EXPIRED)
                self.store.absorbed = []
            event = feedback_event(what, note)
            if event:
                feedback.trigger(event)        # where feedbackd runs (a buzz on a phone); else nothing
            if not note.transient:
                self.emit("history-changed")
            return note.id

        def not_shown(self, replaces_id):
            """Not shown, not kept; over for the sender. The number it gets."""
            note_id = replaces_id.get_uint32() or self.store.new_id()
            GLib.idle_add(self.emit_closed, note_id, EXPIRED)
            return note_id

        def web_app(self, note, sender):
            """The web app whose window this browser's message comes from (its record), or None. Asked once for each
            browser that comes on the bus, and only when there are web apps."""
            if not sender or not BROWSER.search(note.app + " " + note.desktop_entry) or not webapps.is_any():
                return None
            if sender not in self.browsers:
                try:
                    pid = self.connection.call_sync(
                        "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetConnectionUnixProcessID",
                        GLib.Variant("(s)", (sender,)), GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
                except (GLib.Error, AttributeError):
                    return None
                if len(self.browsers) > 50:
                    self.browsers.clear()
                self.browsers[sender] = webapps.of_pid(pid) or ""
            return webapps.engine()[2].load(self.browsers[sender][len("kite-webapp-"):])

        def emit_closed(self, note_id, reason):
            self.emit_dbus("NotificationClosed", GLib.Variant("(uu)", (note_id, reason)))
            return False

        # ---- the cards ----
        def window(self):
            if self.win is not None:
                return self.win
            load_css()
            win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False, resizable=False,
                             accept_focus=False, focus_on_map=False)
            win.set_title("KiteOS notifications")
            if GtkLayerShell.is_supported():
                GtkLayerShell.init_for_window(win)
                GtkLayerShell.set_namespace(win, NAMESPACE)
                # in front of everything, the taskbar's pop-ups too (owner,
                # 2026-12-08); show_window puts them back under a full-screen
                # app (TOP), as before
                GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
                GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.BOTTOM, True)
                GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.RIGHT, True)
                GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
            win.set_app_paintable(True)
            visual = win.get_screen().get_rgba_visual()
            if visual is not None:
                win.set_visual(visual)
            win.get_style_context().add_class("kite-notify")
            win.connect("delete-event", lambda *_: True)
            # The clear room round the stack is for the cards' soft shadows
            # (draw_shadows); only the cards take the pointer (shape).
            self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP,
                               margin_top=ROOM, margin_start=ROOM, margin_end=GAP, margin_bottom=GAP)
            self.box.connect("size-allocate", self.shape)
            # What a card's shadow looks like comes from notify.css
            # (.kite-notify .card-shadow), through a style of its own.
            path = Gtk.WidgetPath()
            path.append_type(Gtk.Window)
            path.iter_set_object_name(0, "window")
            path.iter_add_class(0, "kite-notify")
            path.append_type(Gtk.Box)
            path.iter_set_object_name(1, "box")
            path.iter_add_class(1, "card-shadow")
            self.shadow = Gtk.StyleContext()
            self.shadow.set_path(path)
            self.shadow.set_screen(win.get_screen())
            win.connect("draw", self.draw_shadows)
            self.box.show()
            win.add(self.box)
            self.win = win
            if self.room:
                self.step_aside(self.room)
            return win

        def draw_shadows(self, win, cr):
            """The soft shadow under each card, painted before the cards. A
            card sits in a revealer, which clips what it holds, so a shadow
            of the card's own would be cut off at the card's edge; this one
            follows the revealer (the part of the card that shows while it
            slides in). Painted when the window is, never on a timer."""
            if self.box is None or not Gtk.cairo_should_draw_window(cr, win.get_window()):
                return False                        # (the drop under a finger's text cursor has a window of its own)
            for revealer in self.box.get_children():
                if not revealer.get_mapped():
                    continue
                area = revealer.get_allocation()
                if area.width > 16 and area.height > 16:
                    Gtk.render_background(self.shadow, cr, area.x, area.y, area.width, area.height)
            return False

        def shape(self, *_):
            """Only the cards take the pointer; the clear room between and
            round them lets clicks through to what is under it."""
            if self.win is None or self.win.get_window() is None:
                return
            region = cairo.Region()
            for card in self.cards.values():
                if not card.revealer.get_child_revealed() and not card.revealer.get_reveal_child():
                    continue
                spot = card.event.translate_coordinates(self.win, 0, 0)
                alloc = card.event.get_allocation()
                if spot is not None and alloc.width > 1 and alloc.height > 1:
                    region.union(cairo.RectangleInt(spot[0], spot[1], alloc.width, alloc.height))
            self.win.input_shape_combine_region(region)

        def put(self, note):
            """A new card at the bottom of the stack. It comes up at once,
            in front of everything, also over an open quick settings or
            calendar (owner, 2026-12-08: it used to wait unseen until the
            pop-up closed). While the pop-up is open its time waits (start_timer)."""
            if self.shading and not self.stays_up(note):
                self.close(note.id, EXPIRED)        # in the open list already
                return
            win = self.window()
            from . import autohide
            self.place_window()
            if not self.top:
                self.box.set_margin_bottom(GAP + autohide.room())
            self.cancel_hide()
            card = Card(self, note)
            self.cards[note.id] = card
            self.box.pack_start(card.revealer, False, False, 0)
            if self.top:
                # the newest nearest the status bar, coming down from it
                self.box.reorder_child(card.revealer, 0)
                if card.revealer.get_transition_type() != Gtk.RevealerTransitionType.CROSSFADE:
                    card.revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN)
            card.revealer.show_all()
            self.show_window()
            card.revealer.set_reveal_child(True)
            card.start_timer()
            self.make_room()

        def make_room(self):
            """The oldest cards go (into the list) while the stack is taller than
            the screen, whose top cut them off."""
            from . import autohide, screens
            monitor = screens.main_monitor()
            room = monitor.get_geometry().height - autohide.taken() if monitor is not None else 600
            while sum(c.card.get_preferred_height()[1] + GAP for c in self.cards.values()) > room:
                note = self.store.first_to_go()
                if note is None:
                    return
                self.store.full = True
                self.close(note.id, EXPIRED)
                self.store.full = False

        def place_window(self):
            """Bottom right above the taskbar, or the top centre under the
            status bar (the tablet layout); changed only while no card shows."""
            top = at_top()
            if self.win is None or top == self.top:
                return
            if self.win.get_visible() and self.cards:
                return                              # not under cards on screen; the next ones
            self.top = top
            if GtkLayerShell.is_supported():
                GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.BOTTOM, not top)
                GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.RIGHT, not top)
                GtkLayerShell.set_anchor(self.win, GtkLayerShell.Edge.TOP, top)
                # no margin: the surface already starts under the status bar
                # (it keeps out of the bar's exclusive zone); the bar's height
                # on top of that put the cards 32 px too low (owner: "too far")
                GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.TOP, 0)
            for ctx in (self.win.get_style_context(),):
                (ctx.add_class if top else ctx.remove_class)("top")     # rounder, as the shades' cards
            path = self.shadow.get_path().copy()
            (path.iter_add_class if top else path.iter_remove_class)(0, "top")
            self.shadow.set_path(path)
            if top:
                self.box.set_margin_top(GAP)
                self.box.set_margin_start(ROOM)
                self.box.set_margin_end(ROOM)
                self.box.set_margin_bottom(ROOM)
            else:
                self.box.set_margin_top(ROOM)
                self.box.set_margin_start(ROOM)
                self.box.set_margin_end(GAP)
                self.box.set_margin_bottom(GAP)

        def show_window(self):
            win = self.win
            if win is None or win.get_visible():
                return
            from . import screens
            monitor = screens.main_monitor()                # where the taskbar is
            if GtkLayerShell.is_supported() and monitor is not None:
                GtkLayerShell.set_monitor(win, monitor)
            if GtkLayerShell.is_supported():
                # a full-screen app in front (a video, a game, a slide show):
                # the cards stay under it, as they always did; else in front
                # of everything. One look at the compositor, only when cards
                # come up
                GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP if fullscreen_in_front()
                                        else GtkLayerShell.Layer.OVERLAY)
            win.show()
            self.hold_bar()

        def hold_bar(self):
            """Taskbar auto-hide: the bar stays up while cards are on screen."""
            try:
                from . import autohide
                autohide.hold("toasts", bool(self.cards) and not self.suppressed and
                              self.win is not None and self.win.get_visible())
            except Exception as e:
                print("kiteshell.notify: %s" % e, file=sys.stderr)

        def stays_up(self, note):
            """One that is not put away for an open list: an alarm that rings
            (its card going would silence it), and, but for the tablet's
            shades, what the list does not keep."""
            return note.ringing or (note.transient and not note.count and not self.top)

        def shade(self, on):
            """kiteshell.popup, kiteshell.clock: a full-screen shade or the
            list of notifications opened (ON) or closed. The cards on screen
            are put away (they are in the list) and new ones go straight to
            the list until it closes."""
            self.shading = bool(on)
            if self.shading:
                for note_id in list(self.cards):
                    note = self.store.find(note_id)
                    if note is None or not self.stays_up(note):
                        self.close(note_id, EXPIRED)

        def step_aside(self, room):
            """kiteshell.popup: ROOM px at the right are taken by a card that is open there (0: none any more)."""
            self.room = room                    # (the first card of the session makes the window: window())
            if self.win is None or self.top or not GtkLayerShell.is_supported():
                return
            from . import screens
            monitor = screens.main_monitor()
            wide = monitor.get_geometry().width if monitor is not None else 0
            need = self.win.get_allocated_width() if self.win.get_visible() else CARD_WIDE
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.RIGHT, room if room + need <= wide else 0)

        def suppress(self, on):
            """kiteshell.popup: a panel pop-up opened (ON) or closed. The
            cards no longer step aside for it (owner, 2026-12-08: they stay
            in front of everything, quick settings and the calendar too);
            only their time stops while one is open, so a card is still
            there to read when it closes. One that never goes by itself
            (battery very low) goes into the list then: it lay over the
            sliders until it was closed."""
            on = bool(on)
            if on == self.suppressed:
                return
            self.suppressed = on
            for note in [n for n in self.store.shown if on and n.urgency >= CRITICAL and not n.ringing]:
                self.close(note.id, EXPIRED)
            self.set_paused()
            if not on and self.cards:
                self.show_window()

        def close(self, note_id, reason):
            note, promoted = self.store.close(note_id)
            if note is None:
                return
            card = self.cards.pop(note_id, None)
            if card is not None:
                card.stop_timer()
                if card.answer is not None:
                    typed = card.answer.entry.get_text()
                    if typed.strip():
                        self.drafts[note_id] = typed        # goes on in the list
                    card.answer = None
                    self.typing(False)
                revealer = card.revealer
                if revealer.get_mapped():
                    revealer.set_transition_type(Gtk.RevealerTransitionType.CROSSFADE)
                    revealer.set_transition_duration(100)
                    revealer.connect("notify::child-revealed", self.gone)
                    revealer.set_reveal_child(False)
                else:
                    self.drop(revealer)
            if PAUSES and reason != EXPIRED:
                self.end(note_id)                       # (it is told below)
            # (a summary card is ours, not a sender's)
            if not note.count and not (reason == EXPIRED and self.keep_alive(note_id)):
                self.emit_closed(note_id, reason)
            for nxt in promoted:
                self.put(nxt)
            if not self.cards:
                self.hovered = False
                self.set_paused()
                self.hide_soon()

        def gone(self, revealer, *_):
            """A closing card has faded out."""
            if not revealer.get_reveal_child() and not revealer.get_child_revealed():
                self.drop(revealer)

        def drop(self, revealer):
            """Take a closed card's revealer out and destroy it, once (the
            "child-revealed" notification may come again while it goes)."""
            if getattr(revealer, "kite_dropped", False):
                return
            revealer.kite_dropped = True
            try:
                revealer.disconnect_by_func(self.gone)
            except (TypeError, ValueError):
                pass                          # never connected (closed while unseen)
            parent = revealer.get_parent()
            if parent is not None:
                parent.remove(revealer)
            revealer.destroy()

        def hide_soon(self):
            """With no card left the window is hidden (its surface goes with
            it), from the main loop, never inside a card's own signal: the
            window itself is kept and used again (A2-3: destroying it from
            there destroyed cards that were still fading out)."""
            if not self.hide_due:
                self.hide_due = GLib.idle_add(self.hide_if_empty)

        def cancel_hide(self):
            if self.hide_due:
                GLib.source_remove(self.hide_due)
                self.hide_due = 0

        def hide_if_empty(self):
            self.hide_due = 0
            if self.cards or self.win is None:
                return False
            if self.box is not None:
                for revealer in self.box.get_children():
                    self.drop(revealer)
            self.hovered = False
            self.set_paused()
            self.win.hide()
            self.hold_bar()
            return False

        def invoke(self, note_id, key="default"):
            note = self.store.find(note_id)
            if note is None:
                self.invoke_past(note_id, key)
                return
            if note.count:
                # A burst card: the list, where each of them is.
                self.close(note_id, DISMISSED)
                if self.app.lookup_action("calendar") is not None:
                    GLib.idle_add(lambda: self.app.activate_action("calendar", None) and False)
                return
            if note.file and self.open_file(note.file, key):
                self.emit_dbus("ActionInvoked", GLib.Variant("(us)", (note_id, key)))
                self.close(note_id, DISMISSED)
                self.opened(note_id)
                return
            has_default, others = parse_actions(note.actions)
            acted = key != "default" or has_default
            if acted:
                self.emit_dbus("ActionInvoked", GLib.Variant("(us)", (note_id, key)))
            else:                               # as a click in the list: the app that sent it
                rec = self.store.past_record(note_id)
                if rec is not None:
                    self.start_app(rec)
            if not note.resident or not acted:
                self.close(note_id, DISMISSED)
            self.opened(note_id)                # it stays in the list (a history), read

        def invoke_past(self, note_id, key):
            """An action of a notification that is only in the history now
            (the calendar's list): the sender hears it if it still listens
            (resident and persistent senders do); "default" without such an
            action, or once its sender has finished with it, starts the
            sender's app. It stays in the history, marked opened."""
            rec = self.store.past_record(note_id)
            if rec is None:
                return
            keys = [k for k, _label in rec.get("actions", [])]
            if rec.get("file") and self.open_file(rec["file"], key):
                self.opened(note_id)
                return
            started = key == "default" and (key not in keys or finished(rec)) and self.start_app(rec)
            if key in keys and not started:
                self.emit_dbus("ActionInvoked", GLib.Variant("(us)", (note_id, key)))
            if key in keys or started:
                self.opened(note_id)
            else:
                self.mark_read([note_id])       # nothing to open: looked at

        @staticmethod
        def start_app(rec):
            """Start the app a history record names; False when it names none
            that is installed, or it does not start."""
            entry = (rec.get("desktop_entry") or "").strip()
            if not entry:
                return False
            try:
                info = Gio.DesktopAppInfo.new(entry if entry.endswith(".desktop") else entry + ".desktop")
            except TypeError:
                return False
            try:
                launch(info, rec.get("address"), appscope.launch_context(info))
            except GLib.Error as e:
                print("kiteshell.notify: %s" % e.message, file=sys.stderr)
                return False
            return True

        @staticmethod
        def open_file(path, key):
            """The x-kite-file hint's actions, done by the shell: "default"
            and "open" open the file with its app, "folder" shows it in
            Files. False for any other key (left to the sender)."""
            if key not in ("default", "open", "folder") or not path:
                return False
            if key == "folder":
                argv = ["kite-files", path] if GLib.find_program_in_path("kite-files") else \
                    ["gio", "open", os.path.dirname(path)]
                try:
                    # Files (or what gio opens) in a scope of its own, apart from the desktop.
                    appscope.spawned(GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH
                                                      | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                                                      | GLib.SpawnFlags.STDERR_TO_DEV_NULL), argv[0])
                except GLib.Error as e:
                    print("kiteshell.notify: %s" % e.message, file=sys.stderr)
                return True
            try:
                Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(),
                                                   appscope.launch_context())
            except GLib.Error as e:
                print("kiteshell.notify: %s" % e.message, file=sys.stderr)
            return True

        def dismiss_many(self, ids):
            """Several out of the history at once (an app's group in the
            list); cards still up close too."""
            for note_id in ids:
                if self.store.find(note_id) is not None:
                    self.close(note_id, DISMISSED)
            if self.store.forget_many(ids):
                self.emit("history-changed")

        def dismiss(self, note_id):
            """Out of the history; its card closes too if it is still up."""
            if self.store.find(note_id) is not None:
                self.close(note_id, DISMISSED)
            self.forget(note_id)

        def pause(self, on):
            """The pointer came onto a card (or left): no card's time runs
            while it is there."""
            self.hovered = bool(on)
            self.set_paused()

        def set_paused(self):
            on = self.hovered or self.suppressed
            if on == self.paused:
                return
            self.paused = on
            for card in self.cards.values():
                if on:
                    card.pause()
                else:
                    card.resume()

        # ---- do not disturb, history ----
        def on_dnd(self, action, value):
            action.set_state(value)
            self.store.dnd = value.get_boolean()
            save_dnd(self.store.dnd)

        def history(self):
            records = self.store.history()
            for rec in records:
                if rec.get("reply") and not self.takes_answer(rec["id"]):
                    rec["reply"] = None
            return records

        def clear_history(self):
            if self.store.past:
                self.store.clear()
                self.emit("history-changed")

        def forget(self, note_id):
            if self.store.forget(note_id):
                self.emit("history-changed")

        def mark_read(self, ids):
            """Marked as read in the list: they stay in it. A card still up
            goes as when its time is over (its buttons in the list work on)."""
            ids = list(ids)
            for note_id in ids:
                self.close(note_id, EXPIRED)
            if self.store.mark_read(ids):
                self.emit("history-changed")

        def opened(self, note_id):
            if not (self.store.past_record(note_id) or {}).get("resident"):
                self.end(note_id, DISMISSED)
            if self.store.mark_opened(note_id):
                self.emit("history-changed")

    return Notifications(app)


def start(app):
    """Called once by kite-shell after its application has started."""
    global _server
    if _server is None:
        _server = _make_server(app)
    return _server


def stop(_app=None):
    global _server
    if _server is not None:
        _server.stop()
        _server = None


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    app = Gtk.Application(application_id=os.environ.get("KITE_SHELL_APP_ID", "org.kiteos.Shell.Test.Notify"))

    def startup(a):
        a.hold()
        start(a)
    app.connect("startup", startup)
    app.connect("activate", lambda a: None)
    app.connect("shutdown", stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, app.quit)
    return app.run(argv[:1])


if __name__ == "__main__":
    sys.exit(main())
