"""Settings > Security: how the phone is unlocked and when it locks, the SIM card's
lock, and what protects the phone and what does not yet."""
import kitemobile as km
import kiteui
from gi.repository import GLib

from .. import bus, desktop, forms, host

desk = desktop.module("pages.signin")
signin = desktop.module("signin")
util = desktop.module("util")
password = desktop.module("password")


def encrypted(mounts="/proc/self/mounts"):
    """Does / lie on an encrypted partition?"""
    for line in util.read_text(mounts).splitlines():
        parts = line.split()
        if len(parts) > 1 and parts[1] == "/":
            return parts[0].startswith("/dev/mapper/") and "crypt" in util.read_text(
                "/sys/class/block/%s/dm/uuid" % parts[0].rsplit("/", 1)[-1]).lower()
    return False


class Page(desk.Page):
    rows = (("pin", "Change PIN or password", "code unlock passcode"),
            ("lock-after", "Lock the screen after", "timeout"),
            ("fingerprint", "Fingerprint", "finger reader"),
            ("face", "Face", "camera"),
            ("sim", "SIM card's PIN", "sim lock"),
            ("encryption", "Encryption", "encrypted storage luks lost stolen"))

    def build(self):
        column = super().build()
        column.remove(self.loading)
        ways = self.finger.card.get_parent()
        for method in (self.finger, self.face):
            method.card.get_parent().remove(method.card)
        ways.get_parent().remove(ways)
        self.result.get_parent().remove(self.result)
        self.pin = self.keep_row("pin", km.Row("Change PIN or password", "Unlocks the phone and approves changes",
                                               icon="dialog-password-symbolic", on_activate=lambda: change_secret(self.window)))
        self.lock_row = self.keep_row("lock-after", km.Row("Lock the screen after", "", icon="system-lock-screen-symbolic",
                                                           on_activate=lambda: self.window.show_page("battery", "lock-after")))
        sim = self.keep_row("sim", km.Row("SIM card's PIN", "Protects your number when somebody takes the card",
                                          icon="auth-sim-locked-symbolic",
                                          on_activate=lambda: self.window.show_page("mobile", "pin")))
        safe = encrypted()
        self.crypt = self.keep_row("encryption", km.Row(
            "Encryption", "On. Without your PIN nobody can read the storage" if safe else
            "Off. Somebody with this phone in hand and the right tools could read what is on it: do not keep on it what "
            "nobody may see", icon="channel-secure-symbolic" if safe else "dialog-warning-symbolic", lines=6))
        return host.body(km.Card(self.pin, self.lock_row), km.Section("Other ways to unlock"), self.finger.card, self.face.card,
                         self.result, host.note("Your PIN or password always works too."), km.Section("Lost or stolen"),
                         km.Card(sim, self.crypt))

    def keep_row(self, key, row):
        return self.anchor(key, row)

    def shown(self):
        from .battery import LOCK, words_for
        seconds = util.lock_after()
        self.lock_row.set_subtitle(words_for(LOCK, seconds) if seconds else "Never")
        super().shown()

    def fill(self, state, keep_open=True):
        super().fill(state, keep_open)
        if not state["finger"]["reader"]:
            self.finger.head.set_subtitle("KiteOS has no driver for this phone's reader yet")
        if not state["face"].get("installed"):
            self.face.clear()
            self.face.head.set_subtitle("Not offered: an ordinary camera can be fooled with a photo")


def change_secret(window):
    """The new PIN or password. `passwd` changes it, and the keyring with it; a short PIN,
    which that refuses, goes through AccountsService, which asks for the one now."""
    form = forms.Form(window, "Change PIN or password", "Six digits or more are a PIN. A password has at least eight "
                      "characters.", ok="Change")
    form.entry("old", "The one now", password=True)
    form.entry("new", "The new one", password=True)
    form.entry("again", "The new one again", password=True)

    def check(values):
        new = values["new"]
        if not values["old"] or not new:
            return "Type the one now and the new one."
        if new.isdigit() and len(new) < 6:
            return "A PIN has at least six digits."
        if not new.isdigit() and len(new) < 8:
            return "A password has at least eight characters."
        if new == values["old"]:
            return "The new one is the same as the old one."
        return "" if not values["again"] or new == values["again"] else "The two new ones are not the same."
    form.check = lambda v: check(v) or ("" if v["again"] else "Type the new one again.")
    values = form.ask()
    if not values:
        return
    old, new = values["old"], values["new"]

    def done(result):
        fine, why = result
        if fine:
            window.snack("Changed. Use the new one from now on")
        elif new.isdigit() and ("simple" in why or "short" in why):
            by_accounts(window, new)
        else:
            km.message(window, "Not changed", why)
    kiteui.run_async(lambda: password.change(old, new), done, lambda e: done((False, str(e))))


def by_accounts(window, new):
    import os
    hashed = desktop.module("accounts").hash_password(new)
    service = bus.Service("org.freedesktop.Accounts", "/org/freedesktop/Accounts", start=True)

    def told(_answer, error):
        if error is not None:
            km.message(window, "Not changed", "The PIN could not be changed: %s." % bus.reason(error))
        else:
            window.snack("Changed. Use the new one from now on")
    service.call("SetPassword", GLib.Variant("(ss)", (hashed, "")), told,
                 "/org/freedesktop/Accounts/User%d" % os.getuid(), "org.freedesktop.Accounts.User", ask=True)
