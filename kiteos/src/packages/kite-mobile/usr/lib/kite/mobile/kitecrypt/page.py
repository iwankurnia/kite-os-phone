"""Settings > Security > Encryption: what is true, what it is worth, the recovery key."""
import kitemobile as km
import kiteui

from . import card, client, keyview, words


def row(on_open):
    """The row on the Security page; fill it with set_state()."""
    return km.Row("Encryption", "Looking…", icon="channel-secure-symbolic", lines=6, on_activate=on_open)


def damaged(state):
    """Neither key file can be read any more, and the home is open: the last moment to say so"""
    return state["encrypted"] and not state["keyfiles"]


def set_state(found, state):
    """STATE as client.state() gives it"""
    text = words.ON if state["encrypted"] else words.OFF
    if damaged(state):
        text = words.DAMAGED
    elif state["encrypted"] and not state["saved"]:
        text += ". Your recovery key is not written down yet"
    found.set_subtitle(text)


def digits():
    from phonelock import tries
    import os
    return tries.pin_length(client.me(), home=os.path.expanduser("~"))


class Page(km.Page):
    def __init__(self, state, on_changed=lambda: None):
        super().__init__("Encryption")
        self.on_changed = on_changed
        if not state["encrypted"]:
            self.add(km.Card(km.Row("Not encrypted", words.OFF.partition(". ")[2], icon="dialog-warning-symbolic", lines=8)),
                     km.Label(words.AGAIN, lines=8, use="second"))
            return
        self.key_row = km.Row("Recovery key", "", icon="dialog-password-symbolic", lines=3, on_activate=self.ask)
        self.say_saved(state["saved"])
        if damaged(state):                      # nothing can show the recovery key any more, and the PIN opens nothing
            self.add(km.Card(km.Row("The key is damaged", words.DAMAGED.partition(". ")[2], icon="dialog-warning-symbolic", lines=8)))
        else:
            self.add(km.Card(km.Row("Your files are encrypted", "They open when you enter your PIN after a restart.", icon="channel-secure-symbolic", lines=4)),
                     km.Card(self.key_row))
        self.add(km.Section("How strong it is"), km.Card(km.Row("Your PIN or password", words.worth(digits()), lines=12)),
                 km.Section("While the phone is on"),
                 km.Card(km.Row("The lock screen protects it", "The key stays in memory from your first PIN until you switch the phone off. "
                                "Switch it off when you hand it over.", lines=8),
                         km.Row("Before your first PIN", words.BEFORE, lines=8)),
                 km.Section("Not encrypted"), km.Card(km.Row("What somebody could still read", words.CLEAR, lines=12)))

    def say_saved(self, saved):
        self.key_row.set_subtitle("Shows it again. It opens the phone when you forget your PIN" if saved else
                                  "Not written down yet. Without it a forgotten PIN means your files are gone")

    def ask(self):
        pin = km.ask_text(self.window, "Show the recovery key", "Enter your PIN or password.", ok="Show", password=True)
        if not pin:
            return
        window = self.window

        def done(found):
            answer, key = found
            if key:
                window.push(KeyPage(key, self.kept))
            else:
                km.message(window, "Not shown", words.answer(answer))
        window.snack("One moment…")
        kiteui.run_async(lambda: client.recovery(pin), done, lambda _e: done(("failed", "")))

    def kept(self):
        self.say_saved(True)
        self.on_changed()


class KeyPage(km.Page):
    def __init__(self, key, on_kept):
        self.key, self.on_kept = key, on_kept
        super().__init__("Recovery key", foot=km.BigButton("I wrote it down", self.kept))
        self.add(km.Panel(keyview.KeyView(key)), km.Label(words.KEEP, lines=8, use="second"),
                 km.Card(km.Row("Save it to a memory card", "Then keep the card away from the phone", icon="media-flash-symbolic",
                                on_activate=self.save)))

    def kept(self):
        kiteui.run_async(client.saved)
        self.on_kept()
        self.window.pop()

    def save(self):
        window = self.window

        def done(text):
            kiteui.run_async(client.saved)
            self.on_kept()
            window.snack(text)
        kiteui.run_async(lambda: card.save_mine(self.key), done, lambda e: km.message(window, "Not saved", str(e)))
