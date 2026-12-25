"""First start, after the PIN: the home is encrypted by then; here is its recovery key."""
import kitemobile as km
from kitesetup import helper
from phonesetup import steps

from . import client, keyview, words


class Recovery(steps.Step):
    title = "Your phone is encrypted"
    text = "After a restart your files open only with your PIN or this recovery key."
    primary, second = "I wrote it down", "Later"

    def __init__(self, setup):
        super().__init__(setup)
        self.key, self.busy = "", True

    def build(self, body):
        self.view = keyview.KeyView()
        self.card = km.Card(km.Row("Save it to a memory card", "Then keep the card away from the phone", icon="media-flash-symbolic",
                                   on_activate=self.save))
        secret = self.setup.secret or "000000"
        self.said = steps.label("%s\n\n%s" % (words.KEEP, words.short_worth(len(secret) if secret.isdigit() else 0)), "ms-small", lines=14)
        body.pack_start(steps.column(km.Panel(self.view), self.said, self.card), True, True, 0)

    def ready(self):
        return not self.busy

    def enter(self):
        if self.setup.demo:
            self._key(0, [keyview.SAMPLE])
        elif not self.setup.secret:             # the phone was off since the PIN: Settings shows the key
            self.setup.forward()
        else:
            helper.call(["encryption", "state"], done=self._state)

    def _state(self, _rc, lines):
        if not client.read_state(lines)["encrypted"]:
            self.none()
            return
        helper.call(["encryption", "recovery"], done=self._key, secret=self.setup.secret)

    def _key(self, rc, lines):
        self.busy = False
        if rc or not lines:
            self.said.set_text("The recovery key could not be shown now. You find it in Settings, Security, Encryption.")
            self.primary, self.second = "Next", None
        else:
            self.key = lines[-1].strip()
            self.view.set_key(self.key)
        self.refresh()

    def none(self):
        """It could not be done here: said, not hidden."""
        self.busy, self.key = False, ""
        self.title, self.text = "Not encrypted", "This phone’s storage could not be encrypted."
        self.primary, self.second = "Next", None
        self.view.get_parent().hide()
        self.card.hide()
        self.said.set_text(words.OFF + ".")
        self.refresh()

    def save(self):
        if self.busy or not self.key:
            return
        self.busy = True
        self.refresh()

        def done(rc, lines):
            self.busy = False
            self.said.set_text(helper.words(lines))
            if rc == 0:
                self.primary, self.second = "Next", None
            self.refresh()
        if self.setup.demo:
            done(0, ["Saved to PHOTOS. Take the card out and keep it somewhere safe."])
        else:
            helper.call(["encryption", "card"], done=done, secret=self.setup.secret)

    def on_primary(self):
        if self.key and not self.setup.demo:
            helper.call(["encryption", "saved"])
        self.setup.forward()

    def on_second(self):
        self.setup.forward()
