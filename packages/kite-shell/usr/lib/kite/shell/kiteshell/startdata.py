"""KiteOS Start's data: the arrangement in ~/.config/kite/start.json, folders,
pins, the alphabet, search and drag and drop. No GTK, no screen: tested by
tests/shell/test_start_*.py.

start.json (an older KiteOS reads it too and leaves out what it does not know):

    order     what the drawer up to 2.1.93 showed, in its order; kept up to
              date for it, and it says which apps are in no folder
    folders   {name: [desktop ids]}
    known     every app ever placed (a new one goes in its folder once)
    recent    the apps opened last, newest first
    pinned    the cards on top: desktop ids and "folder:NAME"
    foot      what the foot shows (kiteshell/startfoot.py)
    commands  the commands last run with ">" (kiteshell/startcommands.py)
    pins_made the first pins were chosen for this person (with_pins)

An older KiteOS keeps the first four and leaves out the rest as it writes: after
going back and coming again, Pinned is made as the first time.
"""
import datetime
import json
import math
import os
import re
import time
import unicodedata

from .clock import kitedate

CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                      "kite", "start.json")
COLUMNS = 5             # cards in a row of Pinned
RECENT_SHOWN = 4        # apps under Recent (owner, 2026-12-25)
# The folder of settings tools is not called "Settings": the Settings app
# sits beside it with that name (A2-12). Folders made by 2.0's first builds
# under the old name are renamed (sync_config).
SETTINGS_FOLDER = "More settings"
OLD_SETTINGS_FOLDER = "Settings"
FOLDERS = (SETTINGS_FOLDER, "System")     # what an older KiteOS made at the first run
# nm-connection-editor ("Advanced Network Configuration") opens from
# Settings > Network > Advanced instead (owner, 2026-12-21); a saved
# arrangement drops it from its folder by itself (sync_config).
HIDDEN_EXEC = {"picom", "xfce4-session-logout", "xfce4-appfinder", "kite-start", "kite-shell",
               "kite-lock", "kite-greeter", "kite-session", "nm-connection-editor"}
SETTINGS_EXEC = {"kite-bluetooth"}         # system-category apps that are really settings
INSTALLER = "kite-install.desktop"         # only the live stick has it
RECENT_KEEP = 10


# ----------------------------------------------------------------- model --


def classify(app):
    """'hidden', 'settings', 'system', 'phone' (an app on your phone, from
    KiteOS Phone: its own section) or 'app' (yours: stays loose)."""
    cats = set(app["categories"])
    if PHONE_CATEGORY in cats:
        return "phone"
    exe = os.path.basename(app.get("exec") or "")
    if exe in HIDDEN_EXEC or "Screensaver" in cats:
        return "hidden"
    if "PackageManager" in cats:
        return "app"                       # App Centre is how you get apps
    if exe in SETTINGS_EXEC or cats & {"Settings", "X-XFCE-SettingsDialog", "DesktopSettings", "HardwareSettings"}:
        return "settings"
    if cats & {"Development", "IDE", "WebBrowser", "Office", "Player", "Graphics", "Game"}:
        return "app"
    # Only the system's own tools; Utility, TextEditor and Archiving apps
    # (Calculator, password managers, archive managers, note apps) stay
    # loose, as in Windows' All apps (A2-11).
    if cats & {"System", "Monitor", "TerminalEmulator", "Core", "Mixer"}:
        return "system"
    return "app"


PHONE_CATEGORY = "X-KiteOS-Phone"


def phone_sections(apps):
    """KiteOS Phone's apps, a section per phone, under All apps (as macOS
    puts iPhone apps apart): [(title, [desktop ids])], each by name. Not
    in All apps, folders or your arrangement: the phone decides what is
    there, and they come and go with it."""
    phones = {}
    for a in apps:
        if classify(a) != "phone":
            continue
        key = a.get("phone") or ""
        phones.setdefault(key, {"name": a.get("phone_name") or "", "apps": []})["apps"].append(a)
    out = []
    for key in sorted(phones, key=lambda k: natural_key(phones[k]["name"] or k)):
        name = phones[key]["name"]
        title = "Apps on %s" % name if name else "Phone apps"
        ids = [a["id"] for a in sorted(phones[key]["apps"], key=lambda a: natural_key(a["name"]))]
        out.append((title, ids))
    return out


def visible(apps):
    return [a for a in apps if classify(a) != "hidden"]


def fkey(name):
    return "folder:" + name


def load_config(path=None):
    """What is written down; None when there is nothing, or nothing that can be
    read (that file is set aside). OSError when it is there but the disk, or its
    rights, do not let it be read: that is no first run."""
    try:
        with open(path or CONFIG, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or not (isinstance(data.get("order"), list) or isinstance(data.get("folders"), dict)):
        set_aside(path)
        return None
    return clean(data)


def set_aside(path=None):
    """A start.json that nothing can be made of becomes start.json.bad: Start
    begins afresh, and what was in it can still be looked up."""
    path = path or CONFIG
    try:
        os.replace(path, path + ".bad")
    except OSError:
        pass


def _strings(value):
    """The strings of the list VALUE, each once; [] for anything else."""
    return list(dict.fromkeys(v for v in value if isinstance(v, str) and v)) if isinstance(value, list) else []


def clean(data):
    """DATA without what does not belong in it (written by hand, or damaged):
    only strings in the lists, lists in the folders, an app in one folder."""
    out = dict(data)
    folders, placed = {}, set()
    for name, members in (data["folders"] if isinstance(data.get("folders"), dict) else {}).items():
        if name.strip() and isinstance(members, list):
            folders[name] = [i for i in _strings(members) if i not in placed and not i.startswith("folder:")]
            placed.update(folders[name])
    out["folders"] = folders
    out["order"] = [k for k in _strings(data.get("order")) if k not in placed]
    for name in ("known", "recent", "pinned", "foot", "commands"):
        if name in data:
            if isinstance(data[name], list):
                out[name] = _strings(data[name])
            else:
                del out[name]
    return out


def save_config(data, path=None):
    """Written beside it and put in its place whole. For the person's eyes only:
    the last commands are in it."""
    path = path or CONFIG
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    try:
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(data, f, indent=1)
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)                      # a full disk: no half of it stays
        except OSError:
            pass
        raise


def sync_config(cfg, apps):
    """Bring the arrangement up to date with the installed apps: new apps are
    placed (settings and system ones in their folder, the rest at the end),
    removed ones dropped, one-app folders dissolved. Never re-sorts.
    First run: nothing pinned and no folders (owner, 2026-12-26: "by default
    after fresh install no pinned apps and no app in folder"); on the live
    stick the installer is pinned."""
    shown = [a for a in visible(apps) if classify(a) != "phone"]
    ids = [a["id"] for a in shown]
    kind = {a["id"]: classify(a) for a in shown}
    if cfg is None:
        everything = sorted(shown, key=lambda a: a["name"].lower())
        return tidy({"order": [a["id"] for a in everything], "folders": {}, "known": ids, "recent": [],
                     "pinned": [i for i in ids if i == INSTALLER],
                     "pins_made": True})
    cfg = with_pins(cfg, set(ids))
    order = list(cfg.get("order", []))
    folders = {n: list(v) for n, v in cfg.get("folders", {}).items()}
    pinned = list(cfg["pinned"])
    if OLD_SETTINGS_FOLDER in folders and SETTINGS_FOLDER not in folders:
        folders[SETTINGS_FOLDER] = folders.pop(OLD_SETTINGS_FOLDER)
        order = [fkey(SETTINGS_FOLDER) if k == fkey(OLD_SETTINGS_FOLDER) else k for k in order]
    known = set(cfg.get("known", []))
    placed = {i for v in folders.values() for i in v} | {k for k in order if not k.startswith("folder:")}
    for i in ids:
        if i in placed:
            continue
        target = {"settings": SETTINGS_FOLDER, "system": "System"}.get(kind[i]) if i not in known else None
        if target and target in folders:
            folders[target].append(i)
        else:
            order.append(i)
    live = set(ids)
    order = [k for k in order if (k.startswith("folder:") and k[7:] in folders) or k in live]
    folders = {n: [i for i in v if i in live] for n, v in folders.items()}
    for n in folders:
        if fkey(n) not in order:
            order.append(fkey(n))
    # An app that is away for a moment (an update, a phone) keeps its pin.
    pinned = [k for k in pinned if not k.startswith("folder:") or k[7:] in folders]
    # A web app (kite-webapps) that has no launcher was removed, for good.
    pinned = [k for k in pinned if not k.startswith("kite-webapp-") or k in live]
    return tidy(dict(cfg, order=order, folders=folders, known=sorted(known | live), pinned=pinned,
                     recent=[i for i in cfg.get("recent", []) if i in live]))


def with_pins(cfg, have=()):
    """CFG with its list of pins. The first time (a start.json of an older
    KiteOS): the folders the person made, then the apps that led their
    arrangement, those of them in HAVE, as far as the first row has room."""
    pins = cfg.get("pinned")
    if isinstance(pins, list):
        return cfg if cfg.get("pins_made") else dict(cfg, pins_made=True)
    if cfg.get("pins_made"):
        return dict(cfg, pinned=[])
    own = [k for k in cfg.get("order", []) if k.startswith("folder:") and k[7:] in cfg.get("folders", {})
           and k[7:] not in FOLDERS + (OLD_SETTINGS_FOLDER,)]
    apps = [k for k in cfg.get("order", []) if k in have]
    return dict(cfg, pinned=own + apps[:max(0, COLUMNS - len(own))], pins_made=True)


def tidy(cfg):
    """A folder with one app left becomes that app, in the folder's place;
    an empty one goes. Its pin becomes that app's."""
    order, folders = list(cfg["order"]), dict(cfg["folders"])
    pinned = list(cfg.get("pinned", []))
    for name in list(folders):
        members = folders[name]
        if len(members) >= 2:
            continue
        pos = order.index(fkey(name)) if fkey(name) in order else len(order)
        if fkey(name) in order:
            order.remove(fkey(name))
        if members and members[0] not in order:
            order.insert(pos, members[0])
        if fkey(name) in pinned:
            at = pinned.index(fkey(name))
            pinned[at:at + 1] = [i for i in members if i not in pinned]
        del folders[name]
    return _with(cfg, order, folders, pinned)


def _with(cfg, order, folders, pinned):
    cfg = dict(cfg, order=order, folders=folders)
    if "pinned" in cfg or pinned:
        cfg["pinned"] = pinned
    return cfg


def move_item(seq, key, target, after):
    """KEY moved next to TARGET (before it, or AFTER it)."""
    out = [k for k in seq if k != key]
    if target not in out:
        return out + [key]
    pos = out.index(target) + (1 if after else 0)
    return out[:pos] + [key] + out[pos:]


def new_folder_name(folders, base="Folder"):
    if base not in folders:
        return base
    n = 2
    while "%s %d" % (base, n) in folders:
        n += 1
    return "%s %d" % (base, n)


def make_folder(cfg, app_id, target_id):
    """APP_ID dropped on TARGET_ID: a new folder with both, where the target
    was (among the pins too)."""
    folders = {n: [i for i in v if i not in (app_id, target_id)] for n, v in cfg["folders"].items()}
    name = new_folder_name(folders)
    order = [k for k in cfg["order"] if k != app_id]
    pos = order.index(target_id) if target_id in order else len(order)
    order = [k for k in order if k != target_id]
    order.insert(pos, fkey(name))
    folders[name] = [target_id, app_id]
    pinned = [fkey(name) if k == target_id else k for k in cfg.get("pinned", []) if k != app_id]
    return tidy(_with(cfg, order, folders, pinned))


def add_to_folder(cfg, name, app_id):
    folders = {n: [i for i in v if i != app_id or n == name] for n, v in cfg["folders"].items()}
    order = [k for k in cfg["order"] if k != app_id]
    if app_id not in folders.setdefault(name, []):      # there already: it keeps its place
        folders[name].append(app_id)
    if fkey(name) not in order:
        order.append(fkey(name))
    return tidy(_with(cfg, order, folders, cfg.get("pinned", [])))


def remove_from_folder(cfg, name, app_id):
    """The app leaves the folder and goes right after it in the drawer."""
    folders = dict(cfg["folders"])
    folders[name] = [i for i in folders.get(name, []) if i != app_id]
    order = list(cfg["order"])
    if app_id not in order:              # already loose as well: no second copy
        pos = order.index(fkey(name)) + 1 if fkey(name) in order else len(order)
        order.insert(pos, app_id)
    return tidy(dict(cfg, order=order, folders=folders))


def free_name(cfg, name):
    """NAME, or NAME 2, 3, ... when a folder is called that already."""
    n, free = 2, name
    while free in cfg["folders"]:
        n, free = n + 1, "%s %d" % (name, n)
    return free


def rename_folder(cfg, old, new):
    """The folder OLD called NEW; unchanged when NEW is empty or taken."""
    new = (new or "").strip()
    if old not in cfg["folders"] or not new or new == old or new in cfg["folders"]:
        return cfg
    folders = {(new if n == old else n): v for n, v in cfg["folders"].items()}
    def renamed(keys):
        return [fkey(new) if k == fkey(old) else k for k in keys]
    return _with(cfg, renamed(cfg["order"]), folders, renamed(cfg.get("pinned", [])))


def unfold(cfg, name):
    """The folder goes; its apps take its place in All apps."""
    order = list(cfg["order"])
    pos = order.index(fkey(name)) if fkey(name) in order else len(order)
    order[pos:pos + 1] = [i for i in cfg["folders"].get(name, []) if i not in order]
    folders = {n: v for n, v in cfg["folders"].items() if n != name}
    return _with(cfg, order, folders, [k for k in cfg.get("pinned", []) if k != fkey(name)])


def place_in_folder(cfg, src, name, live):
    """SRC was dropped in the folder NAME, whose order is now LIVE (SRC at its
    new place); it leaves the folder it came from."""
    order = [k for k in cfg["order"] if k != src]
    folders = {n: [i for i in v if i != src or n == name] for n, v in cfg["folders"].items()}
    members = set(folders.get(name, [])) | {src}
    folders[name] = [i for i in live if i in members]
    return tidy(dict(cfg, order=order, folders=folders))


def folder_of(cfg, app_id):
    """The folder APP_ID is in, or None."""
    return next((n for n, v in cfg["folders"].items() if app_id in v), None)


def record_use(cfg, app_id):
    """APP_ID was just opened: first in the recently used list."""
    recent = [app_id] + [i for i in cfg.get("recent", []) if i != app_id]
    return dict(cfg, recent=recent[:RECENT_KEEP])


# --------------------------------------------------------- Pinned and Recent --
def shown_pins(cfg, have):
    """The pins that can be shown: apps in HAVE and folders there are."""
    return [k for k in cfg.get("pinned", []) if (k[7:] in cfg["folders"] if k.startswith("folder:") else k in have)]


def recent(cfg, have):
    """The apps opened last, also those with a card above. (Until 2026.12.22 a pinned app was left out:
    somebody who opens what they pinned saw a list that never changed; owner, 27 December 2026.)"""
    return [i for i in cfg.get("recent", []) if i in have][:RECENT_SHOWN]


def pin(cfg, key, live=None):
    """KEY pinned: last, or where LIVE (the cards' keys as a drag left them)
    has it."""
    pins = list(cfg.get("pinned", []))
    if live is None:
        return cfg if key in pins else dict(cfg, pinned=pins + [key])
    shown = [k for k in live if k in pins or k == key]
    return dict(cfg, pinned=shown + [k for k in pins if k not in shown])


def unpin(cfg, key):
    return dict(cfg, pinned=[k for k in cfg.get("pinned", []) if k != key])


# ------------------------------------------------------------------- All Apps --
INDEX = "ABCDEFGHIJKLMNOPQRSTUVWXYZ#"
_PLAIN = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ð": "d", "ß": "s", "æ": "a", "œ": "o", "ı": "i"})


def fold(text):
    """Lower case, without accents."""
    text = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(c for c in text if not unicodedata.combining(c)).translate(_PLAIN)


def letter(name):
    """The letter an app stands under; "#" for digits, signs and other scripts."""
    first = fold(name).strip()[:1]
    return first.upper() if "a" <= first <= "z" else "#"


def alphabet(cfg, apps):
    """All Apps: [(letter, [(kind, key, name)])]. Every app but the phone's,
    pinned ones too; the apps of a folder stand in the folder, unless it is
    pinned: then it has its card above, and its apps their own rows here."""
    pinned = set(cfg.get("pinned", []))
    folders = {n: v for n, v in cfg["folders"].items() if fkey(n) not in pinned}
    inside = {i for v in folders.values() for i in v}
    rows = [("app", a["id"], a["name"]) for a in apps if classify(a) != "phone" and a["id"] not in inside]
    rows += [("folder", n, n) for n in folders]
    rows.sort(key=lambda r: (letter(r[2]) == "#", natural_key(fold(r[2])), r[1]))
    out = []
    for row in rows:
        if not out or out[-1][0] != letter(row[2]):
            out.append((letter(row[2]), []))
        out[-1][1].append(row)
    return out


HEAD_H, ROW_H = 27, 33          # px at 100 % text, to weigh the columns against each other
SPLIT_FROM = 8                  # rows a letter must save to be split over both columns


def columns(groups):
    """The letters in two columns, about as high: ([line], [line]) with a line
    ("letter", X) or an app's row. A letter stays whole unless that leaves the
    columns very uneven (sixty apps with one letter)."""
    best = None
    total = sum(HEAD_H + ROW_H * len(rows) for _l, rows in groups)
    done = 0
    for g, (_letter, rows) in enumerate(groups):
        for n in range(len(rows) + 1):
            if n == 0 and g == 0:
                continue
            if n == len(rows) and g + 1 < len(groups):
                continue                    # the next letter's n == 0
            left = done + (HEAD_H + ROW_H * n if n else 0)
            right = total - left + (HEAD_H if 0 < n < len(rows) else 0)
            cost = max(left, right) + (SPLIT_FROM * ROW_H if 0 < n < len(rows) else 0)
            if best is None or cost < best[0]:
                best = (cost, g, n)
        done += HEAD_H + ROW_H * len(rows)
    if best is None:
        return [], []
    _cost, at, n = best

    def lines(part):
        return [line for name, rows in part if rows for line in [("letter", name)] + list(rows)]
    return (lines(groups[:at] + ([(groups[at][0], groups[at][1][:n])] if n else [])),
            lines([(groups[at][0], groups[at][1][n:])] + groups[at + 1:]))


def halves(items):
    """ITEMS in two columns without letters (a phone's apps)."""
    half = -(-len(items) // 2)
    return list(items[:half]), list(items[half:])


# ------------------------------------------------------------------- the keys --
def nearest(rects, current, way):
    """The arrow keys: which of RECTS [(x, y, width, height)] lies next to
    CURRENT (an index) on the WAY "up", "down", "left" or "right"; None at the
    edge. Up and down stay in the column, left and right in the line."""
    x, y, w, h = rects[current]
    best = None
    for n, (x2, y2, w2, h2) in enumerate(rects):
        if n == current:
            continue
        if way in ("up", "down"):
            gap = y2 - (y + h) if way == "down" else y - (y2 + h2)
            if gap < -4 or x2 >= x + w or x2 + w2 <= x:
                continue
            key = (gap, abs(x2 - x))
        else:
            gap = x2 - (x + w) if way == "right" else x - (x2 + w2)
            off = abs((y2 + h2 / 2.0) - (y + h / 2.0))
            if gap < -4 or off > max(h, h2):
                continue
            key = (off, gap)
        if best is None or key < best[0]:
            best = (key, n)
    return best[1] if best else None


# -------------------------------------------------------------- times and sizes --
def ago(mtime, now=None):
    """When a file changed, short: "Just now", "5 min ago", "2h ago",
    "Yesterday", "3 days ago", "12 Dec", "Dec 2025"."""
    if not mtime:
        return ""
    now = time.time() if now is None else now
    gone = now - mtime
    then, today = time.localtime(mtime), time.localtime(now)
    if gone < 60:
        return "Just now"
    if gone < 3600:
        return "%d min ago" % (gone // 60)
    days = (datetime.date(*today[:3]) - datetime.date(*then[:3])).days
    if days == 0 or gone < 6 * 3600:
        return "%dh ago" % (gone // 3600)
    if days == 1:
        return "Yesterday"
    if days < 7:
        return "%d days ago" % days
    if then[0] == today[0]:
        return kitedate.date(then, short=True, year=False)
    return kitedate.month(then[0], then[1], short=True)


def cpu_ticks(text):
    """(busy, all) of /proc/stat's first line, as Task Manager counts them."""
    n = [int(x) for x in text.partition("\n")[0].split()[1:9]]
    return (sum(n) - n[3] - n[4], sum(n)) if len(n) >= 5 else (0, 0)


def cpu_share(before, after):
    """Per cent between two cpu_ticks; None when no time has gone by."""
    if before is None or after is None or after[1] <= before[1]:
        return None
    return max(0, min(100, int(round(100.0 * (after[0] - before[0]) / (after[1] - before[1])))))


def memory_share(text):
    """Per cent of the memory in use, from /proc/meminfo; None when unreadable."""
    found = {m.group(1): int(m.group(2)) for m in re.finditer(r"(?m)^(MemTotal|MemAvailable):\s+(\d+)", text)}
    if not found.get("MemTotal") or "MemAvailable" not in found:
        return None
    return int(round(100.0 * (found["MemTotal"] - found["MemAvailable"]) / found["MemTotal"]))


FOOT = ("downloads", "usage")
FOOT_DEFAULT = ("usage",)


def foot(cfg):
    """What the foot shows between the name and the buttons, in FOOT's order."""
    chosen = cfg.get("foot")
    return [n for n in FOOT if n in (chosen if isinstance(chosen, list) else FOOT_DEFAULT)]


def foot_with(cfg, name, on):
    return dict(cfg, foot=[n for n in FOOT if (on if n == name else n in foot(cfg))])


# ------------------------------------------------------- a question, a held key --
class Ask:
    """"Press again to ...": the second press counts only once the question has
    stood there long enough to be read, so a double click is not an answer."""
    READ_S = 0.6

    def __init__(self):
        self.since = None

    def press(self, now=None):
        """True when this press is the answer; False when it asks."""
        now = time.monotonic() if now is None else now
        if self.since is None:
            self.since = now
        return now - self.since >= self.READ_S


class Held:
    """Tells the repeats of a key that is held down from presses (GTK 3 does not)."""
    REPEAT_MS = 700         # a lift may have gone to another window: after so long it is a new press

    def __init__(self):
        self.key, self.time = None, 0

    def press(self, key, time_ms):
        """True for a repeat."""
        again = key == self.key and 0 <= time_ms - self.time < self.REPEAT_MS
        self.key, self.time = key, time_ms
        return again

    def lift(self, key):
        if key == self.key:
            self.key = None


# ---------------------------------------------------------------- notifications --
def note_key(text):
    """A desktop id or a notification's desktop-entry as one key: lower
    case, no ".desktop"."""
    text = (text or "").strip().lower()
    return text[:-len(".desktop")] if text.endswith(".desktop") else text


def note_counts(history, apps):
    """{app id: how many unread notifications it has in the list} (owner,
    2026-12-15: a badge on the apps that have notifications). HISTORY is
    notify.history(); APPS are dicts with "id" and "name". A notification
    names its app by desktop entry (a phone app's is its phone.<id>.<package>
    launcher); one without, or with an unknown one, by the app's name. One
    that was read (opened, or marked as read) stays in the list but is not
    counted."""
    from .notify import is_unread
    by_entry = {note_key(a["id"]): a["id"] for a in apps}
    by_name = {}
    for a in apps:
        name = (a.get("name") or "").strip().casefold()
        if name:
            by_name.setdefault(name, a["id"])
    counts = {}
    for rec in filter(is_unread, history):
        aid = by_entry.get(note_key(rec.get("desktop_entry"))) \
            or by_name.get((rec.get("app_name") or "").strip().casefold())
        if aid:
            counts[aid] = counts.get(aid, 0) + 1
    return counts


def badge_text(count):
    """A tile's badge: "" for none, "1".."9", "9+" (as the bell's)."""
    return "" if count <= 0 else ("9+" if count > 9 else str(count))


def natural_key(text):
    """"App 8" before "App 18" before "App 108" (A2-22): digits compare as
    numbers."""
    return [(0, int(part), "") if n % 2 else (1, 0, part)
            for n, part in enumerate(re.split(r"(\d+)", text)) if part]


def search(apps, query, settings_ids):
    """(best matches, settings) for QUERY: name starts with it, then a word of
    the name does, then the name contains it, then keywords or command."""
    q = query.strip().lower()
    if not q:
        return [], []
    ranked = []
    for a in apps:
        name = a["name"].lower()
        if name.startswith(q):
            rank = 0
        elif any(w.startswith(q) for w in name.replace("-", " ").split()):
            rank = 1
        elif q in name:
            rank = 2
        elif q in " ".join([a.get("generic", ""), " ".join(a.get("keywords", [])), a.get("exec", "")]).lower():
            rank = 3
        else:
            continue
        ranked.append((rank, natural_key(name), a["id"]))
    ids = [i for _, _, i in sorted(ranked)]
    return [i for i in ids if i not in settings_ids], [i for i in ids if i in settings_ids]


def best_of(best, settings, names, query):
    """search()'s one best match, as [id] or []: an app, but Settings and its
    like when only their name begins with the words: "se" is Settings, not the
    browser that has the letters in the middle of its name."""
    if best and settings and begins(names[settings[0]], query) and not begins(names[best[0]], query):
        return settings[:1]
    return (best + settings)[:1]


def begins(name, query):
    """Does NAME, or a word of it, begin with QUERY?"""
    q, name = query.strip().lower(), name.lower()
    return name.startswith(q) or any(w.startswith(q) for w in name.replace("-", " ").split())


def page_before(pages, app, query):
    """The page of Settings (startpages.Index.search) that Enter means before
    APP, the best app for QUERY, or None. It is when a page is called just that
    ("sound"), or when a title has the word and the app only its keywords do
    ("bluetooth"). A row of a page only when it is called just that ("proxy")
    and the app is not: "update" is not the firmware's."""
    q = query.strip().lower()
    name = "%s %s" % (app["name"].lower(), app.get("generic", "").lower())
    exact = next((p for p in pages if not p["row"] and p["title"].lower() == q), None)
    if exact is not None and app["name"].lower() != q:
        return exact
    row = next((p for p in pages if p["title"].lower() == q), None)
    if row is not None and q not in name:
        return row
    titled = any(begins(p["title"].replace("-", ""), q) for p in pages)
    return pages[0] if titled and q not in name and not pages[0]["row"] else None


def drop_zone(x, width, into_allowed):
    """Where over a tile WIDTH wide a drag at X lands: 'before', 'into' (the
    middle: make or fill a folder) or 'after'."""
    w = width or 1
    if not into_allowed:
        return "before" if x < w / 2 else "after"
    return "before" if x < w * 0.3 else ("after" if x > w * 0.7 else "into")


FOLDER_MOST = 4         # an open folder is at most so many apps across and down; past that, pages


def folder_shape(count, most_rows=FOLDER_MOST):
    """An open folder of COUNT apps, as square as it goes (owner, 2026-12-26:
    "make the popup grid more square, based on the app in folder"): (columns,
    rows, pages). Two across at least, for its name. MOST_ROWS: what the
    screen has room for."""
    count = max(1, count)
    columns = min(FOLDER_MOST, max(2, math.ceil(math.sqrt(count))))
    rows = max(1, min(FOLDER_MOST, most_rows, -(-count // columns)))
    if columns * rows < count and columns < FOLDER_MOST:        # a low screen: wider before it turns pages
        columns = FOLDER_MOST
        rows = max(1, min(most_rows, -(-count // columns)))
    return columns, rows, -(-count // (columns * rows))


def wheel_flip(total, delta, locked, step=1.0):
    """Smooth scrolling (a touchpad, a smooth wheel) turns one page per
    gesture: TOTAL is what this gesture has scrolled so far, DELTA the new
    event's. Returns (total, flip, locked): FLIP is -1, 0 or 1 pages, and
    once a page has turned the rest of the gesture is LOCKED (ignored)."""
    if locked:
        return 0.0, 0, True
    total += delta
    if abs(total) >= step:
        return 0.0, (1 if total > 0 else -1), True
    return total, 0, False
