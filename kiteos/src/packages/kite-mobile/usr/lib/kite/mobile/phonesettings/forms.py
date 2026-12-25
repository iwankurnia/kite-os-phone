"""Forms and long lists as pages: the answers of kitesettings' dialogs, asked the
phone's way. Each waits for the answer like the dialog it stands in for."""
import os
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, GObject, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402

from .words import phone_words  # noqa: E402


ELSEWHERE = ("metered",)        # a tick of the laptop's form that a phone's page has as a switch of its own


class Asking:
    """A page over the one there; ask() returns when it has gone again."""

    def __init__(self, parent, title, **how):
        self.window = _window(parent)
        self.answer = None
        self.loop = None
        self.page = km.Page(title, **how)
        self.page.on_left = self._left
        self.page.kite_question = True          # the page that asks goes on listening (app.top_changed)

    def _left(self):
        if self.loop is not None:
            self.loop.quit()

    def wait(self):
        self.window.push(self.page)
        self.loop = GLib.MainLoop()
        gone = self.window.connect("destroy", lambda *_: self._left())      # closed with the form open: no answer
        self.loop.run()
        self.loop = None
        if GObject.signal_handler_is_connected(self.window, gone):
            self.window.disconnect(gone)
        return self.answer

    def done(self, answer):
        self.answer = answer
        if self.page in self.window.stack.pages:
            self.window.stack.pop(self.window.stack.pages[self.window.stack.pages.index(self.page) - 1])


def _window(widget):
    top = widget if isinstance(widget, Gtk.Window) else widget.get_toplevel()
    while not hasattr(top, "kite_phone") and top.get_transient_for() is not None:
        top = top.get_transient_for()
    return top


class Form(Asking):
    """kitesettings.formdialog.FormDialog's calls: fields that come and go with
    a choice, a button that works once everything is right."""

    def __init__(self, parent, title, intro=None, ok="OK", width=0):
        self.ok = km.BigButton(ok, self._ok)
        about = re.fullmatch(r"(.+?) (?:for|of) “(.+)”", title)
        if about:                               # "IP settings for “A long name”" has no room in a title
            super().__init__(parent, about.group(1), foot=self.ok, subtitle=about.group(2))
        else:
            super().__init__(parent, title, foot=self.ok)
        self.fields, self.rules, self.check, self.keep_open = {}, [], None, None
        self.problem = km.Label("", "km-problem", lines=6, use="second")
        self.problem.set_no_show_all(True)
        self.touched = False
        if intro:
            self.page.add(km.Label(phone_words(intro), "km-form-intro", lines=12))

    # -- fields
    def _put(self, key, read, write, parts, show_when, choice=None):
        for part in parts:
            self.page.add(part)
        self.fields[key] = (read, write, parts)
        self.rules.append((key, show_when))

    def entry(self, key, title, value="", placeholder=None, password=False, show_when=None, hint=None, purpose=None):
        field = km.Field(title, value or "", placeholder, "password" if password else purpose,
                         on_change=lambda _t: self.refresh(), on_done=lambda _t: self._next(field.entry))
        if hint:
            field.pack_start(_hint(hint), False, False, 0)
        self._put(key, field.get_text, field.entry.set_text, [field], show_when)
        return field.entry

    def drop(self, key, title, items, active=None, show_when=None):
        state = {"id": active if active is not None else items[0][0]}

        def words():
            return next((label for i, label in items if i == state["id"]), "")

        def pick(item):
            state["id"] = item
            row.set_value(words())
            self.refresh()
        row = km.Row(title, value=words(),
                     on_activate=lambda: km.choose(self.window, title, items, state["id"], pick))
        self._put(key, lambda: state["id"], pick, [km.Card(row)], show_when)
        return row

    def tick(self, key, title, active=False, show_when=None, hint=None):
        if key in ELSEWHERE:
            self._put(key, lambda: active, lambda _v: None, [], show_when)
            return None
        row = km.SwitchRow(title, phone_words(hint), active, lambda _on: self.refresh())
        self._put(key, row.switch.get_active, row.switch.set_active, [km.Card(row)], show_when)
        return row.switch

    def file(self, key, title, value="", patterns=None, show_when=None, filter_name="Certificates"):
        state = {"path": value or ""}

        def name():
            return os.path.basename(state["path"]) or "Choose a file"

        def choose():
            chooser = Gtk.FileChooserNative(title=title, transient_for=self.window, action=Gtk.FileChooserAction.OPEN,
                                            accept_label="Choose")
            if patterns:
                wanted = Gtk.FileFilter()
                wanted.set_name(filter_name)
                for pattern in patterns:
                    wanted.add_pattern(pattern)
                chooser.add_filter(wanted)
            if chooser.run() == Gtk.ResponseType.ACCEPT:
                write(chooser.get_filename())
                self.refresh()
            chooser.destroy()

        def write(path):
            state["path"] = path or ""
            row.set_subtitle(name())
        row = km.Row(title, name(), icon="document-open-symbolic", on_activate=choose)
        self._put(key, lambda: state["path"], write, [km.Card(row)], show_when)
        return row

    def note(self, key, text, kind=None, show_when=None):
        words = _hint(text)
        self._put(key, lambda: None, lambda _v: None, [words], show_when)
        return words

    # -- as the dialog
    values_of = None

    def values(self):
        return {key: read() for key, (read, _write, _parts) in self.fields.items()}

    def visible(self, key, values=None):
        values = values or self.values()
        for name, rule in self.rules:
            if name != key or rule is None:
                continue
            if callable(rule):
                return bool(rule(values))
            if values.get(rule[0]) not in rule[1]:
                return False
        return True

    def shown_values(self):
        out = self.values()
        for key, value in out.items():
            if not self.visible(key):
                out[key] = "" if isinstance(value, str) else False if isinstance(value, bool) else value
        return out

    def refresh(self):
        for key, (_read, _write, parts) in self.fields.items():
            shown = self.visible(key)
            for part in parts:
                part.set_no_show_all(not shown)
                part.set_visible(shown)
        problem = self.check(self.shown_values()) if self.check else ""
        self.ok.set_sensitive(not problem)
        # why the button does not work yet, once somebody has begun to type
        self.say(problem if self.touched else "")
        self.touched = True

    def say(self, text):
        self.problem.set_text(phone_words(text) or "")
        self.problem.set_visible(bool(text))

    def _entries(self):
        return [p.entry for key, (_r, _w, parts) in self.fields.items() for p in parts
                if isinstance(p, km.Field) and p.get_visible()]

    def _next(self, entry):
        entries = self._entries()
        place = entries.index(entry) + 1 if entry in entries else len(entries)
        if place < len(entries):
            entries[place].grab_focus()
        elif self.ok.get_sensitive():
            self._ok()

    def _ok(self):
        values = self.shown_values()
        problem = (self.check(values) if self.check else "") or (self.keep_open(values) if self.keep_open else "")
        if problem:
            self.say(problem)
        else:
            self.done(values)

    def ask(self, keep_open=None):
        self.keep_open = keep_open
        self.page.add(self.problem)
        self.refresh()
        entries = self._entries()
        first = next((parts[0] for _r, _w, parts in self.fields.values() if parts[0].get_visible()), None)
        if entries and isinstance(first, km.Field):         # a page for typing: the keyboard is there as it arrives
            GLib.idle_add(lambda: entries[0].grab_focus() and False)
        return self.wait()


def _hint(text):
    return km.Label(phone_words(text), lines=8, use="second")


MOST = 60                       # rows shown at once; typing finds the others


def choose_from_list(parent, title, items, current=None, placeholder="Search"):
    """One of many (time zones, layouts, headphones) -> its id, or None."""
    search = km.SearchField(placeholder)
    asking = Asking(parent, title, top=search)
    card = km.Card()
    more = _hint("")
    nothing = km.Label("Nothing found", lines=2, xalign=0.5, use="second")
    nothing.set_no_show_all(True)
    known = [(item, label, ("%s %s" % (label, item)).lower()) for item, label in items]

    def fill(*_):
        words = search.get_text().lower().split()
        found = [(i, label) for i, label, text in known if all(w in text for w in words)]
        if not words and current is not None:       # what is chosen now comes first
            found.sort(key=lambda f: f[0] != current)
        card.clear()
        for item, label in found[:MOST]:
            mark = kiteui.add_class(kiteui.icon_image("object-select-symbolic", km.MINOR), "km-tick") if item == current else None
            card.add_row(km.Row(label, control=mark, chevron=False, on_activate=lambda i=item: asking.done(i)))
        card.show_all()
        card.set_visible(bool(found))
        nothing.set_visible(not found)
        left = len(found) - MOST
        more.set_text("%d more: type to find one" % left if left > 0 else "")
    search.connect("search-changed", fill)
    fill()
    asking.page.add(card, nothing, more)
    fill()
    return asking.wait()


def keep_or_revert(parent, title, text, seconds=15, keep="Keep", revert="Go back"):
    """True only when the person says keep within SECONDS."""
    sheet = km.Sheet(parent, title, close_button=False, text=text % seconds if "%d" in text else text)
    words = next((w for w in sheet.body.get_children() if isinstance(w, Gtk.Label)), None)
    buttons = Gtk.Box(spacing=km.GAP, homogeneous=True)
    buttons.pack_start(km.BigButton(revert, lambda: sheet.close(False), kind="plain"), True, True, 0)
    buttons.pack_start(km.BigButton(keep, lambda: sheet.close(True)), True, True, 0)
    sheet.set_foot(buttons)
    left = {"s": seconds}

    def tick():
        left["s"] -= 1
        if left["s"] <= 0:
            left["timer"] = 0
            sheet.close(False)
            return False
        if words is not None and "%d" in text:
            words.set_text(text % left["s"])
        return True
    left["timer"] = GLib.timeout_add_seconds(1, tick)
    answer = sheet.run()
    if left["timer"]:
        GLib.source_remove(left["timer"])
    return bool(answer)
