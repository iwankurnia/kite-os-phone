"""One surface of the shell: a layer-shell window with a role in the motion
contract. It is made once and kept; the compositor parks it off the screen,
brings it in under a finger and says where it is.

    class Start(Surface):
        def __init__(self, shell):
            super().__init__(shell, "kite-start", "start")
        def arriving(self): ...     first pixel on the screen: bring times and lists up to date
        def parked(self): ...       out of sight: stop timers
        def back(self): ...         True when a Back was used up inside

Without the plug-in show and hide map and unmap the window, so everything can
be used and tested without it."""
import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell  # noqa: E402

import kiteui  # noqa: E402, F401  (before the kit's own files)
from kitemobile import metrics, motion  # noqa: E402
from kitemobile import window as kitwindow  # noqa: E402

from . import log, look  # noqa: E402

Layer, Edge = GtkLayerShell.Layer, GtkLayerShell.Edge
KEYS = getattr(GtkLayerShell.KeyboardMode, "ON_DEMAND", GtkLayerShell.KeyboardMode.EXCLUSIVE)


class ShellFrame(kitwindow.Frame):
    """The kit's pages, sheets and snackbars in a surface of the shell."""
    inline_sheets = True            # a layer surface cannot be the parent of a window

    def leave(self):
        self.window.put_away()

    # A panel keeps its height when the keyboard comes; the compositor says
    # instead how much of its foot is covered.
    def _set_insets(self, *insets):
        self.keyboard_up = insets[2] > 100
        super()._set_insets(*insets)
        focus = self.window.get_focus()
        if self.keyboard_up and focus is not None:
            GLib.idle_add(lambda: kitwindow.reveal(focus) and False)

    def _sized(self, widget, allocation):
        super()._sized(widget, allocation)
        if self.insets is not None:
            self.keyboard_up = self.insets[2] > 100

    def _deeper(self):
        return super()._deeper() or self.window.deeper()


class Surface(Gtk.Window):
    """NAMESPACE names it to the compositor; ROLE is the contract's; EDGES
    are the sides it is held to ("tblr": the whole screen); KEYS: takes the
    keyboard when it is touched; FRAME: the kit's pages and sheets inside."""
    place = (0, 0)                  # where its corner is on the screen
    parks = True                    # kept mapped and parked by the compositor; False: comes and goes (cards)

    def __init__(self, shell, namespace, role=None, layer=Layer.TOP, edges="tblr", keys=False, height=None,
                 frame=True, width=None):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell = shell
        self.namespace = namespace
        self.set_title(namespace)
        self.where = "parked"
        self.set_decorated(False)
        self.set_app_paintable(True)
        visual = self.get_screen().get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)
        if GtkLayerShell.is_supported():
            GtkLayerShell.init_for_window(self)
            GtkLayerShell.set_namespace(self, namespace)
            GtkLayerShell.set_layer(self, layer)
            for letter, edge in (("t", Edge.TOP), ("b", Edge.BOTTOM), ("l", Edge.LEFT), ("r", Edge.RIGHT)):
                GtkLayerShell.set_anchor(self, edge, letter in edges)
            GtkLayerShell.set_exclusive_zone(self, -1)
            GtkLayerShell.set_keyboard_mode(self, KEYS if keys else GtkLayerShell.KeyboardMode.NONE)
        if frame:
            self.kite_phone = ShellFrame(self)
            # The kit makes an app's window: maximised, and as large as an upright
            # phone. A layer surface gets its size from the compositor.
            self.unmaximize()
            self.set_default_size(*look.output()[1:])
            self.motion = self.kite_phone.motion
        else:
            self.motion = motion.Motion(self)
            self.motion.on_insets = self.insets_changed
        if role:
            self.motion.role(role)
        if frame:
            self.motion.on_back = lambda: self.kite_phone.back() or self.back()
        self.motion.on_visibility = self._visibility
        self.motion.on_dismissed = self._dismissed
        for name in ("km-window", "ms-surface"):        # the kit's rows and buttons look the same here
            self.get_style_context().add_class(name)
        if look.text_scale() > metrics.CUT_SCALE + .01:         # the kit's frame does it for its windows
            self.get_style_context().add_class("km-large")
        if width or height:
            self.set_size_request(width or -1, height or -1)
        self.connect("draw", self._ground)
        self.connect("delete-event", lambda *_a: True)
        self.connect("key-press-event", self._key)

    def get_insets(self):
        """(top, right, bottom, left): where controls must not be."""
        frame = getattr(self, "kite_phone", None)
        return frame.get_insets() if frame is not None else (0, 0, 0, 0)

    def insets_changed(self, top, right, bottom, left):
        """Of a surface without the kit's frame: the keyboard came or went."""

    # -- drawing: what lies under the widgets
    def ground(self, cr):
        """Paint the surface's own ground (CR is clear before)."""

    def _ground(self, _widget, cr):
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()
        try:
            self.ground(cr)
        except Exception as e:              # a bare surface is better than none
            log("%s: %s: %s" % (self.namespace, type(e).__name__, e))
        return False

    # -- in and out
    def ready(self):
        """Mapped and drawn before a finger needs it (only where the
        compositor parks it)."""
        if self.motion.available and self.parks:
            self.show()
            self.set_focus(None)                # GTK gave it to the first field: that waits for a tap

    def bring(self):
        if self.motion.available and self.parks:
            if not self.get_mapped():
                self.show()
            self.motion.show()
        elif not self.get_visible():
            self._visibility("arriving")
            self.show()
            GLib.idle_add(lambda: self._visibility("shown") and False)

    def put_away(self):
        if self.motion.available and self.parks:
            self.motion.hide()
        elif self.get_visible():
            self.hide()
            self._dismissed("client")
            self._visibility("parked")

    def is_open(self):
        return self.where in ("arriving", "shown") if self.motion.available and self.parks else self.get_visible()

    def toggle(self):
        (self.put_away if self.is_open() else self.bring)()

    def _visibility(self, state):
        if state == self.where:
            return
        self.where = state
        try:
            if state == "arriving":
                self.arriving()
            elif state == "shown":
                self.shown()
            elif state == "parked":
                self.parked()
        except Exception as e:
            log("%s: %s: %s: %s" % (self.namespace, state, type(e).__name__, e))
        self.shell.surface_moved(self, state)

    def arriving(self):
        pass

    def shown(self):
        pass

    def parked(self):
        pass

    def dismissed(self, reason):
        pass

    def _dismissed(self, reason):
        if not self.parks and self.get_visible():
            self.hide()                     # the compositor is moving its last picture out
            self._visibility("parked")
        self.dismissed(reason)

    def _key(self, _window, event):
        if event.keyval in (Gdk.KEY_Escape, Gdk.KEY_Back):
            frame = getattr(self, "kite_phone", None)
            if frame is not None and frame.back():
                return True
            if not self.back():
                self.put_away()
            return True
        return False

    def back(self):
        return False

    def deeper(self):
        """Something is open inside, which a Back would close first; tell
        the frame with back_changed() when that changes."""
        return False


def screen_size():
    return look.output()[1:]
