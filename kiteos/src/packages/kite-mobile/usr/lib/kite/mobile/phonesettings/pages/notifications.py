"""Settings > Notifications on a phone: do not disturb, what the lock screen may show, a
switch for each app. All but the lock screen is the laptop's page."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.notifications")
util = desktop.module("util")
LOCK = (("hide", "Without their words", "Which app, and how many"),
        ("show", "With their words", "Whoever holds the phone can read them"),
        ("none", "Not at all", "They wait until you unlock"))


class Page(desk.Page):
    rows = desk.Page.rows + (("lock", "On the lock screen", "private hide content words"),)

    def build(self):
        column = self.laptop = super().build()
        self.lock = self.anchor("lock", km.Row("On the lock screen", LOCK[0][1], icon="system-lock-screen-symbolic",
                                               on_activate=self.pick_lock))
        self.chosen = "hide"
        parts = [host.out(part) for part in column.get_children()[:-1]]
        return host.body(parts[0], km.Card(self.lock), *parts[1:],
                         host.note("An app that is off shows nothing: no banner, no sound, no badge, and nothing in the list of "
                                   "notifications."))

    def shown(self):
        super().shown()
        self.later(lambda: util.wf_get("kite-shell", "lock_notifications"), self.show_lock)

    def show_lock(self, value):
        self.chosen = value if value in dict((k, w) for k, w, _t in LOCK) else "hide"
        self.lock.set_subtitle(next(words for key, words, _t in LOCK if key == self.chosen))

    def pick_lock(self):
        def pick(value):
            self.show_lock(value)
            kiteui.run_async(lambda: util.wf_set("kite-shell", "lock_notifications", value))
        km.choose(self.window, "On the lock screen", LOCK, self.chosen, pick)
