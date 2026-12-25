""""Forgot your PIN?" on the sign-in screen after a restart: the recovery key, then a
new PIN or password. Lies over the sign-in like the emergency pad."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402

from phoneshell import look  # noqa: E402

from . import client, words  # noqa: E402


class Recover(Gtk.Overlay):
    """DONE(new PIN's digits or None, full?): None when somebody went back; full: the phone
    is open, but there was no room to keep the new PIN beyond the next restart"""

    def __init__(self, name, done, top=40):
        super().__init__()
        self.name, self.done, self.key, self.busy = name, done, "", False
        whole = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        whole.set_margin_top(top)
        back = km.IconButton("go-previous-symbolic", "Back", self.back, side="start")
        back.set_halign(Gtk.Align.START)
        whole.pack_start(back, False, False, 0)
        column = self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for side in ("start", "end", "bottom"):
            getattr(column, "set_margin_" + side)(16)
        whole.pack_start(look.scroller(column), True, True, 0)       # large words, a low screen: what does not fit scrolls
        self.title = km.Label("", use="title", lines=2)
        self.text = km.Label("", lines=6)
        self.one = km.Field("", on_change=lambda _t: self.typed(), on_done=lambda _t: self.next())
        self.two = km.Field("The same again", purpose="password", on_change=lambda _t: self.typed(), on_done=lambda _t: self.next())
        self.new = km.Field("New PIN or password", purpose="password", on_change=lambda _t: self.typed(), enter="Next")
        self.problem = km.Label("", "km-problem", lines=4, use="second")
        self.button = km.BigButton("Next", self.next)
        for widget in (self.title, self.text, self.one, self.new, self.two, self.problem, self.button):
            column.pack_start(widget, False, False, 0)
        for widget in (self.one, self.new, self.two):
            widget.show_all()
            widget.set_no_show_all(True)
            widget.entry.connect("focus-in-event", lambda e, _v: self.keyboard.type_into(e) and False)
        self.text.set_no_show_all(look.text_scale() > 1.3)          # then the field and its button come first
        self.add(whole)
        self.keyboard = km.EntryKeyboard(self.one.entry, False)
        self.add_overlay(self.keyboard)
        whole.set_margin_bottom(self.keyboard.keys_height() + 4)
        self.connect("map", lambda *_a: self.keyboard.set_reveal_child(True))
        self.show_step()

    def show_step(self):
        first = not self.key
        self.title.set_text("Enter your recovery key" if first else "Choose a new PIN")
        self.text.set_text("The 32 letters and digits you wrote down when you set up this phone. Capitals and dashes do not matter." if first else
                           "Six digits or more, or a password of at least eight characters.")
        self.one.name_label.set_text("Recovery key")
        self.one.set_visible(first)
        self.new.set_visible(not first)
        self.two.set_visible(not first)
        self.button.set_text("Next" if first else "Open the phone")
        self.problem.set_text("")
        self.typed()
        GLib.idle_add(lambda: (self.one if first else self.new).entry.grab_focus_without_selecting() and False)

    def typed(self):
        if not hasattr(self, "button"):
            return
        fine = words.looks_whole(self.one.get_text()) if not self.key else bool(self.new.get_text() and self.two.get_text())
        self.button.set_sensitive(fine and not self.busy)

    def next(self):
        if self.busy or not self.button.get_sensitive():
            return
        if not self.key:
            self.key = self.one.get_text().strip()
            self.show_step()
            return
        new = self.new.get_text()
        problem = words.new_problem(new, self.two.get_text())
        if problem:
            self.problem.set_text(problem)
            return
        self.busy = True
        self.problem.set_text("One moment…")
        self.typed()
        kiteui.run_async(lambda: client.recover(self.name, self.key, new), lambda answer: self.answered(answer, new),
                         lambda _e: self.answered("failed", new))

    def answered(self, answer, new):
        self.busy = False
        if answer in ("ok", "kept"):
            self.wipe()
            self.done(len(new) if new.isdigit() else 0, answer == "kept")
            return
        if answer == "wrong":                   # then the key was: back to it, with what was typed
            self.key = ""
            self.show_step()
            self.problem.set_text("That is not this phone’s recovery key. Look at each letter again.")
            return
        self.problem.set_text(words.answer(answer))
        self.typed()

    def wipe(self):
        self.key = ""
        for field in (self.one, self.new, self.two):
            field.entry.set_text("")

    def back(self):
        if self.busy:
            return
        if self.key:
            self.key = ""
            self.show_step()
            return
        self.wipe()
        self.done(None, False)
