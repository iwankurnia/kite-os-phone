"""Settings > Keyboard: the layouts (several, in order, and the keys that
switch between them), how keys repeat, the window keys, your own shortcuts
the on-screen keyboard's Automatic switch (`kite-shell osk_auto`, the shell
follows it at once), clipboard history (`kite-shell clipboard_history`, Super+V,
kiteshell/cliphist.py; Clear empties it at once) and the list of shortcuts the
compositor knows.

Choices go to the compositor through `kite-shell-config set input ...`, which
Wayfire applies at once: xkb_layout and xkb_variant as lists ("us,id" and
","), the switch key as an xkb "grp:" option in xkb_options (other options
are kept). The taskbar shows a layout button as soon as there is more than
one. Your own shortcuts go through `kite-shell-config shortcut ...`
(~/.config/kite/shortcuts.json, written into the [command] section). The
built-in list is read, never edited, from the file Wayfire reads
(~/.config/kite/wayfire.ini).
"""
import json

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import util, widgets, xkb  # noqa: E402
from ..page import BasePage  # noqa: E402

KEY_STYLES = (("auto", "Automatic"), ("chromebook", "Chromebook"), ("standard", "Standard"))
KEY_STYLE_WORDS = {
    "auto": "Chosen from this computer's keyboard.",
    "chromebook": "The Search key opens Start, and the top row keys are the media keys.",
    "standard": "The Super key (the Windows key) opens Start; F1 to F12 keep their own names.",
}


def read_own_shortcuts():
    rc, out = util.run([util.shell_config(), "shortcut", "list"])
    try:
        items = json.loads(out) if rc == 0 else []
    except ValueError:
        items = []
    return items if isinstance(items, list) else []


def gather():
    """The current choices, read off the main loop (each is a call to
    kite-shell-config)."""
    names = ("xkb_layout", "xkb_variant", "xkb_options", "kb_repeat_delay", "kb_repeat_rate")
    shell = ("osk_auto", "osk_sound", "osk_split", "clipboard_history")
    values = util.wf_read(*[("input", name) for name in names] + [("kite-shell", name) for name in shell])
    layout, variant, options = (values["input", name] or "" for name in names[:3])
    layout = layout or "us"
    try:
        delay = int(float(values["input", "kb_repeat_delay"] or 400))
        rate = int(float(values["input", "kb_repeat_rate"] or 40))
    except ValueError:
        delay, rate = 400, 40
    text = util.read_text(xkb.shortcuts_file())
    return {"layouts": xkb.split_layouts(layout, variant) or [("us", "")], "options": options,
            "delay": delay, "rate": rate, "chosen": util.keys_chosen(), "in_use": util.wf_keys(),
            "choices": xkb.layout_choices(), "shortcuts": xkb.shortcuts(text),
            "own": read_own_shortcuts(), "busy": text,
            "osk_auto": util.truthy(values["kite-shell", "osk_auto"], True),
            "osk_sound": util.truthy(values["kite-shell", "osk_sound"], True),
            "osk_split": util.truthy(values["kite-shell", "osk_split"]),
            "clipboard": util.truthy(values["kite-shell", "clipboard_history"])}


class Page(BasePage):
    id = "keyboard"
    title = "Keyboard"
    icon = "input-keyboard-symbolic"
    keywords = ("layout", "language", "typing", "repeat", "shortcuts", "keys", "hotkeys", "chromebook",
                "super", "windows key", "search key", "input method", "switch layout")
    rows = (("layout", "Keyboard layouts", "language qwerty azerty dvorak add remove variant"),
            ("switch-key", "Switch layouts with", "alt shift ctrl caps lock change language"),
            ("repeat", "Key repeat", "delay rate hold"),
            ("window-keys", "Window keys", "chromebook standard super search"),
            ("osk-auto", "On-screen keyboard", "touch screen tablet automatic show hide virtual typing"),
            ("osk-sound", "Key sounds", "on-screen keyboard click tap sound touch typing"),
            ("osk-split", "Floating keyboard", "on-screen keyboard split thumb halves two hands tablet"),
            ("clipboard", "Clipboard history", "copy paste super v windows v history several items clear"),
            ("own-shortcuts", "Your own shortcuts", "custom shortcut command app key add"),
            ("shortcuts", "Keyboard shortcuts", "keys hotkeys list"))

    def build(self):
        self.layouts = []
        self.options = ""
        self.choices = []
        self.names = {}
        self.busy_text = ""
        self.loaded = False

        self.layout_card = kiteui.Card()
        add = kiteui.pill_button("Add a layout", icon="list-add-symbolic")
        add.connect("clicked", self.on_add_layout)
        self.switch_drop = widgets.dropdown(list(xkb.SWITCH_KEYS), xkb.DEFAULT_SWITCH, self.on_switch_key)
        self.switch_row = self.row("switch-key", "Or click the layout on the taskbar", self.switch_drop)
        self.switch_card = kiteui.Card()
        self.switch_card.add_row(self.switch_row)
        add_box = Gtk.Box()
        add_box.pack_start(add, False, False, 0)
        self.layout_section = self.anchor("layout", widgets.section("Layouts", self.layout_card))

        self.delay = widgets.slider(150, 1000, 50, 400, self.on_delay, settle_ms=400, width=200,
                                    on_move=lambda v: self.delay_value.set_text("%d ms" % v))
        self.rate = widgets.slider(5, 80, 5, 40, self.on_rate, settle_ms=400, width=200,
                                   on_move=lambda v: self.rate_value.set_text("%d / s" % v))
        widgets.speak(self.rate, "Repeat speed")
        self.delay_value = widgets.value_label("")
        self.delay_value.set_size_request(64, -1)
        self.rate_value = widgets.value_label("")
        self.rate_value.set_size_request(64, -1)
        repeat_card = kiteui.Card()
        repeat_card.add_row(self.row("repeat", "How long a key is held before it starts repeating",
                                     widgets.buttons(self.delay, self.delay_value), title="Delay before repeat"))
        repeat_card.add_row(kiteui.Row("Repeat speed", "How fast it repeats once it has started",
                                       control=widgets.buttons(self.rate, self.rate_value)))
        self.test = Gtk.Entry(placeholder_text="Hold a key here to try the speed")
        kiteui.add_class(self.test, "kite-field")
        widgets.speak(self.test, "Try the speed")
        self.test.set_margin_top(2)
        test_box = Gtk.Box()
        test_box.pack_start(self.test, True, True, 0)

        pill = kiteui.pill_group(KEY_STYLES, self.on_keys, active="auto")
        pill.set_halign(Gtk.Align.START)
        self.keys_pill = kiteui.choice_or_list(pill, KEY_STYLES)    # a drop-down in a narrow window
        self.keys_note = widgets.note("")
        keys_card = kiteui.Card()
        keys_card.add_row(self.row("window-keys", "Which keys open Start and do the window actions",
                                   self.keys_pill, title="Window keys"))

        self.osk_auto = widgets.switch(True, self.on_osk_auto)
        osk_card = kiteui.Card()
        osk_card.add_row(self.row("osk-auto", "Shown on a touch screen when no keyboard is attached (a USB or "
                                  "Bluetooth keyboard counts). The Keyboard tile switches it for now", self.osk_auto,
                                  title="Show the on-screen keyboard automatically"))
        # owner, 2026-12-10: a sound at each key of the on-screen keyboard (kiteshell/oskclick.py)
        self.osk_sound = widgets.switch(True, self.on_osk_sound)
        osk_card.add_row(self.row("osk-sound", "A soft tap at each key of the on-screen keyboard. Muting the "
                                  "computer silences it", self.osk_sound, title="Key sounds"))
        # owner, 2026-12-13: the floating keyboard, its keys in two halves for the thumbs
        # (kiteshell/oskmodel.py split_sizes); the key beside 123 on the board switches it too
        self.osk_split = widgets.switch(False, self.on_osk_split)
        osk_card.add_row(self.row("osk-split", "The keys part in two halves, one at each side of the screen, "
                                  "within reach of your thumbs. The key beside 123 switches it too",
                                  self.osk_split, title="Floating keyboard"))

        # 2026-12-19: Windows keeps clipboard history under System > Clipboard;
        # KiteOS has no such page, and Super+V is a key, so it lives here.
        self.clipboard = widgets.switch(False, self.on_clipboard)
        clip_card = kiteui.Card()
        clip_card.add_row(self.row("clipboard", "Keep the last 25 texts and pictures you copy and paste any of "
                                   "them with Super + V. Kept in memory only, never passwords from a password "
                                   "manager; cleared when you sign out or turn it off", self.clipboard,
                                   icon="edit-paste-symbolic"))
        self.clipboard_clear = kiteui.pill_button("Clear")
        self.clipboard_clear.connect("clicked", self.on_clipboard_clear)
        self.clipboard_clear_row = clip_card.add_row(kiteui.Row("Clear clipboard history",
                                                                "Everything in the list goes; what is on the "
                                                                "clipboard now stays",
                                                                control=self.clipboard_clear))
        widgets.show(self.clipboard_clear_row, False)          # until the choice is read (fill)

        self.own_card = kiteui.Card()
        add_own = kiteui.pill_button("Add a shortcut", icon="list-add-symbolic")
        add_own.connect("clicked", lambda *_: self.edit_shortcut(None))
        own_box = Gtk.Box()
        own_box.pack_start(add_own, False, False, 0)
        self.own_section = self.anchor("own-shortcuts", widgets.section("Your own shortcuts", self.own_card))

        self.shortcuts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.shortcuts_section = self.anchor("shortcuts", self.shortcuts)
        return widgets.column(widgets.column(self.layout_section, self.switch_card, add_box, spacing=8),
                              widgets.section("Typing", repeat_card), test_box,
                              widgets.section("Window keys", keys_card), self.keys_note,
                              widgets.section("On-screen keyboard", osk_card),
                              widgets.section("Clipboard history", clip_card),
                              widgets.column(self.own_section, own_box, spacing=8),
                              widgets.section("Built-in shortcuts", self.shortcuts_section))

    def shown(self):
        self.reread()

    def reread(self):
        self.later(gather, self.fill)

    # ----------------------------------------------------------------- showing --
    def fill(self, info):
        self.loaded = True
        self.layouts = list(info["layouts"])
        self.options = info["options"]
        self.choices = info["choices"]
        self.names = dict(self.choices)
        self.busy_text = info["busy"]
        self.show_layouts()
        widgets.set_quietly(self.delay, lambda: self.delay.set_value(info["delay"]))
        widgets.set_quietly(self.rate, lambda: self.rate.set_value(info["rate"]))
        self.delay_value.set_text("%d ms" % info["delay"])
        self.rate_value.set_text("%d / s" % info["rate"])
        self.osk_auto.set_quietly(info["osk_auto"])
        self.osk_sound.set_quietly(info["osk_sound"])
        self.osk_split.set_quietly(info["osk_split"])
        self.clipboard.set_quietly(info["clipboard"])
        widgets.show(self.clipboard_clear_row, info["clipboard"])
        self.keys_pill.set_active_id(info["chosen"])
        self.show_keys_note(info["chosen"], info["in_use"])
        widgets.keep_focus(self.own_card, lambda: self.fill_own(info["own"]))
        self.fill_shortcuts(info["shortcuts"])

    def layout_name(self, code, variant):
        if variant and ("%s:%s" % (code, variant)) in self.names:
            return self.names["%s:%s" % (code, variant)]
        return self.names.get(code, code)

    def show_layouts(self):
        widgets.keep_focus(self.layout_card, self.fill_layouts)

    def fill_layouts(self):
        self.layout_card.clear()
        several = len(self.layouts) > 1
        for i, (code, variant) in enumerate(self.layouts):
            controls = Gtk.Box(spacing=4)
            if several:
                up = kiteui.round_button("go-up-symbolic", "Move up", compact=True)
                up.set_sensitive(i > 0)
                up.connect("clicked", lambda _b, i=i: self.move_layout(i, -1))
                down = kiteui.round_button("go-down-symbolic", "Move down", compact=True)
                down.set_sensitive(i < len(self.layouts) - 1)
                down.connect("clicked", lambda _b, i=i: self.move_layout(i, 1))
                remove = kiteui.round_button("user-trash-symbolic", "Remove this layout", compact=True)
                remove.connect("clicked", lambda _b, i=i: self.remove_layout(i))
                for button in (up, down, remove):
                    controls.pack_start(button, False, False, 0)
            subtitle = ("Used when you sign in" if i == 0 else None) if several else \
                "The letters your keys type"
            row = kiteui.Row(self.layout_name(code, variant), subtitle, icon="input-keyboard-symbolic",
                             control=controls)
            self.layout_card.add_row(row)
        self.layout_card.show_all()
        widgets.show(self.switch_card, several)
        current = xkb.switch_key(self.options) or xkb.DEFAULT_SWITCH
        if current not in dict(xkb.SWITCH_KEYS):
            self.switch_drop.set_items(list(xkb.SWITCH_KEYS) + [(current, current)], current)
        else:
            self.switch_drop.set_quietly(current)

    def show_keys_note(self, chosen, in_use):
        text = KEY_STYLE_WORDS.get(chosen, "")
        if chosen == "auto" and in_use:
            text = "Automatic: this computer gets the %s keys. %s" % (in_use, KEY_STYLE_WORDS.get(in_use, ""))
        self.keys_note.set_text(text)

    def fill_own(self, items):
        self.own_card.clear()
        if not items:
            self.own_card.add_row(kiteui.Row("No shortcuts of your own yet",
                                             "Open an app or run a command with keys you choose.",
                                             icon="input-keyboard-symbolic"))
        for item in items:
            controls = kiteui.Wrap(spacing=6)
            for alternative in xkb.key_words(item["keys"]).split(" or "):
                controls.pack_start(kiteui.label(alternative, "kite-keys"))
            edit = kiteui.round_button("document-edit-symbolic", "Change", compact=True)
            edit.connect("clicked", lambda _b, it=item: self.edit_shortcut(it))
            remove = kiteui.round_button("user-trash-symbolic", "Remove", compact=True)
            remove.connect("clicked", lambda _b, it=item: self.remove_shortcut(it))
            controls.pack_start(edit)
            controls.pack_start(remove)
            self.own_card.add_row(kiteui.Row(item["name"], item["command"], control=controls))
        self.own_card.show_all()

    def fill_shortcuts(self, found):
        for child in self.shortcuts.get_children():
            self.shortcuts.remove(child)
        if not found:
            self.shortcuts.pack_start(widgets.note("The shortcut list could not be read."), False, False, 0)
        for group in xkb.GROUPS:
            items = [f for f in found if f[0] == group]
            if not items:
                continue
            card = kiteui.Card()
            for _group, words, keys in items:
                holder = kiteui.Wrap(spacing=6)
                for alternative in keys.split(" or "):
                    holder.pack_start(kiteui.label(alternative, "kite-keys"))
                card.add_row(kiteui.Row(words, control=holder))
            self.shortcuts.pack_start(widgets.section(group, card), False, False, 0)
        self.shortcuts.show_all()

    # ----------------------------------------------------------------- layouts --
    def save_layouts(self):
        layout, variant = xkb.join_layouts(self.layouts)
        options = self.options
        if len(self.layouts) > 1 and not xkb.switch_key(options):
            options = xkb.with_switch_key(options, xkb.DEFAULT_SWITCH)
        self.options = options
        self.show_layouts()

        def work():
            done = util.wf_set("input", "xkb_layout", layout) and util.wf_set("input", "xkb_variant", variant)
            return done and (not options or util.wf_set("input", "xkb_options", options))
        self.save(work, "The keyboard layouts could not be saved")

    def on_add_layout(self, _button):
        if not self.choices:
            return
        if len(self.layouts) >= xkb.MAX_LAYOUTS:
            kiteui.message(self.window, "Four layouts is the most",
                           "Remove one before adding another.")
            return
        have = {"%s:%s" % (c, v) if v else c for c, v in self.layouts}
        picked = widgets.choose_from_list(self.window, "Add a keyboard layout",
                                          [(c, n) for c, n in self.choices if c not in have],
                                          placeholder="Search layouts")
        if picked is None:
            return
        self.layouts.append(xkb.choice_pair(picked))
        self.save_layouts()

    def move_layout(self, index, step):
        other = index + step
        if 0 <= other < len(self.layouts):
            self.layouts[index], self.layouts[other] = self.layouts[other], self.layouts[index]
            self.save_layouts()

    def remove_layout(self, index):
        if len(self.layouts) > 1:
            del self.layouts[index]
            self.save_layouts()

    def on_switch_key(self, key):
        self.options = xkb.with_switch_key(self.options, key)
        options = self.options
        self.save(lambda: util.wf_set("input", "xkb_options", options))

    # ----------------------------------------------------------------- typing --
    def on_delay(self, value):
        self.save(lambda: util.wf_set("input", "kb_repeat_delay", int(value)))

    def on_rate(self, value):
        self.save(lambda: util.wf_set("input", "kb_repeat_rate", int(value)))

    def on_osk_auto(self, on):
        self.save(lambda: util.wf_set("kite-shell", "osk_auto", "true" if on else "false"))

    def on_osk_sound(self, on):
        self.save(lambda: util.wf_set("kite-shell", "osk_sound", "true" if on else "false"))

    def on_osk_split(self, on):
        self.save(lambda: util.wf_set("kite-shell", "osk_split", "true" if on else "false"))

    def on_clipboard(self, on):
        widgets.show(self.clipboard_clear_row, on)
        self.save(lambda: util.wf_set("kite-shell", "clipboard_history", "true" if on else "false"))

    def on_clipboard_clear(self, _button):
        """The items are files in the runtime folder (kiteshell/cliphist.py):
        removed here, the shell reads the folder when Super+V opens."""
        from kiteshell import cliphist
        cliphist.clear()
        self.clipboard_clear.set_sensitive(False)

        GLib.timeout_add(1200, lambda: self.clipboard_clear.set_sensitive(True) and False)

    def on_keys(self, style):
        def work():
            in_use = util.wf_keys(style)
            if in_use:
                GLib.idle_add(self.show_keys_note, style, in_use)
            return in_use is not None

        self.keys_note.set_text("Changing…")
        self.save(work, "The window keys could not be changed", then=lambda: self.later(
            lambda: xkb.shortcuts(util.read_text(xkb.shortcuts_file())), self.fill_shortcuts, extra=True))

    # ---------------------------------------------------------- own shortcuts --
    def edit_shortcut(self, item):
        busy = xkb.bindings_in_use(util.read_text(xkb.shortcuts_file()),
                                   skip=("own_%s" % item["id"]) if item else None)
        dialog = ShortcutDialog(self.window, item, busy)
        answer = dialog.ask()
        if answer is None:
            return
        name, keys, command = answer
        argv = [util.shell_config(), "shortcut"]
        argv += ["set", item["id"]] if item else ["add"]
        argv += [keys, name, command]

        def done(result):
            if result[0] != 0:
                kiteui.message(self.window, "The shortcut could not be saved", result[1] or None, error=True)
            if self.on_screen:
                self.reread()
        kiteui.run_async(lambda: util.run(argv), done)

    def remove_shortcut(self, item):
        if not kiteui.confirm(self.window, "Remove “%s”?" % item["name"],
                              "The keys %s will do nothing any more." % xkb.key_words(item["keys"]),
                              ok="Remove", destructive=True):
            return
        self.save(lambda: util.run([util.shell_config(), "shortcut", "remove", item["id"]])[0] == 0,
                  "The shortcut could not be removed", then=self.reread)


def app_choices():
    """Installed apps for "Choose an app": [(command, name)] by name."""
    out = {}
    for info in Gio.AppInfo.get_all():
        if not info.should_show():
            continue
        command = (info.get_commandline() or "").split(" %")[0].strip()
        if command:
            out.setdefault(command, info.get_display_name() or command)
    return sorted(out.items(), key=lambda i: i[1].lower())


KEYS_HINT = "Keys the desktop already uses, such as Super + E, keep doing their own job: choose others."


class ShortcutDialog(Gtk.Dialog):
    """Name, command (or an app) and the keys, pressed in a field. Warns
    when the keys already do something."""

    def __init__(self, parent, item, busy):
        super().__init__(title="Keyboard shortcut", transient_for=parent, modal=True)
        self.busy = busy
        self.keys = item["keys"] if item else ""
        self.modifiers = set()
        self.set_resizable(False)
        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.ok = self.add_button("Save" if item else "Add", Gtk.ResponseType.OK)
        kiteui.add_class(self.ok, "suggested-action")
        area = self.get_content_area()
        area.set_border_width(0)
        box = widgets.DialogColumn(412, spacing=4)
        box.set_margin_top(20)
        box.set_margin_bottom(16)
        box.set_margin_start(24)
        box.set_margin_end(24)
        area.pack_start(box, True, True, 0)
        box.pack_start(kiteui.label("Change the shortcut" if item else "Add a shortcut", "kite-dialog-title",
                                    wrap=True), False, False, 0)
        box.pack_start(kiteui.label("Open an app or run a command with keys of your choice.", "kite-muted",
                                    wrap=True), False, False, 4)
        self.name = self.field(box, "Name", item["name"] if item else "", "What it does, for the list")
        self.command = self.field(box, "Command", item["command"] if item else "", "brave-browser")
        pick = kiteui.pill_button("Choose an app…", compact=True)
        pick.set_halign(Gtk.Align.START)
        pick.set_margin_top(4)
        pick.connect("clicked", self.on_pick_app)
        box.pack_start(pick, False, False, 0)
        head = kiteui.label("Keys", "kite-field-label")
        head.set_margin_top(10)
        box.pack_start(head, False, False, 0)
        self.press = Gtk.Button()
        head.set_mnemonic_widget(self.press)
        kiteui.add_class(self.press, "kite-pill", "kite-key-capture")
        self.press_label = Gtk.Label()
        self.press.add(self.press_label)
        self.press.connect("clicked", lambda *_: self.start_capture())
        self.press.connect("key-press-event", self.on_key)
        self.press.connect("focus-out-event", lambda *_: self.stop_capture())
        box.pack_start(self.press, False, False, 0)
        self.warning = kiteui.label(KEYS_HINT, "kite-muted", "kite-small", wrap=True)
        box.pack_start(self.warning, False, False, 2)
        self.capturing = False
        for entry in (self.name, self.command):
            entry.connect("changed", lambda *_: self.check())
        kiteui.dialog_look(self)
        self.show_keys()
        self.check()
        self.show_all()

    @staticmethod
    def field(box, title, value, placeholder):
        head = kiteui.label(title, "kite-field-label")
        head.set_margin_top(8)
        box.pack_start(head, False, False, 0)
        entry = Gtk.Entry(text=value, placeholder_text=placeholder)
        head.set_mnemonic_widget(entry)
        kiteui.add_class(entry, "kite-field")
        box.pack_start(entry, False, False, 0)
        return entry

    def on_pick_app(self, _button):
        items = app_choices()
        command = widgets.choose_from_list(self, "Choose an app", [(c, n) for c, n in items],
                                           placeholder="Search apps")
        if command:
            self.command.set_text(command)
            if not self.name.get_text().strip():
                self.name.set_text("Open %s" % dict(items).get(command, command))

    def start_capture(self):
        self.capturing = True
        self.press_label.set_text("Press the keys now…  (Esc to stop)")
        self.press.grab_focus()

    def stop_capture(self):
        if self.capturing:
            self.capturing = False
            self.show_keys()
        return False

    def on_key(self, _widget, event):
        if not self.capturing:
            return False
        name = Gdk.keyval_name(event.keyval) or ""
        if name == "Escape" and not (event.state & Gtk.accelerator_get_default_mod_mask()):
            self.stop_capture()
            return True
        mods = set()
        state = event.state
        if state & Gdk.ModifierType.SUPER_MASK or state & Gdk.ModifierType.MOD4_MASK:
            mods.add("super")
        if state & Gdk.ModifierType.CONTROL_MASK:
            mods.add("ctrl")
        if state & Gdk.ModifierType.MOD1_MASK:
            mods.add("alt")
        if state & Gdk.ModifierType.SHIFT_MASK:
            mods.add("shift")
        # Shift changes the symbol ("B" for "b"); the plain one names the key
        lower = Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval)) or name
        key = xkb.key_name(lower, event.hardware_keycode)
        if key is None:
            return True                              # a modifier alone: wait for the key
        found = xkb.binding(mods, key)
        if found is None:
            self.warning.set_text("Hold Super, Ctrl or Alt with the key, so it still types as usual.")
            return True
        self.keys = found
        self.capturing = False
        self.show_keys()
        self.check()
        return True

    def show_keys(self):
        self.press_label.set_text(xkb.key_words(self.keys) if self.keys else "Click, then press the keys")

    def check(self):
        used = self.busy.get(xkb.normalise(self.keys)) if self.keys else None
        if used:
            self.warning.set_text("These keys already do something: %s. Yours will take their place." % used)
        elif self.keys:
            self.warning.set_text(KEYS_HINT)
        self.ok.set_sensitive(bool(self.keys and self.command.get_text().strip()))

    def ask(self):
        """(name, keys, command), or None when cancelled."""
        answer = self.run()
        result = None
        if answer == Gtk.ResponseType.OK and self.keys and self.command.get_text().strip():
            command = " ".join(self.command.get_text().split())
            result = (self.name.get_text().strip() or command, self.keys, command)
        self.destroy()
        return result

