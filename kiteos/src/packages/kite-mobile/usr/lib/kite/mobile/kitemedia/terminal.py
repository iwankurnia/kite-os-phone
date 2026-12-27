"""Terminal on a phone (docs/design/screens/Terminal): the terminal from edge to
edge, its tabs as chips, and over the keyboard the keys a phone's keyboard has
not: Esc, Tab, Ctrl, Alt, the arrows and three signs every command needs.

The terminals, tabs, find and colours are kite-terminal's own.

Ctrl and Alt hold until the next letter. The letters of a phone's keyboard come
through the input method, straight into the terminal, so while one of the two is
held a small unseen field takes the letter and what it means is sent instead.

A command that works goes on when another app comes in front (Busy): the phone
stays awake for it as long as it writes something or uses the processor. An
idle one (a shell, ssh that waits, vim) sleeps with the phone and wakes with it.
"""
import os
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, Vte  # noqa: E402

from kiteapps import awake  # noqa: E402
from kitemobile import glass, hold, metrics, oskclient  # noqa: E402

from . import share, space  # noqa: E402
from .form import Form, Nothing, focus_soon, light  # noqa: E402
from .parts import FootPage  # noqa: E402

FONT_SIZE = 9                   # pt: 12 px, 47 letters across at 360
ROWS = ((("Esc", "Escape"), ("Tab", "Tab"), ("/", "Slash"), ("-", "Minus"), ("go-up-symbolic", "Up"), ("|", "Pipe")),
        (("Ctrl", "Control"), ("Alt", "Alt"), ("~", "Tilde"), ("go-previous-symbolic", "Left"), ("go-down-symbolic", "Down"),
         ("go-next-symbolic", "Right")))
KEYVALS = {"Escape": Gdk.KEY_Escape, "Tab": Gdk.KEY_Tab, "Up": Gdk.KEY_Up, "Down": Gdk.KEY_Down, "Left": Gdk.KEY_Left,
           "Right": Gdk.KEY_Right}
LOOK_S, QUIET_S = 10, 120       # how often a working command is looked at; how long it may do nothing


def controlled(text, ctrl, alt):
    """The bytes TEXT is with Ctrl and Alt held, as a terminal has them since
    the VT100: Ctrl takes the letter's lower five bits, Alt puts Escape before."""
    out = b""
    for letter in text:
        code = ord(letter)
        if ctrl:
            if letter == "?":
                byte = b"\x7f"
            elif letter in " 2":
                byte = b"\x00"
            elif 0x40 <= code < 0x80:
                byte = bytes((code & 0x1f,))
            else:
                byte = letter.encode()
        else:
            byte = letter.encode()
        out += b"\x1b" + byte if alt else byte
    return out


def used_by(session):
    """Processor time (ticks) of all processes of SESSION (the shell's pid)."""
    total = 0
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                with open("/proc/%s/stat" % name, "rb") as f:
                    fields = f.read().rpartition(b") ")[2].split()
            except OSError:
                continue
            if int(fields[3]) == session and int(name) != session:
                total += int(fields[11]) + int(fields[12])
    return total


class Busy:
    """Keeps the phone awake for commands that work while Terminal is not in
    front. Looks every LOOK_S seconds, and only then."""

    def __init__(self, window):
        self.window = window
        self.hold = None
        self.timer = 0
        self.seen = {}                      # tab -> [ticks, when it last did something]
        window.connect("notify::is-active", lambda *_: self.look())
        window.connect("destroy", lambda *_: self.stop())

    def wrote(self, tab):
        if tab in self.seen:
            self.seen[tab][1] = time.monotonic()

    def look(self):
        if self.window.is_active():
            self.stop()
            return False
        now, busy = time.monotonic(), False
        for tab in self.window.tabs():
            if not tab.running():
                self.seen.pop(tab, None)
                continue
            ticks = used_by(tab.pid)
            known = self.seen.setdefault(tab, [ticks, now])
            if ticks != known[0]:
                known[0], known[1] = ticks, now
            busy = busy or now - known[1] < QUIET_S
        if not busy:
            self.stop()
            return False
        if self.hold is None and hasattr(awake, "Work"):
            self.hold = awake.Work("kite-terminal", "A command is working in Terminal")
        if not self.timer:
            self.timer = GLib.timeout_add_seconds(LOOK_S, self._again)
        return False

    def _again(self):
        self.timer = 0
        self.look()
        return False

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.hold is not None:
            self.hold.done()
            self.hold = None
        self.seen.clear()


class Said:
    """In place of a label: what it would show."""
    words = ""

    def set_text(self, words):
        self.words = words


def tab(Base):                              # noqa: N803 - a class
    class PhoneTab(Base):
        def __init__(self, win, *args, **how):
            super().__init__(win, *args, **how)
            self.term.set_scrollback_lines(3000)
            km.set_name(self.term, "The terminal")
            self.term.connect("contents-changed", lambda *_: win.busy.wrote(self))
            km.on_long_press(self.term, lambda: win.menu(self))

        def _build_find(self):
            self.find_bar = Nothing()
            self.find_entry = self.win.find_entry
            self.find_note, self.nothing = Said(), False

        def find(self, forward):
            """There is no room for words beside the field: said once below, not again with each letter."""
            before = self.nothing
            super().find(forward)
            self.nothing = bool(self.find_note.words)
            if self.nothing and not before:
                self.win.phone.snack(self.find_note.words)

        def show_find(self):
            self.win.show_find()

        def hide_find(self):
            super().hide_find()

        def _button(self, term, event):
            """A tap on an address opens it: there is no Ctrl to hold."""
            if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 1:
                url, tag = term.match_check_event(event)
                if url and tag == self.url_tag:
                    self.win.address(url)
                    return True
            return super()._button(term, event) if event.button != 3 else True
    return PhoneTab


def window(Base, state, termargs):          # noqa: N803 - a class
    class PhoneTerminal(Base):
        def _build(self):
            self.phone = Form(self)
            self.held = {"Control": False, "Alt": False}
            self.keys = {}
            for name in ("strip", "menu_button", "palette_group", "size_label"):
                setattr(self, name, Nothing())
            self.busy = Busy(self)
            self.find_entry = km.SearchField("Find in the terminal", lambda _t: self.current() and self.current().find(False))
            self.find_entry.connect("activate", lambda *_: self.current().find(False))
            self.names = Gtk.Box()
            self.names.kite_bleeds = True
            page = self.page = FootPage("Terminal", order=("find",), top=self.names, scroll=False, actions=[
                km.IconButton("list-add-symbolic", "New tab", self.new_tab),
                km.IconButton("view-more-symbolic", "More", lambda: self.menu(self.current()))])
            page.names_holder = self.names.get_parent()
            page.names_holder.set_no_show_all(True)
            page.set_big_title(False)
            body = self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            kiteui.add_class(body, "kk-term")
            self.body_css = Gtk.CssProvider()
            body.get_style_context().add_provider(self.body_css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 20)
            body.pack_start(self.pages, True, True, 0)
            body.pack_start(self._key_rows(), False, False, 0)
            page.fill(body)
            page.fade.set_no_show_all(True)     # (it would be a light veil over the dark keys)
            page.fade.hide()
            page._room_was, page._room = page._room, self._room
            self.phone.push(page)
            self.phone.step(lambda: "find" in page.bars and self.phone.top() is page, self.hide_find)

        def _room(self, *_):
            """The terminal goes to the lower edge; its keys keep clear of it."""
            page = self.page
            page._room_was()
            page.column.set_margin_bottom(page._under)
            self.key_box.set_margin_bottom(page._insets[1] + space.HEAD_GAP)
            page.column.set_margin_top((page.head_height or metrics.STATUS_BAR + metrics.EDGE))
            return False

        # ------------------------------------------------------ the keys --
        def _key_rows(self):
            box = self.key_box = Gtk.Grid(row_spacing=space.SMALL, column_spacing=space.SMALL, column_homogeneous=True)
            for side in ("start", "end"):
                getattr(box, "set_margin_" + side)(space.MARGIN)
            box.set_margin_top(space.HEAD_GAP)
            self.catcher = Gtk.Entry(has_frame=False)       # takes the letter while Ctrl or Alt is held
            self.catcher.set_input_hints(Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.LOWERCASE)
            km.set_name(self.catcher, "The next letter")
            self.catcher.connect("changed", self._caught)
            for row, keys in enumerate(ROWS):
                for column, (face, name) in enumerate(keys):
                    if name in self.held:
                        button = Gtk.ToggleButton()
                        button.connect("toggled", self._hold, name)
                    else:
                        button = Gtk.Button()
                        button.connect("clicked", lambda _b, f=face, n=name: self.press_key(f, n))
                    button.set_can_focus(False)
                    if face.endswith("-symbolic"):
                        button.add(kiteui.icon_image(face, metrics.MINOR))
                    else:
                        button.add(Gtk.Label(label=face))
                    kiteui.add_class(button, "kk-term-key")
                    km.set_name(button, name)
                    self.keys[name] = button
                    box.attach(button, column, row, 1, 1)
                    if name in ("Up", "Down", "Left", "Right"):
                        self._repeats(button, name)
            holder = Gtk.Overlay()
            holder.add(box)
            hidden = Gtk.Fixed(halign=Gtk.Align.START, valign=Gtk.Align.START)
            hidden.set_size_request(1, 1)
            hidden.put(self.catcher, 0, 0)
            self.catcher.set_size_request(1, 1)
            self.catcher.set_width_chars(0)
            self.catcher.set_opacity(0.0)
            holder.add_overlay(hidden)
            holder.set_overlay_pass_through(hidden, True)
            return holder

        def _repeats(self, button, name):
            """An arrow that is held goes on, as on a keyboard."""
            timer = {"id": 0}

            def again():
                if not button.get_state_flags() & Gtk.StateFlags.ACTIVE:
                    timer["id"] = 0
                    return False
                self.send(name)
                return True

            def held():
                timer["id"] = GLib.timeout_add(60, again)
            press = button.kite_hold = Gtk.GestureLongPress.new(button)
            press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            hold.long_press(press, lambda *_: held())

        def _hold(self, button, name):
            self.held[name] = button.get_active()
            if any(self.held.values()):
                if self.get_focus() is not self.catcher:
                    self.catcher.set_text("")
                    self.catcher.grab_focus()
            elif self.current() is not None and self.get_focus() is self.catcher:
                self.current().term.grab_focus()

        def _let_go(self):
            for name in self.held:
                self.keys[name].set_active(False)

        def _caught(self, entry):
            text = entry.get_text()
            if not text:
                return
            data = controlled(text, self.held["Control"], self.held["Alt"])
            GLib.idle_add(lambda: entry.set_text("") and False)
            self.current().term.feed_child(data)
            self._let_go()

        def press_key(self, face, name):
            km.haptic("tick")
            if name in KEYVALS:
                self.send(name)
            else:
                self.current().term.feed_child(controlled(face, self.held["Control"], self.held["Alt"]))
            self._let_go()
            self.current().term.grab_focus()

        def send(self, name):
            """A key as from a keyboard: vim and less want other codes for the
            arrows than the shell, and the terminal knows which."""
            term, keyval = self.current().term, KEYVALS[name]
            event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
            event.window = term.get_window()
            event.keyval = keyval
            found, keys = Gdk.Keymap.get_for_display(self.get_display()).get_entries_for_keyval(keyval)
            if found and keys:
                event.hardware_keycode, event.group = keys[0].keycode, keys[0].group
            event.state = Gdk.ModifierType(0)
            if self.held["Control"]:
                event.state |= Gdk.ModifierType.CONTROL_MASK
            if self.held["Alt"]:
                event.state |= Gdk.ModifierType.MOD1_MASK
            event.time = Gdk.CURRENT_TIME
            keyboard = self.get_display().get_default_seat().get_keyboard()
            if keyboard is not None:
                event.set_device(keyboard)
            term.event(event)

        # ------------------------------------------------------ the tabs --
        def apply_layer(self):
            """The keys stand on the terminal's own colour."""
            p = termargs.PALETTE_COLOURS[state["prefs"]["palette"]]
            self.body_css.load_from_data(("box { background-color: %s; }" % p["bg"]).encode())
            light(self.body, state["prefs"]["palette"] == "light", "kk-term-light")

        def sync_strip(self):
            tabs = self.tabs()
            for child in self.names.get_children():
                child.destroy()
            if len(tabs) > 1:
                chips = km.Chips([(t.id, t.tab_title()) for t in tabs],
                                 lambda name: GLib.idle_add(lambda: self.select_tab(self.model.find(name)) and False),
                                 self.current().id, name="Terminals")
                self.names.pack_start(chips, True, True, 0)
                self.names.show_all()
            self.page.names_holder.set_visible(len(tabs) > 1)

        def set_title(self, title):
            super().set_title(title)
            tab = self.current() if getattr(self, "model", None) is not None else None
            if tab is not None:
                self.page.set_title(tab.tab_title())

        # ---------------------------------------------------------- find --
        def show_find(self):
            if "find" not in self.page.bars:
                row = Gtk.Box(spacing=space.SMALL)
                kiteui.add_class(row, "kk-tools", "kk-find")
                glass.behind(row, glass.Glass(metrics.ROUND))
                old = self.find_entry.get_parent()
                if old is not None:
                    old.remove(self.find_entry)
                self.find_entry.set_width_chars(4)
                row.pack_start(self.find_entry, True, True, 0)
                for icon, name, callback in (("go-up-symbolic", "The one before", lambda: self.current().find(False)),
                                             ("go-down-symbolic", "The next one", lambda: self.current().find(True)),
                                             ("window-close-symbolic", "Close Find", self.hide_find)):
                    row.pack_start(km.IconButton(icon, name, callback), False, False, 0)
                self.page.foot_bar("find", row)
                self.key_box.hide()
            focus_soon(self.find_entry)
            self.phone.back_changed()

        def hide_find(self):
            if self.find_entry.get_parent() is not None:        # its bar goes, and all that is still in it
                self.find_entry.get_parent().remove(self.find_entry)
            self.page.foot_bar("find", None)
            self.key_box.show()
            self.current().hide_find()
            self.phone.back_changed()

        # ---------------------------------------------------- the menu --
        def menu(self, tab):
            term = tab.term
            chosen = term.get_has_selection()
            km.ActionSheet(self, tab.tab_title(), [
                ("edit-copy-symbolic", "Copy what is chosen" if chosen else "Copy what is on the screen",
                 self.copy if chosen else lambda: self.copy_screen(term)),
                ("edit-paste-symbolic", "Paste", self.paste),
                ("edit-select-all-symbolic", "Choose everything", term.select_all),
                ("edit-find-symbolic", "Find", self.show_find), None,
                ("input-keyboard-symbolic", "Keyboard", self.keyboard),
                ("preferences-desktop-font-symbolic", "Text size and colours", self.show_prefs), None,
                ("window-close-symbolic", "Close this tab", lambda: self.close_tab(tab))]).open()

        def copy(self):
            super().copy()
            self.phone.snack("Copied")

        def copy_screen(self, term):
            found = term.get_text_format(Vte.Format.TEXT) if hasattr(term, "get_text_format") else term.get_text(None, None)
            text = found[0] if isinstance(found, tuple) else found
            share.copy_text(self, (text or "").rstrip() + "\n")
            self.phone.snack("Copied")

        def paste(self):
            """Several lines run as soon as they arrive: that is asked first."""
            text = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text() or ""
            if not text:
                self.phone.snack("There is nothing to paste")
                return
            lines = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n").split("\n")
            if len(lines) == 1:                 # a line end after the only line would run it unasked
                text = lines[0]
            elif not km.confirm(self, "Paste %d lines?" % len(lines),
                                                       "Each line runs as a command as soon as it is pasted.", ok="Paste"):
                return
            self.current().term.paste_text(text)
            self.current().term.grab_focus()

        def keyboard(self):
            """Again, when it was put away."""
            self.current().term.grab_focus()
            oskclient.ask("Show")

        def visit(self, url):
            try:
                Gtk.show_uri_on_window(self, url, Gdk.CURRENT_TIME)
            except GLib.Error:
                self.phone.snack("No app here opens this kind of address")

        def address(self, url):
            km.ActionSheet(self, url, [
                ("web-browser-symbolic", "Open", lambda: self.visit(url)),
                ("edit-copy-symbolic", "Copy", lambda: (share.copy_text(self, url), self.phone.snack("Copied")))]).open()

        def show_prefs(self, *_where):
            sheet = km.Sheet(self, "Text size and colours")
            sheet.add(km.Card(km.SliderRow("Text size", state["prefs"]["font_size"], 6, 24, 1,
                                           lambda v: self.set_font_size(int(v)))),
                      km.Section("Colours"),
                      km.Segmented([("dark", "Dark"), ("light", "Light")], self.set_palette, state["prefs"]["palette"],
                                   name="Colours"))
            sheet.open()
    return PhoneTerminal
