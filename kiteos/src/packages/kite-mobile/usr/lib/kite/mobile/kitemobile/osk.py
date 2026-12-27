"""The session's keyboard: the program kite-mobile-keyboard.

It is always there on a phone, mapped once and parked (docs/MOTION-CONTRACT.md,
"Keyboard"), so it is up with the next frame. When it comes and goes: keymodel.Wish.

What it hears
    fields      the compositor's input method (kiteshell/oskwl.py): a field has
                the focus, what it is for, the text before the cursor
    taps        kite-keyboard/taps of KiteOS's plug-in kite-keyboard: a finger's
                tap ended in a window or on a surface of the shell. A page that merely puts the focus into a
                field does not bring the keyboard up; a tap does, again and again
    windows     the window with the focus, to bring the keyboard back where it was up
    apps        org.kiteos.Keyboard on the session bus: Show, Hide, Toggle,
                Action(what Enter does), Private (learn nothing in this field); the properties Shown and Deaf

Deaf: the program in front cannot say when a text field has the focus (X11
programs speak no text-input protocol). The shell then shows a keyboard button
on the gesture bar (Toggle); what is typed arrives as key presses.

Costs: about 45 MB (Python, GTK, the board's picture); asleep between events.
"""
import os
import signal
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
import kiteui  # noqa: E402
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import glass, keymodel as K, keyboard, look, motion  # noqa: E402

NAME, PATH = "org.kiteos.Keyboard", "/org/kiteos/Keyboard"
INTERFACE = """<node><interface name="%s">
  <method name="Show"/><method name="Hide"/><method name="Toggle"/>
  <method name="Private"/>
  <method name="Action"><arg name="words" type="s" direction="in"/></method>
  <property name="Shown" type="b" access="read"/>
  <property name="Deaf" type="b" access="read"/>
</interface></node>""" % NAME
TAP_LASTS = 0.6                 # a field may take the focus when the finger comes down; the tap ends when it lifts
FIELD_GONE_MS = 120             # from field to field the focus is nowhere for a moment
FIELD_SOON_MS = 700             # asked for before the field has the focus: its keys come with it, not the last field's


CTX_DELETE = 5                  # zwp_input_method_context_v1.delete_surrounding_text(index, length)


TELL = bool(os.environ.get("KITE_KEYBOARD_LOG"))        # what it hears, for tests; never what is typed


def log(text):
    print("kite-mobile-keyboard: %s" % text, flush=True)


def tell(text, *values):
    if TELL:
        log("%.3f %s" % (time.monotonic() % 1000, text % values))


class Relay:
    """Where the keys go: the compositor's input method, once it is there."""
    target = None

    def commit_text(self, text):
        return self.target is not None and self.target.commit_text(text)

    def replace(self, count, text):
        """COUNT letters before the cursor go, TEXT comes."""
        return self.target is not None and self.target.replace(count, text)

    def tap(self, name):
        tell("key %s", name)
        return self.target is not None and self.target.tap(name)


class Keyboard:
    def __init__(self):
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell as L
        self.L = L
        self.wish = K.Wish()
        self.relay = Relay()
        self.up = False
        self.gone = 0
        self.soon = 0
        self.entered = 0.0
        self.private = -9.0                             # when an app last said that its field is in a private tab
        self.deaf = False
        self.action = ""
        self.connection = None
        window = self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        window.set_title("Keyboard")
        window.set_decorated(False)
        window.set_app_paintable(True)
        visual = window.get_screen().get_rgba_visual()
        if visual is not None:
            window.set_visual(visual)
        window.get_style_context().add_class("km-keyboard")
        window.kite_at_foot = True                      # where its glass lies on the wallpaper
        L.init_for_window(window)
        L.set_namespace(window, "kite-osk")
        L.set_layer(window, L.Layer.OVERLAY)
        for edge in (L.Edge.LEFT, L.Edge.RIGHT, L.Edge.BOTTOM):
            L.set_anchor(window, edge, True)
        L.set_keyboard_mode(window, L.KeyboardMode.NONE)
        self.keys = keyboard.Keys(self.relay, self.put_away, self.pulled)
        self.keys.on_height = self.as_high
        self.said = None
        window.add(self.keys)
        self.keys.show()
        self.motion = motion.Motion(window)
        self.motion.role("keyboard")
        self.motion.on_dismissed = lambda _reason: self.dismissed()
        if self.motion.available:
            L.set_exclusive_zone(window, -1)            # the compositor makes the room
            window.show()                               # once; it is parked
        else:
            L.set_exclusive_zone(window, K.height())
            window.realize()

    def as_high(self, height):
        """The screen was turned: another height of the board."""
        self.window.resize(max(1, self.window.get_allocated_width()), height)
        if not self.motion.available:
            self.L.set_exclusive_zone(self.window, height)

    # -- words
    def with_words(self):
        """What typist.py needs is read when the keyboard has been drawn once: a second later nobody notices."""
        from . import typist
        try:
            words = typist.Typist()
        except (OSError, ValueError) as e:
            log("no words: %s" % e)
            words = None
        self.said, self.typist = typist.settings(), typist
        self.keys.words = words
        self.keys.set_pictures(typist.pictures(), typist.used_pictures(), typist.keep_used_pictures)
        if words is not None:
            words.names = typist.names()
            words.kept_out = self.private
            words.field(self.keys.purpose, self.keys.hints, since=self.entered)
        self.keys._changed()
        return False

    def new_words(self):
        """The keyboard comes up: Settings or Contacts may have changed."""
        words = self.keys.words
        if words is None:
            return
        words.memory.again()
        chosen = self.typist.settings()
        if chosen != self.said:
            self.said = chosen
            words.choose_settings(chosen)
            words.field(self.keys.purpose, self.keys.hints, since=self.entered)
        words.names = self.typist.names(words.names)

    # -- up, down
    def show_or_hide(self, up):
        if up == self.up:
            return
        self.up = up
        tell("up" if up else "away")
        if self.motion.available:
            (self.motion.show if up else self.motion.hide)()
        else:
            self.window.set_visible(up)
        if up:
            GLib.idle_add(lambda: self.new_words() and False)
        else:
            self.keys.let_go()
            if self.keys.words is not None:
                self.keys.words.memory.save()
        self.changed("Shown", up)

    def changed(self, name, value):
        if self.connection is not None:
            self.connection.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                        GLib.Variant("(sa{sv}as)", (NAME, {name: GLib.Variant("b", value)}, [])))

    def set_deaf(self, deaf):
        if deaf != self.deaf:
            self.deaf = deaf
            tell("deaf" if deaf else "hears")
            self.changed("Deaf", deaf)

    def put_away(self):
        if self.soon:
            GLib.source_remove(self.soon)
            self.soon = 0
        self.show_or_hide(self.wish.put_away())

    def dismissed(self):
        """The compositor has moved it out already (Back, a pull)."""
        self.wish.put_away()
        self.show_or_hide(False)

    def pulled(self):
        if self.motion.available:
            self.motion.follow_finger()                 # it decides on the lift: dismissed, or back up
        else:
            self.put_away()

    # -- fields
    def left(self):
        """The compositor has given the focus to another field; what for comes in a moment."""
        self.since = time.monotonic()
        if self.keys.words is not None:
            self.keys.words.left()

    since = None

    def field(self, purpose, hints, fresh=True):
        self._stay()
        tell("field: purpose %d, hints %x, %s; %.2f s after a tap", purpose, hints, "new" if fresh else "same",
             time.monotonic() - self.wish.tapped)
        if fresh:
            self.action = ""
        self.keys.set_field(purpose, hints, self.action, fresh, self.since)
        self.entered = time.monotonic()
        up = self.wish.enter(self.entered)
        if self.soon:
            GLib.source_remove(self.soon)
            self.soon = 0
            up = self.wish.ask(True)
        self.show_or_hide(up)

    def _stay(self):
        if self.gone:
            GLib.source_remove(self.gone)
            self.gone = 0

    def no_field(self):
        self._stay()
        self.gone = GLib.timeout_add(FIELD_GONE_MS, self._no_field)

    def _no_field(self):
        self.gone = 0
        tell("no field")
        self.show_or_hide(self.wish.leave())
        return False

    def asked(self):
        """Show, from a page whose one purpose is typing. Its field may be on the way."""
        if self.wish.field or self.up:
            self.show_or_hide(self.wish.ask(True))
        elif not self.soon:
            self.soon = GLib.timeout_add(FIELD_SOON_MS, self._without_field)

    def _without_field(self):
        self.soon = 0
        self.show_or_hide(self.wish.ask(True))
        return False

    def tapped(self, x11=False, when=None, layer=False):
        """A tap ended at WHEN (the compositor's clock, monotonic seconds: this
        program may have been drawing and hear of it late)."""
        now = time.monotonic()
        when = when if when is not None and 0 <= now - when < 5 else now
        tell("tap, %d ms ago", (now - when) * 1000)
        if not layer:                                   # a tap on the bars tells nothing about the app
            self.set_deaf(x11)
            self._cursor_moved(when)
        self.wish.tap(now)
        if self.wish.field and when - self.entered < TAP_LASTS:     # the field was quicker than the news of the tap
            self.show_or_hide(self.wish.enter(now))

    def _cursor_moved(self, when):
        if self.keys.words is not None:
            self.keys.words.tapped(when)
            self.keys._think()

    def field_tapped(self):
        """The tap was on the field that has the focus already, or has got it late: news of that may still be on
        its way to us, and then finds a fresh tap."""
        tell("tap on the field")
        now = time.monotonic()
        self._cursor_moved(now)
        self.wish.tap(now)
        if self.wish.field and not self.gone:
            self.show_or_hide(self.wish.enter(now))

    # -- the bus
    def serve(self):
        def call(_connection, _sender, _path, _interface, method, parameters, invocation):
            if method == "Show":
                self.asked()
            elif method == "Hide":
                self.put_away()
            elif method == "Toggle":
                if not self.up and not self.wish.field:
                    self.keys.set_field()               # nobody says what the field is for
                self.show_or_hide(self.wish.ask(not self.up))
            elif method == "Private":
                self.private = time.monotonic()
                if self.keys.words is not None:
                    self.keys.words.private()
            elif method == "Action":
                self.action = parameters.unpack()[0][:10]
                self.keys.set_field(self.keys.purpose, self.keys.hints, self.action, False)
            invocation.return_value(None)

        def got_bus(connection, _name):
            self.connection = connection
            connection.register_object(PATH, Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0], call,
                                       lambda _c, _s, _p, _i, name: GLib.Variant("b", self.up if name == "Shown" else self.deaf), None)
        Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE, got_bus, None,
                         lambda *_: log("no name on the bus"))


def of_field():
    """(purpose, hints) of the field that just took the focus: the input method hears of them only with its next change.
    None: the compositor did not answer in time."""
    from kiteshell import wf
    try:
        # a compositor that is busy draws no keyboard either: better a little later than with the wrong keys
        said = wf.call("kite-keyboard/field")
        return said["purpose"], said["hint"]
    except (wf.Error, KeyError, TypeError):
        return None


def make_client(oskwl, board):
    """oskwl.ImeClient, which also tells the text before the cursor, and what a
    field is for in one go with its focus."""
    class Client(oskwl.ImeClient):
        def on_ime_activate(self, _data, _ime, ctx):
            self.drop_context()
            self.ctx = ctx
            self.purpose = self.hint = 0
            board.left()                                # at once: a finger's key goes before what waits its turn
            self.ctx_listener = oskwl._CtxListener(
                oskwl._STR_UU(self._surrounding), oskwl._NONE(lambda *_a: None), oskwl._UU(self.on_content_type),
                oskwl._UU(lambda *_a: None), oskwl._U(self._state), oskwl._STR(lambda *_a: None))
            self.lib.wl_proxy_add_listener(ctx, oskwl.ctypes.addressof(self.ctx_listener), None)
            self.start_grab()
            self.on_activate(0, 0)

        def _surrounding(self, _data, _ctx, text, cursor, anchor):
            before = (text or b"")[:cursor].decode("utf-8", "ignore")
            behind = (text or b"")[cursor:cursor + 64].decode("utf-8", "ignore")
            if text and not before:             # GTK 3 tells it before the tap has moved the cursor: no telling where it is
                before = None
            GLib.idle_add(lambda: board.keys.set_before(before, behind, cursor != anchor) and False)

        def replace(self, count, text):
            """COUNT letters before the cursor go and TEXT comes, for the app in one breath."""
            before = (board.keys.words.gone if board.keys.words is not None else "")[-count:] if count else ""
            if not self.ctx:
                return False
            if count:
                size = len(before.encode("utf-8"))
                oskwl._marshal(self.lib, self.ctx, CTX_DELETE, None, 1, 0, -size, size)
            return self.commit_text(text)

        def _state(self, data, ctx, serial):
            self.on_commit_state(data, ctx, serial)

    def sure():
        if board.keys.words is not None:
            board.keys.words.unsure = False

    def ask_again(ctx, times):
        """It was busy drawing: the right keys as soon as it says them, unless the field did meanwhile."""
        if client.ctx != ctx or client.purpose or client.hint:
            return False
        found = of_field()
        if found is None and times > 1:
            GLib.timeout_add(500, ask_again, ctx, times - 1)
        elif found:
            sure()
            client.purpose, client.hint = found
            board.keys.set_field(*found, board.action, False)
        return False

    fresh = [False]

    def settle():
        """What came with the focus, together: the focus, then what the field is for."""
        first, fresh[0] = fresh[0], False
        if client.ctx:
            known = True
            if first and not client.purpose and not client.hint:
                known = of_field()
                if known:
                    client.purpose, client.hint = known
                else:                                   # letters only until somebody says that it is no password
                    GLib.timeout_add(500, ask_again, client.ctx, 6)
            if known:
                sure()
            board.field(client.purpose, client.hint, first)
        return False

    def activated(_hint, _purpose):
        if not fresh[0]:
            fresh[0] = True
            GLib.idle_add(settle)

    def content(_hint, _purpose):
        if not fresh[0]:
            GLib.idle_add(changed)

    def changed():
        if client.ctx:
            sure()
            board.keys.set_field(client.purpose, client.hint, board.action, False)
        return False
    client = Client(activated, lambda: GLib.idle_add(lambda: board.no_field() and False))
    client.on_content = content
    client.on_physical_key = lambda: GLib.idle_add(lambda: board.show_or_hide(board.wish.real_keys()) and False)
    return client


def listen(board):
    """Taps and the window in front, over Wayfire's IPC socket."""
    from kiteshell import wf
    keep = []
    def heard_of():
        def heard(event):
            if event.get("event") == "kite-keyboard/tap":
                tell("a tap on %s", event.get("app-id"))
                board.tapped(event.get("x11", False), event["time"] / 1000.0 if "time" in event else None, event.get("layer", False))
            elif event.get("event") == "kite-keyboard/field-tap":
                board.field_tapped()
            else:
                tell("no tap: %s", event.get("why"))
        return heard

    def taps(yes=True):
        """A compositor that has no time to answer has them all the same; asked again until it says so."""
        if yes:
            try:
                wf.call("kite-keyboard/state")
                watch = wf.Watch(heard_of(), method="kite-keyboard/taps")
                if watch.sock is None:
                    raise wf.Busy("no time for it")
                keep.append(watch)
            except wf.Busy:
                wf.when_known("kite-keyboard/taps", taps)
            except Exception as e:                      # a compositor without it: every field opens the keyboard
                log("no taps (%s)" % e)
                yes = False
        board.wish.taps = yes
    taps()

    def focused(event):
        view = event.get("view") if isinstance(event, dict) else None
        if view:                                        # an app, or a surface of the shell: what was up there is up there again
            board.wish.look_at(view.get("id"))
            if view.get("type") == "toplevel":
                board.set_deaf(False)                   # until a tap says otherwise
    def windows(yes=True, tries=6):
        watch = wf.Watch(focused, ["view-focused"])
        if watch.sock is not None:
            keep.append(watch)
        elif yes and tries:
            wf.when_known("window-rules/events/watch", lambda there: windows(there, tries - 1))
        else:
            log("no windows")
    windows()
    return keep


def end_with_parent():
    """A shell that crashed starts a keyboard of its own again, and the compositor takes one input method only."""
    import ctypes
    parent = os.getppid()
    try:
        ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0)     # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        return
    if os.getppid() != parent:
        sys.exit(0)                             # it was quicker


def main():
    GLib.set_prgname("kite-mobile-keyboard")
    end_with_parent()
    kiteui.init()
    look.load()
    glass._watch()
    kiteui._mica_lib()
    from kiteshell import oskwl
    board = Keyboard()
    client = None
    for attempt in range(20):
        try:
            client = make_client(oskwl, board)
            break
        except oskwl.Unavailable as e:
            if attempt == 19:
                log("cannot start: %s" % e)
                return 3
            time.sleep(0.25)
    board.relay.target = client
    loop = GLib.MainLoop()

    def readable(_fd, _condition):
        if not client.dispatch():
            log("the compositor went away")
            loop.quit()
            return False
        return True
    GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, client.fd, GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
                          readable)
    for number in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_HIGH, number, lambda: loop.quit() or False)
    board.watches = listen(board)
    from kiteshell import osk, shellconf

    def chosen(_keys=None):
        board.wish.auto = osk.auto_chosen(shellconf.values())
    chosen()
    shellconf.watch(chosen)
    board.serve()
    GLib.timeout_add(600, board.with_words)
    log("ready, %s, %s" % ("moved by the compositor" if board.motion.available else "on its own",
                           "opens for taps" if board.wish.taps else "opens for every field"))
    loop.run()
    client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
