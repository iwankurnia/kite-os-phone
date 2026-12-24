"""The "not responding" dialog (kiteshell/hang.py opens it). Part of kite-shell.

The shell's system dialog (kiteshell/sysdialog.py: a card over the dimmed
screen, the keyboard on it), laid out as the polkit prompt: the app's icon
beside the title and the line under it, then the three choices one under the
other, full width, as Windows' own "not responding" dialog lists them:

    [Wait for the program to respond]   accent, focused: Enter waits
    [Close the program]
    [Close and reopen]

Escape and a click beside the card wait too (nothing is lost by waiting).
Without a process to end only Wait is shown; without a desktop file to start
it again, no "Close and reopen".

    dialog = HangDialog(app, title, sub, icon="kite-files", can_close=True,
                        can_reopen=True, on_wait=f, on_close=g, on_reopen=h)
    dialog.present()
    dialog.close()                      # the program responds again

Costs nothing while closed.
"""
from . import hang, sysdialog

NAME = "kite-hang-dialog"
WIDTH = 420

# The choices fill the card's width; their words start where the title
# starts, as a list of commands (Windows' command links), not centred.
CSS = b"""
.kite-hang-dialog button.kite-dialog-button.kite-hang-choice { padding: 0 14px; }
.kite-hang-dialog button.kite-hang-choice label { margin: 0; }
"""
_styled = False


def load_style():
    global _styled
    if _styled:
        return
    _styled = True
    from gi.repository import Gdk, Gtk
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


def choices(can_close=True, can_reopen=True):
    """The buttons' words, in order (the first is the default)."""
    out = [hang.WAIT]
    if can_close:
        out.append(hang.CLOSE)
        if can_reopen:
            out.append(hang.REOPEN)
    return out


class HangDialog:
    def __init__(self, app, title, sub, icon=None, can_close=True, can_reopen=True,
                 on_wait=None, on_close=None, on_reopen=None):
        self.app = app
        self.title = title
        self.sub = sub
        self.icon = icon
        self.words = choices(can_close, can_reopen)
        self.handlers = {hang.WAIT: on_wait, hang.CLOSE: on_close, hang.REOPEN: on_reopen}
        self.dialog = None
        self.buttons = {}

    def present(self):
        from gi.repository import Gtk
        load_style()
        self.dialog = sysdialog.Dialog(self.app, NAME)
        self.dialog.on_cancel = lambda: self.chosen(hang.WAIT, closed=True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_size_request(WIDTH, -1)

        head = Gtk.Box(spacing=14)
        image = Gtk.Image.new_from_icon_name(self.icon or "application-x-executable", Gtk.IconSize.DIALOG)
        image.set_pixel_size(40)
        image.set_valign(Gtk.Align.START)
        head.pack_start(image, False, False, 0)
        head.pack_start(sysdialog.heading(self.title, self.sub), True, True, 0)
        box.pack_start(head, False, False, 0)

        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        first = None
        for word in self.words:
            button = sysdialog.button(word, accent=(word == hang.WAIT))
            button.get_style_context().add_class("kite-hang-choice")
            label = button.get_child()
            if label is not None and hasattr(label, "set_xalign"):
                label.set_xalign(0.0)
            button.connect("clicked", lambda _b, w=word: self.chosen(w))
            column.pack_start(button, False, False, 0)
            self.buttons[word] = button
            first = first or button
        box.pack_start(column, False, False, 0)
        self.dialog.set_content(box)
        self.dialog.present(focus=first)

    def is_open(self):
        return self.dialog is not None and self.dialog.is_open()

    def close(self):
        if self.dialog is not None:
            self.dialog.on_cancel = None
            self.dialog.close()
            self.dialog = None

    def chosen(self, word, closed=False):
        """WORD's button (or Escape, a click beside the card: Wait)."""
        if not closed:
            self.close()
        else:
            self.dialog = None
        handler = self.handlers.get(word)
        if callable(handler):
            handler()
