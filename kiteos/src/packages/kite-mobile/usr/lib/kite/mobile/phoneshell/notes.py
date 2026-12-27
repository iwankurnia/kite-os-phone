"""The rules of notifications on a phone, without GTK: which ones come up over
the app, how the list is put together, what the lock screen may show, how
long ago. Records are kiteshell.notify's (its history() describes them).

On the laptop a notification stays in the list until the person takes it out
(owner, 16 December 2026). The phone keeps that; what its sender has taken
back is marked as read, so that it no longer counts."""
import time

import kitedate

LOW, NORMAL, CRITICAL = 0, 1, 2
HEADS_MS = 5000                 # a card over the app stays this long
HEADS_LONG_MS = 8000            # ... with something to press
LOCK_MAX = 4                    # apps on the lock screen
GROUP_SHOWN = 3                 # of an open group before "Show all"
CONTENT = ("show", "hide", "none")      # Settings, Notifications: on the lock screen


def key_of(record):
    """The app a notification belongs to."""
    entry = (record.get("desktop_entry") or "").strip().lower()
    if entry.endswith(".desktop"):
        entry = entry[:-8]
    return entry or (record.get("app_name") or "").strip().casefold() or "?"


def ago(when, now=None):
    """"now", "4 min", "2 h", "Tue", "14 Dec"."""
    now = time.time() if now is None else now
    gone = max(0, now - when)
    if gone < 60:
        return "now"
    if gone < 3600:
        return "%d min" % (gone // 60)
    if gone < 86400:
        return "%d h" % (gone // 3600)
    then = time.localtime(when)
    if gone < 6 * 86400:
        return time.strftime("%a", then)
    return kitedate.date(then, short=True, year=False)


def groups(records):
    """[{"key", "app", "notes": [newest first], "unread": n}], the app with
    the newest one first, urgent ones before all others."""
    found, order = {}, []
    for record in records:
        key = key_of(record)
        if key not in found:
            found[key] = {"key": key, "app": record.get("app_name") or "App", "notes": [], "unread": 0}
            order.append(key)
        found[key]["notes"].append(record)
        found[key]["unread"] += 0 if record.get("read") else 1
    out = [found[k] for k in order]

    def urgent(group):
        return any(n.get("urgency") == CRITICAL and not n.get("read") for n in group["notes"])
    return sorted(out, key=lambda g: 0 if urgent(g) else 1)      # stable: else as they came


def comes_up(urgency, dnd, locked, shade_open, fullscreen, own_front):
    """Does a notification show a card over what is open? Not over the list
    it is in, not over the lock screen (which has its own list), not from the
    app that is in front (it shows it itself), and over a full-screen video
    or in Do not disturb only when it cannot wait."""
    if locked or shade_open:
        return False
    if urgency == CRITICAL:
        return True
    return not (dnd or fullscreen or own_front or urgency == LOW)


def body_of(record, lines):
    """(the words, lines a paragraph) of a card with at most LINES of them: Pango counts them for each paragraph,
    and a text of a hundred short lines was a card taller than the screen."""
    from kiteshell.notify import few_lines
    return few_lines(record.get("body") or "", lines, 40)


def actions_of(record):
    """[(key, words)] to press, without the tap itself, and whether it takes an answer."""
    found = [(key, words) for key, words in record.get("actions") or [] if key != "default" and words]
    return found[:3], bool(record.get("reply"))


def count_words(count, one="new notification", many="new notifications"):
    return "%d %s" % (count, one if count == 1 else many)


def for_lock(records, content="hide", private=(), since=0.0):
    """What the lock screen shows: [{"app", "entry", "icon", "title", "text",
    "time", "count"}], one for each app with unread ones, newest first.
    CONTENT "hide": how many, not what. "none": nothing at all. PRIVATE: apps
    (key_of) that never show their words; so do notes sent with x-kite-private. Calls and other urgent ones say who
    they are from: a phone that hides a missed call is no use."""
    if content == "none":
        return []
    out = []
    for group in groups([r for r in records if not r.get("read") and r.get("time", 0) >= since]):
        newest = group["notes"][0]
        hidden = (content != "show" or group["key"] in private or bool(newest.get("private"))) and newest.get("urgency") != CRITICAL
        count = len(group["notes"])
        if hidden:
            title, text = count_words(count), "Unlock to read" if count == 1 else "Unlock to read them"
        else:
            title = newest.get("summary") or group["app"]
            text = newest.get("body") or (count_words(count) if count > 1 else "")
        out.append({"app": group["app"], "entry": newest.get("desktop_entry") or "", "icon": newest.get("app_icon") or "",
                    "title": title, "text": text, "time": newest.get("time", 0), "count": count,
                    "id": newest["id"], "hidden": hidden})
    return out[:LOCK_MAX]


def same_list(a, b):
    """Would two lists look the same? (Then nothing is built again.)"""
    def keys(records):
        return [(r["id"], r.get("read"), r.get("opened"), r.get("time"), r.get("summary"), r.get("body"),
                 bool(r.get("reply"))) for r in records]
    return keys(a) == keys(b)
