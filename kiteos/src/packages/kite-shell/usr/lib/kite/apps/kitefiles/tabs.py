"""The tabs of a Files window, without GTK: their order, the chosen one, and
each tab's own history (Back and Forward). The window keeps a page (a folder
view with its own selection and scroll position) for each tab beside this
model, in `Tab.page`.

Behaviour follows Windows 11's File Explorer and the browsers people know:
Ctrl+T adds a tab at the end; a folder opened "in a new tab" (middle click,
the menu) lands right after the current tab, a second one after that, and so
on, without taking the focus; closing the chosen tab chooses its right-hand
neighbour (the left one when it was the last); Ctrl+1..8 choose the first to
eighth tab and Ctrl+9 the last one (kitetabs, the same in every app)."""
import os
import sys

try:
    import kitetabs
except ImportError:                   # run from the source tree or a test
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "ui"))
    import kitetabs

from . import names  # noqa: E402

HISTORY_LIMIT = 100


class History:
    """Where one tab has been. `location` is where it is now."""

    def __init__(self, location=None):
        self.location = location
        self.back = []
        self.forward = []

    def visit(self, location):
        """Go to LOCATION as a new step: the old place goes on the back list
        and the forward list is dropped. False when LOCATION is where we are."""
        if location == self.location:
            return False
        if self.location is not None:
            self.back.append(self.location)
            del self.back[:-HISTORY_LIMIT]
        self.forward = []
        self.location = location
        return True

    def go_back(self):
        if not self.back:
            return None
        self.forward.append(self.location)
        self.location = self.back.pop()
        return self.location

    def go_forward(self):
        if not self.forward:
            return None
        self.back.append(self.location)
        self.location = self.forward.pop()
        return self.location

    @property
    def can_go_back(self):
        return bool(self.back)

    @property
    def can_go_forward(self):
        return bool(self.forward)


class Tab:
    def __init__(self, location):
        self.id = kitetabs.new_id()
        self.history = History(location)
        self.page = None              # the window's widgets for this tab

    @property
    def location(self):
        return self.history.location

    def __repr__(self):
        return "Tab(%d, %r)" % (self.id, self.location)


class Tabs(kitetabs.TabList):
    """An ordered list of tabs and the chosen one (`current`, an index, -1
    when there are none); the order rules are kitetabs.TabList's, shared
    with Terminal and Text Editor."""

    def new(self, location, select=True):
        """A new tab at the end (Ctrl+T, the + button, a new window)."""
        return self.add(Tab(location), select)

    def open_beside(self, location, select=False):
        """A folder opened in a new tab from the current one: after the
        current tab, and after the tabs opened from it just before."""
        return self.add_beside(Tab(location), select)


def title_for(location, home=None, places=None):
    """The name a tab (and the window) shows for LOCATION."""
    home = (home or os.path.expanduser("~")).rstrip("/") or "/"
    if location == "trash:":
        return "Trash"
    if location == "recent:":
        return "Recent"
    if location == "computer:":
        return "Computer"
    if not location:
        return "Files"
    if location.rstrip("/") == home:
        return "Home"
    if places and location in places:
        return places[location]
    if location == "/":
        return "File system"
    return names.base(location) or location


def icon_for(location, home=None, special=None):
    """The 16 px symbolic icon of a tab: the place's own one where it has one
    (SPECIAL maps the XDG folders' paths to their icons), a folder otherwise."""
    home = (home or os.path.expanduser("~")).rstrip("/") or "/"
    if location == "trash:":
        return "user-trash-symbolic"
    if location == "recent:":
        return "document-open-recent-symbolic"
    if location == "computer:":
        return "computer-symbolic"
    if location and location.rstrip("/") == home:
        return "user-home-symbolic"
    if location == "/":
        return "drive-harddisk-symbolic"
    if special and location in special:
        return special[location]
    return "folder-symbolic"
