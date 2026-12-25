"""Settings > Troubleshoot on a phone: the laptop's repairs and its report; the
system log takes the page's place and Back leaves it. No keys to press here: two
buttons restart a phone that does not answer."""
import os

import kitemobile as km

from .. import desktop, parts

desk = desktop.module("pages.troubleshoot")
desktop.module("problems")
BEFORE = "/var/cache/kite-update/previous"      # what kite-update can go back to; a phone has no such packages yet


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0] != "keys" and (r[0] != "previous" or os.path.isdir(BEFORE))) + (
        ("force", "When nothing answers", "frozen hang force restart power volume"),)

    def build(self):
        stack = super().build()
        self.anchors["desktop"].title.set_text("Restart Home and the shades")
        self.anchors["desktop"].set_subtitle("Starts Home, Start and the notifications again, when they are stuck. Open apps "
                                             "stay open.")
        if not os.path.isdir(BEFORE):
            row = self.parts["previous"]["row"]
            row.get_parent().remove(row)
        main = stack.get_child_by_name("main")
        main.remove(main.get_children()[-1])        # keys of a laptop
        force = km.Row("When nothing answers", "%s: the phone restarts. What was not saved is lost." % parts.about(
                       "force", "Hold the power button for ten seconds or longer"), icon="system-shutdown-symbolic", lines=6)
        self.anchor("force", force)
        main.pack_start(km.Card(force), False, False, 0)
        return stack

    def open_log(self):
        self.window.kite_phone.motion.page("push")
        super().open_log()
        self.host.set_title("System log")
        self.host.quiet_back = True
        self.window.back_changed()

    def close_log(self):
        if getattr(self, "log_open", False) and self.host is not None:
            self.window.kite_phone.motion.page("pop")
            self.host.set_title("Troubleshoot")
            self.host.quiet_back = False
            self.window.back_changed()
        super().close_log()

    def on_back(self):
        if getattr(self, "log_open", False):
            self.close_log()
            return True
        return False

    def to_top(self):
        if self.host is not None:
            self.host.to_top()
        self.window.refit()
