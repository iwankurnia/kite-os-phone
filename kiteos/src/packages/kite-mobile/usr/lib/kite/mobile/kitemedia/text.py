"""Text Editor on a phone (docs/design/screens/TextEditor): the text over the
whole screen, the open files as chips when there are several, and at the foot,
over the keyboard, what one does all the time: undo, redo, indent, find.

Documents, encodings, colours and saving are kite-text's own. What is new is
that nothing typed is ever lost: two seconds after the last letter, and at
once when another app comes in front, every text that is not saved is kept as a
draft, and it is there again when the editor opens. So closing asks nothing.

A file that makes the editor hang must not do so at each start: what was open is
written down as "opening" first, and what is still there next time stays closed.
"""
import json
import os

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

from kiteapps import common, textio  # noqa: E402
from kitefiles import names  # noqa: E402
from kitemobile import glass, metrics  # noqa: E402

from . import called, kept, share, space  # noqa: E402
from .form import Form, Nothing, focus_soon  # noqa: E402
from .parts import FootPage  # noqa: E402

DRAFT_MS = 2000
LARGEST = 20 * 1024 * 1024      # bytes of a file: GTK needs ten times that for its text
LONGEST = 200_000               # letters in one line, which GTK lays out as a whole again and again


def drafts_folder():
    return os.path.join(kept.folder(), "text")


def too_much(path):
    """Why the file PATH is not opened here, or None."""
    try:
        size = os.path.getsize(path)
        if size > LARGEST:
            return "It is %s large, more than the editor can hold on a phone (20 MB)." % names.format_size(size)
        if size > LONGEST:
            with open(path, "rb") as f:
                if any(len(line) > LONGEST for line in f):
                    return "It has a line of more than 200,000 letters, which would stop the editor for minutes."
    except OSError:
        pass                                    # the editor says what is wrong with it
    return None


def rescue(drafts, folder=None):
    """DRAFTS that could not be shown go into Documents as files, for another
    app to open. Returns their paths."""
    from kitefiles import sidebar
    folder = folder or next((p for k, _l, p in sidebar.user_dirs() if k == "DOCUMENTS"), os.path.expanduser("~"))
    out = []
    for name, what in drafts:
        stem = os.path.splitext(textio.display_name(what.get("path")))[0]

        def free():
            wanted = "%s (kept).txt" % stem
            return os.path.join(folder, names.free_name(wanted, lambda n: os.path.lexists(os.path.join(folder, n))))
        try:
            out.append(common.write_new(free, lambda tmp, t=what["text"]: textio.write_text(tmp, t)))
        except OSError:
            continue                            # it stays a draft
        drop_draft(name)
    return out


def write_draft(name, **what):
    folder = drafts_folder()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    textio.write_text(os.path.join(folder, name + ".json"), json.dumps(what, ensure_ascii=False))


def read_drafts():
    """[(name, what)] in the order they were begun."""
    out = []
    try:
        there = sorted(n for n in os.listdir(drafts_folder()) if n.endswith(".json"))
    except OSError:
        return out
    for name in there:
        try:
            with open(os.path.join(drafts_folder(), name), encoding="utf-8") as f:
                what = json.load(f)
            if isinstance(what.get("text"), str):
                out.append((name[:-5], what))
        except (OSError, ValueError, AttributeError):
            continue                            # damaged: left where it is, a person may still read it
    return out


def drop_draft(name):
    try:
        os.unlink(os.path.join(drafts_folder(), name + ".json"))
    except OSError:
        pass


class EditorPage(FootPage):
    def __init__(self, win):
        self.names = Gtk.Box()                  # the open files, when there are several
        self.names.kite_bleeds = True
        self.save = km.IconButton("document-save-symbolic", "Save", win.save)
        super().__init__("Untitled", order=("find", "replace", "keys"), top=self.names, scroll=False, actions=[
            self.save, km.IconButton("view-more-symbolic", "More", win.more)])
        self.names.get_parent().set_no_show_all(True)
        self.set_big_title(False)
        self.fill(win.pages)


class LookPage(km.Page):
    """How the text is shown."""

    def __init__(self, win, prefs):
        super().__init__("View")
        self.add(
            km.Card(km.SwitchRow("Word wrap", active=prefs["wrap"], on_change=lambda on: win.set_pref("wrap", on)),
                    km.SwitchRow("Line numbers", active=prefs["numbers"], on_change=lambda on: win.set_pref("numbers", on)),
                    km.SwitchRow("Tabs as spaces", active=prefs["spaces"], on_change=lambda on: win.set_pref("spaces", on))),
            km.Section("Tab width"),
            km.Segmented([(2, "2"), (4, "4"), (8, "8")], lambda v: win.set_pref("tab_width", int(v)), prefs["tab_width"],
                         name="Tab width"),
            km.Section("Text size"),
            km.Card(km.SliderRow("Text size", prefs["zoom"], 50, 300, 10, lambda v: win.zoom(int(v) - prefs["zoom"]))),
            km.Section("Find"),
            km.Card(km.SwitchRow("Match capitals", active=win.case_toggle.get_active(),
                                 on_change=win.case_toggle.set_active)))


def window(Base, Doc, prefs, save_prefs, apply_zoom):       # noqa: N803 - classes
    class PhoneEditor(Base):
        def _build(self):
            self.phone = Form(self)
            self.timer = 0
            self.restored = self.settled = False
            for name in ("strip", "goto_bar", "goto_entry", "goto_hint", "zoom_label", "save_button"):
                setattr(self, name, Nothing())
            self.find_bar = Gtk.Box()           # asked only whether it is there
            self.find_bar.hide()
            self.find_entry = km.SearchField("Find", lambda _t: self.find_changed())
            self.find_entry.connect("activate", lambda *_: self.find_step(True))
            self.replace_entry = Gtk.Entry(placeholder_text="Replace with")
            kiteui.add_class(self.replace_entry, "km-search")
            km.set_name(self.replace_entry, "Replace with")
            self.replace_entry.connect("activate", lambda *_: self.replace_one())
            self.replace_row = Nothing()
            self.find_count = km.Label("", use="hint", xalign=0.5)
            self.case_toggle = Gtk.ToggleButton()
            self.case_toggle.connect("toggled", lambda *_: self.find_changed())
            self.status_pos = km.Label("Ln 1, Col 1", use="hint", xalign=0.5)
            self.status_lang, self.status_enc = km.Label("Plain text"), km.Label("UTF-8")
            self.keys = self._keys()
            self.page = EditorPage(self)
            self.page.foot_bar("keys", self.keys)
            self.phone.push(self.page)
            self.phone.step(lambda: "find" in self.page.bars and self.phone.top() is self.page, self.hide_find)
            self.connect("notify::is-active", lambda *_: self.is_active() or self.keep_all())

        # -------------------------------------------------- the foot --
        def _keys(self):
            """Two at each side, where the cursor is in the middle."""
            row = Gtk.Box()
            kiteui.add_class(row, "kk-tools", "kk-row")
            glass.behind(row, glass.Glass(metrics.ROUND))
            self.undo_key = km.IconButton("edit-undo-symbolic", "Undo", lambda: self.current().buffer.undo())
            self.redo_key = km.IconButton("edit-redo-symbolic", "Redo", lambda: self.current().buffer.redo())
            where = self.where = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
            where.add_named(self.status_pos, "place")
            where.add_named(self.find_count, "count")
            row.pack_start(self.undo_key, False, False, 0)
            row.pack_start(self.redo_key, False, False, 0)
            row.pack_start(where, True, True, 0)
            tab = km.TextButton("Tab", self.indent)
            kiteui.add_class(tab, "kk-speed")
            km.set_name(tab, "Tab: indent")
            row.pack_start(tab, False, False, 0)
            row.pack_start(km.IconButton("edit-find-symbolic", "Find", lambda: self.show_find(False)), False, False, 0)
            return row

        def indent(self):
            """The Tab key that a phone's keyboard has not."""
            doc = self.current()
            buf = doc.buffer
            buf.begin_user_action()
            if buf.get_has_selection():
                a, b = buf.get_selection_bounds()
                doc.view.indent_lines(a, b)
            else:
                width = prefs["tab_width"]
                col = doc.view.get_visual_column(buf.get_iter_at_mark(buf.get_insert()))
                buf.insert_at_cursor(" " * (width - col % width) if prefs["spaces"] else "\t")
            buf.end_user_action()
            doc.view.scroll_mark_onscreen(buf.get_insert())

        def show_find(self, replace):
            doc = self.current()
            if "find" in self.page.bars and not replace:
                self.hide_find()
                return
            self.find_bar.show()
            if "find" not in self.page.bars:
                self.page.foot_bar("find", self._field_row(self.find_entry, (
                    ("go-up-symbolic", "The one before", lambda: self.find_step(False)),
                    ("go-down-symbolic", "The next one", lambda: self.find_step(True)),
                    ("window-close-symbolic", "Close Find", self.hide_find))))
            if replace and "replace" not in self.page.bars:
                self.page.foot_bar("replace", self._field_row(self.replace_entry, (
                    ("edit-find-replace-symbolic", "Replace this one", self.replace_one),
                    ("object-select-symbolic", "Replace all", self.replace_all))))
            self.where.set_visible_child_name("count")
            for other in self.docs():           # (the view did not know the phone's colours when it was made)
                other.search.set_match_style(self._found_style())
            if doc.buffer.get_has_selection():
                a, b = doc.buffer.get_selection_bounds()
                text = doc.buffer.get_text(a, b, False)
                if text and "\n" not in text:
                    self.find_entry.set_text(text)
            focus_soon(self.find_entry)
            self.find_changed()
            self.phone.back_changed()

        @staticmethod
        def _field_row(entry, buttons):
            row = Gtk.Box(spacing=space.SMALL)
            kiteui.add_class(row, "kk-tools", "kk-find")
            glass.behind(row, glass.Glass(metrics.ROUND))
            old = entry.get_parent()
            if old is not None:
                old.remove(entry)
            entry.set_width_chars(4)
            row.pack_start(entry, True, True, 0)
            for icon, name, callback in buttons:
                row.pack_start(km.IconButton(icon, name, callback), False, False, 0)
            return row

        def hide_find(self):
            self.find_bar.hide()
            for entry in (self.find_entry, self.replace_entry):     # their bar goes, and all that is still in it
                if entry.get_parent() is not None:
                    entry.get_parent().remove(entry)
            for name in ("find", "replace"):
                self.page.foot_bar(name, None)
            self.where.set_visible_child_name("place")
            for doc in self.docs():
                doc.search_settings.set_search_text(None)
            self.current().view.grab_focus()
            self.phone.back_changed()

        def replace_all(self):
            super().replace_all()
            said = self.find_count.get_text()
            self.phone.snack(said, undo=self.current().buffer.undo if "replaced" in said else None)

        def show_goto(self):
            doc = self.current()
            count = doc.buffer.get_line_count()
            text = km.ask_text(self, "Go to a line", "1 to %d" % count, ok="Go", purpose="number")
            if text and text.strip().isdigit():
                it = doc.buffer.get_iter_at_line(max(1, min(int(text), count)) - 1)
                doc.buffer.place_cursor(it)
                doc.view.scroll_to_iter(it, 0.1, True, 0, 0.3)
                doc.view.grab_focus()

        # ---------------------------------------------------- the menu --
        def more(self):
            doc = self.current()
            path = doc.path
            km.ActionSheet(self, doc.name(), [
                ("document-new-symbolic", "New", self.new_doc),
                ("document-open-symbolic", "Open", self.open_dialog),
                ("document-save-as-symbolic", "Save as", self.save_as),
                ("send-to-symbolic", "Share", self.share, None if doc.buffer.get_char_count() else "off"), None,
                ("edit-find-replace-symbolic", "Replace", lambda: self.show_find(True)),
                ("go-jump-symbolic", "Go to a line", self.show_goto),
                ("preferences-desktop-font-symbolic", "View", lambda: self.phone.push(LookPage(self, prefs))), None,
                ("window-close-symbolic", "Close this file" if path else "Close this text", lambda: self.close_doc(doc))]).open()

        def share(self):
            """The file, when it is as one sees it; else the words."""
            doc = self.current()
            if doc.path and not doc.modified():
                share.files(self, [doc.path])
            else:
                share.text(self, doc.buffer.get_text(*doc.buffer.get_bounds(), True))

        # ------------------------------------------- the open documents --
        def sync_strip(self):
            holder = self.page.names.get_parent()
            for child in self.page.names.get_children():
                child.destroy()
            docs = self.docs()
            if len(docs) > 1:
                chips = km.Chips([(d.id, ("• " if d.modified() else "") + d.name()) for d in docs],
                                 lambda name: GLib.idle_add(lambda: self.select_doc(self.model.find(name)) and False), self.current().id, name="Open files")
                self.page.names.pack_start(chips, True, True, 0)
                self.page.names.show_all()
            holder.set_visible(len(docs) > 1)

        def refresh_title(self, doc):
            super().refresh_title(doc)
            self.page.set_title(doc.name())
            facts = [self.status_lang.get_text()]
            if self.status_enc.get_text() != "UTF-8":
                facts.append(self.status_enc.get_text())
            if doc.modified():
                facts.append("Not saved")
            self.page.set_subtitle(" · ".join(facts))
            self.page.save.set_sensitive(doc.modified() or not doc.path)
            self.undo_key.set_sensitive(doc.buffer.can_undo())
            self.redo_key.set_sensitive(doc.buffer.can_redo())

        def add_doc(self, doc):
            for name in ("can-undo", "can-redo"):
                doc.buffer.connect("notify::" + name, lambda *_: doc is self.current() and self.refresh_title(doc))
            doc.buffer.connect("changed", lambda *_: self._typed(doc))
            doc.buffer.connect("modified-changed", lambda *_: doc.modified() or self._no_draft(doc))
            for side in ("left", "right"):
                getattr(doc.view, "set_%s_margin" % side)(space.MARGIN if side == "right" else space.HEAD_GAP)
            kiteui.add_class(doc.scroller, "kk-editor")
            km.set_name(doc.view, "The text")
            return super().add_doc(doc)

        def _found_style(self):
            """What Find found: a tint of the accent on the page, as on a laptop."""
            gi.require_version("GtkSource", "4")
            from gi.repository import GtkSource
            ctx = self.get_style_context()
            (one, accent), (two, base) = ctx.lookup_color("kite_accent"), ctx.lookup_color("kite_surface")
            if not one or not two:
                return None
            return GtkSource.Style(background_set=True, background="#%02x%02x%02x" % tuple(
                int(round((getattr(accent, c) * 0.3 + getattr(base, c) * 0.7) * 255)) for c in ("red", "green", "blue")))

        def page_switched(self, doc):
            """Opening does not bring up the keyboard; a tap in the text does.
            An empty page is there to be written on."""
            self.refresh_title(doc)
            self.cursor_moved(doc)
            if self.find_bar.get_visible():
                self.find_changed()
            if doc.path is None and doc.buffer.get_char_count() == 0:
                GLib.idle_add(lambda: doc.view.grab_focus() and False)
            else:
                self.set_focus(None)

        def close_doc(self, doc):
            """The window stays when the last one goes, with an empty page."""
            if doc is not None and doc in self.model.tabs and len(self.model) == 1:
                if doc.path is None and doc.buffer.get_char_count() == 0:
                    return True
                if doc.modified():
                    answer = self.ask_save(doc)
                    if answer == "cancel" or answer == "save" and not self.save():
                        return False
                    doc.buffer.set_modified(False)
                self.new_doc()
            gone = super().close_doc(doc)
            if gone and doc is not None:
                self._no_draft(doc)
            return gone

        # --------------------------------------------------- the drafts --
        def _typed(self, doc):
            if doc.loading:
                return
            if self.timer:
                GLib.source_remove(self.timer)
            self.timer = GLib.timeout_add(DRAFT_MS, self._due)

        def _due(self):
            self.timer = 0
            self.keep_all()
            return False

        def _no_draft(self, doc):
            if getattr(doc, "draft", None):
                drop_draft(doc.draft)
                doc.draft = None

        def keep_all(self):
            """Every text that is not saved goes to its draft."""
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0
            for doc in self.docs():
                if doc.loading:
                    continue
                if not doc.modified():
                    self._no_draft(doc)
                    continue
                if not getattr(doc, "draft", None):
                    doc.draft = "%016x" % GLib.get_real_time()
                text = doc.buffer.get_text(*doc.buffer.get_bounds(), True)
                try:
                    write_draft(doc.draft, path=doc.path, text=text, encoding=doc.encoding, newline=doc.newline,
                                cursor=doc.buffer.get_property("cursor-position"), stamp=doc.seen)
                    self._told = False
                except OSError as e:
                    if not getattr(self, "_told", False):       # said once, not after each letter
                        self._told = True
                        self.phone.snack("This text could not be kept: %s" % (e.strerror or e))
            self._remember()

        def _remember(self):
            if not self.settled:
                return
            self._write_state({"open": [d.path for d in self.docs() if d.path and not d.modified()],
                               "active": self.current().path if self.current() else None})

        @staticmethod
        def _write_state(state):
            try:
                common.save_json(os.path.join(kept.folder(), "text.json"), state)
            except OSError:
                pass

        def _settle(self):
            """Everything that was opened is on the screen: next time it may be again."""
            if any(d.loading for d in self.docs()):
                return True
            # (after GTK has laid the text out, which it does when nothing else is to do)
            GLib.idle_add(self._settled, priority=GLib.PRIORITY_LOW)
            return False

        def _settled(self):
            self.settled = True
            self._remember()
            return False

        def restore(self):
            """What was open and what was not saved, from the last time."""
            if self.restored:
                return
            self.restored = True
            state = common.load_json(os.path.join(kept.folder(), "text.json"))
            drafts = read_drafts()
            if state.get("opening") and drafts:         # the last start got no further
                saved = rescue(drafts)
                drafts = read_drafts() if len(saved) < len(drafts) else []
                if saved:
                    GLib.idle_add(lambda: self.phone.snack("Text that could not be shown is in Documents: %s" %
                                                           ", ".join(called(p) for p in saved)) and False)
            self._write_state({"opening": True})
            GLib.timeout_add(1500, self._settle)
            for name, what in drafts:
                doc = Doc(self, what.get("path") or None)
                doc.draft, doc.seen = name, what.get("stamp")
                doc.encoding, doc.newline = what.get("encoding") or "utf-8", what.get("newline") or "\n"
                buf = doc.buffer
                doc.loading = True
                buf.begin_not_undoable_action()
                buf.set_text(what["text"])
                buf.end_not_undoable_action()
                doc.loading = False
                buf.set_modified(True)
                buf.place_cursor(buf.get_iter_at_offset(min(int(what.get("cursor") or 0), buf.get_char_count())))
                doc.set_language()
                self.add_doc(doc)
                if doc.path:
                    doc.watch()
                    if doc.seen is not None and textio.stamp(doc.path) != doc.seen:
                        doc.banner_text.set_text("“%s” was changed by another program." % doc.name())
                        doc.banner.show()
            paths = state.get("open") if isinstance(state.get("open"), list) else []
            for path in paths:
                if isinstance(path, str) and os.path.isfile(path) and not too_much(path):
                    Base.open_path(self, path)
            active = next((d for d in self.docs() if d.path and d.path == state.get("active")), None)
            if active is not None:
                self.select_doc(active)

        def start(self):
            self.restore()
            if not self.docs():
                self.new_doc()

        def open_path(self, path):
            self.restore()
            why = too_much(path)
            if why:
                if not self.docs():
                    self.new_doc()
                GLib.idle_add(lambda: km.message(self, "“%s” is not opened" % called(path), why) and False)
                return None
            return super().open_path(path)

        def save(self):
            """Two apps on one file: what the other one wrote is not written over without a word."""
            doc = self.current()
            if doc.path and doc.seen is not None and textio.stamp(doc.path) not in (None, doc.seen) and not km.confirm(
                    self, "“%s” has changed" % called(doc.path), "Another app wrote it since it was opened here. Saving puts "
                    "this text in place of that one. “Save as” in the menu keeps both.", ok="Save anyway", danger=True):
                return False
            return super().save()

        def close_all(self):
            """The window goes: what is not saved waits as a draft."""
            self.settled = True                 # an editor that hangs is not closed like this
            self.keep_all()
            return True

        def ask_save(self, doc):
            sheet, answer = km.Sheet(self, "Save “%s”?" % doc.name()), {"what": "cancel"}

            def row(icon, title, second, what, danger=False):
                return km.Row(title, second, icon=icon, chevron=False, destructive=danger,
                              on_activate=lambda: (answer.update(what=what), sheet.close(True)))
            sheet.add(km.Card(row("document-save-symbolic", "Save", None if doc.path else "You choose where", "save")),
                      km.Card(row("edit-delete-symbolic", "Throw the changes away", None, "discard", True)))
            sheet.run()
            return answer["what"]
    return PhoneEditor
