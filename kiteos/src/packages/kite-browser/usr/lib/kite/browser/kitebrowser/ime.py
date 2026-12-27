"""The keyboard opens on a tap into a field, not because a page says so.

WebKit tells its input method when a field gets the focus, whoever put it
there. This stands between WebKit and GTK's input method: a focus that no
finger caused is held back until the page is touched. Purpose and hints (the
page's type, inputmode, autocapitalize) go through unchanged, and so does the
text around the cursor.
"""
import time
import weakref

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk, WebKit2  # noqa: E402

TOUCH_COUNTS_MS = 900       # a page may set the focus a moment after the tap (menus, search buttons)

PURPOSE = {
    WebKit2.InputPurpose.FREE_FORM: Gtk.InputPurpose.FREE_FORM, WebKit2.InputPurpose.DIGITS: Gtk.InputPurpose.DIGITS,
    WebKit2.InputPurpose.NUMBER: Gtk.InputPurpose.NUMBER, WebKit2.InputPurpose.PHONE: Gtk.InputPurpose.PHONE,
    WebKit2.InputPurpose.URL: Gtk.InputPurpose.URL, WebKit2.InputPurpose.EMAIL: Gtk.InputPurpose.EMAIL,
    WebKit2.InputPurpose.PASSWORD: Gtk.InputPurpose.PASSWORD,
}
HINTS = ((WebKit2.InputHints.SPELLCHECK, Gtk.InputHints.SPELLCHECK), (WebKit2.InputHints.LOWERCASE, Gtk.InputHints.LOWERCASE),
         (WebKit2.InputHints.UPPERCASE_CHARS, Gtk.InputHints.UPPERCASE_CHARS),
         (WebKit2.InputHints.UPPERCASE_WORDS, Gtk.InputHints.UPPERCASE_WORDS),
         (WebKit2.InputHints.UPPERCASE_SENTENCES, Gtk.InputHints.UPPERCASE_SENTENCES),
         (WebKit2.InputHints.INHIBIT_OSK, Gtk.InputHints.INHIBIT_OSK))


class InputMethod(WebKit2.InputMethodContext):
    __gtype_name__ = "KiteBrowserInputMethod"

    def __init__(self, view, private=False):
        super().__init__()
        self.private, self.watch = private, 0
        self.page_of, self.secret = weakref.ref(view), None     # the page on which a password was asked for
        self.im = Gtk.IMMulticontext()
        self.wants = self.given = False         # a field has the focus; GTK knows
        self.names = False                      # the field is for the name of an account, says the part beside the page
        self.touched, self.place = 0, None
        self.wrote = 0.0                        # when a person last wrote something here (time.monotonic): a page can put words into a field, too
        self.on_open = None                     # called when the keyboard is asked for
        self.preedit = ("", None, 0)
        self.im.connect("commit", lambda _c, text: self.emit("committed", text))
        self.im.connect("preedit-start", lambda *_: self.emit("preedit-started"))
        self.im.connect("preedit-changed", lambda *_: self.emit("preedit-changed"))
        self.im.connect("preedit-end", lambda *_: self.emit("preedit-finished"))
        self.im.connect("delete-surrounding", self._delete)
        self.im.connect("retrieve-surrounding", self._retrieve)
        self.around = ("", 0)
        self.connect("committed", lambda *_: self.written())
        self.connect("notify::input-purpose", self._kind)
        self.connect("notify::input-hints", self._kind)
        view.connect("realize", lambda v: self.im.set_client_window(v.get_window()))
        view.connect("unrealize", lambda *_: self.im.set_client_window(None))
        view.connect("event", self._event)
        view.set_input_method_context(self)

    # -- fingers
    def _event(self, _view, event):
        now = GLib.get_monotonic_time() // 1000
        if event.type in (Gdk.EventType.TOUCH_BEGIN, Gdk.EventType.BUTTON_PRESS, Gdk.EventType.KEY_PRESS):
            self.touched = now
            if event.type == Gdk.EventType.KEY_PRESS:
                self.written()
            self.place = event.get_coords()[1:] if event.type != Gdk.EventType.KEY_PRESS else None
        elif event.type in (Gdk.EventType.TOUCH_END, Gdk.EventType.BUTTON_RELEASE) and self.wants and self.place:
            _ok, x, y = event.get_coords()
            if abs(x - self.place[0]) < 12 and abs(y - self.place[1]) < 12 and now - self.touched < 600:
                # The field may have the focus already, with the keyboard put away or held back: ask
                # again, after WebKit has dealt with the tap (it may move the focus elsewhere).
                GLib.timeout_add(120, self._again)
        return False

    def written(self):
        self.wrote = time.monotonic()

    def _again(self):
        if self.wants and not self.given:               # (GTK sees to a second tap by itself)
            self._give()
        return False

    def by_hand(self):
        """A finger (or a key) has brought the focus to where it is, or the keyboard is open for it."""
        return self.given or GLib.get_monotonic_time() // 1000 - self.touched <= TOUCH_COUNTS_MS

    def _give(self):
        self.given = True
        self._kind()
        self.im.focus_in()
        if self.unlearned():                            # the keyboard learns nothing there
            from kitemobile import oskclient
            oskclient.ask("Private")
            if not self.watch:                          # one that crashed and is there again has not heard of it
                self.watch = Gio.bus_watch_name(Gio.BusType.SESSION, "org.kiteos.Keyboard", Gio.BusNameWatcherFlags.NONE,
                                                lambda *_: oskclient.ask("Private"), None)
        if self.on_open:
            self.on_open()

    def _page(self):
        view = self.page_of()
        return ((view.get_uri() if view is not None else "") or "").partition("#")[0]

    def unlearned(self):
        """Private, or a page that has asked for a password: with "Show" its field is one for words like any other, and what a
        person types there would be known to the keyboard."""
        return self.private or self.secret is not None and self.secret == self._page()

    def _kind(self, *_):
        if self.get_property("input-purpose") == WebKit2.InputPurpose.PASSWORD:
            self.secret = self._page()
        elif self.given and self.unlearned():           # it was one a moment ago
            from kitemobile import oskclient
            oskclient.ask("Private")
        hints = self.get_property("input-hints")
        flags = Gtk.InputHints.NONE
        for theirs, ours in HINTS:
            if hints & theirs:
                flags |= ours
        purpose = PURPOSE.get(self.get_property("input-purpose"), Gtk.InputPurpose.FREE_FORM)
        if self.names and purpose == Gtk.InputPurpose.FREE_FORM:
            purpose = Gtk.InputPurpose.EMAIL            # "@" and "." at hand, no capital, and nothing in it is a slip or a word to learn
        self.im.set_property("input-purpose", purpose)
        self.im.set_property("input-hints", flags)

    def name_field(self, yes=True):
        """The field with the focus takes the name of an account (signin.py), or no more. WebKit calls it plain text, and says
        nothing when the focus goes from one field of a page to the next."""
        if (self.wants or not yes) and self.names != yes:
            self.names = yes
            self._kind()

    # -- what WebKit asks of an input method
    def do_notify_focus_in(self):
        self.wants = True
        if self.by_hand():
            self._give()

    def do_notify_focus_out(self):
        self.wants = self.names = False
        if self.watch:
            Gio.bus_unwatch_name(self.watch)
            self.watch = 0
        if self.given:
            self.given = False
            self.im.focus_out()

    def do_set_enable_preedit(self, enabled):
        self.im.set_use_preedit(enabled)

    def do_filter_key_event(self, event):
        return self.im.filter_keypress(event)

    def do_notify_cursor_area(self, x, y, width, height):
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = x, y, width, height
        self.im.set_cursor_location(rect)

    def do_notify_surrounding(self, text, _length, cursor, _selection):
        if self.get_property("input-purpose") == WebKit2.InputPurpose.PASSWORD:
            text, cursor = "", 0                        # the keyboard has no use for what a password is so far
        self.around = (text or "", cursor)
        self.im.set_surrounding(text or "", -1, cursor)

    def do_reset(self):
        self.im.reset()

    def do_get_preedit(self):
        text, attributes, cursor = self.im.get_preedit_string()
        lines = []
        length = len(text)
        if text:
            line = WebKit2.InputMethodUnderline.new(0, length)
            lines.append(line)
        return text or "", lines, cursor

    def _delete(self, _im, offset, count):
        self.emit("delete-surrounding", offset, count)
        return True

    def _retrieve(self, _im):
        text, cursor = self.around
        self.im.set_surrounding(text, -1, cursor)
        return True


GObject.type_register(InputMethod)
