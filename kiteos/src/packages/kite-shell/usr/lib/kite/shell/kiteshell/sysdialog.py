"""The shell's system dialogs: a card in the middle of the screen over a dimmed
desktop, for the moments the computer has to ask something (the power
button's choices, a network's password). Part of kite-shell.

    dialog = sysdialog.Dialog(app, "kite-power-dialog")
    dialog.set_content(widget)        # the card's inside
    dialog.on_cancel = callable       # Escape, a click on the dimmed part
    dialog.on_outside = callable      # ... that click instead, where it is no answer
    dialog.present(focus=widget)
    dialog.close()

One layer-shell surface (namespace `kite-dialog`) on the overlay layer covers
the monitor the compositor chooses (the one in use) and takes the keyboard
while it is open, as a dialog of the system must: nothing else is typed into
by mistake. It fades in over 120 ms and is gone at once when closed.

Costs nothing while closed: the surface is destroyed, nothing listens.
"""
import os

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell  # noqa: E402

NAMESPACE = "kite-dialog"
STYLE = "sysdialog.css"
OPEN_MS = 120

_styled = False
_open = []


def load_style():
    """sysdialog.css, once, at application priority (beside shell.css)."""
    global _styled
    if _styled:
        return
    _styled = True
    folder = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
    try:
        from . import app as shell_app
        shell_app.load_styles((STYLE,), folder)
    except Exception as e:
        print("kiteshell.sysdialog: %s" % e, flush=True)


def any_open():
    return bool(_open)


class Dialog:
    def __init__(self, app, name="kite-dialog"):
        self.app = app
        self.name = name
        self.window = None
        self.card = None
        self.on_cancel = None
        self.on_outside = None
        self.tick = 0
        self.started = 0

    def set_content(self, widget):
        load_style()
        if self.window is None:
            self._build()
        for child in self.card.get_children():
            self.card.remove(child)
        self.card.pack_start(widget, True, True, 0)

    def _build(self):
        win = Gtk.Window()
        win.set_decorated(False)
        win.get_style_context().add_class("kite-dialog-window")
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, NAMESPACE)
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
        for edge in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT,
                     GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM):
            GtkLayerShell.set_anchor(win, edge, True)
        GtkLayerShell.set_exclusive_zone(win, -1)          # over the taskbar too
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.KEY_PRESS_MASK)
        win.connect("key-press-event", self._on_key)
        win.connect("button-press-event", self._on_press)
        win.connect("delete-event", lambda *_a: (self.cancel(), True)[1])

        # The card is a box (GTK 3 draws a box's CSS background, border and
        # padding; an event box draws none) inside an event box that keeps a
        # press on the card from counting as "outside".
        catcher = Gtk.EventBox(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        catcher.set_visible_window(False)
        catcher.connect("button-press-event", lambda *_a: True)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.card.get_style_context().add_class("kite-dialog-card")
        self.card.get_style_context().add_class(self.name)
        catcher.add(self.card)
        win.add(catcher)
        self.window = win

    def present(self, focus=None):
        if self.window is None:
            self._build()
        if self not in _open:
            _open.append(self)
        try:
            from . import popup
            popup.close_all()
        except Exception:
            pass
        self.window.set_opacity(0.0)
        self.window.show_all()
        self.window.present()
        if focus is not None:
            focus.grab_focus()
            GLib.idle_add(lambda: (focus.grab_focus(), False)[1])     # again once mapped
        self.started = 0
        if self.tick:
            self.window.remove_tick_callback(self.tick)
        self.tick = self.window.add_tick_callback(self._fade)

    def _fade(self, _widget, clock):
        now = clock.get_frame_time()
        if not self.started:
            self.started = now
        t = min(1.0, (now - self.started) / (OPEN_MS * 1000.0))
        self.window.set_opacity(1.0 - (1.0 - t) * (1.0 - t))
        if t >= 1.0:
            self.tick = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def is_open(self):
        return self.window is not None and self.window.get_visible()

    def close(self):
        if self in _open:
            _open.remove(self)
        if self.window is not None:
            if self.tick:
                self.window.remove_tick_callback(self.tick)
                self.tick = 0
            self.window.destroy()
            self.window = None
            self.card = None

    def cancel(self):
        callback = self.on_cancel
        self.close()
        if callable(callback):
            callback()

    def _on_key(self, _win, event):
        if event.keyval == Gdk.KEY_Escape:
            self.cancel()
            return True
        return False

    def _on_press(self, _win, _event):
        (self.on_outside or self.cancel)()     # a press outside the card
        return True


def heading(text, sub=None):
    """The card's title and an optional muted line under it."""
    from . import tips
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    title = tips.long_words(Gtk.Label(label=text, xalign=0, max_width_chars=44))
    title.get_style_context().add_class("kite-dialog-title")
    box.pack_start(title, False, False, 0)
    if sub:
        line = tips.long_words(Gtk.Label(label=sub, xalign=0, max_width_chars=48))
        line.get_style_context().add_class("kite-dialog-sub")
        box.pack_start(line, False, False, 0)
    return box


def button(label, accent=False):
    b = Gtk.Button(label=label)
    b.get_style_context().add_class("kite-dialog-button")
    if accent:
        b.get_style_context().add_class("accent")
    return b
