"""The order of the tabs in a KiteOS app window, without GTK: which tab is
chosen, where a new one goes, what closing one chooses, and which keys work
the tabs. Files, Terminal and Text Editor share it with the tab strip in
their title bars (kiteui.TitleTabs), so the three behave alike.

A tab is any object with an `id` attribute (an int, unique in the window).

Behaviour follows Windows 11 (File Explorer, Terminal, Notepad) and the
browsers people know: a new tab goes at the end and is chosen; a tab opened
"beside" the current one (a folder opened in a new tab) lands right after
it, a second one after that, without taking the focus; closing the chosen
tab chooses its right-hand neighbour (the left one when it was the last);
Ctrl+1..8 choose the first to eighth tab and Ctrl+9 the last one."""
import itertools

_ids = itertools.count(1)


def new_id():
    """A tab id unique in this process."""
    return next(_ids)


class TabList:
    """An ordered list of tabs and the chosen one (`current`, an index, -1
    when there are none)."""

    def __init__(self):
        self.tabs = []
        self.current = -1
        self._insert_at = None        # where the next background tab goes

    def __len__(self):
        return len(self.tabs)

    def __iter__(self):
        return iter(self.tabs)

    def __getitem__(self, i):
        return self.tabs[i]

    @property
    def active(self):
        return self.tabs[self.current] if 0 <= self.current < len(self.tabs) else None

    def index(self, tab):
        return self.tabs.index(tab)

    def find(self, tab_id):
        """The tab with id TAB_ID, or None."""
        for tab in self.tabs:
            if tab.id == tab_id:
                return tab
        return None

    def add(self, tab, select=True):
        """TAB at the end (Ctrl+T, the + button, a new window)."""
        self.tabs.append(tab)
        if select or self.current < 0:
            self.select(len(self.tabs) - 1)
        return tab

    def add_beside(self, tab, select=False):
        """TAB after the current tab, and after the tabs opened from it just
        before (a folder opened in a new tab)."""
        if self.current < 0:
            return self.add(tab)
        at = self._insert_at if self._insert_at is not None else self.current + 1
        at = max(0, min(at, len(self.tabs)))
        self.tabs.insert(at, tab)
        if at <= self.current:
            self.current += 1
        if select:
            self.select(at)
        else:
            self._insert_at = at + 1
        return tab

    def select(self, index):
        if not self.tabs:
            self.current = -1
            return None
        index = max(0, min(index, len(self.tabs) - 1))
        if index != self.current:
            self._insert_at = None
        self.current = index
        return self.tabs[index]

    def select_next(self, step=1):
        """Ctrl+Tab (STEP 1) and Ctrl+Shift+Tab (-1), round the ends."""
        if self.tabs:
            self.select((self.current + step) % len(self.tabs))
        return self.active

    def select_number(self, n):
        """Ctrl+N: N = 1..8 is that tab (if there is one), 9 the last tab."""
        if not self.tabs or n < 1:
            return None
        if n == 9:
            return self.select(len(self.tabs) - 1)
        if n > len(self.tabs):
            return None
        return self.select(n - 1)

    def close(self, index):
        """Remove the tab at INDEX; returns it. The chosen tab moves to the
        right-hand neighbour when the chosen one closes."""
        tab = self.tabs.pop(index)
        if self._insert_at is not None and index < self._insert_at:
            self._insert_at -= 1
        if not self.tabs:
            self.current = -1
            self._insert_at = None
        elif index < self.current:
            self.current -= 1
        elif index == self.current:
            self.current = min(index, len(self.tabs) - 1)
            self._insert_at = None
        return tab

    def move(self, old, new):
        """Drag a tab from OLD to NEW (indices); the chosen tab stays chosen."""
        new = max(0, min(new, len(self.tabs) - 1))
        if old == new:
            return
        chosen = self.active
        tab = self.tabs.pop(old)
        self.tabs.insert(new, tab)
        self.current = self.tabs.index(chosen)
        self._insert_at = None


def key_action(key, ctrl=False, shift=False, alt=False, terminal=False):
    """What a key press does to the tabs: ("new",), ("close",), ("step", 1 or
    -1), ("number", 1..9) or None. KEY is the GDK name of the key without
    Shift ("t", "Tab", "ISO_Left_Tab", "Page_Down", "3").

    Every app: Ctrl+Tab and Ctrl+Page Down the next tab, Ctrl+Shift+Tab and
    Ctrl+Page Up the one before, Ctrl+1..9 a tab by its place. Ctrl+T a new
    tab and Ctrl+W closes one, except in a TERMINAL, where the shell owns
    those two (Ctrl+W deletes a word, Ctrl+T swaps two letters) and the tab
    keys are Ctrl+Shift+T and Ctrl+Shift+W, as in Windows Terminal; the
    Ctrl+Shift forms work in every app."""
    if not ctrl or alt:
        return None
    if key in ("Tab", "KP_Tab", "ISO_Left_Tab"):
        return ("step", -1 if shift or key == "ISO_Left_Tab" else 1)
    if key in ("Page_Down", "KP_Page_Down", "KP_Next", "Next") and not shift:
        return ("step", 1)
    if key in ("Page_Up", "KP_Page_Up", "KP_Prior", "Prior") and not shift:
        return ("step", -1)
    if len(key) == 1 and key in "123456789" and not shift:
        return ("number", int(key))
    lower = key.lower()
    if lower in ("t", "w"):
        if terminal and not shift:
            return None
        return ("new",) if lower == "t" else ("close",)
    return None


# ------------------------------------------- a tab dropped near its strip --
# A tab let go of just under its own tab bar was meant to stay, not to leave
# for a window of its own (owner, 2026-12-02): a drop up to this far below
# the bar, anywhere across the window, counts as back on the strip. Only a
# drop further down, or outside the window, opens a new window. Pixels at
# text scale 1.0; it grows with the text scale, as the bar does.
TEAR_TOLERANCE = 50


def tear_tolerance(text_scale=1.0):
    """The tolerance in pixels at TEXT_SCALE (Settings' text size)."""
    try:
        text_scale = float(text_scale)
    except (TypeError, ValueError):
        text_scale = 1.0
    return int(round(TEAR_TOLERANCE * (text_scale if text_scale > 0 else 1.0)))


def drop_on_strip(x, y, window, bar_bottom, tolerance):
    """Does a tab let go of at (X, Y) count as back on its own strip?
    WINDOW is the window's visible area (left, top, right, bottom) and
    BAR_BOTTOM the tab bar's lower edge, all in the same coordinates as X
    and Y. Yes inside the window from its top down to TOLERANCE below the
    bar; no below that and anywhere outside the window. X or Y None (the
    pointer's place unknown): no, a new window as before."""
    if x is None or y is None:
        return False
    left, top, right, bottom = window
    if not (left <= x < right and top <= y < bottom):
        return False
    return y <= bar_bottom + tolerance


def pointer_inside(x, y, width, height):
    """Is the point (x, y), in a tab's own coordinates, on a tab WIDTH by HEIGHT?
    A "leave" for a pointer that still is on the tab (the layout moved by a
    pixel when the close button appeared) must not end the hover."""
    return 0 <= x < width and 0 <= y < height


def nearest_slot(x, slots):
    """The index of the tab nearest X along the row; SLOTS are the tabs'
    (left, right) in order. A place over a tab is that tab; between or past
    the tabs, the one whose middle is nearest. None when there are no tabs."""
    if not slots:
        return None
    for i, (left, right) in enumerate(slots):
        if left <= x < right:
            return i
    return min(range(len(slots)), key=lambda i: abs(x - (slots[i][0] + slots[i][1]) / 2.0))
