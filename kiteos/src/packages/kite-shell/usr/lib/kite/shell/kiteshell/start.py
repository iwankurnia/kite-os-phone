"""KiteOS Start: the Start menu, an app drawer, as a part of the shell.

It opens above the Start button: a search box, your apps and folders in the
order you arranged them, and your name with the Settings and power buttons at
the bottom.
Typing searches at once: apps, Settings, and (with the indexer running)
your files by name and by what is in them, then a row that searches the web
(kiteshell/filesearch.py). Drag an app onto the middle of another tile to make
(or fill) a folder, onto its left or right edge to move it there. Right-click
an app to change its launcher (kite-launcher-editor). Settings
panels and system tools start in the Settings and System folders; new apps
of those kinds join them, any other new app goes at the end. Nothing is ever
re-sorted.

`start(app)` builds the drawer hidden and gives the shell's application two
actions:

    start           open Start, or close it when it is open
    start-search    the same, for the Search key (the search box has the focus
                    either way)

/usr/bin/kite-start calls them (`kite-shell-action start`). It closes on
Escape, on a click outside it (the taskbar and other monitors included), when
it loses the keyboard focus (another window was activated) and when one of the
panel's pop-ups opens.

How: one layer-shell surface (namespace `kite-start`, layer TOP) covers the
main screen above the taskbar and is see-through; the drawer is a card in
its bottom-left corner, 8 px from the left edge and 8 px above the taskbar.
A click on the see-through part is the "click outside". An open folder is a
card over the dimmed drawer, in the same surface.

Your arrangement lives in ~/.config/kite/start.json (the format of the X11
desktop's KiteOS Start: order, folders, known, recent).

Battery: nothing runs while it is closed. The drawer is built once and kept
(so it opens at once); Gio.AppInfoMonitor tells it about installed or removed
apps (an inotify watch GLib keeps anyway). A file search runs on a thread
150 ms after typing pauses (two questions to the index, about a millisecond
each). Opening and closing animate on the
frame clock for 140 ms and stop; a scroll bar fades 0.6 s after scrolling.

    python3 -m kiteshell.start      run it alone (testing) as the application
                                    org.kiteos.Shell.Test.Start, opened once
"""
import json
import os
import sys
import time

CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                      "kite", "start.json")
# App icons drawn once at each size and kept as PNGs: drawing ~40 SVG icons
# took half a second of every opening on the N4020.
ICON_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                          "kite-start", "icons")
DESKTOP_JSON = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                            "kite", "desktop.json")
SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
DEBUG = bool(os.environ.get("KITE_START_DEBUG"))
NAMESPACE = "kite-start"
BAR_NAMESPACE = "kite-panel"   # the taskbar's layer-shell namespace (docs/DESKTOP2.md, contracts)
COLUMNS = 5
WIDTH, HEIGHT = 580, 600
GAP = 8                  # px to the screen's left edge and to the taskbar
TILE_ROOM = 112          # px an app needs across, on a screen too narrow for COLUMNS of them
BAR = 40                 # the taskbar's height as KiteOS sets it (autohide.HEIGHT says what it is now)
SLIDE = GAP              # px the drawer travels up while it fades in (from the bar)
OPEN_MS = 140
CLOSE_MS = 100
# A click on the Start button (or the Search key) that takes the focus away
# from the open drawer closes it; the same click then asks for it again, which
# must not open it straight back: asked within this long, it stays closed.
REOPEN_S = 0.5

POWER = [
    ("system-lock-screen-symbolic", "Lock", ["kite-lock"]),
    ("weather-clear-night-symbolic", "Sleep", ["systemctl", "suspend"]),
    ("document-save-symbolic", "Hibernate", ["systemctl", "hibernate"]),
    ("system-reboot-symbolic", "Restart", ["systemctl", "reboot"]),
    ("system-shutdown-symbolic", "Shut down", ["systemctl", "poweroff"]),
    ("system-log-out-symbolic", "Sign out", None),       # the shell's own way (quick.sign_out)
]
# The folder of settings tools is not called "Settings": the Settings app
# sits beside it with that name (A2-12). Folders made by 2.0's first builds
# under the old name are renamed (sync_config).
SETTINGS_FOLDER = "More settings"
OLD_SETTINGS_FOLDER = "Settings"
FOLDERS = (SETTINGS_FOLDER, "System")     # first-run folders, in this order
# nm-connection-editor ("Advanced Network Configuration") opens from
# Settings > Network > Advanced instead (owner, 2026-12-21); a saved
# arrangement drops it from its folder by itself (sync_config).
HIDDEN_EXEC = {"picom", "xfce4-session-logout", "xfce4-appfinder", "kite-start", "kite-shell",
               "kite-lock", "kite-greeter", "kite-session", "nm-connection-editor"}
SETTINGS_EXEC = {"kite-bluetooth"}         # system-category apps that are really settings
# First run: KiteOS's favourites, installed ones only. Each entry is a list
# of desktop ids; the first one installed is taken (ours, or the XFCE app it
# replaces while ours is not there).
DEFAULT_FAVOURITES = (
    ("kite-install",),
    ("org.kiteos.Browser", "brave-browser"),                   # the phone's own browser, or Brave
    ("onlyoffice-desktopeditors",),
    ("code",),
    ("kite-files", "thunar"),
    ("kite-terminal", "xfce4-terminal"),
    ("kite-text", "org.xfce.mousepad", "mousepad"),
    ("kite-preview", "org.xfce.ristretto", "ristretto"),       # Preview: pictures and PDFs
    ("kite-apps",),
    ("kite-settings",),
)
RECENT_KEEP = 10


# --------------------------------------------------------------- picture --
def _touch(event):
    """An enter made from a finger: no hover look on Start's tiles (owner,
    2026-12-07: no hover from touch)."""
    from .taskbar import from_touch
    return from_touch(event)


def shared_avatar(size):
    """KiteOS's one account picture (kiteui.Avatar, A1-12): your picture, or
    the same default picture the login and lock screens and Settings show.
    None when the shared toolkit cannot be loaded."""
    lib = os.environ.get("KITE_UI_LIB", "/usr/lib/kite/ui")
    try:
        if os.path.isdir(lib) and lib not in sys.path:
            sys.path.append(lib)
        import kiteui
        return kiteui.Avatar(size, kiteui.avatar_file())
    except Exception as e:
        print("kiteshell.start: no shared avatar (%s)" % e, flush=True)
        return None


# ----------------------------------------------------------------- model --
# No GTK here: tested with pytest (tests/shell/test_start_*.py).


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
    try:
        with open(path or CONFIG) as f:
            data = json.load(f)
        if isinstance(data.get("order"), list) and isinstance(data.get("folders"), dict):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


def save_config(data, path=None):
    path = path or CONFIG
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def default_favourites(installed):
    """KiteOS's first-run favourites that are INSTALLED (desktop ids), in order."""
    out = []
    for choices in DEFAULT_FAVOURITES:
        for name in choices:
            if name + ".desktop" in installed:
                out.append(name + ".desktop")
                break
    return out


def sync_config(cfg, apps, favourites=None):
    """Bring the arrangement up to date with the installed apps: new apps are
    placed (settings and system ones in their folder, the rest at the end),
    removed ones dropped, one-app folders dissolved. Never re-sorts.
    First run: FAVOURITES (else KiteOS's defaults) come first, then your
    other apps, then the Settings and System folders; a favourite that is a
    settings or system app is only in All apps, not also in its folder."""
    shown = [a for a in visible(apps) if classify(a) != "phone"]
    ids = [a["id"] for a in shown]
    kind = {a["id"]: classify(a) for a in shown}
    if cfg is None:
        have = set(ids)
        if favourites is None:
            favourites = default_favourites(have)
        first = []
        for f in favourites:
            if f in have and f not in first:
                first.append(f)
        loose = sorted((a for a in shown if kind[a["id"]] == "app" and a["id"] not in first),
                       key=lambda a: a["name"].lower())
        folders = {}
        for name, k in zip(FOLDERS, ("settings", "system")):
            members = sorted((a for a in shown if kind[a["id"]] == k and a["id"] not in first),
                             key=lambda a: a["name"].lower())
            if members:
                folders[name] = [a["id"] for a in members]
        cfg = {"order": first + [a["id"] for a in loose] + [fkey(n) for n in folders],
               "folders": folders, "known": ids, "recent": []}
        return tidy(cfg)
    order = list(cfg.get("order", []))
    folders = {n: list(v) for n, v in cfg.get("folders", {}).items()}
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
    return tidy({"order": order, "folders": folders, "known": sorted(known | live),
                 "recent": [i for i in cfg.get("recent", []) if i in live]})


def tidy(cfg):
    """A folder with one app left becomes that app, in the folder's place;
    an empty one goes."""
    order, folders = list(cfg["order"]), dict(cfg["folders"])
    for name in list(folders):
        members = folders[name]
        if len(members) >= 2:
            continue
        pos = order.index(fkey(name)) if fkey(name) in order else len(order)
        if fkey(name) in order:
            order.remove(fkey(name))
        if members and members[0] not in order:
            order.insert(pos, members[0])
        del folders[name]
    return dict(cfg, order=order, folders=folders)


def grid(apps, cfg):
    """The drawer in your order: ('folder', name) or ('app', id)."""
    have = {a["id"] for a in apps}
    out = []
    for k in cfg["order"]:
        if k.startswith("folder:") and k[7:] in cfg["folders"]:
            out.append(("folder", k[7:]))
        elif k in have:
            out.append(("app", k))
    return out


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
    """APP_ID dropped on TARGET_ID: a new folder with both, where the target was."""
    folders = {n: [i for i in v if i != app_id] for n, v in cfg["folders"].items()}
    name = new_folder_name(folders)
    order = [k for k in cfg["order"] if k != app_id]
    pos = order.index(target_id) if target_id in order else len(order)
    order = [k for k in order if k != target_id]
    order.insert(pos, fkey(name))
    folders[name] = [target_id, app_id]
    return tidy(dict(cfg, order=order, folders=folders))


def add_to_folder(cfg, name, app_id):
    folders = {n: [i for i in v if i != app_id] for n, v in cfg["folders"].items()}
    order = [k for k in cfg["order"] if k != app_id]
    folders.setdefault(name, []).append(app_id)
    if fkey(name) not in order:
        order.append(fkey(name))
    return tidy(dict(cfg, order=order, folders=folders))


def remove_from_folder(cfg, name, app_id):
    """The app leaves the folder and goes right after it in the drawer."""
    folders = dict(cfg["folders"])
    folders[name] = [i for i in folders.get(name, []) if i != app_id]
    order = list(cfg["order"])
    if app_id not in order:              # already loose as well: no second copy
        pos = order.index(fkey(name)) + 1 if fkey(name) in order else len(order)
        order.insert(pos, app_id)
    return tidy(dict(cfg, order=order, folders=folders))


def rename_folder(cfg, old, new):
    """The folder OLD called NEW; unchanged when NEW is empty or taken."""
    new = (new or "").strip()
    if old not in cfg["folders"] or not new or new == old or new in cfg["folders"]:
        return cfg
    folders = {(new if n == old else n): v for n, v in cfg["folders"].items()}
    order = [fkey(new) if k == fkey(old) else k for k in cfg["order"]]
    return dict(cfg, folders=folders, order=order)


def unfold(cfg, name):
    """The folder goes; its apps take its place in All apps."""
    order = list(cfg["order"])
    pos = order.index(fkey(name)) if fkey(name) in order else len(order)
    order[pos:pos + 1] = [i for i in cfg["folders"].get(name, []) if i not in order]
    folders = {n: v for n, v in cfg["folders"].items() if n != name}
    return dict(cfg, order=order, folders=folders)


def commit_drop(cfg, src, src_folder, dest_folder, live):
    """SRC was dropped in DEST_FOLDER (None: All apps), whose order is now
    LIVE (SRC at its new place). It leaves SRC_FOLDER (None: All apps) when
    it came from elsewhere."""
    order = list(cfg["order"])
    folders = {n: list(v) for n, v in cfg["folders"].items()}
    if dest_folder is None:
        for n in folders:
            folders[n] = [i for i in folders[n] if i != src]
        known = set(order) | {src}
        order = [k for k in live if k in known]
    else:
        order = [k for k in order if k != src]
        for n in folders:
            if n != dest_folder:
                folders[n] = [i for i in folders[n] if i != src]
        members = set(folders.get(dest_folder, [])) | {src}
        folders[dest_folder] = [i for i in live if i in members]
    return tidy(dict(cfg, order=order, folders=folders))


def record_use(cfg, app_id):
    """APP_ID was just opened: first in the recently used list."""
    recent = [app_id] + [i for i in cfg.get("recent", []) if i != app_id]
    return dict(cfg, recent=recent[:RECENT_KEEP])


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


def recent_row(cfg, installed, n=COLUMNS):
    """The recently used row: the last N apps opened that are still installed."""
    return [i for i in cfg.get("recent", []) if i in installed][:n]


def natural_key(text):
    """"App 8" before "App 18" before "App 108" (A2-22): digits compare as
    numbers."""
    import re
    return [(0, int(part), "") if part.isdigit() else (1, 0, part)
            for part in re.split(r"(\d+)", text) if part]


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


def drop_zone(x, width, into_allowed):
    """Where over a tile WIDTH wide a drag at X lands: 'before', 'into' (the
    middle: make or fill a folder) or 'after'."""
    w = width or 1
    if not into_allowed:
        return "before" if x < w / 2 else "after"
    return "before" if x < w * 0.3 else ("after" if x > w * 0.7 else "into")


FOLDER_COLUMNS = 4      # an open folder is at most this many apps across ...
FOLDER_ROWS = 3         # ... and this many rows; past that, pages of that size


def folder_grid(count, columns=FOLDER_COLUMNS, rows=FOLDER_ROWS):
    """An open folder's size for COUNT apps: (columns, rows, paged). It
    grows a row at a time: 1 to 4 apps are one row of that many, 5 to 8 are
    2 rows of 4, 9 to 12 are 3 rows of 4. Past COLUMNS x ROWS it stays that
    size and turns pages of COLUMNS x ROWS (folder_pages). An empty folder
    is one cell."""
    count = max(1, count)
    need = -(-count // columns)
    return min(count, columns), min(need, rows), need > rows


def folder_pages(count, columns=FOLDER_COLUMNS, rows_per_page=FOLDER_ROWS):
    """A paged folder of COUNT apps: (pages, empty rows to add at the end so
    that the last page, too, starts at a whole page). ROWS_PER_PAGE is less
    than FOLDER_ROWS only when the drawer is too short for them all (large
    text, a small screen)."""
    columns, rows_per_page = max(1, columns), max(1, rows_per_page)
    rows = max(1, -(-count // columns))
    pages = -(-rows // rows_per_page)
    return pages, pages * rows_per_page - rows


def page_of(index, columns=FOLDER_COLUMNS, rows_per_page=FOLDER_ROWS):
    """The page the app at INDEX (0-based, in the folder's order) is on."""
    return max(0, index) // (max(1, columns) * max(1, rows_per_page))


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


def drawer_height(monitor_height, bar=BAR, gap=GAP, wanted=HEIGHT):
    """The drawer's height on a monitor this high: WANTED, or what fits."""
    return max(240, min(wanted, monitor_height - bar - 2 * gap))


def taskbar_align(path=None):
    """Where the taskbar's Start button and apps sit: 'center' (the default,
    like Windows 11) or 'left'; ~/.config/kite/desktop.json, key taskbar_align."""
    try:
        with open(path or DESKTOP_JSON) as f:
            value = json.load(f).get("taskbar_align")
    except (OSError, ValueError, AttributeError):
        value = None
    return "left" if value == "left" else "center"


def start_align():
    """Where Start opens: as the taskbar is aligned, but always in the middle
    over the tablet layout's dock (kiteshell/tabletlayout)."""
    try:
        from . import tabletlayout
        if tabletlayout.active():
            return "center"
    except Exception:
        pass
    return taskbar_align()


def drawer_size(monitor_width, gap=GAP):
    """(apps across, px wide): COLUMNS and WIDTH where the screen has room for
    them, else the whole width of a narrow one (a phone held upright)."""
    room = monitor_width - 2 * gap
    if room >= WIDTH:
        return COLUMNS, WIDTH
    return max(3, min(COLUMNS, (room - 24) // TILE_ROOM)), room


def drawer_x(align, monitor_width, width=WIDTH, gap=GAP):
    """The drawer's left edge: centred on the monitor, or GAP from the left
    edge with a left-aligned taskbar; never off the monitor."""
    if align == "left":
        x = gap
    else:
        x = (monitor_width - width) // 2
    return max(0, min(x, monitor_width - width))


def ease_out(t):
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) * (1.0 - t)


# -------------------------------------------------------------------- UI --

FOLDER_PREVIEW = 4      # a folder's icon always shows a 2x2 grid, empty cells included
MINI = 17               # px of each icon in that grid
HOLD_OPEN_MS = 700      # an app held over a folder this long opens it
BAR_HIDE_MS = 600       # the scroll bar fades this long after scrolling stops
SEARCH_HINT = "Search apps, settings and files"
FILE_ICON = 24          # px of a file's icon in the Files section of a search
FOLDER_SPACING = (8, 14)  # px between rows, columns of apps in an open folder
PAGE_MS = 200           # a folder's page turn (a cut with reduce motion)
PAGE_EDGE = 28          # px at a paged folder's top and bottom where a dragged app turns the page
PAGE_EDGE_MS = 500      # ... after being held there this long
# Clear room round an open folder for its soft shadow (GTK draws a 24 px blur
# some 40 px wide, and the shadow hangs 8 px low): top, sides, bottom. What is
# cut beyond that is under half a per cent, on the dimmed drawer.
FOLDER_ROOM = (28, 36, 44)
FOLDER_ICON = 36        # app icons in an open folder (compact tiles)
FOLDER_TILE_W = 100     # px, at least, of a tile in an open folder (wider with large text)
APP_ICON = 42
BADGE_ROOM = 8          # px either side of a tile's icon: a badge stands half out past its corner
# The pinned section title's frosted pill (owner, 2026-12-12: "make the pills
# like frosted glass", then "make the blur more and more spread"): the apps
# under it are drawn at 1/PIN_BLUR of their size, smoothed PIN_BLUR_PASSES times
# with a 3 x 3 average there, and scaled back up in two steps; PIN_BLUR_ROOM px
# round it go in too, so colours from beside it spread into it.
PIN_BLUR = 12
PIN_BLUR_PASSES = 2
PIN_BLUR_ROOM = 24
FOLDER_RADIUS = 24     # px, the open folder's corners (start.css .folder; owner: "more rounded", then 24; was 8)
# The open folder's blur spreads further than the pill's (owner, 2026-12-12: "in
# the folder the blur should more spread"): (shrink, 3 x 3 passes, room in px).
FOLDER_BLUR = (20, 3, 40)
# Opening and closing a folder (owner, 2026-12-12: "give some animation when
# open/close folder"): the card grows from FOLDER_ZOOM of its size as it fades
# in; closing is the same backwards, a little quicker. Reduce motion keeps
# only the fade.
FOLDER_OPEN_MS = 180
FOLDER_CLOSE_MS = 140
FOLDER_ZOOM = 0.92

def _box3(surface):
    """SURFACE blurred once: each pixel the average of the 3 x 3 round it (the
    edges padded), as nine shifted copies added at a ninth each."""
    import cairo
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, surface.get_width(), surface.get_height())
    oc = cairo.Context(out)
    oc.set_operator(cairo.OPERATOR_ADD)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            oc.set_source_surface(surface, dx, dy)
            oc.get_source().set_extend(cairo.EXTEND_PAD)
            oc.paint_with_alpha(1.0 / 9)
    return out


def frosted_backdrop(cr, source, x, y, width, height, radius, base=None, cache=None,
                     shrink=PIN_BLUR, passes=PIN_BLUR_PASSES, room=PIN_BLUR_ROOM):
    """Paint what SOURCE (a GTK widget) draws at (X, Y, WIDTH, HEIGHT) of it,
    blurred, into CR at (0, 0), clipped to a rectangle with RADIUS corners,
    over BASE (an (r, g, b) colour, 0-1) so the sharp content under it does
    not show through where the blurred copy is thin.
    The compositor cannot blur inside a surface, so a frosted thing over the
    surface's own content draws its blur itself. CACHE (a dict) keeps the
    blurred copy while the place and SOURCE's height stay the same, so a
    repaint with nothing moved costs one scaled paint. SHRINK, PASSES and ROOM
    set how far it spreads (the pinned title's by default)."""
    import cairo
    key = (x, y, width, height, source.get_allocated_height(), shrink, passes, room)
    mid = cache.get(key) if cache is not None else None
    if mid is None:
        small_w = max(1, -(-(width + 2 * room) // shrink))
        small_h = max(1, -(-(height + 2 * room) // shrink))
        small = cairo.ImageSurface(cairo.FORMAT_ARGB32, small_w, small_h)
        sc = cairo.Context(small)
        sc.scale(1.0 / shrink, 1.0 / shrink)
        sc.translate(-(x - room), -(y - room))
        source.draw(sc)
        for _ in range(passes):
            small = _box3(small)
        # a third of the way up first, then the rest: smoother than one bilinear step
        mid = cairo.ImageSurface(cairo.FORMAT_ARGB32, small_w * 3, small_h * 3)
        mc = cairo.Context(mid)
        mc.scale(3, 3)
        mc.set_source_surface(small, 0, 0)
        mc.get_source().set_filter(cairo.FILTER_BILINEAR)
        mc.get_source().set_extend(cairo.EXTEND_PAD)
        mc.paint()
        if cache is not None:
            cache.clear()
            cache[key] = mid
    r = max(0.0, min(radius, width / 2.0, height / 2.0))
    cr.save()
    cr.new_sub_path()
    cr.arc(width - r, r, r, -1.5708, 0)
    cr.arc(width - r, height - r, r, 0, 1.5708)
    cr.arc(r, height - r, r, 1.5708, 3.14159)
    cr.arc(r, r, r, 3.14159, 4.71239)
    cr.close_path()
    cr.clip()
    if base is not None:
        cr.set_source_rgb(*base)
        cr.paint()
    cr.translate(-room, -room)
    cr.scale(shrink / 3.0, shrink / 3.0)
    cr.set_source_surface(mid, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BILINEAR)
    cr.get_source().set_extend(cairo.EXTEND_PAD)
    cr.paint()
    cr.restore()


_start = None
_css_loaded = False


def _make_start(app):
    """The GTK half, built on first use so that the data code above can be
    imported (and tested) without a screen."""
    import hashlib
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, GtkLayerShell, Pango
    ui = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")
    if ui not in sys.path:                      # (app.py has done it, but not when Start runs alone)
        sys.path.append(ui)
    import kitetouch
    from . import appicon, filesearch, tips

    def load_css():
        """The shell loads start.css too; twice is harmless."""
        global _css_loaded
        if _css_loaded:
            return
        _css_loaded = True
        path = os.path.join(SHARE, "start.css")
        if not os.path.exists(path):
            return
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except GLib.Error as e:
            print("kiteshell.start: %s" % e.message, file=sys.stderr)
            return
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def cached_icon(theme, gicon, size, scale):
        """GICON drawn at SIZE (x SCALE), from ICON_CACHE when the icon file
        is no newer than the cached copy; None if the theme has no such icon.
        A package's files carry the time they were built, so the time the file
        was put there (ctime) counts too: an update's new drawing shows at once."""
        info = theme.lookup_by_gicon_for_scale(gicon, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
        if info is None:
            return None
        src = info.get_filename()
        path = None
        if src:
            key = hashlib.sha1(("%s|%d|%d" % (src, size, scale)).encode()).hexdigest()
            path = os.path.join(ICON_CACHE, key + ".png")
            try:
                put = os.stat(src)
                if os.path.getmtime(path) >= max(put.st_mtime, put.st_ctime):
                    return GdkPixbuf.Pixbuf.new_from_file(path)
            except (OSError, GLib.Error):
                pass
        try:
            pb = info.load_icon()
        except GLib.Error:
            return None
        if path is not None:
            try:
                os.makedirs(ICON_CACHE, exist_ok=True)
                pb.savev(path + ".tmp", "png", [], [])
                os.replace(path + ".tmp", path)
            except (OSError, GLib.Error):
                pass
        return pb

    def load_apps():
        apps, seen = [], set()
        for info in Gio.AppInfo.get_all():
            if not info.should_show() or not isinstance(info, Gio.DesktopAppInfo):
                continue
            aid = info.get_id()
            if aid in seen:
                continue
            seen.add(aid)
            apps.append({"id": aid, "name": info.get_display_name() or info.get_name(),
                         "generic": info.get_generic_name() or "",
                         "keywords": list(info.get_keywords() or []),
                         "categories": [c for c in (info.get_categories() or "").split(";") if c],
                         "exec": info.get_executable() or "", "info": info,
                         "phone": info.get_string(PHONE_CATEGORY) or "",
                         "phone_name": info.get_string(PHONE_CATEGORY + "-Name") or ""})
        return apps

    def style(widget, *names):
        ctx = widget.get_style_context()
        for name in names:
            ctx.add_class(name)
        return widget

    class Start:
        def __init__(self, application):
            self.app = application
            self.window = None
            self.is_open = False
            self.closed_by_focus = 0.0   # when losing the focus last closed it (monotonic)
            self.apps_dirty = False      # apps installed or removed since the list was read
            self.columns, self.width = COLUMNS, WIDTH       # drawer_size() of the screen
            self.prepare_id = 0
            self.focus_id = 0
            self.watch = None             # the compositor's events while open
            self.busy = 0                # a menu, popover or drag is open: losing focus is not "outside"
            self.drag = None             # {"src", "from" (None: All apps, else a folder), "zone", "target"}
            self.hold_timer = 0
            self.was_active = False
            self.tick = 0
            self.anim = None
            self.level = 0.0
            self.folder = None
            self.flows = []
            self.main_flow = None
            self.folder_flow = None
            # An open folder's pages (fit_folder): paged or not, the page
            # shown and how many, its columns, rows per page, one row's
            # height in px with the spacing, and for which folder.
            self.fpaged, self.fpage, self.fpages, self.fcols, self.fper = False, 0, 1, 1, FOLDER_ROWS
            self.frow, self.fpage_of, self.fview_h, self.frefit_id = 0, None, 0, 0
            self.fwheel = {"total": 0.0, "locked": False, "time": 0}
            self.fanim, self.fanim_id = None, 0   # the page turn and its tick callback, only while it turns
            self.edge_timer, self.edge_dir = 0, 0
            self.bars = {}               # the taskbar's window(s) -> our press listener on it
            self.bar_closed = False      # the press now held on the taskbar closed Start
            self.catchers = []           # see-through surfaces on the other monitors while open
            self.badges = []             # each tile's badge (its .ids: the apps it counts)
            self.note_counts = {}        # app id -> notifications in the list
            self.notes_server = None
            # The Files section of a search: the last answer of the indexer
            # (None: no indexer, or nothing asked yet) and the text it was for.
            self.files_found = None
            self.files_text = ""
            self.files_box = None
            self.file_lists = []          # the Files and Web lists while searching
            self.file_headings = []       # and their headings
            self.searcher = filesearch.Searcher(filesearch.TrackerBackend(), self.on_files)
            for name, handler in (("start", lambda *_: self.toggle()),
                                  ("start-search", lambda *_: self.toggle(search=True))):
                action = Gio.SimpleAction.new(name, None)
                action.connect("activate", handler)
                application.add_action(action)
            load_css()
            self.load(first_run=True)
            self.watch_notes()
            self.build()
            # An app installed or removed (a .desktop file added, changed or
            # deleted) shows in the drawer without a restart.
            self.monitor = Gio.AppInfoMonitor.get()
            self.monitor.connect("changed", self.on_apps_changed)
            # A new icon theme (Settings, or the dark-surface copy that
            # kitetheme.py puts on in dark and mixed mode): tiles drawn again.
            Gtk.IconTheme.get_default().connect("changed", self.on_apps_changed)
            self.prepare()
            # One of the panel's pop-ups opening closes Start.
            try:
                from . import popup
                popup.opened_hooks.append(lambda _p: self.close(animate=False))
            except Exception:
                pass

        # ---------------------------------------------------- open, close --
        def toggle(self, search=False):
            if self.is_open:
                self.close()
            elif time.monotonic() - self.closed_by_focus >= REOPEN_S:
                self.open()

        def measure(self):
            """Apps across and width for the screen as it is now (it may have
            been turned); with another number the list is made again."""
            from . import screens
            monitor = screens.main_monitor()
            if monitor is None:
                return
            columns, self.width = drawer_size(monitor.get_geometry().width)
            if columns != self.columns:
                self.columns = columns
                self.apps_dirty = True

        def open(self):
            if self.is_open:
                return
            try:
                from . import popup
                popup.close_all()
            except Exception:
                pass
            self.measure()
            if self.prepare_id or self.apps_dirty:
                if self.prepare_id:
                    GLib.source_remove(self.prepare_id)
                self.prepare()
            from . import screens
            display = Gdk.Display.get_default()
            monitor = screens.main_monitor()               # the taskbar's screen
            from . import autohide
            if monitor is not None:
                GtkLayerShell.set_monitor(self.window, monitor)
                geometry = monitor.get_geometry()
                height = drawer_height(geometry.height, autohide.HEIGHT)
                # the tablet layout's dock is always centred: Start opens over
                # its middle, whatever the taskbar's alignment (owner, 2026-12-13)
                self.card.set_margin_start(drawer_x(start_align(), geometry.width, self.width))
            else:
                height = HEIGHT
            from . import motion
            self.slide = motion.slide(SLIDE)
            # With auto-hide the bar has no exclusive zone: the drawer keeps
            # its place free itself (the same height fits either way).
            self.below = autohide.room()
            self.card.set_size_request(self.width, height)
            self.is_open = True
            autohide.hold("start", True)
            self.was_active = False
            self.busy = 0
            self.closed_by_focus = 0.0
            self.level = 0.0
            self.apply_level()
            self.window.show()
            self.window.present()
            # Nothing has the focus: typing still searches (on_key puts the key
            # in the search box), but no text field is focused, so the on-screen
            # keyboard does not come up just because Start opened (owner,
            # 2026-12-04); a tap on the search box brings it.
            self.window.set_focus(None)
            self.animate(1.0, OPEN_MS)
            self.watch_windows(True)
            self.watch_outside(display, monitor)

        def search_for(self, words):
            """Open with WORDS in the search box (Task view found no window
            for them)."""
            self.open()
            self.entry.set_text(words)
            self.entry.grab_focus()
            self.entry.set_position(-1)

        def watch_outside(self, display, mine):
            """Two places Start's own surface does not cover, where a press
            is a click outside all the same: the taskbar (the surface ends
            where the bar begins) and the other monitors."""
            try:
                for win in Gtk.Window.list_toplevels():
                    if win in self.bars or win is self.window:
                        continue
                    if not (GtkLayerShell.is_layer_window(win)
                            and GtkLayerShell.get_namespace(win) == BAR_NAMESPACE):
                        continue
                    gesture = Gtk.GestureMultiPress(widget=win, button=0)
                    gesture.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
                    gesture.connect("pressed", self.on_bar_press)
                    gesture.connect("released", self.on_bar_release)
                    self.bars[win] = gesture
                    win.connect("destroy", lambda w: self.bars.pop(w, None))
                for i in range(display.get_n_monitors()):
                    monitor = display.get_monitor(i)
                    if monitor is None or monitor == mine:
                        continue
                    win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False)
                    style(win, "kite-start-window")
                    visual = win.get_screen().get_rgba_visual()
                    if visual is not None:
                        win.set_visual(visual)
                    win.set_app_paintable(True)
                    GtkLayerShell.init_for_window(win)
                    GtkLayerShell.set_namespace(win, NAMESPACE)
                    GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
                    for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                                 GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
                        GtkLayerShell.set_anchor(win, edge, True)
                    GtkLayerShell.set_exclusive_zone(win, 0)
                    GtkLayerShell.set_monitor(win, monitor)
                    GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
                    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
                    win.connect("button-press-event", lambda *_a: self.close() or True)
                    win.show()
                    self.catchers.append(win)
            except Exception as e:           # Start works without them
                print("kiteshell.start: %s" % e, file=sys.stderr)

        def unwatch_outside(self):
            for win in self.catchers:
                win.destroy()
            self.catchers = []

        def on_bar_press(self, *_):
            """A press anywhere on the taskbar while Start is open closes
            it. On the Start button the same click then asks for Start
            again (on release), which must not open it straight back: see
            on_bar_release and toggle."""
            self.bar_closed = False
            if self.is_open and self.busy == 0:
                self.bar_closed = True
                self.close(by_focus=True)

        def on_bar_release(self, *_):
            if self.bar_closed:
                self.bar_closed = False
                self.closed_by_focus = time.monotonic()     # however long the button was held

        def watch_windows(self, on):
            """While open: an app window that maps or takes the focus (a
            taskbar click, an app starting) closes Start. Start holds the
            keyboard while it is open, so it never sees the focus leave."""
            if self.watch is not None:
                self.watch.close()
                self.watch = None
            if not on:
                return
            try:
                from . import wf
                self.watch = wf.Watch(self.on_compositor, ["view-focused", "view-mapped"])
            except Exception as e:
                print("kiteshell.start: %s" % e, file=sys.stderr)

        def on_compositor(self, event):
            view = event.get("view") if isinstance(event, dict) else None
            if self.is_open and self.busy == 0 and isinstance(view, dict) and view.get("role") == "toplevel":
                self.close(by_focus=True)

        def close(self, animate=True, by_focus=False):
            if not self.is_open:
                return
            self.is_open = False
            self.searcher.stop()
            from . import autohide
            autohide.hold("start", False)
            self.watch_windows(False)
            self.unwatch_outside()
            if self.folder is not None:
                self.rename_folder()
                self.folder = None
                self.draw_panel()
            if by_focus:
                self.closed_by_focus = time.monotonic()
            if animate and self.window.get_mapped():
                self.animate(0.0, CLOSE_MS)
            else:
                self.finish(0.0)
            self.prepare_later(CLOSE_MS + 200)          # after the slide-out

        def stop(self):
            self.searcher.stop()
            self.watch_windows(False)
            self.unwatch_outside()
            self.stop_animation()
            for name in ("prepare_id", "focus_id", "hold_timer"):
                if getattr(self, name):
                    GLib.source_remove(getattr(self, name))
                    setattr(self, name, 0)
            if self.window is not None:
                self.window.destroy()
                self.window = None

        def prepare(self, *_):
            """Get the closed drawer ready for the next opening: search box
            empty, no folder open, at the top, the app list up to date. Done
            while closed, so opening only has to show it."""
            self.prepare_id = 0
            if self.is_open:
                return False
            if self.apps_dirty:
                self.apps_dirty = False
                self.load()
            self.folder = None
            self.files_found = None                 # no files from the last opening
            if self.entry.get_text():
                self.entry.set_text("")
            self.refresh()
            self.scroll.get_vadjustment().set_value(0)
            return False

        def prepare_later(self, ms=0):
            if self.prepare_id:
                GLib.source_remove(self.prepare_id)
            self.prepare_id = GLib.timeout_add(ms, self.prepare)

        def load(self, first_run=False):
            """The installed apps, and the arrangement brought up to date."""
            self.apps = load_apps()
            self.by_id = {a["id"]: a for a in self.apps}
            self.shown = visible(self.apps)
            self.settings_ids = {a["id"] for a in self.shown if classify(a) == "settings"}
            self.count_notes()
            old = load_config() if first_run else self.cfg
            self.cfg = sync_config(old, self.apps)
            if self.cfg != old:
                self.save()

        # ---- a badge on the apps with notifications in the list ----
        def watch_notes(self):
            """Follow the notification list (kiteshell.notify, started before
            Start): each change counts again. Nothing runs in between."""
            try:
                from . import notify
                server = notify.server()
            except Exception:
                server = None
            if server is not None and self.notes_server is None:
                self.notes_server = server
                server.connect("history-changed", lambda *_a: self.on_notes_changed())
            self.count_notes()

        def count_notes(self):
            history = self.notes_server.history() if self.notes_server is not None else []
            self.note_counts = note_counts(history, getattr(self, "apps", []))

        def on_notes_changed(self):
            self.count_notes()
            for badge in self.badges:
                self.show_badge(badge)

        def show_badge(self, badge):
            count = sum(self.note_counts.get(i, 0) for i in badge.ids)
            badge.set_text(badge_text(count))
            badge.set_visible(count > 0)

        def badged(self, widget, ids):
            """WIDGET (an app's icon, or a folder's) with a badge at its top
            right counting the notifications of IDS."""
            over = Gtk.Overlay(halign=Gtk.Align.CENTER)
            # room beside the icon so the badge stands half out past its corner
            widget.set_margin_start(BADGE_ROOM)
            widget.set_margin_end(BADGE_ROOM)
            over.add(widget)
            badge = style(Gtk.Label(halign=Gtk.Align.END, valign=Gtk.Align.START), "tile-badge")
            badge.set_no_show_all(True)
            badge.ids = list(ids)
            over.add_overlay(badge)
            over.set_overlay_pass_through(badge, True)
            self.badges.append(badge)
            badge.connect("destroy", lambda b: b in self.badges and self.badges.remove(b))
            self.show_badge(badge)
            return over

        def on_apps_changed(self, *_):
            self.apps_dirty = True
            if not self.is_open:
                self.prepare_later(1000)     # an install changes many files at once
            elif self.drag is None and self.busy == 0 and self.folder is None \
                    and not self.entry.get_text():
                self.apps_dirty = False
                self.load()
                self.refresh()

        def save(self):
            try:
                save_config(self.cfg)
            except OSError as e:
                print("kiteshell.start: cannot save: %s" % e, file=sys.stderr)

        def busy_add(self, n):
            self.busy = max(0, self.busy + n)

        # ------------------------------------------------------ the fade --
        def apply_level(self):
            self.card.set_opacity(self.level)
            slide = getattr(self, "slide", SLIDE)
            self.card.set_margin_bottom(GAP + getattr(self, "below", 0) - slide + int(round(slide * self.level)))

        def animate(self, target, duration):
            self.stop_animation()
            if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
                self.finish(target)
                return
            self.anim = (None, duration * 1000.0, self.level, target)
            self.tick = self.window.add_tick_callback(self.on_tick)

        def stop_animation(self):
            if self.tick and self.window is not None:
                self.window.remove_tick_callback(self.tick)
            self.tick = 0
            self.anim = None

        def finish(self, target):
            self.stop_animation()
            self.level = target
            self.apply_level()
            if target <= 0.0 and not self.is_open:
                self.window.hide()

        def on_tick(self, _widget, clock):
            start, duration, begin, target = self.anim
            now = clock.get_frame_time()
            if start is None:
                start = now
                self.anim = (start, duration, begin, target)
            t = ease_out((now - start) / duration)
            self.level = begin + (target - begin) * t
            if t >= 1.0:
                self.tick = 0
                self.anim = None
                self.finish(target)
                return False
            self.apply_level()
            return True

        # ------------------------------------------------------- window --
        def build(self):
            win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL, decorated=False)
            win.set_title("KiteOS Start")
            style(win, "kite-start-window")
            visual = win.get_screen().get_rgba_visual()
            if visual is not None:
                win.set_visual(visual)
            win.set_app_paintable(True)
            if GtkLayerShell.is_supported():
                GtkLayerShell.init_for_window(win)
                GtkLayerShell.set_namespace(win, NAMESPACE)
                GtkLayerShell.set_layer(win, GtkLayerShell.Layer.TOP)
                for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                             GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
                    GtkLayerShell.set_anchor(win, edge, True)
                GtkLayerShell.set_exclusive_zone(win, 0)
                # The keyboard while open, so typing searches at once.
                # "On demand" would let an app window take it back, but
                # Wayfire 0.9 does not always give such a surface the focus
                # when it maps; an app window taking the focus is heard
                # from the compositor instead (watch_windows).
                GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            win.connect("delete-event", lambda *_: self.close() or True)
            win.connect("key-press-event", self.on_key)
            win.connect("button-press-event", self.on_press)
            win.connect("focus-out-event", self.on_focus_out)
            win.connect("notify::is-active", self.on_active)
            win.connect("set-focus", self.on_focus_widget)
            if DEBUG:
                def show_event(_w, e):
                    if e.type not in (Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.KEY_RELEASE):
                        print("kiteshell.start: %s %s" % (e.type.value_nick, getattr(e, "x_root", "")),
                              flush=True)
                    return False
                win.connect("event", show_event)
                win.connect("notify::is-active", lambda w, *_: print(
                    "kiteshell.start: active=%s" % w.is_active(), flush=True))
            self.window = win

            holder = Gtk.Box()
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.START,
                           valign=Gtk.Align.END, margin_start=GAP, margin_bottom=GAP)
            style(card, "kite-start")
            card.set_size_request(WIDTH, HEIGHT)
            self.card = card
            holder.pack_start(card, True, True, 0)       # placed by halign/valign and margins
            win.add(holder)

            self.entry = Gtk.SearchEntry()
            style(self.entry, "search")
            self.entry.get_accessible().set_name(SEARCH_HINT)
            self.entry.connect("search-changed", lambda *_: self.refresh())
            self.entry.connect("activate", self.open_first)
            # GTK 3 hides an entry's placeholder while it has the focus, and
            # the search box has it whenever the drawer is open; so the hint
            # is a label over the empty box instead, shown focused or not.
            self.hint = style(Gtk.Label(label=SEARCH_HINT, halign=Gtk.Align.START), "hint")
            search = Gtk.Overlay(margin_start=20, margin_end=20, margin_top=16, margin_bottom=12)
            search.add(self.entry)
            search.add_overlay(self.hint)
            search.set_overlay_pass_through(self.hint, True)
            self.entry.connect("changed", lambda e: self.hint.set_visible(not e.get_text()))
            self.entry.connect("size-allocate", lambda e, _a: self.hint.set_margin_start(e.get_text_area().x))
            card.pack_start(search, False, False, 0)

            # The drawer, with an open folder as a card over it.
            self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                                   margin_start=14, margin_end=14, margin_top=4, margin_bottom=20)
            area = Gtk.EventBox()          # drop on empty space: the end of All apps
            area.add(self.content)
            self.dest(area, "main-end")
            scroll = Gtk.ScrolledWindow()
            self.quick_scrollbar(scroll)
            scroll.add(area)
            self.scroll = scroll
            self.area = area
            overlay = Gtk.Overlay()
            # in a box: with a scrolled window as its child, GTK's overlay
            # keeps what it lays over the list off the scroll bar's strip,
            # and the pinned title's line stopped short of the right edge
            holder_box = Gtk.Box()
            holder_box.pack_start(scroll, True, True, 0)
            overlay.add(holder_box)
            overlay.add_overlay(self.build_pinned_heading())
            self.pin_pass_through(overlay)
            # The drawer dims while a folder is open (a click on it closes the
            # folder: on_press_capture), and an app dragged out of the folder
            # onto it closes the folder, so the drag goes on in All apps.
            # clear (owner, 2026-12-12: "make backdrop transparent"; a blur on it
            # was tried and dropped): it only catches the click that closes the folder
            self.layer = style(Gtk.EventBox(), "dim")
            self.dest(self.layer, "outside-panel")
            overlay.add_overlay(self.layer)
            overlay.add_overlay(self.build_folder())
            card.pack_start(overlay, True, True, 0)
            card.pack_start(self.footer(), False, False, 0)
            holder.show_all()
            self.layer.hide()
            self.frev.hide()                             # see fold()

            # While a folder is open, a click anywhere else in the drawer (the
            # search box and the footer too) only closes the folder.
            self.outside = Gtk.GestureMultiPress(widget=win, button=0)
            self.outside.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            self.outside.connect("pressed", self.on_press_capture)

        def build_folder(self):
            """An open folder: a frosted card over the drawer, its name on top."""
            # no transition of its own: fold_animate fades and zooms the card
            self.frev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.NONE,
                                     halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            self.flevel = 0.0                 # 0 closed .. 1 open (opacity, zoom)
            self.fold_anim = None
            self.fold_tick = 0
            self.closing_folder = False
            # The revealer clips what it holds: the clear margin is the room
            # for the card's soft shadow.
            fcard = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=FOLDER_ROOM[0],
                                  margin_start=FOLDER_ROOM[1], margin_end=FOLDER_ROOM[1],
                                  margin_bottom=FOLDER_ROOM[2]), "folder")
            # Frosted glass (owner, 2026-12-12: "do the same for folder"): the
            # drawer's apps behind the card, blurred, under its tint (start.css .folder).
            self.folder_blur_cache = {}
            fcard.connect("draw", self.draw_folder_backdrop)
            # No fixed size: the card takes its apps' grid (fit_folder) and
            # its name. The overlay never gives it more than the drawer has,
            # so on a small screen or with large text it is cut to the drawer
            # and its apps scroll.
            root = Gtk.EventBox()                       # drop on empty space: the folder's end
            root.set_visible_window(False)
            self.dest(root, "folder-end")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.title = Gtk.Entry(has_frame=False, xalign=0.5, margin_top=14, margin_bottom=4,
                                   margin_start=16, margin_end=16)
            style(self.title, "folder-title")
            self.title.connect("activate", self.rename_folder)
            self.title.connect("focus-out-event", self.rename_folder)
            self.title.connect("changed", self.fit_title)
            inner.pack_start(self.title, False, False, 0)
            self.panel_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            fscroll = Gtk.ScrolledWindow(margin=12, propagate_natural_height=True,
                                      propagate_natural_width=True)   # else the tiles get their least width
            self.quick_scrollbar(fscroll)
            fscroll.add(self.panel_box)
            self.fscroll = fscroll
            # Past 12 apps the folder turns pages of 12 (3 rows of 4; see
            # FOLDER_COLUMNS, FOLDER_ROWS), as Windows 11's
            # Start does its pinned apps: the wheel, a touchpad or a swipe
            # turns one page, page dots on the right show and pick the page,
            # and an empty column of the same width on the left keeps the
            # apps centred.
            body = Gtk.Box()
            self.fspacer = Gtk.Box(no_show_all=True)
            self.fdots = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, no_show_all=True,
                                 valign=Gtk.Align.CENTER, margin_end=6)
            style(self.fdots, "page-dots")
            sizes = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)
            sizes.add_widget(self.fspacer)
            sizes.add_widget(self.fdots)
            self.fsizes = sizes                          # kept: the group lives as long as Start
            body.pack_start(self.fspacer, False, False, 0)
            body.pack_start(fscroll, True, True, 0)
            body.pack_start(self.fdots, False, False, 0)
            inner.pack_start(body, True, True, 0)
            fscroll.connect("scroll-event", self.on_folder_scroll)
            # ... and over the dots or the name, too
            root.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
            root.connect("scroll-event", self.on_folder_scroll)
            fscroll.connect("size-allocate", self.on_folder_allocate)
            fscroll.get_vadjustment().connect("changed", lambda *_: self.snap_page())
            self.fswipe = Gtk.GestureDrag(widget=fscroll, touch_only=True)
            self.fswipe.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            self.fswipe.connect("drag-update", self.on_swipe_update)
            self.fswipe.connect("drag-end", self.on_swipe_end)
            root.add(inner)
            fcard.pack_start(root, True, True, 0)
            self.frev.add(fcard)
            self.frev.connect("notify::child-revealed", self.on_folded)
            self.fcard = fcard
            return self.frev

        def fold(self, open_):
            """Show the folder card (growing and fading in: fold_animate) or
            take it away at once (an animated close is close_folder's). A
            closed card's revealer is hidden as well: even unrevealed, its
            input window would sit over the drawer's tiles and take their
            clicks."""
            if open_:
                self.closing_folder = False
                self.frev.show()
                self.frev.set_reveal_child(True)
                if self.fold_anim is None and self.flevel >= 1.0:
                    return                    # already open (the panel drawn again)
                self.set_flevel(self.flevel)  # no frame of a full card before the fade
                self.fold_animate(1.0, FOLDER_OPEN_MS)
                return
            self.stop_fold_animation()
            self.set_flevel(0.0)
            if self.frev.get_visible():
                self.frev.set_reveal_child(False)
                if not self.frev.get_mapped():
                    self.frev.hide()

        def set_flevel(self, level):
            self.flevel = level
            self.frev.set_opacity(level)
            self.fcard.queue_draw()           # the zoom is applied as it draws

        def fold_animate(self, target, duration, done=None):
            """Take the folder's level to TARGET over DURATION ms (ease out),
            then call DONE. A cut without animations or with Start not on screen."""
            self.stop_fold_animation()
            if (not Gtk.Settings.get_default().get_property("gtk-enable-animations")
                    or not self.window.get_mapped()):
                self.set_flevel(target)
                if done is not None:
                    done()
                return
            if target > 0 and self.flevel >= target:
                self.set_flevel(0.0)          # a fresh open starts closed
            self.fold_anim = (None, duration * 1000.0, self.flevel, target, done)
            self.fold_tick = self.window.add_tick_callback(self.on_fold_tick)

        def stop_fold_animation(self):
            if self.fold_tick:
                self.window.remove_tick_callback(self.fold_tick)
            self.fold_tick = 0
            self.fold_anim = None

        def on_fold_tick(self, _widget, clock):
            if self.fold_anim is None:
                self.fold_tick = 0
                return False
            start, duration, begin, target, done = self.fold_anim
            now = clock.get_frame_time()
            if start is None:
                self.fold_anim = (now, duration, begin, target, done)
                start = now
            t = min(1.0, (now - start) / duration)
            self.set_flevel(begin + (target - begin) * ease_out(t))
            if t < 1.0:
                return True
            self.fold_tick = 0
            self.fold_anim = None
            if done is not None:
                done()
            return False

        def on_folded(self, revealer, *_):
            if not revealer.get_reveal_child() and not revealer.get_child_revealed():
                revealer.hide()

        def quick_scrollbar(self, scroll):
            """A scroll bar that shows while the list scrolls or the pointer is
            on it and fades BAR_HIDE_MS after. GTK 3's overlay bar stays about
            three seconds, and that delay is fixed in GTK."""
            scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroll.set_overlay_scrolling(False)
            bar = scroll.get_vscrollbar()
            bar.set_opacity(0)
            state = {"wait": 0, "fade": 0, "over": False}

            def stop(key):
                if state[key]:
                    GLib.source_remove(state[key])
                    state[key] = 0

            def fade():
                left = max(bar.get_opacity() - 0.25, 0)
                bar.set_opacity(left)
                if left == 0:
                    state["fade"] = 0
                    return False
                return True

            def later():
                state["wait"] = 0
                if not state["over"]:
                    state["fade"] = GLib.timeout_add(30, fade)
                return False

            def show(*_):
                if not self.is_open:
                    return                  # prepare() scrolling the closed drawer to the top
                stop("wait")
                stop("fade")
                bar.set_opacity(1)
                state["wait"] = GLib.timeout_add(BAR_HIDE_MS, later)

            def over(on):
                state["over"] = on
                show()
                return False

            scroll.get_vadjustment().connect("value-changed", show)
            bar.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            bar.connect("enter-notify-event", lambda *_: over(True))
            bar.connect("leave-notify-event", lambda *_: over(False))

        def footer(self):
            bar = style(Gtk.Box(spacing=12), "footer")
            name = GLib.get_real_name()
            if not name or name == "Unknown":
                name = GLib.get_user_name()
            avatar = shared_avatar(32)
            if avatar is None:
                avatar = Gtk.Image.new_from_icon_name("avatar-default", Gtk.IconSize.DND)
                avatar.set_pixel_size(32)
            style(avatar, "avatar")
            bar.pack_start(avatar, False, False, 0)
            who = style(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END), "name")
            tips.when_cut(who, who)                  # a long name in full on hover (A5-20)
            bar.pack_start(who, True, True, 0)
            # Settings, then Power, as at the foot of Quick settings
            settings = style(Gtk.Button(valign=Gtk.Align.CENTER), "round")
            settings.add(Gtk.Image.new_from_icon_name("kite-shell-settings-symbolic", Gtk.IconSize.MENU))
            settings.set_tooltip_text("Settings")
            settings.connect("clicked", lambda _b: self.run_tool("kite-settings", "Settings"))
            power = style(Gtk.MenuButton(valign=Gtk.Align.CENTER), "round")
            power.add(Gtk.Image.new_from_icon_name("system-shutdown-symbolic", Gtk.IconSize.MENU))
            power.set_tooltip_text("Power")
            pop = style(Gtk.Popover(relative_to=power, position=Gtk.PositionType.TOP), "kite-start-popover")
            items = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            self.power_rows = {}
            for icon, label, cmd in POWER:
                b = style(Gtk.Button(), "menu-row")
                self.power_rows[label] = b
                row = Gtk.Box(spacing=10)
                row.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU), False, False, 0)
                row.pack_start(Gtk.Label(label=label, xalign=0), True, True, 0)
                b.add(row)
                b.connect("clicked", lambda _b, c=cmd, p=pop: (p.popdown(), self.power(c)))
                items.pack_start(b, False, False, 0)
            items.show_all()
            pop.add(items)
            pop.connect("show", lambda *_: (self.busy_add(1), self.ask_logind()))
            pop.connect("closed", lambda *_: self.busy_add(-1))
            power.set_popover(pop)
            buttons = Gtk.Box(spacing=4)
            buttons.pack_start(settings, False, False, 0)
            buttons.pack_start(power, False, False, 0)
            bar.pack_end(buttons, False, False, 0)
            return bar

        # -------------------------------------------------------- tiles --
        def icon(self, app_, size):
            gicon = appicon.of(app_["info"]) or Gio.ThemedIcon.new("application-x-executable")
            scale = self.window.get_scale_factor() if self.window is not None else 1
            pb = cached_icon(Gtk.IconTheme.get_default(), gicon, size, scale)
            if pb is None:
                img = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DIALOG)
                img.set_pixel_size(size)
                return img
            return Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pb, scale, None))

        def tile(self, kind, key, where, ghost=False):
            """WHERE: 'main', a folder name, 'recent', 'search' or 'phone'. Only tiles
            in All apps and in a folder can be dragged and dropped on."""
            t = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6), "tile")
            if ghost:
                style(t, "ghost")
            if kind == "folder":
                # Always a 2x2 grid of MINI icons: the same size for 2 apps or 25.
                grid_ = style(Gtk.Grid(row_spacing=3, column_spacing=3, halign=Gtk.Align.CENTER),
                              "folder-icon")
                members = self.cfg["folders"].get(key, [])
                for n in range(FOLDER_PREVIEW):
                    if n < len(members) and members[n] in self.by_id:
                        cell = self.icon(self.by_id[members[n]], MINI)
                    else:
                        cell = Gtk.Box()
                    cell.set_size_request(MINI, MINI)
                    grid_.attach(cell, n % 2, n // 2, 1, 1)
                t.pack_start(grid_ if ghost else self.badged(grid_, members), False, False, 0)
                name = key
            else:
                compact = where not in ("main", "recent", "search", "phone")    # in an open folder
                if compact:
                    t.set_size_request(FOLDER_TILE_W, -1)   # as wide as ever, however few apps
                image = self.icon(self.by_id[key], FOLDER_ICON if compact else APP_ICON)
                t.pack_start(image if ghost else self.badged(image, [key]), False, False, 0)
                name = self.by_id[key]["name"]
            lab = Gtk.Label(label=name, max_width_chars=11, justify=Gtk.Justification.CENTER)
            lab.set_line_wrap(True)                    # long names take two lines, then "…"
            lab.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lab.set_lines(2)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            t.pack_start(lab, False, False, 0)

            ev = Gtk.EventBox()
            ev.add(t)
            tips.when_cut(ev, lab)                   # a name cut to "…": in full on hover (A2-6)
            ev.kite = (kind, key)
            ev.where = where
            ev.box = t
            ev.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
            ev.connect("enter-notify-event", lambda _w, e: (not _touch(e)
                                                            and t.get_style_context().add_class("hover")) or False)
            ev.connect("leave-notify-event", lambda w, e: (e.detail != Gdk.NotifyType.INFERIOR
                                                           and t.get_style_context().remove_class("hover")) or False)
            ev.connect("button-press-event", self.on_button)
            if where in ("recent", "search", "phone") or ghost:
                return ev
            kitetouch.safe_drag(ev)
            ev.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [], Gdk.DragAction.MOVE)
            ev.drag_source_add_text_targets()
            if kind == "app" and self.by_id[key]["info"].get_icon():
                ev.drag_source_set_icon_gicon(appicon.of(self.by_id[key]["info"]))
            else:
                ev.drag_source_set_icon_name("folder")
            ev.connect("drag-begin", self.on_drag_begin)
            ev.connect("drag-data-get", lambda w, ctx, data, *_: data.set_text(self.item_key(w.kite), -1))
            ev.connect("drag-end", self.on_drag_end)
            self.dest(ev, "tile")
            return ev

        @staticmethod
        def item_key(kite):
            kind, key = kite
            return fkey(key) if kind == "folder" else key

        def dest(self, widget, role):
            widget.role = role
            widget.drag_dest_set(Gtk.DestDefaults.DROP, [], Gdk.DragAction.MOVE)
            widget.drag_dest_add_text_targets()
            widget.connect("drag-motion", self.on_drag_motion)
            widget.connect("drag-leave", self.on_drag_leave)
            widget.connect("drag-data-received", self.on_drop)

        def flow(self, items, where, live=None, columns=None, spacing=(4, 4)):
            """A grid of tiles; with LIVE (a list of keys) it is kept sorted by
            that list, so tiles move aside while something is dragged."""
            columns = columns or self.columns
            fb = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.SINGLE, homogeneous=True,
                             min_children_per_line=columns, max_children_per_line=columns,
                             activate_on_single_click=True, row_spacing=spacing[0], column_spacing=spacing[1],
                             valign=Gtk.Align.START)
            fb.connect("child-activated", self.on_activate)
            fb.where = where
            for kind, key in items:
                fb.add(self.tile(kind, key, where))
            if live is not None:
                fb.live = live
                fb.set_sort_func(self.sort_live, fb)
            return fb

        def sort_live(self, a, b, fb):
            ka, kb = self.item_key(a.get_child().kite), self.item_key(b.get_child().kite)
            ia = fb.live.index(ka) if ka in fb.live else len(fb.live)
            ib = fb.live.index(kb) if kb in fb.live else len(fb.live)
            return ia - ib

        # ---- the section's title pinned at the top while its apps scroll ----
        PIN_TOP = 12        # the pinned title's text, from the list's top (the first heading's too)
        PIN_BOTTOM = 14     # and the room under it, clear of the apps (owner, 2026-12-08: more)

        def build_pinned_heading(self):
            """Owner, 2026-12-08: "when scroll the section title stick at the
            top". A copy of the section's title over the list's top, shown
            once its own heading has scrolled under it, in a frosted pill;
            it gives way as the next section's heading comes up. Looked at
            only when the list scrolls or is laid out: nothing runs while
            Start sits still."""
            self.headings = []
            # A pill (owner, 2026-12-12: "make the section subtitle stick as pills
            # with solid background", then "make the pills like frosted glass"),
            # the apps scrolling past beside it; clicks pass through. The label is the pill: GTK 3
            # gives a label its CSS padding and line, an event box neither. Its
            # text sits where the strip's did (24 px in, PIN_TOP down): the pill's
            # margin, its 1 px line and its padding (start.css .pinned-heading:
            # 6 px 14 px) add up to that.
            self.pinned = style(Gtk.Label(xalign=0), "heading", "pinned-heading")
            pill = Gtk.EventBox(halign=Gtk.Align.START, valign=Gtk.Align.START, visible_window=False,
                                margin_start=24 - 15, margin_top=self.PIN_TOP - 7)
            pill.add(self.pinned)
            # frosted: before GTK paints the pill's tint, the apps under it, blurred
            self.pin_blur_cache = {}
            self.pinned.connect("draw", self.draw_pill_backdrop)
            self.pin_box = Gtk.EventBox(valign=Gtk.Align.START, visible_window=False)
            self.pin_box.add(pill)
            pill.show_all()
            self.pin_box.set_no_show_all(True)
            self.pin_idle = 0
            self.scroll.get_vadjustment().connect("value-changed", lambda *_a: self.pin_heading())
            self.content.connect("size-allocate", lambda *_a: self.pin_later())
            return self.pin_box

        def draw_pill_backdrop(self, label, cr):
            """The apps under the pinned title, blurred, under the pill's
            see-through tint and glass edge (start.css .pinned-heading)."""
            xy = label.translate_coordinates(self.area, 0, 0)
            width, height = label.get_allocated_width(), label.get_allocated_height()
            if xy is None or width <= 0 or height <= 0:
                return False
            # the drawer's own colour under the blur (light or dark with the mode)
            found, colour = label.get_style_context().lookup_color("theme_bg_color")
            base = (colour.red, colour.green, colour.blue) if found else None
            try:
                frosted_backdrop(cr, self.area, xy[0], xy[1], width, height, height / 2.0,
                                 base, self.pin_blur_cache)
            except Exception:                # the pill just shows its tint
                pass
            return False

        def draw_folder_backdrop(self, card, cr):
            """The drawer's apps behind the open folder, blurred, under the
            card's see-through tint and glass edge (start.css .folder). While
            it opens or closes the card is drawn smaller, round its middle:
            the scale is left on CR for GTK's own drawing of the card."""
            from . import motion
            xy = card.translate_coordinates(self.area, 0, 0)
            width, height = card.get_allocated_width(), card.get_allocated_height()
            if xy is None or width <= 0 or height <= 0:
                return False
            if self.flevel < 1.0 and not motion.reduced():
                zoom = FOLDER_ZOOM + (1.0 - FOLDER_ZOOM) * self.flevel
                cr.translate(width / 2.0, height / 2.0)
                cr.scale(zoom, zoom)
                cr.translate(-width / 2.0, -height / 2.0)
            found, colour = card.get_style_context().lookup_color("theme_bg_color")
            base = (colour.red, colour.green, colour.blue) if found else None
            try:
                shrink, passes, room = FOLDER_BLUR
                frosted_backdrop(cr, self.area, xy[0], xy[1], width, height, FOLDER_RADIUS,
                                 base, self.folder_blur_cache, shrink, passes, room)
            except Exception:                # the card just shows its tint
                pass
            return False

        def pin_pass_through(self, overlay):
            overlay.set_overlay_pass_through(self.pin_box, True)

        def add_heading(self, text, after_section=False):
            lab = self.heading(text, after_section)
            self.headings.append(lab)
            self.content.pack_start(lab, False, False, 0)

        def pin_later(self):
            if not self.pin_idle:
                self.pin_idle = GLib.idle_add(self.pin_heading)

        def pin_heading(self):
            self.pin_idle = 0
            value = self.scroll.get_vadjustment().get_value()
            height = self.pinned.get_preferred_height()[1] + self.PIN_TOP + self.PIN_BOTTOM
            current = upcoming = None
            for lab in self.headings:
                if not lab.get_mapped():
                    continue
                xy = lab.translate_coordinates(self.area, 0, 0)
                if xy is None:
                    continue
                top = xy[1] - value
                if top < self.PIN_TOP:
                    current = lab
                else:
                    upcoming = top
                    break
            # the next heading close under it: no pinned title, so the two never overlap
            show = current is not None and (upcoming is None or upcoming >= height)
            if show:
                if self.pinned.get_text() != current.get_text():
                    self.pinned.set_text(current.get_text())
                self.pin_box.show()
            elif self.pin_box.get_visible():
                self.pin_box.hide()
            return False

        @staticmethod
        def heading(text, after_section=False):
            # A heading under another section stands clear of that section's apps.
            # (with the list's own 4 px the first heading's text sits where the pinned one does)
            lab = Gtk.Label(label=text, xalign=0, margin_start=10, margin_bottom=10,
                            margin_top=26 if after_section else 8)
            return style(lab, "heading")

        def refresh(self):
            """Draw the drawer (and the open folder, if there is one)."""
            for child in self.content.get_children():
                self.content.remove(child)
                child.destroy()
            self.flows = []
            self.headings = []
            self.main_flow = None
            q = self.entry.get_text()
            self.shown_text = q           # what the lists now on show were drawn for
            self.file_lists = []
            self.files_box = None
            if q.strip():
                best, sett = search(self.shown, q, self.settings_ids)
                for title, ids in (("Best matches", best), ("Settings", sett)):
                    if ids:
                        self.add_heading(title, bool(self.flows))
                        self.flows.append(self.flow([("app", i) for i in ids], "search"))
                        self.content.pack_start(self.flows[-1], False, False, 0)
                # files and the web: filled now with the last answer, again
                # when the indexer answers for this text (on_files)
                self.files_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                self.content.pack_start(self.files_box, False, False, 0)
                self.fill_files()
            else:
                recent = recent_row(self.cfg, {a["id"] for a in self.shown}, self.columns)
                if recent:
                    self.add_heading("Recent apps")
                    self.flows.append(self.flow([("app", i) for i in recent], "recent"))
                    self.content.pack_start(self.flows[-1], False, False, 0)
                self.add_heading("All apps", bool(recent))
                items = grid(self.shown, self.cfg)
                self.main_flow = self.flow(items, "main", live=[self.item_key(i) for i in items])
                self.flows.append(self.main_flow)
                self.content.pack_start(self.main_flow, False, False, 0)
                for title, ids in phone_sections(self.shown):
                    self.add_heading(title, True)
                    self.flows.append(self.flow([("app", i) for i in ids], "phone"))
                    self.content.pack_start(self.flows[-1], False, False, 0)
            self.content.show_all()
            self.draw_panel()
            if q.strip():
                self.mark_first()
            if self.searcher is not None:
                self.searcher.request(q if self.is_open or not q.strip() else "")

        # ---- the Files and Web sections of a search ----
        def on_files(self, text, found):
            """The indexer's answer for TEXT (None: no indexer, or no text)."""
            self.files_found, self.files_text = found, text
            if self.files_box is not None and text == self.entry.get_text():
                self.fill_files()
                self.files_box.show_all()
                if self.entry.has_focus() or self.window.get_focus() is None:
                    self.mark_first()

        def fill_files(self):
            box = self.files_box
            self.headings = [h for h in self.headings if h not in self.file_headings]
            self.file_headings = []
            for child in box.get_children():
                box.remove(child)
                child.destroy()
            self.file_lists = []
            q = self.entry.get_text()
            state = filesearch.files_state(self.files_found, self.files_text, q)
            found = self.files_found if self.files_found is not None else []
            if found:
                self.add_files_heading(box, "Files")
                rows = [self.file_row(f) for f in found]
                if GLib.find_program_in_path("kite-files"):
                    rows.append(self.action_row("system-search-symbolic", "Show more in Files",
                                                None, ("more", q)))
                files = self.result_list(rows)
                if state == "stale":
                    # the last search's files until this one's come: greyed,
                    # no click, no Enter, no arrow key (they are not an answer)
                    files.set_sensitive(False)
                box.pack_start(files, False, False, 0)
            if not self.flows and not found and state != "stale":
                what = "No apps, settings or files match" if self.files_found is not None \
                    else "No apps or settings match"
                box.pack_start(style(Gtk.Label(label=what, margin_top=28, margin_bottom=8), "empty"),
                               False, False, 0)
            self.add_files_heading(box, "Web")
            web = self.action_row("globe-symbolic", "Search the web for \u2018%s\u2019" % q.strip(),
                                  "Brave Search", ("web", q))
            box.pack_start(self.result_list([web]), False, False, 0)

        def add_files_heading(self, box, text):
            lab = self.heading(text, bool(self.flows) or bool(self.file_lists))
            self.headings.append(lab)
            self.file_headings.append(lab)
            box.pack_start(lab, False, False, 0)

        def result_list(self, rows):
            lst = style(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE,
                                    activate_on_single_click=True), "results")
            for r in rows:
                lst.add(r)
            lst.connect("row-activated", lambda _l, r: self.on_result(r))
            self.file_lists.append(lst)
            return lst

        def result_row(self, image, title, subtitle, what):
            row = style(Gtk.ListBoxRow(), "result")
            row.what = what
            line = Gtk.Box(spacing=12, margin_start=10, margin_end=10, margin_top=6, margin_bottom=6)
            image.set_valign(Gtk.Align.CENTER)
            line.pack_start(image, False, False, 0)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
            name = Gtk.Label(label=title, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
            words.pack_start(style(name, "result-title"), False, False, 0)
            row.title_label = name
            if subtitle:
                where = Gtk.Label(label=subtitle, xalign=0, ellipsize=Pango.EllipsizeMode.START)
                words.pack_start(style(where, "result-where"), False, False, 0)
            line.pack_start(words, True, True, 0)
            ev = Gtk.EventBox()
            ev.add(line)
            ev.connect("button-press-event", lambda _w, e: self.on_result_button(row, e))
            row.add(ev)
            row.get_accessible().set_name(title if not subtitle else "%s, %s" % (title, subtitle))
            return row

        def file_row(self, f):
            # the indexer's type; without one (contents not read), from the name
            ctype = f["type"] or ("inode/directory" if os.path.isdir(f["path"])
                                  else Gio.content_type_guess(f["name"], None)[0])
            gicon = Gio.content_type_get_icon(ctype) if ctype else None
            image = Gtk.Image.new_from_gicon(gicon or Gio.ThemedIcon.new("text-x-generic"), Gtk.IconSize.DND)
            image.set_pixel_size(FILE_ICON)
            row = self.result_row(image, f["name"], filesearch.folder_label(f["folder"]), ("file", f["path"]))
            tips.when_cut(row, row.title_label)        # a long name cut with "…": in full on hover
            return row

        def action_row(self, icon, title, subtitle, what):
            image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DND)
            image.set_pixel_size(20)
            image.set_size_request(FILE_ICON, FILE_ICON)
            return self.result_row(image, title, subtitle, what)

        def sections(self):
            """The lists the arrow keys walk through, top to bottom."""
            return [w for w in self.flows + self.file_lists
                    if w.get_mapped() and w.get_children() and w.get_sensitive()]

        @staticmethod
        def at_edge(item, down):
            """Is ITEM (a tile or a row) in its list's last (DOWN) or first
            row, so the arrow key has nowhere to go inside it?"""
            ys = [c.get_allocation().y for c in item.get_parent().get_children() if c.get_visible()]
            y = item.get_allocation().y
            return y >= max(ys) if down else y <= min(ys)

        def arrow(self, down):
            """Up or Down between the search box and the sections, as in
            Windows' Start: past a section's edge to the next section's first
            item or the previous one's last, above the first to the search
            box. True when it moved the focus here (else GTK moves it inside
            the list)."""
            sections = self.sections()
            if not sections:
                return False
            focus = self.window.get_focus()
            if focus is None or focus is self.entry:
                if not down:
                    return False
                target, item = sections[0], sections[0].get_children()[0]
            else:
                holder = focus.get_parent() if isinstance(focus, (Gtk.FlowBoxChild, Gtk.ListBoxRow)) else None
                if holder not in sections or not self.at_edge(focus, down):
                    return False
                i = sections.index(holder) + (1 if down else -1)
                if i < 0:
                    holder.unselect_all()
                    self.entry.grab_focus_without_selecting()
                    return True
                if i >= len(sections):
                    return True                   # the last item stays
                target = sections[i]
                items = target.get_children()
                item = items[0] if down else items[-1]
            item.grab_focus()
            if isinstance(target, Gtk.ListBox):
                target.select_row(item)
            else:
                target.select_child(item)
            return True

        def mark_first(self):
            """While searching, the first match is marked (Enter opens it):
            the first app, else the first file, else the web row."""
            for fb in self.flows:
                first = fb.get_child_at_index(0)
                if first is not None:
                    fb.select_child(first)
                    return
            for lst in self.file_lists:
                first = lst.get_row_at_index(0)
                if first is not None and lst.get_sensitive():
                    lst.select_row(first)
                    return

        def on_result(self, row):
            kind, value = row.what
            if kind == "file":
                self.open_file(value)
            elif kind == "more":
                self.spawn(["kite-files", "--search", value.strip()], "kite-files")
                self.close()
            elif kind == "web":
                self.open_uri(filesearch.web_search_url(value))

        def on_result_button(self, row, event):
            if event.button != 3 or row.what[0] != "file":
                return False
            path = row.what[1]
            menu = style(Gtk.Menu(), "kite-menu")
            for label, do in (("Open", lambda *_: self.open_file(path)),
                              ("Open file location", lambda *_: self.open_location(path)),
                              ("Copy path", lambda *_: self.copy_path(path))):
                item = Gtk.MenuItem(label=label)
                item.connect("activate", do)
                menu.append(item)
            menu.show_all()
            self.busy_add(1)
            menu.connect("deactivate", lambda *_: self.busy_add(-1))
            menu.attach_to_widget(row)
            menu.popup_at_pointer(event)
            return True

        def open_uri(self, uri):
            from . import appscope
            try:
                Gio.AppInfo.launch_default_for_uri(uri, appscope.launch_context())
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)
            self.close()

        def open_file(self, path):
            """The file with its default app; a folder in Files."""
            if os.path.isdir(path) and GLib.find_program_in_path("kite-files"):
                self.spawn(["kite-files", path], "kite-files")
                self.close()
                return
            self.open_uri(Gio.File.new_for_path(path).get_uri())

        def open_location(self, path):
            """Files on the file's folder with the file selected."""
            if GLib.find_program_in_path("kite-files"):
                self.spawn(["kite-files", path], "kite-files")
                self.close()
            else:
                self.open_uri(Gio.File.new_for_path(os.path.dirname(path)).get_uri())

        def copy_path(self, path):
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(path, -1)
            self.close()

        @staticmethod
        def spawn(argv, name):
            from . import appscope
            try:
                appscope.spawned(GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH
                                                  | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                                                  | GLib.SpawnFlags.STDERR_TO_DEV_NULL), name)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)

        def draw_panel(self):
            for child in self.panel_box.get_children():
                self.panel_box.remove(child)
                child.destroy()
            self.folder_flow = None
            if self.folder is None or self.folder not in self.cfg["folders"] or self.entry.get_text().strip():
                self.folder = None
                self.fpage_of = None
                self.stop_page_turn()
                self.stop_edge()
                self.layer.hide()
                self.fold(False)
                return
            if self.fpage_of != self.folder:         # another folder: its first page
                self.fpage, self.fpage_of = 0, self.folder
            members = self.cfg["folders"][self.folder]
            self.title.set_text(self.folder)
            self.folder_flow = self.flow([("app", i) for i in members if i in self.by_id], self.folder,
                                         live=list(members), columns=FOLDER_COLUMNS, spacing=FOLDER_SPACING)
            self.panel_box.pack_start(self.folder_flow, False, False, 0)
            self.panel_box.show_all()
            self.fit_folder()
            self.layer.show_all()
            self.fold(True)
            # Focus on the apps, not the name: a stray key must not rename it.
            # (The first app of the page shown, so the page stays.)
            first = self.folder_flow.get_child_at_index(self.fpage * self.fcols * self.fper) \
                or self.folder_flow.get_child_at_index(0)
            if first is not None and self.is_open:
                first.grab_focus()
            self.title.select_region(0, 0)

        def fit_title(self, *_):
            """The name's box as wide as the name (within reason), so that a
            folder of one or two apps is a small card too."""
            chars = max(6, min(len(self.title.get_text()) + 2, 22))
            self.title.set_width_chars(chars)
            self.title.set_max_width_chars(chars)

        def fit_folder(self):
            """Size the open folder to its apps (folder_grid): one row of up
            to 4, then rows of 4 up to 3; past 12 a 3 x 4 window on pages.
            Again whenever its tiles change (a ghost tile while dragging)."""
            fb = self.folder_flow
            if fb is None:
                return
            kids = fb.get_children()
            cols, _rows, paged = folder_grid(len(kids))
            fb.set_min_children_per_line(cols)
            fb.set_max_children_per_line(cols)
            # The tiles are all one size (homogeneous): the largest one's,
            # which with large text is larger.
            w = max([c.get_preferred_width()[1] for c in kids] or [0])
            h = max([c.get_preferred_height_for_width(w)[1] for c in kids] or [0])
            self.frow = h + FOLDER_SPACING[0]
            self.fcols, self.fpaged = cols, paged
            scroll = self.fscroll
            if paged:
                # Pages, not a scroll bar: the window shows FOLDER_ROWS rows.
                scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
                scroll.set_kinetic_scrolling(False)          # a swipe turns the page instead
                scroll.set_max_content_height(max(1, FOLDER_ROWS * self.frow - FOLDER_SPACING[0]))
                self.panel_box.set_margin_start(0)
            else:
                # Its own size. Only when the drawer is too short for it
                # (large text, a small screen) does it scroll, with the thin
                # bar; the bar's room is kept on the left too, so the apps
                # stay centred.
                scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
                scroll.set_kinetic_scrolling(True)
                scroll.set_max_content_height(-1)
                self.panel_box.set_margin_start(scroll.get_vscrollbar().get_preferred_width()[1])
                self.fper = FOLDER_ROWS
            self.fspacer.set_visible(paged)
            self.fdots.set_visible(paged)
            self.fit_pages()

        def fit_pages(self):
            """The pages of a paged folder: blank rows at the end so the last
            page starts at a whole page, the dots, the page shown."""
            fb = self.folder_flow
            if fb is None:
                return
            if not self.fpaged:
                fb.set_margin_bottom(0)
                self.fpages, self.fpage = 1, 0
                return
            pages, blank = folder_pages(len(fb.get_children()), self.fcols, self.fper)
            # The drawer may give the window a little more than fper whole
            # rows (a small screen): that much more room at the end as well.
            spare = max(0, self.fview_h - (self.fper * self.frow - FOLDER_SPACING[0])) if self.fview_h else 0
            fb.set_margin_bottom(blank * self.frow + spare)
            self.fpages = pages
            self.fpage = max(0, min(self.fpage, pages - 1))
            self.draw_dots()
            self.snap_page()

        def on_folder_allocate(self, scroll, _alloc):
            """How many rows fit: FOLDER_ROWS, unless the drawer is too short
            for them; a page is then that many rows. Re-fitted once, after
            this allocation, only when it changes."""
            if not self.fpaged or self.frow <= 0:
                return
            view = int(scroll.get_vadjustment().get_page_size())
            fit = max(1, min(FOLDER_ROWS, (view + FOLDER_SPACING[0]) // self.frow))
            if (fit, view) != (self.fper, self.fview_h) and not self.frefit_id:
                self.fper, self.fview_h = fit, view

                def refit():
                    self.frefit_id = 0
                    self.fit_pages()
                    return False
                self.frefit_id = GLib.idle_add(refit)

        def draw_dots(self):
            """One dot a page, the page shown in the accent; a click on one
            turns to its page."""
            dots = self.fdots.get_children()
            if len(dots) != self.fpages:
                for dot in dots:
                    self.fdots.remove(dot)
                    dot.destroy()
                for p in range(self.fpages):
                    b = style(Gtk.Button(relief=Gtk.ReliefStyle.NONE, can_focus=False), "page-dot")
                    b.add(style(Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER), "dot"))
                    b.set_tooltip_text("Page %d of %d" % (p + 1, self.fpages))
                    b.connect("clicked", lambda _b, p=p: self.show_page(p))
                    self.fdots.pack_start(b, False, False, 0)
                    b.show_all()
                dots = self.fdots.get_children()
            for p, dot in enumerate(dots):
                ctx = dot.get_style_context()
                (ctx.add_class if p == self.fpage else ctx.remove_class)("current")

        def snap_page(self):
            """Keep the page shown in place (the list's height changed); not
            while a page turns."""
            if not self.fpaged or self.fanim_id or self.frow <= 0:
                return
            adj = self.fscroll.get_vadjustment()
            want = self.fpage * self.fper * self.frow
            if abs(adj.get_value() - want) > 0.5:
                adj.set_value(want)

        def show_page(self, page):
            """Turn to PAGE: a short glide (PAGE_MS), a cut with reduce motion."""
            from . import motion
            if not self.fpaged:
                return
            page = max(0, min(page, self.fpages - 1))
            self.fpage = page
            self.draw_dots()
            adj = self.fscroll.get_vadjustment()
            target = page * self.fper * self.frow
            clock = self.fscroll.get_frame_clock()
            if motion.reduced() or clock is None or not self.fscroll.get_mapped():
                self.stop_page_turn()
                adj.set_value(target)
                return
            self.fanim = (adj.get_value(), target, clock.get_frame_time())
            if not self.fanim_id:
                self.fanim_id = self.fscroll.add_tick_callback(self.on_page_tick)

        def on_page_tick(self, scroll, clock):
            start_, end, t0 = self.fanim
            t = (clock.get_frame_time() - t0) / (PAGE_MS * 1000.0)
            scroll.get_vadjustment().set_value(start_ + (end - start_) * ease_out(t))
            if t >= 1:
                self.fanim_id = 0
                return False
            return True

        def stop_page_turn(self):
            if self.fanim_id:
                self.fscroll.remove_tick_callback(self.fanim_id)
                self.fanim_id = 0

        def on_folder_scroll(self, _scroll, event):
            """A paged folder turns one page a notch of the wheel, or one a
            touchpad gesture (wheel_flip), never part of one."""
            if not self.fpaged:
                return False
            d = event.direction
            if d in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.LEFT):
                self.show_page(self.fpage - 1)
            elif d in (Gdk.ScrollDirection.DOWN, Gdk.ScrollDirection.RIGHT):
                self.show_page(self.fpage + 1)
            elif d == Gdk.ScrollDirection.SMOOTH:
                w = self.fwheel
                if event.is_scroll_stop_event() or event.time - w["time"] > 250:
                    w["total"], w["locked"] = 0.0, False         # a new gesture
                w["time"] = event.time
                _ok, dx, dy = event.get_scroll_deltas()
                device = event.get_source_device()
                pad = device is not None and device.get_source() == Gdk.InputSource.TOUCHPAD
                w["total"], flip, w["locked"] = wheel_flip(w["total"], dy if abs(dy) >= abs(dx) else dx,
                                                           w["locked"], 1.5 if pad else 1.0)
                if flip:
                    self.show_page(self.fpage + flip)
            return True

        def on_swipe_update(self, gesture, dx, dy):
            # A finger moving up or down a paged folder is a page turn, not
            # a tap or a drag of the app under it.
            if self.fpaged and abs(dy) > 24 and abs(dy) > abs(dx):
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)

        def on_swipe_end(self, _gesture, dx, dy):
            if self.fpaged and abs(dy) > 48 and abs(dy) > abs(dx):
                self.show_page(self.fpage + (1 if dy < 0 else -1))

        def drag_edge(self, widget, y):
            """An app dragged and held at a paged folder's top or bottom edge
            turns the page there (once every PAGE_EDGE_MS while held)."""
            if not self.fpaged or self.folder_flow is None or not widget.is_ancestor(self.fcard):
                self.stop_edge()
                return
            spot = widget.translate_coordinates(self.fscroll, 0, y)
            if spot is None:
                return
            fy, height = spot[1], self.fscroll.get_allocated_height()
            way = -1 if fy < PAGE_EDGE else (1 if fy > height - PAGE_EDGE else 0)
            if way == 0 or not 0 <= self.fpage + way < self.fpages:
                self.stop_edge()
                return
            if way != self.edge_dir:
                self.stop_edge()
            self.edge_dir = way
            if not self.edge_timer:
                self.edge_timer = GLib.timeout_add(PAGE_EDGE_MS, self.edge_turn)

        def edge_turn(self):
            self.edge_timer = 0
            if self.drag is not None and self.fpaged:
                self.show_page(self.fpage + self.edge_dir)
            return False

        def stop_edge(self):
            if self.edge_timer:
                GLib.source_remove(self.edge_timer)
                self.edge_timer = 0
            self.edge_dir = 0

        # ------------------------------------------------------ actions --
        def on_activate(self, _flow, child):
            kind, key = child.get_child().kite
            if kind == "folder":
                self.open_folder(key)
            else:
                self.launch(key)

        def open_first(self, *_):
            # GTK's search box says "changed" 150 ms after the last key: an
            # Enter before that would open a match of the text before. Draw
            # the lists for what the box says now first.
            if getattr(self, "shown_text", None) != self.entry.get_text():
                self.refresh()
            if DEBUG:
                print("kiteshell.start: open first of %d lists" % len(self.flows), flush=True)
            for fb in self.flows:
                child = fb.get_child_at_index(0)
                if child is not None:
                    self.on_activate(fb, child)
                    return
            for lst in self.file_lists:
                row = lst.get_row_at_index(0)
                if row is not None and lst.get_sensitive():     # never a file of the last search
                    self.on_result(row)
                    return

        def launch(self, app_id):
            """Start the app. GLib starts it through a short-lived middle
            process, so it is not the shell's child: it lives on when the
            shell ends or restarts. It runs in a scope of its own, apart
            from the desktop (kiteshell.appscope)."""
            from . import appscope
            self.cfg = record_use(self.cfg, app_id)
            self.save()
            ctx = appscope.hook(self.window.get_display().get_app_launch_context(), app_id)
            try:
                self.by_id[app_id]["info"].launch_uris_as_manager(
                    [], ctx, GLib.SpawnFlags.SEARCH_PATH, None, None, None, None)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)
            self.close()

        def edit_launcher(self, app_id):
            """The app's .desktop file in a window (kite-launcher-editor)."""
            self.run_tool("kite-launcher-editor " + GLib.shell_quote(app_id).replace("%", "%%"), "Edit launcher")

        def run_tool(self, command, name):
            """Start one of KiteOS's own programs by its command, whether or
            not its launcher is shown in Start."""
            from . import appscope
            ctx = appscope.hook(self.window.get_display().get_app_launch_context(), command.split()[0])
            try:
                info = Gio.AppInfo.create_from_commandline(
                    command, name, Gio.AppInfoCreateFlags.SUPPORTS_STARTUP_NOTIFICATION)
                info.launch([], ctx)
            except GLib.Error as e:
                print("kiteshell.start: %s" % e.message, file=sys.stderr)
            self.close()

        def ask_logind(self):
            """Only what logind says can be done (Secure Boot refuses
            hibernation, a desktop may have no sleep), with the same rule as
            the power button's card (kiteshell.power.choices): asked each
            time the menu opens, without waiting (A1-17)."""
            ids = {"Sleep": "sleep", "Hibernate": "hibernate", "Restart": "reboot", "Shut down": "poweroff"}
            methods = ("CanSuspend", "CanHibernate", "CanPowerOff", "CanReboot")
            answers = {}

            def apply():
                try:
                    from . import power
                    offered = {cid for cid, _i, _l, _c in power.choices(answers)}
                except Exception as e:              # the power module is missing: logind's word alone
                    print("kiteshell.start: power: %s" % e, file=sys.stderr)
                    offered = {cid for label, cid in ids.items()
                               if answers.get({"sleep": "CanSuspend", "hibernate": "CanHibernate",
                                               "reboot": "CanReboot", "poweroff": "CanPowerOff"}[cid],
                                              "yes") in ("yes", "challenge")}
                for label, cid in ids.items():
                    row = self.power_rows.get(label)
                    if row is not None:
                        row.set_visible(cid in offered)

            def done(bus, result, method):
                try:
                    answers[method] = bus.call_finish(result).unpack()[0]
                except GLib.Error:
                    answers[method] = None          # no logind (a container): as if yes
                if len(answers) == len(methods):
                    apply()
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            except GLib.Error:
                return
            for method in methods:
                bus.call("org.freedesktop.login1", "/org/freedesktop/login1",
                         "org.freedesktop.login1.Manager", method, None, GLib.VariantType("(s)"),
                         Gio.DBusCallFlags.NONE, 2000, None, done, method)

        def power(self, cmd):
            self.close(animate=False)
            if cmd is None:
                try:
                    from . import quick
                    quick.sign_out()
                    return
                except Exception as e:      # the panel's part is missing: logind's way
                    print("kiteshell.start: sign out: %s" % e, file=sys.stderr)
                    sid = os.environ.get("XDG_SESSION_ID")
                    cmd = ["loginctl", "terminate-session", sid] if sid else None
            if cmd:
                try:
                    GLib.spawn_async(cmd, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL)
                except GLib.Error as e:
                    print("kiteshell.start: %s" % e.message, file=sys.stderr)

        def open_folder(self, name):
            self.folder = name
            self.draw_panel()

        def on_press_capture(self, gesture, _n, x, y):
            """With a folder open: a press outside the folder but inside the
            drawer only closes the folder."""
            if self.folder is None:
                return
            for widget, inside_closes in ((self.fcard, False), (self.card, True)):
                spot = widget.translate_coordinates(self.window, 0, 0)
                if spot is None:
                    continue
                w, h = widget.get_allocated_width(), widget.get_allocated_height()
                if spot[0] <= x < spot[0] + w and spot[1] <= y < spot[1] + h:
                    if inside_closes:
                        gesture.set_state(Gtk.EventSequenceState.CLAIMED)   # the click goes no further
                        self.close_folder()
                    return

        def on_press(self, _window, event):
            """A press nobody in the drawer took: outside the drawer it closes."""
            if not self.is_open:
                return True
            spot = self.card.translate_coordinates(self.window, 0, 0)
            area = self.card.get_allocation()
            if spot is not None and not (spot[0] <= event.x_root < spot[0] + area.width and
                                         spot[1] <= event.y_root < spot[1] + area.height):
                self.close()
                return True
            return False

        def close_folder(self):
            """Shrink and fade the folder away (FOLDER_CLOSE_MS), then close it."""
            if self.folder is None or self.closing_folder:
                return
            self.rename_folder()
            self.closing_folder = True

            def closed():
                self.closing_folder = False
                if self.folder is None:
                    return
                self.folder = None
                self.draw_panel()
                self.refresh()          # the folder's icon shows its new contents
                self.window.set_focus(None)     # as on opening: no keyboard pop-up
            self.fold_animate(0.0, FOLDER_CLOSE_MS, closed)

        def rename_folder(self, *_):
            if self.folder is None:
                return False
            cfg = rename_folder(self.cfg, self.folder, self.title.get_text())
            if cfg is not self.cfg:
                self.folder = self.title.get_text().strip()
                if self.fpage_of is not None:
                    self.fpage_of = self.folder          # same folder, same page
                self.cfg = cfg
                self.save()
            return False

        def changed(self):
            self.cfg = tidy(self.cfg)
            if self.folder is not None and self.folder not in self.cfg["folders"]:
                self.folder = None
            self.save()
            self.refresh()

        # ---------------------------------------------------- drag & drop --
        # Like Android: over the edges of a tile, the others move aside to
        # show where the app will land; over the middle of a tile in All apps,
        # it highlights to make (or fill) a folder, and a folder held this way
        # opens. Out of an open folder, the folder closes and the drag goes on
        # in All apps.
        def on_drag_begin(self, widget, _ctx):
            self.busy_add(1)
            self.drag = {"src": self.item_key(widget.kite), "from": None if widget.where == "main" else widget.where,
                         "zone": None, "target": None, "dropped": False}
            widget.box.get_style_context().add_class("dragged")

        def on_drag_end(self, _widget, _ctx):
            self.busy_add(-1)
            self.stop_hold()
            self.stop_edge()
            dropped = self.drag and self.drag.get("dropped")
            self.drag = None
            if not dropped:
                self.refresh()     # cancelled: everything back where it was

        @staticmethod
        def flow_of(widget):
            """The FlowBox a tile is in, and that flow's container: None (All
            apps) or the open folder's name."""
            w = widget
            while w is not None and not isinstance(w, Gtk.FlowBox):
                w = w.get_parent()
            if w is None or not hasattr(w, "live"):
                return None, None
            return w, (None if w.where == "main" else w.where)

        def ensure_ghost(self, fb, src):
            """Dragging into a grid that has no tile for SRC: a faint one
            takes its place, so the gap shows where it will land."""
            if src in fb.live:
                return
            kind, key = ("folder", src[7:]) if src.startswith("folder:") else ("app", src)
            fb.live.append(src)
            fb.add(self.tile(kind, key, fb.where, ghost=True))
            fb.show_all()
            if fb is self.folder_flow:
                self.fit_folder()          # one more tile: the folder may grow a column, a row or a page

        def on_drag_motion(self, widget, ctx, x, y, time_):
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE, time_)
            d = self.drag
            if d is None:
                return True
            role = widget.role
            self.drag_edge(widget, y)
            if role == "outside-panel":
                if self.folder is not None:      # dragged out of the open folder
                    self.folder = None
                    self.draw_panel()
                return True
            if role in ("main-end", "folder-end"):
                return True
            fb, container = self.flow_of(widget)
            if fb is None:
                return True
            target = self.item_key(widget.kite)
            if target == d["src"]:
                return True
            zone = drop_zone(x, widget.get_allocated_width(),
                             container is None and not d["src"].startswith("folder:"))   # no folders in folders
            self.mark(widget, zone == "into")
            d["zone"], d["target"] = zone, target
            if zone == "into":
                if widget.kite[0] == "folder" and not self.hold_timer:
                    self.hold_timer = GLib.timeout_add(HOLD_OPEN_MS, self.hold_open, widget.kite[1])
                return True
            self.stop_hold()
            self.ensure_ghost(fb, d["src"])
            fb.live[:] = move_item(fb.live, d["src"], target, zone == "after")
            fb.invalidate_sort()
            return True

        def on_drag_leave(self, widget, *_):
            if getattr(widget, "role", "") == "tile":
                self.mark(widget, False)
                self.stop_hold()

        @staticmethod
        def mark(widget, on):
            ctx = widget.box.get_style_context()
            (ctx.add_class if on else ctx.remove_class)("drop-into")

        def hold_open(self, name):
            self.hold_timer = 0
            if self.drag is not None and name in self.cfg["folders"]:
                self.folder = name
                self.draw_panel()
            return False

        def stop_hold(self):
            if self.hold_timer:
                GLib.source_remove(self.hold_timer)
                self.hold_timer = 0

        def on_drop(self, widget, _ctx, _x, _y, _data, *_):
            d = self.drag
            if d is None:
                return
            d["dropped"] = True
            src = d["src"]
            role = widget.role
            if role == "tile" and d["zone"] == "into":
                kind, key = widget.kite
                cfg = self.cfg
                if d["from"] is not None:        # out of a folder first
                    cfg = commit_drop(cfg, src, d["from"], None, cfg["order"] + [src])
                self.cfg = add_to_folder(cfg, key, src) if kind == "folder" else make_folder(cfg, src, key)
            elif role == "tile" or role in ("main-end", "folder-end"):
                if role == "tile":
                    fb, container = self.flow_of(widget)
                elif role == "folder-end" and self.folder_flow is not None:
                    fb, container = self.folder_flow, self.folder
                else:
                    fb, container = self.main_flow, None
                if fb is None:
                    return
                if src not in fb.live:
                    fb.live.append(src)
                if container is not None and src.startswith("folder:"):
                    return                       # no folders in folders
                self.cfg = commit_drop(self.cfg, src, d["from"], container, list(fb.live))
            else:
                return
            self.stop_hold()
            self.changed()

        # ---------------------------------------------------- right-click --
        def on_button(self, widget, event):
            if event.button != 3 or widget.where == "phone":
                return False
            kind, key = widget.kite
            if kind == "app" and classify(self.by_id[key]) == "phone":
                return False                     # a phone app goes in no folder, and the phone names it
            menu = style(Gtk.Menu(), "kite-menu")
            if kind == "app" and widget.where != "search":
                if widget.where not in ("main", "recent"):      # in a folder
                    item = Gtk.MenuItem(label="Move out of folder")
                    item.connect("activate", lambda *_: self.do(
                        lambda: commit_drop(self.cfg, key, widget.where, None, self.cfg["order"] + [key])))
                    menu.append(item)
                sub = style(Gtk.Menu(), "kite-menu")
                for name in self.cfg["folders"]:
                    if name != widget.where:
                        it = Gtk.MenuItem(label=name)
                        it.connect("activate", lambda _i, n=name: self.do(lambda: add_to_folder(self.cfg, n, key)))
                        sub.append(it)
                if self.cfg["folders"]:
                    sub.append(Gtk.SeparatorMenuItem())
                hint = Gtk.MenuItem(label="New folder: drag onto another app")
                hint.set_sensitive(False)
                sub.append(hint)
                item = Gtk.MenuItem(label="Add to folder")
                item.set_submenu(sub)
                menu.append(item)
                menu.append(Gtk.SeparatorMenuItem())
            if kind == "app":
                item = Gtk.MenuItem(label="Edit launcher…")
                item.connect("activate", lambda *_: self.edit_launcher(key))
                menu.append(item)
            else:
                item = Gtk.MenuItem(label="Remove folder (apps stay)")
                item.connect("activate", lambda *_: self.do(lambda: unfold(self.cfg, key)))
                menu.append(item)
            menu.show_all()
            self.busy_add(1)
            menu.connect("deactivate", lambda *_: self.busy_add(-1))
            menu.attach_to_widget(widget)
            menu.popup_at_pointer(event)
            return True

        def do(self, change):
            self.cfg = change()
            self.changed()

        # --------------------------------------------------------- keys --
        def on_key(self, _w, event):
            if event.keyval == Gdk.KEY_Escape:
                # An open folder closes first; otherwise Start closes, search
                # text or not (it is cleared for the next opening anyway).
                if self.folder is not None:
                    self.close_folder()
                else:
                    self.close()
                return True
            # Enter in the search box opens the first match. Done here, not
            # by the entry's key binding: bindings are matched by key code,
            # and a virtual keyboard (wtype, on-screen keyboards) brings
            # keymaps of its own that GTK 3's bindings do not always follow.
            if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter) and self.entry.has_focus():
                self.open_first()
                return True
            if event.keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down, Gdk.KEY_Up, Gdk.KEY_KP_Up) \
                    and self.folder is None and self.arrow(event.keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down)):
                return True
            # Typing anywhere searches (it closes an open folder).
            if not self.entry.has_focus() and not self.title.has_focus() \
                    and event.string and event.string.isprintable():
                # Put the character in ourselves: when the keyboard arrives
                # with this very key (Start opened by a click on the bar),
                # the entry is not focused yet and would drop it.
                self.entry.grab_focus_without_selecting()
                pos = self.entry.get_position()
                self.entry.insert_text(event.string, pos)
                self.entry.set_position(pos + len(event.string))
                return True
            return False

        def on_focus_widget(self, _window, widget):
            """The arrow keys select the tile they land on; when the focus
            goes elsewhere (back to the search box, to another group), that
            tile must not stay marked. While searching, the first match is
            marked whenever the search box has the focus: Enter opens it."""
            flows = list(self.flows)
            if self.folder_flow is not None:
                flows.append(self.folder_flow)
            for fb in flows:
                if widget is None or not widget.is_ancestor(fb):
                    fb.unselect_all()
            for lst in self.file_lists:
                if widget is None or not widget.is_ancestor(lst):
                    lst.unselect_all()
                elif isinstance(widget, Gtk.ListBoxRow):
                    lst.select_row(widget)
            # The arrow keys cross a paged folder's pages: the page turns to
            # the app they land on.
            if self.fpaged and widget is not None and widget.get_parent() is self.folder_flow                     and self.folder_flow is not None:
                page = page_of(widget.get_index(), self.fcols, self.fper)
                if page != self.fpage:
                    self.show_page(page)
            if widget is self.entry and self.entry.get_text().strip():
                self.mark_first()

        def on_active(self, window, *_):
            # GTK on Wayland does not always send focus-out-event when the
            # compositor moves the keyboard to another window; is-active
            # follows it.
            if window.is_active():
                self.was_active = True
            else:
                self.on_focus_out()

        def on_focus_out(self, *_):
            # Another window took the keyboard: close (not while one of its
            # menus, its power menu or a drag is open).
            def check():
                self.focus_id = 0
                if self.is_open and self.was_active and self.busy == 0 and not self.window.is_active():
                    self.close(by_focus=True)
                return False
            if not self.focus_id:
                self.focus_id = GLib.timeout_add(150, check)
            return False

    return Start(app)


def start(app):
    """Called once by kite-shell after its application has started."""
    global _start
    if _start is None:
        _start = _make_start(app)
    return _start


def stop(_app=None):
    global _start
    if _start is not None:
        _start.stop()
        _start = None


def main(argv=None):
    argv = sys.argv if argv is None else argv
    if len(argv) > 1 and argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    app = Gtk.Application(application_id=os.environ.get("KITE_SHELL_APP_ID", "org.kiteos.Shell.Test.Start"))

    def startup(a):
        a.hold()
        start(a)
    app.connect("startup", startup)
    app.connect("activate", lambda a: a.activate_action("start", None))
    app.connect("shutdown", stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, 15, app.quit)
    return app.run(argv[:1])


if __name__ == "__main__":
    sys.exit(main())
