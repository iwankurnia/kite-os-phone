"""Saved passwords on the screen, beside a page: the row over the keyboard that fills in, the card that asks whether to
save, the PIN, the clipboard. The pages of Settings are in passpages.py, what is kept in vault.py.

Two rules decide how it looks. A page must not notice that something is saved for it: so the row stands in the address
bar's place, exactly as high, and the card lies over the page without taking the focus. And nothing goes into a page
without a tap on a button of ours."""
import time

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import metrics  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import address, engine, vault  # noqa: E402

add_class = kiteui.add_class
ACTION = "org.kiteos.browser.passwords"         # usr/share/polkit-1/actions
GRANTED = 120                                   # seconds a right PIN counts for the pages of Settings
ON_CLIPBOARD = 45                               # seconds a copied password stays there
TOO_SOON = 0.5                                  # a page can move the focus just before a finger lands
DAY = 86400
LONGEST_HOST = 60               # letters of a host that are shown
WHY = {vault.NONE: "This phone's keyring does not answer, and without it no password can be kept safely. Restarting the phone often helps.",
       vault.DAMAGED: "The file with the saved passwords is damaged, and so is the copy of it.",
       vault.UNREAD: "The file with the saved passwords cannot be read just now. Nothing of it is lost: try again in a moment.",
       vault.LOST: "The key of the saved passwords is not in this phone's keyring any more."}


def clock():
    """Seconds, those the phone has slept through too."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def shown_place(place):
    """A site for people. The end of a long one says whose it is, so that is what stays."""
    host, colon, port = place.partition(":") if not place.startswith("[") else (place, "", "")
    host = address.shown_host(host)
    return ("\u2026" + host[-LONGEST_HOST:] if len(host) > LONGEST_HOST + 1 else host) + colon + port


class Gate:
    """The PIN, asked for the way KiteOS asks for it everywhere: polkit's question, answered in the shell's card and
    checked by PAM, which counts wrong ones and makes one wait."""

    def __init__(self, app):
        self.app, self.until, self.asking = app, 0.0, False

    def granted(self):
        return clock() < self.until

    def end(self):
        self.until = 0.0

    def ask(self, window, done, fresh=False, otherwise=None):
        """DONE() once the PIN was right, OTHERWISE() if it is not given. FRESH: also when it was given a moment ago."""
        if self.granted() and not fresh:
            return done()
        if self.asking:
            return otherwise() if otherwise else None
        self.asking = True

        def answered(right, why=""):
            self.asking = False
            self.app.pin_asked()
            if right:
                self.until = clock() + GRANTED
                done()
                return
            if otherwise:
                otherwise()
            if why:
                window.snack(why)
        return self._question(answered)

    @staticmethod
    def _question(answered):
        """ANSWERED(right, why not). A question that cannot be asked is a no."""
        def got(bus, result):
            try:
                right = bus.call_finish(result).unpack()[0][0]
            except GLib.Error:
                return answered(False, "The PIN could not be asked for")
            return answered(bool(right))
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error:
            return answered(False, "The PIN could not be asked for")
        subject = ("system-bus-name", {"name": GLib.Variant("s", bus.get_unique_name())})
        return bus.call("org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority", "org.freedesktop.PolicyKit1.Authority",
                        "CheckAuthorization", GLib.Variant("((sa{sv})sa{ss}us)", (subject, ACTION, {}, 1, "")), GLib.VariantType("((bba{ss}))"),
                        Gio.DBusCallFlags.NONE, 2147483647, None, got)


class Clip:
    """A password on the clipboard: marked as one, so that no clipboard history keeps it, and gone after a while. KiteOS
    pauses this program when one goes to paste; it goes on for as long as it is asked, and the time counts all the same."""
    MARK = "x-kde-passwordManagerHint"          # what KDE, KeePassXC and wl-clipboard agree on

    def __init__(self):
        self.text, self.until, self.timer, self.holder = None, 0.0, 0, None

    def put(self, text):
        if self.holder is None:
            self.holder = Gtk.Invisible()
            names = ("UTF8_STRING", "text/plain;charset=utf-8", "text/plain", "TEXT", "STRING", self.MARK)     # (at once: Wayland hears of the last call only)
            Gtk.selection_add_targets(self.holder, Gdk.SELECTION_CLIPBOARD, [Gtk.TargetEntry.new(name, 0, 0) for name in names])
            self.holder.connect("selection-get", self._get)
            self.holder.connect("selection-clear-event", lambda *_: self._over())
        if not Gtk.selection_owner_set(self.holder, Gdk.SELECTION_CLIPBOARD, Gtk.get_current_event_time()):
            return False
        self.text, self.until = text, clock() + ON_CLIPBOARD
        self._stop()
        self.timer = GLib.timeout_add_seconds(ON_CLIPBOARD, self.clear)
        return True

    def _get(self, _widget, data, _info, _time):
        if self.text is None or clock() > self.until:
            return
        if data.get_target().name() == self.MARK:
            data.set(data.get_target(), 8, b"secret")
        else:
            data.set_text(self.text, -1)

    def _over(self):
        """Somebody else has copied something."""
        self.text = None
        self._stop()
        return False

    def clear(self):
        self.timer = 0
        if self.text is not None:
            self.text = None
            board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)      # (GTK gives a selection up only through its own)
            board.set_text("", -1)
            board.clear()
        return False

    def _stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0


class Keeper:
    """One for the program."""

    def __init__(self, app, folder, keys=None):
        from . import keys as ring
        self.app = app
        self.vault = vault.Vault(folder, keys or ring.Keyring())
        self.gate, self.clip = Gate(app), Clip()
        self.pages = []                         # pages of Settings that show a password: they go when one leaves

    # --- the choices ------------------------------------------------------------------------
    @property
    def offers(self):
        return self.app.store.get("offer passwords", True)

    @property
    def pin_first(self):
        return self.app.store.get("pin before filling", False)

    # --- opening ------------------------------------------------------------------------------
    def ready(self, window, act, anew=None):
        """ACT() with the passwords open and a key to keep them. Else says why not, or asks for what opens them."""
        def opened(state):
            if state == vault.OPEN:
                if self.vault.mended:
                    window.snack("The file with the passwords was damaged. The one before the last change is in use.")
                return act()
            if state == vault.LOCKED:
                return self.unlock(window, lambda: self.ready(window, act, anew))
            return window.snack(WHY.get(state, "The saved passwords cannot be opened."))
        self.vault.ready(opened)

    def unlock(self, window, then):
        """The keyring is shut: somebody has signed in without the PIN, or it was changed past the keyring."""
        def tried(word):
            if not word:
                return

            def done(right):
                self.vault.forget()
                then() if right else self._forgotten(window)
            self.vault.keys.unlock(word, done)
        tried(km.ask_text(window, "Open the saved passwords", "They are shut with the PIN or password this phone had when they were last open.",
                          ok="Open", password=True))

    def _forgotten(self, window):
        """The wrong one; or nobody knows the right one any more, and that must not be the end of saving passwords."""
        if not km.confirm(window, "That does not open them", "Without the PIN or password this phone had then, nobody can read them. If it is forgotten you "
                          "can start with none: the shut files stay on the phone under another name, and other apps that kept a sign-in "
                          "in the same place ask for it once more.", ok="Start with none", danger=True):
            return
        try:
            fine = self.vault.keys.set_aside()
            if fine:
                self.vault.start_anew()
        except OSError as why:
            fine = False
            print("kite-browser: the shut passwords: %s" % why.strerror, flush=True)
        km.message(window, "Restart the phone once" if fine else "That did not work",
                   "After you have signed in with your PIN, passwords can be saved again." if fine else "Nothing was changed that cannot be opened with the right PIN.")

    def left(self):
        """The browser is not in front any more."""
        self.gate.end()
        for page in list(self.pages):
            page.leave()
        for tab in self.app.engine.tabs:
            tab.signin.grown_old()
        for browse in self.app.browses():
            browse.end_filling()
        self.vault.forget()

    def kept(self, window, act, *words):
        """ACT(), and one of WORDS on what came of it. True when it worked."""
        try:
            act()
        except vault.Problem as why:
            km.message(window, "Not saved", "%s Nothing was changed." % why)
            return False
        if words:
            window.snack(*words)
        return True

    # --- what a sign-in means -------------------------------------------------------------------
    def signed_in(self, browse, attempt):
        """A sign-in that seems to have worked."""
        if not self.offers:
            return

        def opened(state):
            if state == vault.LOCKED or state == vault.OPEN and attempt.place not in self.vault.never():
                what, logins = self.vault.judge(attempt.place, attempt.name, attempt.secret, attempt.old) if state == vault.OPEN else ("new", [])
                if what != "same":
                    browse.show_offer(Offer(browse, attempt, logins))
        self.vault.open(opened)

    def made(self, browse, attempt):
        """The strong password is on its way to the site: it is kept now, or nobody would ever know it again."""
        def not_kept(why, logins=()):
            """The site has it, and nobody else knows it: the question stays over the page until it is saved."""
            browse.show_offer(Offer(browse, attempt, list(logins)))
            GLib.idle_add(lambda: km.message(        # (not here: WebKit waits for us to have heard what the page has said)
                browse.window_, "The new password is not saved yet", "%s The site may have it already, and it is written down nowhere else: "
                "save it with the button over the page before you go on." % why) and False)

        def keep():
            before = attempt.made and attempt.made["id"] and self.vault.get(attempt.made["id"])
            if before and before["secret"] == attempt.secret:
                # sent once more: the name was taken, so there is another one now. One password, one entry
                if attempt.name and attempt.name != before["name"] and self.vault.judge(attempt.place, attempt.name, attempt.secret)[0] == "new":
                    self.kept(browse.window_, lambda: self._other_name(before, attempt))
                return
            what, logins = self.vault.judge(attempt.place, attempt.name, attempt.secret, attempt.old)
            if what == "same":
                return
            old = logins[0] if what == "update" and len(logins) == 1 else None      # (it stays with the new one, should the site not take that)
            try:
                if old:
                    self.vault.change(old["id"], secret=attempt.secret, **self._name(old, attempt))
                else:
                    old, logins = None, [self.vault.add(attempt.place, attempt.name, attempt.secret)]
            except vault.Problem as why:
                return not_kept(why, logins if what == "update" else ())
            if attempt.made:
                attempt.made["id"] = logins[0]["id"]
            browse.window_.snack(("The new password for %s is saved, the one before it is kept" if old else "The new password for %s is saved")
                                 % shown_place(attempt.place))

        def opened(state):
            if state == vault.OPEN:
                return self.ready(browse.window_, keep)
            return not_kept(WHY.get(state, "The saved passwords are shut."))
        self.vault.ready(opened)

    def _other_name(self, login, attempt):
        if not login.get("was"):
            return self.vault.change(login["id"], name=attempt.name)
        # it was taken for a new password of an account that is there already: that one gets its own back
        self.vault.go_back(login["id"])
        attempt.made["id"] = self.vault.add(attempt.place, attempt.name, attempt.secret)["id"]
        return None

    @staticmethod
    def _name(login, attempt):
        return {"name": attempt.name} if attempt.name and not login["name"] else {}

    # --- filling in -------------------------------------------------------------------------------
    def field(self, browse, tab, ask):
        """A field has the finger: is there something for it?"""
        if ask.wants == "new" and (tab.private or not self.offers):
            return ask.answer()

        def opened(state):
            if not ask.open or browse.tab is not tab:
                return
            if state == vault.LOCKED and ask.wants == "login" and self.vault.exists():
                return browse.show_filling(ask, "Saved passwords are shut", "Tap to open them", lambda: self._unlock(browse, ask))
            if state != vault.OPEN:
                return ask.answer()
            if ask.wants == "new":
                strong = vault.strong(ask.longest) if ask.place not in self.vault.never() else None
                if strong is None:
                    return ask.answer()
                return browse.show_filling(ask, "Use a strong password", "Made and kept by KiteOS", lambda: tab.signin.strong(ask, strong))
            found = [(e, exact) for e, exact in self.vault.for_place(ask.place, engine.site_of) if e["name"] or not ask.only_name]
            named = tab.signin.named[1].casefold() if tab.signin.named else None
            found.sort(key=lambda f: (not f[1], f[0]["name"].casefold() != named))
            if not found:
                return ask.answer()
            if len(found) == 1 and found[0][1] and not ask.sends:
                login = found[0][0]
                return browse.show_filling(ask, login["name"] or "Saved password", "Fill in for %s" % shown_place(login["host"]),
                                           lambda: self.fill(browse, tab, ask, login))
            words = "%d saved sign-ins" % len(found) if len(found) > 1 else found[0][0]["name"] or "Saved password"
            second = "Choose one" if len(found) > 1 else "This form goes to %s" % shown_place(ask.sends) if ask.sends else \
                "Saved for %s" % shown_place(found[0][0]["host"])
            return browse.show_filling(ask, words, second,
                                       lambda: self.choose(browse, tab, ask, found))
        return self.vault.open(opened)

    def _unlock(self, browse, ask):
        ask.answer()
        self.unlock(browse.window_, lambda: browse.window_.snack("Open. Tap the field once more"))

    def choose(self, browse, tab, ask, found):
        """Several, or one of another host of the same site: whose, and from where, in full."""
        chosen = []

        def closed(_why):
            if not chosen:
                ask.answer()
        sheet = km.Sheet(browse.window_, "Fill in for %s" % shown_place(ask.place), on_closed=closed,
                         text="This form does not stay on the site. It sends what is filled in to %s." % shown_place(ask.sends) if ask.sends else None)
        for exact, words in ((True, None), (False, "Saved for another part of the site")):
            card = km.Card()
            for login, here in found:
                if here != exact:
                    continue

                def pick(entry=login):
                    chosen.append(entry)
                    sheet.close()
                    GLib.idle_add(lambda: self.fill(browse, tab, ask, entry) and False)
                card.add_row(km.Row(address.safe_text(login["name"]) or "No name", None if exact else shown_place(login["host"]), icon="avatar-default-symbolic",
                                    on_activate=pick, chevron=False))
            if card.get_children():
                if words:
                    sheet.add(km.Section(words))
                sheet.add(card)
        ask.held = True                         # (the page loses the focus to the sheet: the question stays open)
        sheet.open()

    def fill(self, browse, tab, ask, login):
        if not ask.open:
            return browse.window_.snack("The page has changed. Tap the field once more")

        def go():
            if not ask.open:
                return browse.window_.snack("The page has changed. Tap the field once more")
            tab.signin.filled = time.monotonic()
            tab.signin.give(ask, {"name": login["name"]} if ask.only_name else {"name": login["name"], "secret": login["secret"]})
            if ask.only_name:
                tab.signin.fill_named(ask.place, login["name"])
            if not tab.private and time.time() - login.get("used", 0) > DAY and self.vault.get(login["id"]):
                try:                            # (which of several was used last; once a day is enough for the flash)
                    self.vault.change(login["id"], used=int(time.time()))
                except vault.Problem:
                    pass
            return None
        if self.pin_first:
            ask.held = True
            self.gate.ask(browse.window_, go, otherwise=ask.answer)
        else:
            go()
        return None

    # --- the clipboard ---------------------------------------------------------------------------------
    def copy(self, window, secret):
        window.snack("Copied. It leaves the clipboard after %d seconds" % ON_CLIPBOARD if self.clip.put(secret) else "It could not be copied")


class Filling(Gtk.Box):
    """In the address bar's place while a field can be filled in, and as high as that: a page would notice another height.
    Built like it: a symbol at each side, the button with the name between them."""

    def __init__(self, browse, ask, title, second, act):
        super().__init__()
        add_class(self, "kb-bar")
        self.browse, self.ask, self.act, self.since = browse, ask, act, time.monotonic()
        self.pack_start(self._end(km.IconButton("dialog-password-symbolic", "All saved passwords", self._all, side="start")), False, False, 0)
        self.button = add_class(Gtk.Button(), "kb-where", "kb-fill")
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        first = add_class(Gtk.Label(label=address.safe_text(title), xalign=0.5, ellipsize=Pango.EllipsizeMode.END), "km-t-tab")
        lines.pack_start(first, False, False, 0)
        if metrics.text_scale() <= metrics.CUT_SCALE:       # two lines of large words are higher than the bar
            lines.pack_start(add_class(Gtk.Label(label=second, xalign=0.5, ellipsize=Pango.EllipsizeMode.START), "km-t-hint"), False, False, 0)
        self.button.add(lines)
        km.set_name(self.button, "%s. %s" % (title, second))
        self.button.connect("clicked", lambda *_: self._tapped())
        pill = add_class(Gtk.Box(), "kb-pill")
        pill.pack_start(self.button, True, True, 0)
        self.pack_start(pill, True, True, 0)
        self.pack_start(self._end(km.IconButton("window-close-symbolic", "Not now", browse.end_filling, side="end")), False, False, 0)
        self.button.set_focus_on_click(False)
        self.get_accessible().set_role(metrics_role("ALERT"))
        km.set_name(self, "%s. %s" % (title, second))

    @staticmethod
    def _end(button):
        button.set_focus_on_click(False)                    # the page keeps the focus, and the keyboard stays
        return button

    def _tapped(self):
        if time.monotonic() - self.since < TOO_SOON:
            return
        self.act()
        self.browse.end_filling(keep=True)

    def _all(self):
        self.browse.end_filling()
        self.browse.app.show_passwords()


def metrics_role(name):
    from kitemobile.widgets import _role
    return _role(name)


class Offer(Gtk.EventBox):
    """"Save the password for example.org?", over the foot of the page. It takes no focus and moves nothing: the page
    does not hear of it."""

    def __init__(self, browse, attempt, logins):
        super().__init__(valign=Gtk.Align.END)
        self.browse, self.attempt, self.logins, self.since = browse, attempt, logins, time.monotonic()
        for side, room in (("start", metrics.MARGIN), ("end", metrics.MARGIN), ("bottom", metrics.GAP)):      # as the kit's snackbar
            getattr(self, "set_margin_" + side)(room)
        where = shown_place(attempt.place)
        title = "Update the password for %s?" % where if logins else "Save the password for %s?" % where
        who = attempt.name or (logins[0]["name"] if len(logins) == 1 else "")
        box = add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "kb-offer")
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.HAIR)
        add_class(head, "kb-offer-words")
        head.pack_start(km.Label(title, lines=4, use="head"), False, False, 0)
        if who:
            head.pack_start(km.Label(address.safe_text(who), lines=2, use="second"), False, False, 0)
        box.pack_start(head, False, False, 0)
        large = metrics.text_scale() > metrics.CUT_SCALE
        row = add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL if large else Gtk.Orientation.HORIZONTAL), "kb-offer-row")
        never = km.TextButton("Never here", self._never) if not logins else None      # (it is saved here already)
        later = km.TextButton("Not now", self._later)
        save = km.TextButton("Update" if logins else "Save", self._save, kind="main")
        for button in filter(None, (save, later, never)):     # large words: one under the other; else "Never here" at the other side
            button.set_focus_on_click(False)
            button.set_halign(Gtk.Align.START if large else Gtk.Align.FILL)
            (row.pack_start if large or button is never else row.pack_end)(button, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.add(box)
        self.get_accessible().set_role(metrics_role("ALERT"))
        km.set_name(self, title)
        self.connect("button-press-event", lambda *_: True)         # what lies under it is not touched
        self.connect("touch-event", lambda *_: True)
        self.show_all()

    def give_way(self, typing):
        """While the keyboard is open there is little of the page to be seen, and what is typed into (a code that was sent
        by mail, say) may lie right under this: it waits."""
        if typing == self.get_visible():
            self.set_visible(not typing)
            self.since = time.monotonic()

    def _later(self):
        if self._early():
            return
        for tab in self.browse.app.engine.tabs:
            tab.signin.not_now(self.attempt)
        self.browse.end_offer()

    def _early(self):
        return time.monotonic() - self.since < TOO_SOON

    def _save(self):
        if self._early():
            return
        keeper, window, attempt = self.browse.app.keeper, self.browse.window_, self.attempt

        def keep(login=None):
            if login is None:
                act = lambda: keeper.vault.add(attempt.place, attempt.name, attempt.secret)  # noqa: E731
            else:
                act = lambda: keeper.vault.change(login["id"], secret=attempt.secret, **keeper._name(login, attempt))  # noqa: E731
            if keeper.kept(window, act, "Password updated" if login else "Password saved"):
                self.browse.end_offer()

        def opened():
            # (it may have been shut when the card came: what is there is looked at now)
            what, logins = keeper.vault.judge(attempt.place, attempt.name, attempt.secret, attempt.old)
            if what == "same":
                return self.browse.end_offer()
            if len(logins) > 1:
                choice = [(e["id"], address.safe_text(e["name"]) or "No name") for e in logins] + [("", "A new one")]
                return km.choose(window, "Whose password is it?", choice, None, lambda ident: keep(keeper.vault.get(ident) if ident else None))
            return keep(logins[0] if logins else None)
        keeper.ready(window, opened)

    def _never(self):
        if self._early():
            return
        keeper, window, place = self.browse.app.keeper, self.browse.window_, self.attempt.place

        def opened():
            if keeper.kept(window, lambda: keeper.vault.set_never(place)):
                self.browse.end_offer()
                window.snack("%s is not asked about again" % shown_place(place),
                             undo=lambda: keeper.ready(window, lambda: keeper.kept(window, lambda: keeper.vault.set_never(place, False))))
        keeper.ready(window, opened)
