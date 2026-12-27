"""Settings > Security: how the phone is unlocked and when it locks, the SIM card's
lock, and what protects the phone and what does not yet."""
import kitemobile as km
import kiteui
from kitecrypt import client, page as crypt

from .. import desktop, forms, host

desk = desktop.module("pages.signin")
signin = desktop.module("signin")
util = desktop.module("util")
password = desktop.module("password")


class Page(desk.Page):
    rows = (("pin", "Change PIN or password", "code unlock passcode"),
            ("lock-after", "Lock the screen after", "timeout"),
            ("fingerprint", "Fingerprint", "finger reader"),
            ("face", "Face", "camera"),
            ("sim", "SIM card's PIN", "sim lock"),
            ("encryption", "Encryption", "encrypted storage luks lost stolen"),
            ("emergency-info", "Emergency information", "medical id blood group allergies medicines accident help contact ice"))

    def build(self):
        self.laptop = super().build()
        for widget in (self.finger.card, self.face.card, self.result):
            host.out(widget)
        self.finger.head.title.set_text("Fingerprint")
        self.face.head.title.set_text("Face")
        self.pin = self.keep_row("pin", km.Row("Change PIN or password", "Unlocks the phone and approves changes",
                                               icon="dialog-password-symbolic", on_activate=lambda: change_secret(self.window)))
        self.lock_row = self.keep_row("lock-after", km.Row("Lock the screen after", "", icon="system-lock-screen-symbolic",
                                                           on_activate=lambda: self.window.show_page("battery", "lock-after")))
        sim = self.keep_row("sim", km.Row("SIM card's PIN", "Protects your number when somebody takes the card",
                                          icon="auth-sim-locked-symbolic",
                                          on_activate=lambda: self.window.show_page("mobile", "pin")))
        help_ = self.keep_row("emergency-info", km.Row("Emergency information", "What a helper sees without your PIN: blood group, allergies, "
                                                       "whom to call", icon="user-identity-symbolic", on_activate=open_help_info))
        self.crypt_state = None
        self.crypt = self.keep_row("encryption", crypt.row(self.open_crypt))
        return host.body(km.Card(self.pin, self.lock_row), km.Section("Other ways to unlock"), self.finger.card, self.face.card,
                         self.result, host.note("Your PIN or password always works too."), km.Section("Lost or stolen"),
                         km.Card(sim, self.crypt), km.Section("If something happens to you"), km.Card(help_))

    def open_crypt(self):
        if self.crypt_state is not None:
            self.window.push(crypt.Page(self.crypt_state, self.look_crypt))

    def look_crypt(self):
        def found(state):
            self.crypt_state = state
            crypt.set_state(self.crypt, state)
        kiteui.run_async(client.state, found, lambda _e: found(client.read_state([])))

    def keep_row(self, key, row):
        return self.anchor(key, row)

    def shown(self):
        from .battery import LOCK, words_for
        seconds = util.lock_after()
        self.lock_row.set_subtitle(words_for(LOCK, seconds) if seconds else "Never")
        self.look_crypt()
        super().shown()

    def fill(self, state, keep_open=True):
        super().fill(state, keep_open)
        if not state["finger"]["reader"]:
            self.finger.head.set_subtitle("KiteOS has no driver for this phone's reader yet")
        if not state["face"].get("installed"):
            self.face.clear()
            self.face.set_open(False)
            self.face.head.set_subtitle("Not offered: an ordinary camera can be fooled with a photo")


def open_help_info():
    """It is written in Contacts, where the people are."""
    from kitecalls import ui
    ui.start(["kite-contacts", "--emergency-info"])


def change_secret(window):
    """The new PIN or password. `passwd` changes it, and the keyring's with it (kite-mobile lets it take
    six digits on a phone)."""
    form = forms.Form(window, "New PIN or password", "Six digits or more are a PIN. A password has at least eight "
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
        if not values["again"]:
            return "Type the new one again."
        return "" if new == values["again"] else "The two new ones are not the same."
    form.check = check
    values = form.ask()
    if not values:
        return

    def done(result):
        fine, why = result
        if fine:
            window.snack("Changed. Use the new one from now on")
        else:
            km.message(window, "Not changed", why)
    kiteui.run_async(lambda: password.change(values["old"], values["new"]), done, lambda e: done((False, str(e))))
