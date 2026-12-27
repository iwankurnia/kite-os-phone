"""Choosing a file or a folder, or a name to save under, on a phone.

`FileChooser` answers to the calls KiteOS's apps make on
Gtk.FileChooserDialog and Gtk.FileChooserNative, and takes their place on a
phone (install()): GTK's own needs more than twice this screen's width. It is
a window of its own as high as the screen, so a page, not a sheet; folders
are pages that Back leaves again.

Places first: the usual folders and what is plugged in; the folder the app
asked for lies open on top of them.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
import kitedate  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, GObject, Gtk  # noqa: E402

from . import metrics, motion, sheet, widgets, window  # noqa: E402

ACCEPT = (Gtk.ResponseType.OK, Gtk.ResponseType.ACCEPT, Gtk.ResponseType.YES, Gtk.ResponseType.APPLY)
FIRST = 200                     # rows made at once; the rest when the end comes near
FOLDERS = (("Downloads", GLib.UserDirectory.DIRECTORY_DOWNLOAD, "folder-download"),
           ("Documents", GLib.UserDirectory.DIRECTORY_DOCUMENTS, "folder-documents"),
           ("Pictures", GLib.UserDirectory.DIRECTORY_PICTURES, "folder-pictures"),
           ("Music", GLib.UserDirectory.DIRECTORY_MUSIC, "folder-music"),
           ("Videos", GLib.UserDirectory.DIRECTORY_VIDEOS, "folder-videos"))


def read_folder(path, hidden=False):
    """[(is a folder, name, size, changed)], folders first, by name."""
    found = []
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.name.startswith(".") and not hidden:
                continue
            try:
                info = entry.stat()
                found.append((entry.is_dir(), entry.name, info.st_size, info.st_mtime))
            except OSError:
                continue
    return sorted(found, key=lambda e: (not e[0], e[1].casefold()))


def shown(name):
    """NAME as words. A file from an old system or a camera may have one that is
    no text; GTK takes none of those, and one of them left the page empty."""
    return os.fsencode(name).decode("utf-8", "replace")


def icon_of(name, folder):
    if folder:
        return "folder"
    kind, _sure = Gio.content_type_guess(shown(name), None)
    icon = Gio.content_type_get_icon(kind)
    names = icon.get_names() if isinstance(icon, Gio.ThemedIcon) else []
    theme = Gtk.IconTheme.get_default()
    return next((n for n in names if not n.endswith("-symbolic") and theme.has_icon(n)), "text-x-generic")


class _Folder(window.Page):
    """One folder's page."""

    def __init__(self, chooser, path):
        self.chooser, self.path = chooser, path
        actions = [widgets.IconButton("folder-new-symbolic", "New folder", self.new_folder)] \
            if chooser.action != Gtk.FileChooserAction.OPEN else []
        # (the person's own folder is called as in the list of places, not by the name of the account)
        name = "Home" if os.path.realpath(path) == os.path.realpath(os.path.expanduser("~")) else os.path.basename(path.rstrip("/"))
        super().__init__(shown(name or path), actions=actions, foot=chooser.make_foot())
        self.on_shown = None
        self.load()

    def load(self):
        self.clear()
        self.set_state("loading")
        kiteui.run_async(lambda: read_folder(self.path), self.show_entries,
                         lambda e: self.set_state("failed", "This folder cannot be opened", str(e)))

    def show_entries(self, entries):
        if self.column is None:
            return
        only_folders = self.chooser.action == Gtk.FileChooserAction.SELECT_FOLDER
        self.entries = [e for e in entries if e[0] or not only_folders and self.chooser.fits(self.path, e[1])]
        if not self.entries:
            self.set_state("empty", "No folders in here" if only_folders else "Nothing in here yet" if self.chooser.action ==
                           Gtk.FileChooserAction.SAVE else "Nothing to choose in here")
            return
        self.set_state("ready")
        self.card = widgets.Card()
        self.made = 0
        self.more()
        self.add(self.card)
        self.scroller.get_vadjustment().connect("value-changed", self._near_end)

    def _near_end(self, adj):
        if self.made < len(self.entries) and adj.get_value() + 3 * adj.get_page_size() > adj.get_upper():
            self.more()

    def more(self):
        for folder, name, size, changed in self.entries[self.made:self.made + FIRST]:
            when = kitedate.date(int(changed), short=True)
            path = os.path.join(self.path, name)
            tick = None
            if not folder and self.chooser.multiple:
                tick = kiteui.icon_image("object-select-symbolic", metrics.ICON)
                tick.get_style_context().add_class("km-tick")
                tick.set_opacity(1.0 if path in self.chooser.chosen else 0.0)
            row = widgets.Row(shown(name), when if folder else "%s, %s" % (kiteui.format_size(size), when),
                              icon=icon_of(name, folder), icon_size=metrics.PICTURE, control=tick, chevron=folder,
                              on_activate=lambda p=path, f=folder, t=tick: self.tapped(p, f, t))
            self.card.add_row(row)
            row.show_all()
        self.made += FIRST

    def tapped(self, path, folder, tick):
        if folder:
            self.chooser.open_folder(path)
        else:
            self.chooser.pick(path, tick)

    def new_folder(self):
        name = sheet.ask_text(self.chooser, "New folder", ok="Create", placeholder="Name")
        if not name or "/" in name:
            return
        try:
            os.mkdir(os.path.join(self.path, name))
        except OSError as e:
            sheet.message(self.chooser, "The folder was not made", e.strerror)
            return
        self.chooser.open_folder(os.path.join(self.path, name))
        self.load()


class FileChooser(Gtk.Window):
    __gtype_name__ = "KiteMobileFileChooser"
    __gsignals__ = {"response": (GObject.SignalFlags.RUN_LAST, None, (int,))}

    def __init__(self, title="", transient_for=None, action=Gtk.FileChooserAction.OPEN, accept_label=None,
                 cancel_label=None, parent=None, **_other):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_title(title or "Open")
        # with the compositor's plug-in a child as high as the screen is a page; without
        # it a child would not be made shorter for the keyboard
        if (transient_for or parent) and motion.client() is not None:
            self.set_transient_for(transient_for or parent)
            self.set_modal(True)
        self.action, self.multiple = action, False
        self.accept, self.accept_id = (accept_label or "").replace("_", ""), int(Gtk.ResponseType.ACCEPT)
        self.chosen, self.filters, self.filter = [], [], None
        self.folder, self.name, self.asks, self.extra = None, "", False, None
        self.loop, self.answer, self.feet = None, int(Gtk.ResponseType.CANCEL), []
        self.connect("delete-event", lambda *_: self.response(Gtk.ResponseType.CANCEL) or True)

    @classmethod
    def new(cls, title, parent, action, accept=None, cancel=None):
        return cls(title, parent, action, accept, cancel)

    # -- what the app says before
    def add_button(self, words, response):
        if response in ACCEPT:
            self.accept, self.accept_id = words.replace("_", ""), int(response)
        return Gtk.Button(label=words)              # only for the app's hands; the page has its own

    def add_buttons(self, *pairs):
        for words, response in zip(pairs[::2], pairs[1::2]):
            self.add_button(words, response)

    def set_select_multiple(self, multiple):
        self.multiple = multiple

    def set_do_overwrite_confirmation(self, asks):
        self.asks = asks

    def set_current_folder(self, path):
        self.folder = path
        return True

    def set_current_folder_uri(self, uri):
        return self.set_current_folder(Gio.File.new_for_uri(uri).get_path())

    def set_filename(self, path):
        self.folder, self.name = os.path.split(path)
        self.chosen = [path]
        return True

    def set_current_name(self, name):
        self.name = name
        for foot in self.feet:
            foot.name.entry.set_text(name)

    def get_current_name(self):
        return self.name

    def add_filter(self, one):
        self.filters.append(one)
        self.filter = self.filter or one

    def set_filter(self, one):
        self.filter = one

    def get_filter(self):
        return self.filter

    def set_extra_widget(self, widget):
        self.extra = widget

    def _nothing(self, *_):
        """Asked by apps, and without a meaning here."""

    set_default_response = set_local_only = set_show_hidden = set_create_folders = set_preview_widget = _nothing
    set_use_preview_label = set_preview_widget_active = _nothing

    # -- what it answers
    def get_current_folder(self):
        return self.folder

    def get_filename(self):
        if self.action == Gtk.FileChooserAction.SAVE:
            return os.path.join(self.folder or os.path.expanduser("~"), self.name) if self.name else None
        if self.action == Gtk.FileChooserAction.SELECT_FOLDER:
            return self.folder
        return self.chosen[0] if self.chosen else None

    def get_filenames(self):
        one = self.get_filename()
        return list(self.chosen) if self.action == Gtk.FileChooserAction.OPEN else [one] if one else []

    def get_uri(self):
        path = self.get_filename()
        return Gio.File.new_for_path(path).get_uri() if path else None

    def get_uris(self):
        return [Gio.File.new_for_path(p).get_uri() for p in self.get_filenames()]

    def get_file(self):
        path = self.get_filename()
        return Gio.File.new_for_path(path) if path else None

    def get_files(self):
        return [Gio.File.new_for_path(p) for p in self.get_filenames()]

    # -- pages
    def _build(self):
        if hasattr(self, "kite_phone"):
            return
        self.kite_phone = None
        frame = window.Frame(self)
        frame.leave = lambda: self.response(Gtk.ResponseType.CANCEL)
        self.stack = frame.with_pages()
        close = widgets.IconButton("window-close-symbolic", "Cancel", lambda: self.response(Gtk.ResponseType.CANCEL))
        page = window.Page(self.get_title(), actions=[close])
        home = os.path.expanduser("~")
        places = [("Home", home, "user-home")]
        for name, which, icon in FOLDERS:
            path = GLib.get_user_special_dir(which)
            if path and os.path.isdir(path) and os.path.realpath(path) != os.path.realpath(home):
                places.append((name, path, icon))
        page.add(widgets.Card(*[self._place(*p) for p in places]))
        plugged = [(m.get_name(), m.get_root().get_path(), "drive-removable-media")
                   for m in Gio.VolumeMonitor.get().get_mounts() if m.get_root().get_path() and not m.is_shadowed()]
        if plugged:
            page.add(widgets.Section("Plugged in"), widgets.Card(*[self._place(*p) for p in plugged]))
        self.stack.push(page)
        if self.folder and os.path.isdir(self.folder):
            self.open_folder(self.folder)
        elif self.action == Gtk.FileChooserAction.SAVE:     # a name can only be given in a folder
            self.open_folder(dict((p[0], p[1]) for p in places).get("Documents", home))

    def _place(self, name, path, icon):
        return widgets.Row(name, icon=icon, icon_size=metrics.PICTURE, on_activate=lambda: self.open_folder(path))

    def open_folder(self, path):
        self.stack.push(_Folder(self, path))
        self._here()

    def _here(self):
        page = self.stack.top_page()
        if isinstance(page, _Folder):
            self.folder = page.path

    def fits(self, folder, name):
        """The app's filter lets the file NAME through."""
        if self.filter is None:
            return True
        # An app names one filter after the other, and a laptop's window has a list to switch between them: "WireGuard", then
        # "OpenVPN". Here what any of them takes can be chosen; only "All files", beside others, would make the rest pointless.
        others = [f for f in self.filters if f is not self.filter and not all(self._takes(f, folder, n) for n in ("a", "b.zzz"))]
        return any(self._takes(one, folder, name) for one in [self.filter] + others)

    def _takes(self, one, folder, name):
        info = Gtk.FileFilterInfo()
        needed = one.get_needed()
        info.contains = needed
        info.filename = os.path.join(folder, shown(name))
        info.display_name = shown(name)
        info.uri = Gio.File.new_for_path(os.path.join(folder, name)).get_uri()
        info.mime_type = Gio.content_type_guess(shown(name), None)[0]
        try:
            return one.filter(info)
        except (TypeError, ValueError):
            return True

    def make_foot(self):
        words = self.accept or {Gtk.FileChooserAction.SAVE: "Save", Gtk.FileChooserAction.OPEN: "Open"}.get(
            self.action, "Choose")
        if self.action == Gtk.FileChooserAction.OPEN and not self.multiple:
            return None                             # a tap on a file is the answer
        foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.GAP)
        if self.action == Gtk.FileChooserAction.SAVE:
            foot.name = widgets.Field("Name", self.name, on_change=lambda t: setattr(self, "name", t.strip()),
                                      on_done=lambda _t: self.done())
            foot.pack_start(foot.name, False, False, 0)
            self.feet.append(foot)
            foot.connect("destroy", lambda *_: foot in self.feet and self.feet.remove(foot))
        foot.button = widgets.BigButton(words if self.action != Gtk.FileChooserAction.SELECT_FOLDER else
                                        "%s this folder" % words, self.done)
        foot.pack_start(foot.button, False, False, 0)
        return foot

    def pick(self, path, tick):
        if self.action == Gtk.FileChooserAction.SAVE:
            self.set_current_name(os.path.basename(path))
        elif not self.multiple:
            self.chosen = [path]
            self.response(self.accept_id)
        else:
            if path in self.chosen:
                self.chosen.remove(path)
            else:
                self.chosen.append(path)
            tick.set_opacity(1.0 if path in self.chosen else 0.0)

    def done(self):
        self._here()
        path = self.get_filename()
        if not path:
            self.kite_phone.snack("Give it a name first" if self.action == Gtk.FileChooserAction.SAVE else
                                  "Choose a file first")
            return
        if self.action == Gtk.FileChooserAction.SAVE and ("/" in self.name or self.name in (".", "..")):
            self.kite_phone.snack("A name cannot have a “/” in it" if "/" in self.name else "Give it another name")
            return                              # it would be a file in another folder, or none
        if self.action == Gtk.FileChooserAction.SAVE and self.asks and os.path.lexists(path) and not sheet.confirm(
                self, "Replace “%s”?" % self.name, "A file with that name is already there.", ok="Replace", danger=True):
            return
        self.response(self.accept_id)

    # -- open, close
    def show(self):
        self._build()
        Gtk.Window.show(self)

    show_all = show

    def run(self):
        self.show()
        self.loop = GLib.MainLoop()
        self.loop.run()
        self.hide()
        return self.answer

    def response(self, answer):
        self.answer = int(answer)
        if self.loop is not None:
            self.loop.quit()
            self.loop = None
        self.emit("response", self.answer)


def install():
    Gtk.FileChooserDialog = FileChooser
    Gtk.FileChooserNative = FileChooser
