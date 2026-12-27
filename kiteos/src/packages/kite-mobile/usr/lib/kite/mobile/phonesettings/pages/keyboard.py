"""Settings > Keyboard on a phone: the keyboard on the screen first; what is only for a connected
one after it: its layouts (the one on the screen has letters of its own, kitemobile/keymodel.py)
and its repeat. Window keys and shortcuts are the laptop's.
Not here, because nothing on a phone would follow them: the sound of keys (the phone's
keyboard has none) and the clipboard's history (its card belongs to the laptop's shell)."""
import kitemobile as km

from kitemobile import typist

from .. import desktop, host

desk = desktop.module("pages.keyboard")


class Page(desk.Page):
    rows = tuple((r[0], "Layouts of a connected keyboard", r[2]) if r[0] == "layout" else r for r in desk.Page.rows
                 if r[0] not in ("window-keys", "own-shortcuts", "shortcuts", "osk-split", "osk-sound", "clipboard"))

    rows += (("words", "Suggest words", "suggestions correction autocorrect spelling prediction learn dictionary"),
             ("words-id", "Indonesian", "bahasa indonesia suggestions language"), ("words-en", "English", "suggestions language"),
             ("words-forget", "Forget learned words", "keyboard privacy"))

    def words(self):
        """What the keyboard offers and puts right (kitemobile/typist.py keeps it in a file of its own: the shell has no part in it)."""
        now, self.word_rows = typist.settings(), {}

        def row(key, title, text, change):
            made = self.word_rows[key] = self.anchor(key, km.SwitchRow(title, text, on_change=change))
            return made
        out = [km.Section("Words"), km.Card(
            row("words", "Suggest words", "Three over the keys. Not in passwords, and no word leaves this phone", self.on_words("suggest")),
            row("words-correct", "Correct slips", "With the space after the word. Backspace brings back what you typed", self.on_words("correct")),
            row("words-learn", "Learn my words", "Names and words it does not know, once you wrote them twice", self.on_words("learn"))), km.Card(
            row("words-id", "Indonesian", None, self.on_language("id")), row("words-en", "English", None, self.on_language("en")))]
        self.forget = self.anchor("words-forget", km.Row("Forget learned words", icon="edit-clear-all-symbolic", on_activate=self.on_forget))
        out += [km.Card(self.forget), host.note("Both languages at once are fine: it follows the one you are writing. For other languages there are no "
                                                "words yet. Switch both off then, or good words are taken for slips.")]
        self.quiet_words = True
        for key, name in (("words", "suggest"), ("words-correct", "correct"), ("words-learn", "learn")):
            self.word_rows[key].switch.set_active(now[name])
        for lang in ("id", "en"):
            self.word_rows["words-" + lang].switch.set_active(lang in now["languages"])
        self.quiet_words = False
        self.words_follow()
        return out

    def words_follow(self):
        on = self.word_rows["words"].switch.get_active()
        for key in ("words-correct", "words-learn", "words-id", "words-en"):
            self.word_rows[key].set_sensitive(on)

    def on_words(self, name):
        def change(on):
            if not self.quiet_words:
                self.save_words(**{name: on})
                self.words_follow()
        return change

    def on_language(self, lang):
        def change(on):
            if not self.quiet_words:
                self.save_words(languages=[x for x in typist.settings()["languages"] if x != lang] + [lang] * on)
        return change

    def save_words(self, **what):
        try:
            typist.save_settings(**what)
        except OSError as e:
            self.snack("Not saved: %s" % (e.strerror or e))

    def on_forget(self):
        if not km.confirm(self.window, "Forget learned words?", "Everything the keyboard learned from you is deleted: words, what follows them, "
                          "and the emoji you used last.", "Forget", danger=True):
            return
        try:
            typist.forget()
            self.snack("Learned words are forgotten")
        except OSError as e:
            self.snack("Not forgotten: %s" % (e.strerror or e))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it

        out = host.out
        screen = self.anchors["osk-auto"].get_parent()
        for key in ("osk-split", "osk-sound"):
            screen.remove(self.anchors[key])
        self.anchors["osk-auto"].title.set_text("Open it by itself")
        self.anchors["osk-auto"].set_subtitle("When you tap a text field. With a connected keyboard it stays closed")
        add = km.Row("Add a layout", icon="list-add-symbolic", on_activate=lambda: self.on_add_layout(None))
        self.anchors["switch-key"].set_subtitle("The keys that go from one layout to the next")
        repeat = self.anchors["repeat"].get_parent()
        test = out(self.test)
        test.set_placeholder_text("Try it here")
        km.set_name(test, "Try the keyboard here")
        host.show(self.layout_card, False)          # empty until the layouts are read: a line and nothing else
        return host.body(km.Section("On the screen"), out(screen), *self.words(), km.Section("Languages and layouts"), out(self.layout_card),
                         km.Card(add), host.note("The keyboard on the screen has the Latin letters in the order of the first one: QWERTY, "
                                                 "QWERTZ or AZERTY. Hold a letter for its accents."), test,
                         host.fold("Connected keyboard", "How keys repeat, and the key that changes the layout",
                                   out(repeat), out(self.switch_card)))

    def fill(self, info):
        super().fill(info)
        host.show(self.layout_card)
