"""Settings > Troubleshoot: one button for each thing that can be put right
without restarting the computer (recovery audit, fix I): Wi-Fi, Bluetooth,
sound, the desktop, updates. What each button runs is in ../troubleshoot.py.

"Find out what went wrong" (../problems.py): System log, a sub-page shown in
place of the other sections with a Back button, and Report a problem, which
saves one zip on the desktop. Leaving the page closes System log and forgets
what it read.

The command runs in the background (Gio.Subprocess) and the row shows its
latest line, then whether it worked. One repair at a time: the buttons wait
while one runs. Settings stays open in the background until it has finished
(the application is held), so closing the window never cuts a repair short.
Nothing runs while no button has been pressed.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from .. import problems, troubleshoot, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

CHROMEBOOK_KEYS = os.environ.get("KITE_CHROMEBOOK_KEYD", "/etc/keyd/kite-chromebook.conf")

# key -> (button, what it says when it worked, the start of what it says when it did not)
REPAIRS = {
    "wifi": ("Restart", "Wi-Fi was turned off and on again. It joins your network in a few seconds. "
             "Still not working? Restart the Wi-Fi service.",
             "Wi-Fi could not be restarted"),
    "wifi-service": ("Restart the service", "The Wi-Fi service was started again.",
                     "The Wi-Fi service could not be restarted"),
    "bluetooth": ("Reset", "Bluetooth was switched off and on again. Your devices connect again in a few "
                  "seconds. Still not working? Restart the Bluetooth service.",
                  "Bluetooth could not be reset"),
    "bluetooth-service": ("Restart the service", "The Bluetooth service was started again.",
                          "The Bluetooth service could not be restarted"),
    "sound": ("Restart", "Sound was started again. An app that was playing may need you to press Play again.",
              "Sound could not be restarted"),
    "desktop": ("Restart", "The desktop was started again.", "The desktop could not be restarted"),
    "repair": ("Repair", "Updates were repaired. Restart the computer if something still looks wrong.",
               "Updates could not be repaired"),
    "previous": ("Go back", "KiteOS went back to the previous version. Restart the computer to finish.",
                 "KiteOS could not go back"),
}

# a second step offered in the row of the first once that has run
SECOND = {"wifi": "wifi-service", "bluetooth": "bluetooth-service"}


class Page(BasePage):
    id = "troubleshoot"
    title = "Troubleshoot"
    icon = "help-faq-symbolic"              # no drafting compass (A4-18); the theme has no wrench
    keywords = ("troubleshoot", "repair", "fix", "problem", "not working", "broken", "stuck", "frozen",
                "restart", "reset", "recover", "help")
    rows = (("wifi", "Restart Wi-Fi", "wireless network internet connection not working"),
            ("bluetooth", "Reset Bluetooth", "headphones mouse keyboard pair not working"),
            ("sound", "Restart sound", "audio speaker microphone volume no sound pipewire"),
            ("desktop", "Restart the desktop", "taskbar start menu frozen stuck shell"),
            ("repair", "Repair updates", "update broken interrupted install upgrade"),
            ("previous", "Go back to the previous version", "downgrade rollback undo update"),
            ("log", "System log", "journal journalctl messages errors warnings events what went wrong logs"),
            ("report", "Report a problem", "bug report zip logs help support send crash"),
            ("keys", "Keys that always work", "ctrl alt delete task manager power button frozen safety"))

    def build(self):
        self.busy = None                      # the key of the repair that is running
        self.held = None                      # the application held while it runs
        self.runner = None
        self.parts = {}                       # key -> {"row", "button", "spinner", "status", "icon", "line"}

        fixes = kiteui.Card()
        fixes.add_row(self.repair_row("wifi", "network-wireless-symbolic",
                                      "Turns Wi-Fi off and on again, when it stops finding or joining networks."))
        fixes.add_row(self.repair_row("bluetooth", "bluetooth-symbolic",
                                      "Switches Bluetooth off and on again, when devices do not connect."))
        fixes.add_row(self.repair_row("sound", "audio-volume-high-symbolic",
                                      "Starts the sound system again, when nothing plays or the microphone "
                                      "is silent. No password needed."))
        fixes.add_row(self.repair_row("desktop", "user-desktop-symbolic",
                                      "Starts the taskbar, Start and notifications again, when they are stuck. "
                                      "Open windows stay open."))

        updates = kiteui.Card()
        updates.add_row(self.repair_row("repair", "software-update-available-symbolic",
                                        "Finishes an update that was cut short and reinstalls KiteOS parts that "
                                        "are broken. Asks for your password and uses the internet."))
        updates.add_row(self.repair_row("previous", "edit-undo-symbolic",
                                        "Puts back the KiteOS version you had before the last update. "
                                        "Your files and settings stay."))

        keys = kiteui.Card()
        keys.add_row(self.key_row("Safety screen", "Task Manager, Restart the desktop, Sign out, Restart and "
                                  "Shut down, even when the desktop does not answer.", "Ctrl+Alt+Delete"))
        keys.add_row(self.key_row("Task Manager", "End an app that does not answer.", "Ctrl+Shift+Esc"))
        keys.add_row(self.key_row("Switch off", "When nothing else works, hold the power button for a few "
                                  "seconds. Work that is not saved is lost.", "Hold the power button"))
        self.anchor("keys", keys)
        keys_note = None
        if os.path.exists(CHROMEBOOK_KEYS):     # keyd maps it on a Chromebook keyboard, which has no Delete key
            keys_note = widgets.note("On this keyboard, press Ctrl+Alt+Backspace for Ctrl+Alt+Delete.")

        self.problems = problems.Problems(self)
        intro = widgets.note("When something stops working, try these before you restart the computer.")
        main = widgets.column(intro, widgets.section("Quick fixes", fixes), widgets.section("Updates", updates),
                              self.problems.section(),
                              widgets.section("Keys that always work", keys, *([keys_note] if keys_note else [])))
        # System log is shown in place of the rest (a sub-page): the stack is as tall as what is on show
        self.stack = Gtk.Stack()
        self.stack.set_vhomogeneous(False)
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self.stack.add_named(main, "main")
        self.log_open = False
        return self.stack

    # ------------------------------------------------------------ system log --
    def open_log(self):
        view = self.problems.log_view()
        if view.get_parent() is None:
            self.stack.add_named(view, "log")
        view.show()
        self.stack.set_visible_child_name("log")
        self.log_open = True
        self.set_heading("System log")
        self.to_top()
        view.opened()

    def close_log(self):
        if not getattr(self, "log_open", False):
            return
        self.log_open = False
        self.problems.view.closed()
        self.stack.set_visible_child_name("main")
        self.set_heading()
        self.to_top()

    def to_top(self):
        scroller = getattr(self.window, "built", {}).get(self.id) if self.window is not None else None
        if scroller is not None:
            adj = scroller.get_vadjustment()
            adj.set_value(adj.get_lower())
        refit = getattr(self.window, "refit", None)
        if refit is not None and self.on_screen:
            GLib.idle_add(refit, self.id)

    def hidden(self):
        """Off screen: System log closes and drops what it read (nothing
        else here runs by itself; a repair or a report keeps going)."""
        self.close_log()

    # ------------------------------------------------------------------ rows --
    def repair_row(self, key, icon, text):
        button = kiteui.pill_button(REPAIRS[key][0])
        button.connect("clicked", lambda _b: self.on_repair(key))
        spinner = Gtk.Spinner()
        spinner.set_no_show_all(True)
        controls = [spinner]
        second = SECOND.get(key)
        if second:
            extra = kiteui.pill_button(REPAIRS[second][0])
            extra.connect("clicked", lambda _b: self.on_repair(second, row_key=key))
            extra.set_no_show_all(True)
            controls.append(extra)
            self.parts[second] = {"button": extra}
        controls.append(button)
        row = self.row(key, text, control=widgets.buttons(*controls), icon=icon)
        # the latest line of the command, then how it went, under the row's text
        status = Gtk.Box(spacing=6)
        status.set_no_show_all(True)
        mark = kiteui.icon_image("object-select-symbolic", 16)
        mark.set_valign(Gtk.Align.START)
        line = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        line.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        status.pack_start(mark, False, False, 0)
        status.pack_start(line, True, True, 0)
        row.subtitle.get_parent().pack_start(status, False, False, 2)
        self.parts[key] = {"row": row, "button": button, "spinner": spinner, "status": status,
                           "icon": mark, "line": line}
        return row

    @staticmethod
    def key_row(title, text, keys):
        return kiteui.Row(title, text, control=kiteui.label(keys, "kite-keys"))

    # --------------------------------------------------------------- running --
    def on_repair(self, key, row_key=None):
        if self.busy is not None:
            return
        if key == "previous" and not kiteui.confirm(
                self.window, "Go back to the previous version of KiteOS?",
                "KiteOS puts back the version you had before the last update. Your files and settings stay. "
                "It asks for your password, and you restart the computer when it has finished.",
                ok="Go back"):
            return
        row_key = row_key or key
        self.busy = key
        self.set_buttons()
        parts = self.parts[row_key]
        parts["spinner"].show()
        parts["spinner"].start()
        self.show_status(row_key, "", None)
        self.hold(True)
        runner = troubleshoot.Runner(troubleshoot.ACTIONS[key],
                                     on_line=lambda text: self.show_status(row_key, text, None),
                                     on_done=lambda ok, reason: self.done(key, row_key, ok, reason))
        runner.start()
        self.runner = runner

    def done(self, key, row_key, ok, reason):
        _label, worked, failed = REPAIRS[key]
        parts = self.parts[row_key]
        parts["spinner"].stop()
        parts["spinner"].hide()
        if ok:
            self.show_status(row_key, worked, True)
        else:
            self.show_status(row_key, "%s. %s" % (failed, reason or ""), False)
        second = SECOND.get(key)
        if second:                           # the first step has run: offer the stronger one
            widgets.show(self.parts[second]["button"], True)
        self.busy = None
        self.runner = None
        self.set_buttons()
        self.hold(False)

    def set_buttons(self):
        for parts in self.parts.values():
            parts["button"].set_sensitive(self.busy is None)

    def show_status(self, key, text, ok):
        parts = self.parts[key]
        line, mark = parts["line"], parts["icon"]
        line.set_text(text)
        ctx = line.get_style_context()
        for name, on in (("kite-error-text", ok is False), ("kite-muted", ok is not False)):
            (ctx.add_class if on else ctx.remove_class)(name)
        if ok is None:
            mark.hide()
        else:
            mark.set_from_icon_name("object-select-symbolic" if ok else "dialog-warning-symbolic",
                                    Gtk.IconSize.BUTTON)
            mark.set_pixel_size(16)
            mark_ctx = mark.get_style_context()
            for name, on in (("kite-accent-icon", ok), ("kite-error-text", not ok)):
                (mark_ctx.add_class if on else mark_ctx.remove_class)(name)
            mark.show()
        parts["status"].set_visible(bool(text))
        line.set_visible(bool(text))
        refit = getattr(self.window, "refit", None)
        if refit is not None and self.on_screen:
            GLib.idle_add(refit, self.id)

    def hold(self, on):
        """Keep Settings running while a repair runs, even with its window
        closed: a repair (pkexec kite-update) must not lose its output pipe
        half-way."""
        if on:
            app = self.window.get_application() if self.window is not None else None
            if app is not None:
                app.hold()
                self.held = app
        elif self.held is not None:
            self.held.release()
            self.held = None
