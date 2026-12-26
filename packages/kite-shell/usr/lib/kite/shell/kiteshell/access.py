"""An app's permission questions ("may this app use the camera?"), as KiteOS
asks everything else: a card in the middle of the screen (sysdialog), not a
bare GTK window. Part of kite-shell.

xdg-desktop-portal asks org.freedesktop.impl.portal.Access for the camera, the
microphone, the place, a screenshot without a window of its own ...
(kiteos-portals.conf: Access=kite;gtk). kiteshell.portal starts this and has the
bus name. One card at a time, the others wait their turn: an answer is kept by
the portal, so none is given that nobody chose. The answer nobody gave by
accident: the keyboard is on "Don't allow", and a click beside the card is none.

Costs nothing: a D-Bus object, and a card while something is asked.
"""
from gi.repository import Gio, GLib

OBJECT_PATH = "/org/freedesktop/portal/desktop"
GRANTED, DENIED, ENDED = 0, 1, 2
WIDTH = 420

XML = """
<node>
  <interface name="org.freedesktop.impl.portal.Access">
    <method name="AccessDialog">
      <arg type="o" name="handle" direction="in"/>
      <arg type="s" name="app_id" direction="in"/>
      <arg type="s" name="parent_window" direction="in"/>
      <arg type="s" name="title" direction="in"/>
      <arg type="s" name="subtitle" direction="in"/>
      <arg type="s" name="body" direction="in"/>
      <arg type="a{sv}" name="options" direction="in"/>
      <arg type="u" name="response" direction="out"/>
      <arg type="a{sv}" name="results" direction="out"/>
    </method>
  </interface>
  <interface name="org.freedesktop.impl.portal.Request">
    <method name="Close"/>
  </interface>
</node>
"""


def log(text):
    print("kiteshell.access: %s" % text, flush=True)


class Question:
    """What one AccessDialog call asks. CHOICES: [(id, words, [(id, words)], chosen)]."""

    def __init__(self, handle, app_id, title, subtitle, body, options, answer):
        self.handle, self.app_id, self.answer = handle, app_id, answer
        self.title = title or "Allow this app to do this?"
        self.text = "\n\n".join(t for t in (subtitle, body) if t)
        self.grant, self.deny = str(options.get("grant_label") or "Allow"), str(options.get("deny_label") or "Don’t allow")
        self.icon = str(options.get("icon") or "")
        self.choices = [(str(c[0]), str(c[1]), [(str(i), str(w)) for i, w in c[2]], str(c[3]))
                        for c in options.get("choices") or []]


class Access:
    def __init__(self, app, card=None):
        self.app = app
        self.card = card or Card
        self.asked = []                 # questions, the first one on the screen
        self.shown = None
        self.bus = None
        self.ids = []

    def start(self, bus):
        self.bus = bus
        self.info = Gio.DBusNodeInfo.new_for_xml(XML)
        self.ids.append(bus.register_object(OBJECT_PATH, self.info.interfaces[0], self.on_call, None, None))

    def stop(self):
        for ident in self.ids:
            self.bus.unregister_object(ident)
        self.ids = []
        for question in list(self.asked):
            self.answered(question, ENDED)

    def on_call(self, bus, _sender, _path, _iface, _method, params, invocation):
        handle, app_id, _parent, title, subtitle, body, options = params.unpack()

        def answer(code, results=None):
            if request:
                bus.unregister_object(request)
            chosen = {"choices": GLib.Variant("a(ss)", results)} if results else {}
            invocation.return_value(GLib.Variant("(ua{sv})", (code, chosen)))
        question = Question(handle, app_id, title, subtitle, body, options, answer)
        request = 0
        try:                            # the app may take its question back
            request = bus.register_object(handle, self.info.interfaces[1], lambda *a: self.on_close(question, a[-1]), None, None)
        except GLib.Error as e:
            log("no request at %s: %s" % (handle, e.message))
        self.ask(question)

    def on_close(self, question, invocation):
        invocation.return_value(None)
        self.answered(question, ENDED)

    def ask(self, question):
        self.asked.append(question)
        self.next()

    def next(self):
        if self.shown is None and self.asked:
            question = self.asked[0]
            log("%s asks: %s" % (question.app_id or "a program", question.title))
            self.shown = self.card(self.app, question, lambda code, results=None: self.answered(question, code, results))

    def answered(self, question, code, results=None):
        if question not in self.asked:
            return                      # twice, or taken back meanwhile
        first = self.asked[0] is question
        self.asked.remove(question)
        if first and self.shown is not None:
            self.shown.close()
            self.shown = None
        question.answer(code, results)
        self.next()


class Card:
    """QUESTION on the screen; ANSWER(code, [(choice, value)])."""

    def __init__(self, app, question, answer):
        from gi.repository import Gtk, Pango

        from . import appicon, sysdialog
        self.answer = answer
        self.values = {}
        self.dialog = dialog = sysdialog.Dialog(app, "kite-access-dialog")
        dialog.on_cancel = lambda: answer(DENIED)           # Escape
        dialog.on_outside = lambda: None                    # a click beside it is no answer
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_size_request(WIDTH, -1)
        head = Gtk.Box(spacing=14)
        image = Gtk.Image(valign=Gtk.Align.START)
        icon = appicon.of(self.app_info(question.app_id))
        icon = icon or Gio.ThemedIcon.new(question.icon or "application-x-executable")
        image.set_from_gicon(icon, Gtk.IconSize.DIALOG)
        image.set_pixel_size(40)
        head.pack_start(image, False, False, 0)
        head.pack_start(sysdialog.heading(question.title, question.text), True, True, 0)
        box.pack_start(head, False, False, 0)
        for ident, words, values, chosen in question.choices:
            box.pack_start(self.choice(Gtk, Pango, ident, words, values, chosen), False, False, 0)
        row = Gtk.Box(spacing=8, homogeneous=True)
        deny, grant = sysdialog.button(question.deny), sysdialog.button(question.grant, accent=True)
        for button, code in ((deny, DENIED), (grant, GRANTED)):
            button.set_use_underline(True)
            label = button.get_child()
            if isinstance(label, Gtk.Label):
                label.set_line_wrap(True)
                label.set_justify(Gtk.Justification.CENTER)
            button.connect("clicked", lambda _b, c=code: answer(c, list(self.values.items())))
            row.pack_start(button, True, True, 0)
        box.pack_start(row, False, False, 0)
        dialog.set_content(box)
        dialog.present(focus=deny)

    def choice(self, Gtk, Pango, ident, words, values, chosen):
        """A switch, or a list of values where the portal gives some."""
        row = Gtk.Box(spacing=16)
        row.pack_start(Gtk.Label(label=words, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR), True, True, 0)
        if values:
            control = Gtk.ComboBoxText()
            for value, text in values:
                control.append(value, text)
            control.set_active_id(chosen or values[0][0])
            self.values[ident] = control.get_active_id() or ""
            control.connect("changed", lambda c: self.values.__setitem__(ident, c.get_active_id() or ""))
        else:
            control = Gtk.Switch(active=chosen == "true")
            self.values[ident] = "true" if chosen == "true" else "false"
            control.connect("notify::active", lambda s, _p: self.values.__setitem__(ident, "true" if s.get_active() else "false"))
        control.set_valign(Gtk.Align.CENTER)
        control.get_accessible().set_name(words)
        row.pack_end(control, False, False, 0)
        return row

    @staticmethod
    def app_info(app_id):
        try:
            return Gio.DesktopAppInfo.new(app_id + ".desktop") if app_id else None
        except TypeError:                           # no such launcher
            return None

    def close(self):
        self.dialog.on_cancel = None
        self.dialog.close()
