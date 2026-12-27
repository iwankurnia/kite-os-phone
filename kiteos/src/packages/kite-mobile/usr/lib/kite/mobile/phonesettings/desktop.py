"""A page of the laptop's Settings on a phone.

    class Page(desktop.page("vpn")):
        ...what is different on a phone

The page keeps its code; what it builds with is exchanged: rows and cards are
the kit's already (kitemobile/adapt.py), forms and long lists become pages
(forms.py), and words about a computer, a taskbar and clicking become a phone's.
Only the modules of kitesettings see any of it."""
import importlib
import sys
import types

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from kitemobile.widgets import _Shared  # noqa: E402

from . import forms  # noqa: E402
from .words import phone_words  # noqa: E402

# A button's words that only say what the row says already ("Change…"); others are the
# value the button changes ("Jakarta", "Inter") and stay in sight.
SHORT = 14                      # letters of a value that fit beside the words
VERBS = {"add", "add…", "change", "choose", "clean", "clear", "connect", "edit", "empty", "import", "install", "make",
         "open", "remove", "rename", "repair", "reset", "restart", "review", "run", "send", "set", "show", "start", "try",
         "turn", "use", "view", "save", "find", "report", "rebuild", "go", "delete", "…", ""}


def _verb(text):
    return text.endswith("…") or text.split(" ")[0].lower() in VERBS


def _words(button):
    from kitemobile import sheet        # (get_label() is what the button was made with: widgets.button_words writes inside it)
    return sheet.words_in(button) or button.get_label() or button.get_tooltip_text() or \
        button.get_accessible().get_name() or ""


def _parts(control):
    if isinstance(control, (Gtk.Box, kiteui.Wrap)) and not isinstance(control, Gtk.ButtonBox):
        return [p for child in control.get_children() for p in _parts(child)]
    return [control]


class Row(km.Row):
    """A row of the laptop's page. What stands at its end there is under the thumb
    here: a button becomes the row itself, several become a sheet, a slider goes
    under the words with its value beside them."""

    def __init__(self, title, subtitle=None, icon=None, control=None, on_activate=None, icon_size=km.ICON, **how):
        self.kite_control = control                 # it lives as long as the row, also when it is not in it
        self.follows = []                           # (widget, handler): what of the control the row follows
        buttons, scale, labels, spinners, only_words = [], None, [], [], False
        if control is not None and on_activate is None:
            parts = _parts(control)
            buttons = [p for p in parts if isinstance(p, Gtk.Button)
                       and not isinstance(p, (Gtk.ToggleButton, Gtk.MenuButton, Gtk.ScaleButton))]
            scales = [p for p in parts if isinstance(p, Gtk.Scale)]
            labels = [p for p in parts if isinstance(p, Gtk.Label)]
            spinners = [p for p in parts if isinstance(p, Gtk.Spinner)]
            others = len(parts) - len(buttons) - len(scales) - len(labels) - len(spinners)
            scale = scales[0] if len(scales) == 1 and not others and not buttons else None
            only_words = labels and not (buttons or scales or spinners or others)
            if others or scales or (len(buttons) == 1 and not labels and not buttons[0].get_label()
                                    and _icon_only(buttons[0])):
                buttons = []
        title, subtitle = phone_words(title), phone_words(subtitle)
        if buttons:
            super().__init__(title, subtitle, icon, None, lambda: self._press(buttons), icon_size, value="", **how)
            self._follow_buttons(buttons, labels)
            for spinner in spinners:
                spinner.get_parent().remove(spinner)
                spinner.set_valign(Gtk.Align.CENTER)
                spinner.set_margin_end(km.MARGIN)
                self.line.pack_end(spinner, False, False, 0)
        elif only_words:
            super().__init__(title, subtitle, icon, None, None, icon_size, value="", **how)
            self._follow_words(labels)
        elif scale is not None and len(_parts(control)) > 1:
            if scale.get_parent() is not None:
                scale.get_parent().remove(scale)
            scale.set_hexpand(True)
            km.set_name(scale, title)
            scale.set_halign(Gtk.Align.FILL)
            super().__init__(title, subtitle, icon, scale, None, icon_size, **how)
            at = [parts.index(label) - parts.index(scale) for label in labels]
            ends = bool(at) and at[0] < 0 < at[-1]          # "Less" and "More" at its ends: no value to show
            self._value_beside_title([] if ends else labels[-1:])
        else:
            for part in (_parts(control) if control is not None and on_activate is None else ()):
                if isinstance(part, Gtk.Scale):             # a slider among other things: they all go under the words
                    part.set_size_request(80, -1)
                    part.set_hexpand(True)
                    control.set_hexpand(True)
                    km.set_name(part, title)
            super().__init__(title, subtitle, icon, control, on_activate, icon_size, **how)

        self.subtitle.set_lines(8)
        self.connect("destroy", Row._follow_no_more)
        if self.value is not None:
            self.about, self.whole = subtitle, self.value.get_text()
            self.value.connect("notify::label", self._place_value)
            self._place_value()

    follows = ()

    def _follow(self, widget, signal, sync):
        self.follows.append((widget, widget.connect(signal, sync)))

    def _follow_no_more(self):
        """The control may be used again in another row, or be nobody's: it lets go of this one."""
        for widget, handler in self.follows:
            if widget.handler_is_connected(handler):
                widget.disconnect(handler)
        self.follows = ()

    def _place_value(self, *_):
        """A short value stands at the end; a long one ("English (United Kingdom)") under the
        name, in place of what the row is for."""
        self.whole = self.value.get_text()
        long = len(self.whole) > SHORT / km.text_scale()
        super().set_subtitle(self.whole if long else self.about)
        self.value.set_no_show_all(long or not self.whole)
        self.value.set_visible(not long and bool(self.whole))

    def set_subtitle(self, text):
        self.about = phone_words(text)
        if self.value is None or len(getattr(self, "whole", "")) <= SHORT / km.text_scale():
            super().set_subtitle(self.about)

    def _follow_words(self, labels):
        def sync(*_):
            self.set_value(phone_words(", ".join(w.get_text() for w in labels if w.get_text())))
        for label in labels:
            self._follow(label, "notify::label", sync)
        sync()

    def _follow_buttons(self, buttons, labels):
        def sync(*_):
            words = [w.get_text() for w in labels if w.get_text()]
            if len(buttons) == 1 and not words and not _verb(_words(buttons[0])):
                words = [_words(buttons[0])]
            self.set_value(phone_words(", ".join(words)))
            usable = any(b.get_sensitive() for b in buttons)
            self.set_sensitive(usable)
        for button in buttons:
            self._follow(button, "notify::sensitive", sync)
            self._follow(button, "notify::label", sync)
            child = button.get_child()          # its words, alone or beside an icon
            for label in [w for w in (child.get_children() if isinstance(child, Gtk.Box) else [child]) if isinstance(w, Gtk.Label)]:
                self._follow(label, "notify::label", sync)
        for label in labels:
            self._follow(label, "notify::label", sync)
        sync()

    def _press(self, buttons):
        usable = [b for b in buttons if b.get_sensitive() and (b.get_visible() or not b.get_no_show_all())]
        if len(usable) == 1:
            usable[0].clicked()
        elif usable:
            km.ActionSheet(self, self.title.get_text(), [
                (_icon(b), phone_words(_words(b)), b.clicked,
                 "danger" if _words(b).lower().startswith(("remove", "delete", "forget")) else None)
                for b in usable]).open()

    def _value_beside_title(self, labels):
        if not labels:
            return
        words = self.title.get_parent()
        words.remove(self.title)
        value = km.Label(labels[0].get_text(), "km-row-value", xalign=1.0, use="value")
        self._follow(labels[0], "notify::label", lambda *_: value.set_text(labels[0].get_text()))
        line = _Shared(self.title, value)
        words.pack_start(line, False, False, 0)
        words.reorder_child(line, 0)


def _icon(button):
    from kitemobile import sheet
    return sheet.icon_in(button) or "go-next-symbolic"


def _icon_only(button):
    from kitemobile import sheet
    return not sheet.words_in(button)


def label(text="", *classes, **how):
    """kiteui.label; what is written into it later is put into a phone's words too."""
    made = kiteui.label(phone_words(text), *classes, **how)

    def changed(which, _what):
        now = which.get_text()
        wanted = phone_words(now)
        if wanted != now:
            which.set_text(wanted)
    made.connect("notify::label", changed)
    return made


def _note(text):
    """Small words under a card, in a phone's words now and later."""
    made = km.Label(phone_words(text), lines=12, use="second")
    made.connect("notify::label", lambda which, _w: _again(which))
    made.kite_note = True
    return made


def _again(which):
    now = which.get_text()
    if phone_words(now) != now:
        which.set_text(phone_words(now))


def _worded(name):
    """A function of kiteui whose first two texts are read by the person."""
    def with_words(*args, **how):
        args = [phone_words(a) if isinstance(a, str) else a for a in args]
        for key in ("text", "ok"):
            if key in how:
                how[key] = phone_words(how[key])
        return getattr(kiteui, name)(*args, **how)
    return with_words


class _Toolkit(types.ModuleType):
    """kiteui, as the pages see it."""

    def __getattr__(self, name):
        return getattr(kiteui, name)


toolkit = _Toolkit("kiteui")
toolkit.Row, toolkit.label = Row, label
for _name in ("confirm", "message", "ask_text", "empty_state", "banner"):
    setattr(toolkit, _name, _worded(_name))


def _exchange():
    """Give every module of kitesettings that is loaded what a phone builds with."""
    for name, module in list(sys.modules.items()):
        if module is None or not name.startswith("kitesettings"):
            continue
        if getattr(module, "kiteui", None) is kiteui:
            module.kiteui = toolkit
        if getattr(module, "FormDialog", None) not in (None, forms.Form):
            module.FormDialog = forms.Form
    widgets = sys.modules.get("kitesettings.widgets")
    if widgets is not None:
        from . import host
        widgets.SLIDER_SMALLEST = 80                # beside a button and a figure at 160 %
        widgets.choose_from_list = forms.choose_from_list
        widgets.keep_or_revert = forms.keep_or_revert
        widgets.column = lambda *children, spacing=0: host.body(*children)      # the grid's distances
        widgets.section = lambda title, *children: host.section(phone_words(title), *children)
        widgets.note = lambda text: _note(text)


def module(name):
    """kitesettings.NAME with the phone's parts in it."""
    found = importlib.import_module("kitesettings." + name)
    _exchange()
    return found


def page(name):
    """The class of the laptop's page NAME."""
    return module("pages." + name).Page
