"""What lies where on Home: pages of apps and folders, and the dock. No GTK.

    {"version": 1,
     "pages": [["kite-files.desktop", "folder:1", ...], ...],
     "dock": ["kite-calls.desktop", ...],             at most DOCK
     "folders": {"1": {"name": "Tools", "apps": [desktop ids]}},
     "lost": {desktop id: [page, place]}}             gone apps: they come back to their place

Kept in ~/.config/kite/home.json. An item is a desktop id or "folder:ID".
Pages have no gaps, as KiteOS's Start: the items flow, nothing is re-sorted.
How many a page holds depends on the screen (flow()); a page that has more
goes on over the next screen without being changed on disk, so that turning
the phone or a larger text never moves anything for good.

Every function takes a layout and returns a new one."""
import copy
import json
import os

COLUMNS = 4
DOCK = 4
FOLDER = "folder:"
FOLDER_MAX = 24
LOST_MAX = 60

# The first arrangement: what a new phone shows (docs/design, screen Main).
# Each entry is one place; the first of its choices that is installed is taken.
FIRST_DOCK = (("kite-calls", "org.kiteos.Calls", "kite-dialer", "org.gnome.Calls"),
              ("kite-messages", "org.kiteos.Messages", "sm.puri.Chatty"),
              ("kite-browser", "org.kiteos.Browser", "brave-browser", "com.brave.Browser", "firefox"),
              ("kite-camera",))
FIRST_PAGE = (("kite-calendar", "org.gnome.Calendar"), ("kite-photos", "kite-preview"), ("kite-music",),
              ("kite-weather", "org.gnome.Weather"), ("kite-contacts", "org.kiteos.Contacts"),
              ("org.kiteos.Notes", "kite-notes"), ("kite-files",),
              ("folder", "Tools", (("kite-calc",), ("kite-clock",), ("kite-recorder",), ("kite-text",))))
SECOND_PAGE = (("kite-settings",), ("kite-apps",), ("kite-video",), ("kite-terminal",), ("kite-tasks",))


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "kite", "home.json")


def is_folder(item):
    return item.startswith(FOLDER)


def _first_of(names, installed):
    for name in names:
        if name + ".desktop" in installed:
            return name + ".desktop"
    return None


def first(installed):
    """The layout of a new phone with the desktop ids INSTALLED."""
    layout = {"version": 1, "pages": [], "dock": [], "folders": {}, "lost": {}}
    taken = set()

    def take(names):
        found = _first_of([n for n in names if n + ".desktop" not in taken], installed)
        if found:
            taken.add(found)
        return found
    for names in FIRST_DOCK:
        found = take(names)
        if found:
            layout["dock"].append(found)
    for page in (FIRST_PAGE, SECOND_PAGE):
        items = []
        for entry in page:
            if entry[0] == "folder":
                apps = [a for a in (take(names) for names in entry[2]) if a]
                if len(apps) > 1:
                    key = _new_key(layout)
                    layout["folders"][key] = {"name": entry[1], "apps": apps}
                    items.append(FOLDER + key)
                else:
                    items += apps
            else:
                found = take(entry)
                if found:
                    items.append(found)
        if items:
            layout["pages"].append(items)
    if not layout["pages"]:
        layout["pages"] = [[]]
    return layout


def _new_key(layout):
    used = {int(k) for k in layout["folders"] if k.isdigit()}
    n = 1
    while n in used:
        n += 1
    return str(n)


def checked(data):
    """DATA from the file as a sound layout, or None when it is not one. A
    file somebody edited by hand must not keep Home from coming up."""
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list):
        return None

    def ids(value):
        return [v for v in value if isinstance(v, str) and v] if isinstance(value, list) else []
    out = {"version": 1, "pages": [], "dock": [], "folders": {}, "lost": {}}
    seen = set()
    folders = data.get("folders") if isinstance(data.get("folders"), dict) else {}
    for page in data["pages"]:
        items = []
        for item in ids(page):
            if item in seen:
                continue
            if is_folder(item):
                known = folders.get(item[len(FOLDER):])
                if not isinstance(known, dict):
                    continue
                apps = [a for a in ids(known.get("apps")) if not is_folder(a) and a not in seen][:FOLDER_MAX]
                if not apps:
                    continue
                seen.update(apps)
                name = known.get("name")
                out["folders"][item[len(FOLDER):]] = {"name": name if isinstance(name, str) and name else "Folder",
                                                      "apps": apps}
            seen.add(item)
            items.append(item)
        out["pages"].append(items)
    for item in ids(data.get("dock")):
        if item not in seen and not is_folder(item) and len(out["dock"]) < DOCK:
            seen.add(item)
            out["dock"].append(item)
    lost = data.get("lost")
    if isinstance(lost, dict):
        for key, place in list(lost.items())[:LOST_MAX]:
            if isinstance(place, list) and len(place) == 2 and all(isinstance(v, int) and v >= 0 for v in place):
                out["lost"][key] = place
    return tidy(out)


def renamed(text):
    """Web apps of the browser's first version have other launchers since (kitebrowser/webapps.py, write_moved)."""
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    try:
        with open(os.path.join(base, "kite", "webapps", "moved.names"), encoding="utf-8") as f:
            pairs = [line.split() for line in f]
    except OSError:
        return text
    for old, new in (p for p in pairs if len(p) == 2):
        text = text.replace(json.dumps(old), json.dumps(new))
    return text


def load(file=None):
    try:
        with open(file or path(), encoding="utf-8") as f:
            return checked(json.loads(renamed(f.read())))
    except (OSError, ValueError):
        return None


def save(layout, file=None):
    file = file or path()
    os.makedirs(os.path.dirname(file), exist_ok=True)
    tmp = file + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(layout, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, file)


def tidy(layout):
    """Folders of one app become the app, empty folders and pages go; at
    least one page stays."""
    out = copy.deepcopy(layout)
    pages = []
    for page in out["pages"]:
        items = []
        for item in page:
            if is_folder(item):
                folder = out["folders"].get(item[len(FOLDER):])
                if not folder or not folder["apps"]:
                    out["folders"].pop(item[len(FOLDER):], None)
                    continue
                if len(folder["apps"]) == 1:
                    items.append(folder["apps"][0])
                    del out["folders"][item[len(FOLDER):]]
                    continue
            items.append(item)
        if items:
            pages.append(items)
    out["pages"] = pages or [[]]
    used = {i[len(FOLDER):] for page in out["pages"] for i in page if is_folder(i)}
    out["folders"] = {k: v for k, v in out["folders"].items() if k in used}
    return out


def where(layout, item):
    """("page", page, place), ("dock", place), ("folder", id, place) or None."""
    for p, page in enumerate(layout["pages"]):
        if item in page:
            return "page", p, page.index(item)
    if item in layout["dock"]:
        return "dock", layout["dock"].index(item)
    for key, folder in layout["folders"].items():
        if item in folder["apps"]:
            return "folder", key, folder["apps"].index(item)
    return None


def sync(layout, installed):
    """The layout with the apps that are INSTALLED now: one that went (an
    update may take it away for a minute) leaves its place in "lost" and
    comes back to it."""
    out = copy.deepcopy(layout)
    for p, page in enumerate(out["pages"]):
        for item in [i for i in page if not is_folder(i) and i not in installed]:
            out["lost"][item] = [p, page.index(item)]
            page.remove(item)
    for i, item in enumerate(list(out["dock"])):
        if item not in installed:
            out["lost"][item] = [1000, i]
            out["dock"].remove(item)
    for key, folder in out["folders"].items():
        spot = where(out, FOLDER + key)
        for app in [a for a in folder["apps"] if a not in installed]:
            if spot is not None:                # it comes back beside the folder, which may be gone by then
                out["lost"][app] = [spot[1], spot[2] + 1]
            folder["apps"].remove(app)
    for item, (p, place) in list(out["lost"].items()):
        if item in installed:
            del out["lost"][item]
            if where(out, item) is not None:
                continue
            if p == 1000 and len(out["dock"]) < DOCK:
                out["dock"].insert(min(place, len(out["dock"])), item)
            else:
                page = out["pages"][min(p, len(out["pages"]) - 1)]
                page.insert(min(place, len(page)), item)
    while len(out["lost"]) > LOST_MAX:
        del out["lost"][next(iter(out["lost"]))]
    return tidy(out)


def _without(layout, item):
    out = copy.deepcopy(layout)
    for page in out["pages"]:
        if item in page:
            page.remove(item)
    if item in out["dock"]:
        out["dock"].remove(item)
    for folder in out["folders"].values():
        if item in folder["apps"]:
            folder["apps"].remove(item)
    return out


def remove(layout, item):
    """ITEM off Home (the app stays installed). A folder goes with what is in it."""
    out = _without(layout, item)
    out["lost"].pop(item, None)
    if is_folder(item):
        out["folders"].pop(item[len(FOLDER):], None)
    return tidy(out)


def add(layout, item, capacity=16):
    """ITEM after the last one of the last page (or on a new page when that
    is full). No change when it is on Home already."""
    if where(layout, item) is not None:
        return layout
    out = copy.deepcopy(layout)
    if len(out["pages"][-1]) >= capacity:
        out["pages"].append([])
    out["pages"][-1].append(item)
    return tidy(out)


def move(layout, item, page, place, keep_pages=False):
    """ITEM to PLACE of PAGE (one past the last page: a new one). KEEP_PAGES:
    empty pages stay for now (while a finger still holds the item)."""
    out = _without(layout, item)
    while len(out["pages"]) <= page:
        out["pages"].append([])
    out["pages"][page].insert(max(0, min(place, len(out["pages"][page]))), item)
    return out if keep_pages else tidy(out)


def stepped(layout, item, by):
    """ITEM one place on (BY 1) or back (-1), over the page's end too; LAYOUT itself where there is no such place."""
    spot = where(layout, item)
    if not spot or spot[0] != "page":
        return layout
    _kind, page, place = spot
    place += by
    if place < 0:
        page, place = page - 1, 10 ** 6
    elif place >= len(layout["pages"][page]):
        page, place = page + 1, 0
    out = move(layout, item, page, place) if page >= 0 else layout
    return layout if out["pages"] == layout["pages"] else out


def to_dock(layout, item, place, keep_pages=False):
    """ITEM into the dock at PLACE. A full dock gives its last app back to
    the page the new one came from. Folders do not go into the dock."""
    if is_folder(item):
        return layout
    source = where(layout, item)
    out = _without(layout, item)
    if len(out["dock"]) >= DOCK:
        pushed = out["dock"].pop(DOCK - 1 if place < DOCK - 1 else 0)
        if source and source[0] == "page":
            out["pages"][source[1]].insert(source[2], pushed)
        else:
            out["pages"][-1].append(pushed)
    out["dock"].insert(max(0, min(place, len(out["dock"]))), item)
    return out if keep_pages else tidy(out)


def into(layout, item, target, name="Folder"):
    """ITEM dropped on TARGET: into that folder, or both into a new one."""
    if item == target or is_folder(item):
        return layout
    spot = where(layout, target)
    if spot is None or spot[0] != "page":
        return layout
    out = _without(layout, item)
    page = next(p for p in out["pages"] if target in p)
    if is_folder(target):
        apps = out["folders"][target[len(FOLDER):]]["apps"]
        if len(apps) >= FOLDER_MAX:
            return layout
        apps.append(item)
    else:
        key = _new_key(out)
        out["folders"][key] = {"name": name, "apps": [target, item]}
        page[page.index(target)] = FOLDER + key
    return tidy(out)


def out_of_folder(layout, item):
    """ITEM out of its folder, to the place after the folder."""
    spot = where(layout, item)
    if spot is None or spot[0] != "folder":
        return layout
    out = copy.deepcopy(layout)
    folder = FOLDER + spot[1]
    out["folders"][spot[1]]["apps"].remove(item)
    for page in out["pages"]:
        if folder in page:
            page.insert(page.index(folder) + 1, item)
    return tidy(out)


def rename(layout, folder, name):
    name = " ".join((name or "").split())[:40]
    key = folder[len(FOLDER):]
    if not name or key not in layout["folders"]:
        return layout
    out = copy.deepcopy(layout)
    out["folders"][key]["name"] = name
    return out


def flow(pages, capacity):
    """What each screen shows: [(page, first place, [items])]. A page with
    more than CAPACITY goes on over the next screen."""
    capacity = max(1, capacity)
    screens = []
    for p, page in enumerate(pages):
        for start in range(0, max(1, len(page)), capacity):
            screens.append((p, start, page[start:start + capacity]))
    return screens


# ---------------------------------------------------------------- where on the screen --
class Grid:
    """The places of Home for a screen of WIDTH x HEIGHT whose bars take TOP
    and BOTTOM. The numbers, all on the grid of 4 (docs/PHONE-UX.md, Spacing):

        360 = 16 + 4 x 64 + 3 x 24 + 16     a tile of glass is 64, its icon 48 (8 all round)
        a cell is a tile and one gap wide (88), so that a name may be wider than its tile
        and stands centred under it
        dock  328 = 16 + 5 x 40 + 4 x 24 + 16, 72 high: 16 all round, from margin to margin
        labels, 16, dots of 8, 16, dock, 12, gesture bar

    A wider screen gets wider gaps, never other margins. CELL_H is what one app
    with its name needs. The rows stand at the foot, where the thumb is."""
    SIDE, TILE, GAP_Y = 16, 64, 8
    DOCK_H, DOCK_GAP, DOTS = 72, 12, 40
    DOCK_ICON, DOCK_PAD, DOCK_ICONS = 40, 16, 5

    def __init__(self, width, height, top, bottom, cell_h=96, head=112, left=0, right=0):
        self.width, self.height = width, height
        self.land = width > height
        room = width - left - right - 2 * self.SIDE
        self.columns = COLUMNS if not self.land else max(COLUMNS, min(8, (room + 24) // (self.TILE + 24)))
        self.cell_h = cell_h
        self.gap_y = self.GAP_Y if not self.land else 0
        self.dock_y = height - bottom - self.DOCK_GAP - self.DOCK_H
        self.dots_y = self.dock_y - self.DOTS
        first = top + (head if not self.land else 0)
        self.rows = max(1, (self.dots_y - first + self.gap_y) // (cell_h + self.gap_y))
        self.top = self.dots_y - self.rows * (cell_h + self.gap_y) + self.gap_y
        self.pitch = self.TILE + (room - self.columns * self.TILE) / (self.columns - 1)
        self.cell_w = min(self.pitch, self.TILE + 24)
        self.left = left + self.SIDE - (self.cell_w - self.TILE) / 2

        across = min(width - left - right, height) - 2 * self.SIDE          # turned, it keeps its width
        icons = self.DOCK_ICON * self.DOCK_ICONS + 2 * self.DOCK_PAD
        self.dock_gap = max(12, min(48, (across - icons) // (self.DOCK_ICONS - 1)))
        self.dock_w = icons + self.dock_gap * (self.DOCK_ICONS - 1)

    @property
    def dock_cell(self):
        """What a finger gets of the dock for one icon: up to the next one's,
        and at the ends no further than the glass."""
        return self.DOCK_ICON + min(self.dock_gap, 2 * self.DOCK_PAD)

    def dock_place(self, x):
        """Before which app of the dock a finger at X stands (Start is the first of the five)."""
        first = (self.width - self.dock_w) / 2 + self.DOCK_PAD + self.DOCK_ICON / 2
        return max(0, int((x - first) / (self.DOCK_ICON + self.dock_gap) + .5) - 1)

    @property
    def capacity(self):
        return self.rows * self.columns

    def rows_of(self, count):
        return max(1, (count + self.columns - 1) // self.columns)

    def rect(self, place, count):
        """(x, y, w, h) of PLACE on a page of COUNT items: the last row
        stands lowest, so two rows are at the foot, not at the head."""
        row = place // self.columns + self.rows - min(self.rows, self.rows_of(count))
        return (self.left + (place % self.columns) * self.pitch, self.top + row * (self.cell_h + self.gap_y),
                self.cell_w, self.cell_h)

    def place_at(self, x, y, count):
        """The place a finger at X, Y (on this page) means, 0 to COUNT, and
        how near it is to the middle of that cell (0 to 1): near the middle
        of another app means "into a folder with it"."""
        skipped = self.rows - min(self.rows, self.rows_of(count))
        row = int((y - self.top + self.gap_y / 2) // (self.cell_h + self.gap_y)) - skipped
        column = int((x - self.left + (self.pitch - self.cell_w) / 2) // self.pitch)
        row = max(0, min(self.rows_of(count) - 1 + (1 if skipped else 0), row))
        column = max(0, min(self.columns - 1, column))
        place = max(0, min(count, row * self.columns + column))
        rx, ry, rw, _rh = self.rect(min(place, max(0, count - 1)), count)
        dx, dy = abs(x - (rx + rw / 2)) / 32.0, abs(y - (ry + 40)) / 32.0
        return place, max(0.0, 1.0 - max(dx, dy))
