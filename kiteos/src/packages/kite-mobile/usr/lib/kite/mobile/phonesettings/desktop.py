"""A page of the laptop's Settings on a phone.

    class Page(desktop.page("vpn")):
        ...what is different on a phone

The page keeps its code; what it builds with is exchanged: rows and cards are
the kit's already (kitemobile/adapt.py), forms and long lists become pages
(forms.py), and words about a computer, a taskbar and clicking become a phone's.
Only the modules of kitesettings see any of it."""
import importlib
import re
import sys
import types

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from . import forms  # noqa: E402

# Not in "to a paired phone, tablet or computer": there a computer is meant.
_COMPUTER = re.compile(r"(?<!or )(?<!other )(?<!another )(?<!a )(?<!from your )\b([Cc]omputer|[Ll]aptop)(s?)\b(?! or)")
_WORDS = (
    (re.compile(r"\bthe end of the taskbar\b"), "the top of the screen"),
    (re.compile(r"\b[Tt]he taskbar, Start\b"), "Home, Start"),
    (re.compile(r"\btaskbar\b"), "status bar"),
    (re.compile(r"\bTaskbar\b"), "Status bar"),
    (re.compile(r"\bClick\b"), "Tap"), (re.compile(r"\bclick\b"), "tap"),
    (re.compile(r"\bclicks\b"), "taps"),
    (re.compile(r"\bsign in to KiteOS\b"), "unlock the phone"),
    (re.compile(r"\bstarts with the desktop except the desktop itself\b"), "starts with the phone except KiteOS itself"),
    (re.compile(r" \((?:Super|Ctrl|Alt|Shift)\+[^)]*\)"), ""),          # keys nobody has here
)


def phone_words(text):
    """TEXT of a laptop's page as it reads on a phone."""
    if not text or not isinstance(text, str):
        return text
    text = _COMPUTER.sub(lambda m: ("Phone" if m.group(1)[0].isupper() else "phone") + m.group(2), text)
    for pattern, words in _WORDS:
        text = pattern.sub(words, text)
    return text


# A button's words that only say what the row says already ("Change…"); others are the
# value the button changes ("Jakarta", "Inter") and stay in sight.
VERBS = {"add", "add…", "change", "choose", "clean", "clear", "connect", "edit", "empty", "import", "install", "make",
         "open", "remove", "rename", "repair", "reset", "restart", "review", "run", "send", "set", "show", "start", "try",
         "turn", "use", "view", "save", "find", "report", "rebuild", "go", "delete", "…", ""}


def _verb(text):
    return text.endswith("…") or text.split(" ")[0].lower() in VERBS


def _words(button):
    from kitemobile import sheet
    return button.get_label() or sheet.words_in(button) or button.get_tooltip_text() or \
        button.get_accessible().get_name() or ""


def _parts(control):
    if isinstance(control, (Gtk.Box, kiteui.Wrap)) and not isinstance(control, Gtk.ButtonBox):
        return [p for child in control.get_children() for p in _parts(child)]
    return [control]


class Row(km.Row):
    """A row of the laptop's page. What stands at its end there is under the thumb
    here: a button becomes the row itself, several become a sheet, a slider goes
    under the words with its value beside them."""

    def __init__(self, title, subtitle=None, icon=None, control=None, on_activate=None, icon_size=24, **how):
        self.kite_control = control                 # it lives as long as the row, also when it is not in it
        buttons, scale, labels, spinners = [], None, [], []
        if control is not None and on_activate is None:
            parts = _parts(control)
            buttons = [p for p in parts if isinstance(p, Gtk.Button)
                       and not isinstance(p, (Gtk.ToggleButton, Gtk.MenuButton, Gtk.ScaleButton))]
            scales = [p for p in parts if isinstance(p, Gtk.Scale)]
            labels = [p for p in parts if isinstance(p, Gtk.Label)]
            spinners = [p for p in parts if isinstance(p, Gtk.Spinner)]
            others = len(parts) - len(buttons) - len(scales) - len(labels) - len(spinners)
            scale = scales[0] if len(scales) == 1 and not others and not buttons else None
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
                self.get_child().pack_end(spinner, False, False, 0)
        elif scale is not None and len(_parts(control)) > 1:
            if scale.get_parent() is not None:
                scale.get_parent().remove(scale)
            scale.set_hexpand(True)
            scale.set_halign(Gtk.Align.FILL)
            super().__init__(title, subtitle, icon, scale, None, icon_size, **how)
            self._value_beside_title(labels[-1:])
        else:
            super().__init__(title, subtitle, icon, control, on_activate, icon_size, **how)

    def set_subtitle(self, text):
        super().set_subtitle(phone_words(text))

    def _follow_buttons(self, buttons, labels):
        def sync(*_):
            words = [w.get_text() for w in labels if w.get_text()]
            if len(buttons) == 1 and not words and not _verb(_words(buttons[0])):
                words = [_words(buttons[0])]
            self.set_value(phone_words(", ".join(words)))
            usable = any(b.get_sensitive() for b in buttons)
            self.set_sensitive(usable)
        for button in buttons:
            button.connect("notify::sensitive", sync)
            button.connect("notify::label", sync)
            child = button.get_child()
            for label in ([child] if isinstance(child, Gtk.Label) else []):
                label.connect("notify::label", sync)
        for label in labels:
            label.connect("notify::label", sync)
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
        line = Gtk.Box(spacing=12)
        line.pack_start(self.title, True, True, 0)
        value = km.Label(labels[0].get_text(), "km-row-value", xalign=1.0)
        labels[0].connect("notify::label", lambda *_: value.set_text(labels[0].get_text()))
        line.pack_end(value, False, False, 0)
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
for _name in ("confirm", "message", "empty_state", "banner"):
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
        widgets.choose_from_list = forms.choose_from_list
        widgets.keep_or_revert = forms.keep_or_revert


def module(name):
    """kitesettings.NAME with the phone's parts in it."""
    found = importlib.import_module("kitesettings." + name)
    _exchange()
    return found


def page(name):
    """The class of the laptop's page NAME."""
    return module("pages." + name).Page
