"""Copy and Cut on the system clipboard in the formats other file managers
and apps understand: x-special/gnome-copied-files (Nautilus, Thunar, Nemo,
Caja), text/uri-list (browsers, mail, chat) and plain text (the paths).
PyGObject cannot call gtk_clipboard_set_with_data, so this owns the
clipboard the way GtkClipboard itself does: an invisible widget with
selection targets."""
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import names  # noqa: E402

GNOME, URIS, TEXT, UTF8 = 1, 2, 3, 4
TARGETS = ((names.GNOME_TARGET, GNOME), (names.URI_TARGET, URIS), ("text/plain;charset=utf-8", TEXT),
           ("UTF8_STRING", UTF8), ("text/plain", TEXT), ("STRING", TEXT))


class Clipboard:
    def __init__(self):
        self.op = None
        self.paths = []
        self.owner = Gtk.Invisible()
        self.owner.connect("selection-get", self._get)
        self.owner.connect("selection-clear-event", self._cleared)
        self.listeners = []

    def put(self, op, paths):
        self.op, self.paths = op, list(paths)
        sel = Gdk.SELECTION_CLIPBOARD
        # Own the clipboard before adding the targets: on Wayland GDK makes a
        # new data source for each target added while another owner is on
        # record, so a Copy or Cut while Files did not own the clipboard
        # (the first one, or after another app copied) offered only
        # text/plain and STRING: a Cut pasted as a copy, and other apps saw
        # no files.
        Gtk.selection_owner_set(self.owner, sel, Gdk.CURRENT_TIME)
        Gtk.selection_clear_targets(self.owner, sel)
        for name, info in TARGETS:
            Gtk.selection_add_target(self.owner, sel, Gdk.Atom.intern(name, False), info)
        if not Gtk.selection_owner_set(self.owner, sel, Gtk.get_current_event_time()):
            # Some compositors want a recent input serial; try again with "now".
            Gtk.selection_owner_set(self.owner, sel, Gdk.CURRENT_TIME)
        self._notify()

    def clear(self):
        if self.paths:
            self.op, self.paths = None, []
            Gtk.selection_owner_set(None, Gdk.SELECTION_CLIPBOARD, Gdk.CURRENT_TIME)
            self._notify()

    def cut_paths(self):
        return self.paths if self.op == "cut" else []

    def _get(self, _w, data, info, _time):
        if info == GNOME:
            text = names.clipboard_gnome(self.op or "copy", self.paths)
            data.set(data.get_target(), 8, text.encode("utf-8", "surrogateescape"))
        elif info == URIS:
            data.set_uris([names.path_to_uri(p) for p in self.paths])
        else:
            data.set_text("\n".join(names.shown(p) for p in self.paths), -1)

    def _cleared(self, *_):
        if self.paths:
            self.op, self.paths = None, []
            self._notify()
        return False

    def _notify(self):
        for fn in list(self.listeners):
            fn()

    # --------------------------------------------------------------- read --
    @staticmethod
    def read(callback):
        """CALLBACK(op, paths) with what is on the clipboard (from any app);
        (None, []) when it holds no files."""
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)

        def got_gnome(_c, data):
            raw = data.get_data() if data is not None else None
            if raw:
                op, paths = names.parse_clipboard(raw.decode("utf-8", "surrogateescape"))
                if paths:
                    callback(op, paths)
                    return
            clip.request_contents(Gdk.Atom.intern(names.URI_TARGET, False), got_uris)

        def got_uris(_c, data):
            uris = data.get_uris() if data is not None else None
            paths = [p for p in (names.uri_to_path(u) for u in uris or []) if p]
            if paths:
                callback("copy", paths)
                return
            clip.request_text(got_text)

        def got_text(_c, text):
            # plain words come from anywhere, a web page too: such a list is copied, never moved
            op, paths = names.parse_clipboard(text or "")
            callback("copy" if paths else op, paths)

        clip.request_contents(Gdk.Atom.intern(names.GNOME_TARGET, False), got_gnome)
