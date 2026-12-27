"""Phone: who called, whom to call, voicemail, the keypad, and its settings.

    kite-calls [--tab recents|contacts|voicemail] [--keypad] [--number N] [tel:N] [--emergency] [--sim] [--settings]"""
import urllib.parse

from . import contactsui, emergencyui, pad, simui, tones, ui
from .ui import PICTURE, GLib, Gtk, km

MARKS = {"missed": "call-missed-symbolic", "blocked": "action-unavailable-symbolic", "declined": "call-missed-symbolic"}
PAGE = 80


class PhoneApp(ui.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Phone")
        self.missed_only = False
        self.set_tabs([("recents", "Recents"), ("contacts", "Contacts"), ("voicemail", "Voicemail")],
                      {"recents": lambda: RecentsPage(self), "contacts": lambda: contactsui.PeoplePage(self, "Contacts"),
                       "voicemail": lambda: VoicemailPage(self)}, ahead=True)
        self.set_fab("input-dialpad-symbolic", "Keypad", self.keypad)

    def arrive(self, arguments):
        self.open_part(["kite-calls", *arguments])

    def open_part(self, command):
        """What the command line asks for, in this window."""
        if command[0] != "kite-calls":
            return False
        arguments = command[1:]
        number = ui.option(arguments, "--number")
        for word in arguments:
            if word.lower().startswith("tel:"):
                number = urllib.parse.unquote(word[4:]).split(";")[0]
                if "*" in number or "#" in number:          # it could divert every call, and looks like a number
                    self.show_tab("recents")
                    self.snack("This link holds a code for the network, not a number. It was not taken.")
                    return True
        if number is not None:                          # a link never calls by itself
            self.keypad(ui.numbers.clean(number))
        elif "--emergency" in arguments:
            self.push(emergencyui.EmergencyPage(self))
        elif "--sim" in arguments:
            self.push(simui.SimPage(self))
        elif "--settings" in arguments:
            self.push(SettingsPage(self))
        elif "--keypad" in arguments:
            self.keypad()
        elif ui.option(arguments, "--tab"):
            self.show_tab(ui.option(arguments, "--tab"))
        return True

    def keypad(self, number=""):
        top = self.stack.top_page()
        if isinstance(top, pad.PadPage):
            top.set(number)
        else:
            self.push(pad.PadPage(self, number))

    def voicemail(self):
        number = self.phone.Settings.get("voicemail")
        if number:
            ui.call(self, number)
        else:
            VoicemailPage.ask_number(self)

    def add_number(self, number):
        contactsui.add_number(self, number)

    def search(self, words=""):
        page = ui.search_page(self, "Search", "Names and numbers", self.found)
        if words:
            page.field.set_text(words)

    def found(self, page, words):
        """People first, then calls with numbers nobody has a name for."""
        page.clear()
        page.set_state("ready")
        if not words:
            return
        people = self.phone.people().search(words, 30, with_number=True)
        digits = ui.numbers.typed(words)
        calls, seen = [], set()
        for row in self.phone.store().calls(500) if len(digits) >= 2 else ():
            if row["key"] not in seen and digits in ui.numbers.search_forms(row["number"], self.phone.region) and \
                    self.phone.who(row["number"])[1] is None:
                seen.add(row["key"])
                calls.append(row)
        if people:
            page.add(km.Section("Contacts"), km.Card(*[ui.PersonRow(
                ui.Face(p["name"], PICTURE, p["uid"], bool(p["photo"])), p["name"], "%s, %s" % (p["label"], self.phone.pretty(p["number"])),
                button=("call-start-symbolic", "Call %s" % p["name"], lambda n=p["number"]: ui.call(self, n)),
                on_activate=lambda u=p["uid"]: ui.open_person(self, u)) for p in people]))
        if calls:
            page.add(km.Section("Recent"), km.Card(*[call_row(self, r, 1) for r in calls[:20]]))
        if not people and not calls:
            number = ui.numbers.dialable(words)
            page.set_state("empty", "Nobody found", "" if number else "Try another part of the name.", icon="edit-find-symbolic",
                           button=("Call %s" % self.phone.pretty(number), lambda: ui.call(self, number)) if number else None)


def call_row(window, row, count, times=True):
    """One line of the log."""
    phone = window.phone
    name, person = phone.who(row["number"])
    missed = row["result"] == "missed"
    words = [person["label"]] if person else []
    words.append(ui.clock(row["start"]) if times else ui.brief(row["start"]))
    if row["answered"] and row["ended"]:
        words.append(ui.spell((row["ended"] - row["answered"]) / 1000))
    else:
        words.append({"missed": "Missed", "blocked": "Blocked", "declined": "Declined", "failed": "Not connected",
                      "noanswer": "No answer"}.get(row["result"], ""))
    if not person and ui.abroad(row["number"]):
        words.insert(0, ui.abroad(row["number"]))
    mark = MARKS.get(row["result"]) or ("call-incoming-symbolic" if row["incoming"] else "call-outgoing-symbolic")
    ids = row["ids"] if "ids" in row.keys() else [row["id"]]

    def menu():
        number = row["number"]
        actions = [("call-start-symbolic", "Call", lambda: ui.call(window, number)),
                   ("chat-message-new-symbolic", "Send a text", lambda: ui.write_to(window, number))] if number else []
        if number and not person:
            actions.append(("contact-new-symbolic", "Add to contacts", lambda: contactsui.add_number(window, number)))
        if number:
            blocked = phone.store().is_blocked(number)
            actions.append(("action-unavailable-symbolic", "Unblock" if blocked else "Block",
                            lambda: block(window, number, not blocked)))
        actions += [None, ("edit-delete-symbolic", "Delete from the list", lambda: delete(window, ids), "danger")]
        km.ActionSheet(window, name, actions).open()
    return ui.PersonRow(ui.Face(name, PICTURE, person["uid"] if person else "", bool(person and person["photo"]), known=bool(person)),
                        name + (" (%d)" % count if count > 1 else ""), " · ".join(w for w in words if w), mark=mark, danger=missed,
                        button=("call-start-symbolic", ("Call %s" if person else "Call back %s") % name, lambda: ui.call(window, row["number"]))
                        if row["number"] else None,
                        on_activate=(lambda: ui.open_person(window, person["uid"] if person else None, row["number"])) if row["number"] else None,
                        menu=menu, second_lines=2 if km.text_scale() > 1.3 else 1)


def delete(window, ids):
    phone = window.phone
    phone.store().delete_calls(ids)
    phone.log_changed()
    window.snack("Deleted", undo=lambda: (phone.store().put_back_calls(ids), phone.log_changed()))


def block(window, number, on):
    window.phone.do("Block", "(sb)", number, on)
    window.snack("%s is blocked: calls are refused, texts come quietly" % window.phone.pretty(number) if on else
                 "%s can reach you again" % window.phone.pretty(number),
                 undo=lambda: window.phone.do("Block", "(sb)", number, not on))


class RecentsPage(km.Page):
    def __init__(self, window):
        super().__init__("Phone", actions=[km.IconButton("edit-find-symbolic", "Search contacts and calls", lambda: window.search()),
                                           km.IconButton("view-more-symbolic", "More", self.more)])
        self.of, self.phone, self.limit, self.missed = window, window.phone, PAGE, False
        self.phone.follow(self.heard, self)
        self.scroller.get_vadjustment().connect("value-changed", self.near_end)
        self.build()
        self.on_shown = self.look
        window.connect("focus-in-event", lambda *_: self.look() and False)

    def look(self):
        """The log is in sight: nothing is new any more."""
        if self.phone.Unseen.get("missed") and self.get_mapped() and self.of.is_active():
            self.phone.do("SeeCalls")

    def heard(self, what):
        if what in ("log", "people", "Line"):
            if what == "people":
                ui.forget_photos()
            self.build()
            self.look()

    def build(self):
        self.clear()
        self.set_state("ready")
        if self.phone.store().temporary:
            self.set_state("failed", "The list cannot be read", "The phone's storage may be full. Free some space, then try again.",
                           button=("Try again", lambda: (self.phone.store().recover(), self.build())))
            return
        words = pad.line_card(self.of)
        if words is not None:
            self.add(words)
        starred = self.phone.people().rows(favourites=True)[:8]
        if starred and not self.missed:
            self.add(favourites(self.of, starred))
        rows = self.phone.store().calls(self.limit, missed=self.missed)
        self.more_there = len(rows) == self.limit
        if not rows:
            title = "No missed calls" if self.missed else "No calls yet"
            if starred or words is not None:
                self.add(km.Label(title, "kc-nothing", use="head", xalign=0.5))
            else:
                self.set_state("empty", title, "Calls you make and get are listed here.", icon="call-start-symbolic",
                               button=("Open the keypad", self.of.keypad))
            return
        day, card, last = None, None, None
        merged = []
        for row in rows:                                    # one line for a row of calls of one person on one day
            heading = ui.day(row["start"])
            if last is not None and last["key"] == row["key"] and last["heading"] == heading and \
                    (last["result"] == "missed") == (row["result"] == "missed"):
                last["ids"].append(row["id"])
                continue
            last = dict(row, heading=heading, ids=[row["id"]])
            merged.append(last)
        for row in merged:
            if row["heading"] != day:
                day = row["heading"]
                card = km.Card()
                self.add(km.Section(day), card)
            card.add_row(call_row(self.of, row, len(row["ids"])))
            card.show_all()

    def near_end(self, adj):
        if self.more_there and adj.get_value() > adj.get_upper() - 2 * adj.get_page_size():
            self.more_there = False
            self.limit += PAGE

            def longer():
                value = adj.get_value()
                self.build()
                GLib.idle_add(lambda: adj.set_value(value) and False)
                return False
            GLib.idle_add(longer)

    def more(self):
        def wipe():
            ids = [r["id"] for r in self.phone.store().calls(1 << 30)]
            delete(self.of, ids)

        def missed():
            self.missed = not self.missed
            self.build()
            self.to_top()
        km.ActionSheet(self.of, "Phone", [
            ("call-missed-symbolic", "All calls" if self.missed else "Missed calls only", missed),
            ("action-unavailable-symbolic", "Blocked numbers", lambda: self.of.push(BlockedPage(self.of))),
            ("emblem-important-symbolic", "Emergency call", lambda: self.of.push(emergencyui.EmergencyPage(self.of))),
            ("preferences-system-symbolic", "Settings for calls and texts", lambda: self.of.push(SettingsPage(self.of))), None,
            ("edit-delete-symbolic", "Delete the whole list", wipe, "danger" if self.phone.store().calls(1) else "off")]).open()


def favourites(window, people):
    """Four in a row, in equal columns. A tap calls (or asks which number)."""
    tiles = km.Tiles()
    for person in people:
        tile = km.Tile(ui.Face(person["name"], km.OFTEN, person["uid"], bool(person["photo"]), letters=1), person["name"],
                       lambda u=person["uid"]: contactsui.call_person(window, u))
        km.set_name(tile, "Call %s" % person["name"])
        km.on_long_press(tile, lambda u=person["uid"]: ui.open_person(window, u))
        tiles.put(tile)
    for _missing in range(len(people), 4):                  # fewer than four keep their place and size
        tiles.put(Gtk.Box())
    return tiles


class VoicemailPage(km.Page):
    """GSM leaves voicemail to the operator: it is a number to call. The phone cannot
    know whether there is something on it, and says so."""

    def __init__(self, window):
        super().__init__("Voicemail")
        self.of, self.phone = window, window.phone
        self.phone.follow(lambda what: what == "Settings" and self.build(), self)
        self.build()

    def build(self):
        self.clear()
        self.set_state("ready")
        number = self.phone.Settings.get("voicemail")
        if not number:
            self.set_state("empty", "No voicemail number yet", "Your operator keeps voicemail under a number of its own. Enter it once, "
                           "then a tap here calls it.", icon="call-start-symbolic", button=("Enter the number", lambda: self.ask_number(self.of)))
            return
        self.add(km.Card(ui.PersonRow(ui.Face("", PICTURE, known=False), "Voicemail", self.phone.pretty(number),
                                      button=("call-start-symbolic", "Call voicemail", lambda: ui.call(self.of, number)),
                                      on_activate=lambda: ui.call(self.of, number))),
                 km.Card(km.Row("Change the number", icon="document-edit-symbolic", on_activate=lambda: self.ask_number(self.of))),
                 km.Label("Your operator sends a text when somebody has left a message. Holding 1 on the keypad calls voicemail too.",
                          use="second", lines=4))

    @staticmethod
    def ask_number(window):
        number = km.ask_text(window, "Voicemail number", value=window.phone.Settings.get("voicemail") or "", ok="Save", purpose="phone")
        if number and not ui.numbers.dialable(number):
            window.snack("That is not a number to call")
        elif number is not None:
            window.phone.set("voicemail", ui.numbers.dialable(number))
            window.phone.tell("Settings")


class BlockedPage(km.Page):
    def __init__(self, window):
        super().__init__("Blocked numbers", actions=[km.IconButton("list-add-symbolic", "Block a number", self.ask)])
        self.of, self.phone = window, window.phone
        self.phone.follow(lambda what: what in ("log", "Settings") and self.build(), self)
        self.build()

    def build(self):
        self.clear()
        self.set_state("ready")
        rows = self.phone.store().blocked()
        self.add(km.Card(km.SwitchRow("Refuse hidden numbers", "Callers who do not show their number",
                                      active=bool(self.phone.Settings.get("block_hidden")),
                                      on_change=lambda on: self.phone.set("block_hidden", on))))
        if rows:
            card = km.Card()
            for row in rows:
                name, person = self.phone.who(row["number"])
                card.add_row(ui.PersonRow(None, name, self.phone.pretty(row["number"]) if person else "Since %s" % ui.brief(row["since"]),
                                          button=("list-remove-symbolic", "Unblock %s" % name,
                                                  lambda n=row["number"]: block(self.of, n, False))))
            self.add(card)
        self.add(km.Label("Blocked callers hear that the call is refused. Their texts are kept, but do not ring and are not announced.",
                          use="second", lines=4))

    def ask(self):
        number = km.ask_text(self.of, "Block a number", ok="Block", purpose="phone", placeholder="0812 …")
        if number and ui.numbers.dialable(number):
            block(self.of, ui.numbers.dialable(number), True)
        elif number:
            self.of.snack("That is not a number")


class SettingsPage(km.Page):
    """What rings and how, answers by text, the country, the SIM card."""

    def __init__(self, window):
        super().__init__("Calls and texts")
        self.of, self.phone = window, window.phone
        self.phone.follow(lambda what: what == "RingMode" and self.build(), self)
        self.build()
        self.on_left = lambda: self.phone.do("Try", "(s)", "")

    def build(self):
        self.clear()
        s, put = self.phone.Settings, self.phone.set
        ringing = s.get("ring_mode") == "ring"
        volume = km.SliderRow("Loudness", s.get("ring_volume", 60), 0, 100, 5, icon="audio-volume-high-symbolic")
        self.timer = 0

        def loud(slider):
            if self.timer:
                GLib.source_remove(self.timer)

            def later():
                self.timer = 0
                put("ring_volume", int(slider.get_value()))
                self.phone.do("Try", "(s)", self.phone.Settings.get("ringtone", "breeze"))
                return False
            self.timer = GLib.timeout_add(350, later)
        volume.slider.connect("value-changed", loud)
        volume.set_sensitive(ringing)
        tone = tones.title(s.get("ringtone"), tones.RINGTONES)
        self.add(
            km.Segmented([("ring", "Ring"), ("vibrate", "Vibrate"), ("silent", "Silent")], self.mode, s.get("ring_mode"), name="Incoming calls"),
            km.Card(km.Row("Ringtone", value=tone, icon="audio-x-generic-symbolic", on_activate=self.tone), volume,
                    km.SwitchRow("Start softly", "Gets louder over twelve seconds", s.get("rising", True), lambda on: put("rising", on)),
                    km.SwitchRow("Vibrate while ringing", active=s.get("vibrate", True), on_change=lambda on: put("vibrate", on)),
                    km.SwitchRow("Turn over to silence", "Lay the phone on its face", s.get("flip_silences", True),
                                 lambda on: put("flip_silences", on))),
            km.Section("Texts"),
            km.Card(km.SwitchRow("Sound for texts", active=s.get("text_sound", True), on_change=lambda on: put("text_sound", on)),
                    km.Row("Text sound", value=tones.title(s.get("text_tone"), tones.TEXTS), icon="audio-x-generic-symbolic", on_activate=self.text_tone),
                    km.Row("Answers for calls you decline", icon="chat-message-new-symbolic", on_activate=lambda: self.of.push(RepliesPage(self.of)))),
            km.Section("Line"),
            km.Card(km.Row("Blocked numbers", icon="action-unavailable-symbolic", on_activate=lambda: self.of.push(BlockedPage(self.of))),
                    km.Row("Country", "For numbers written without one", value=ui.numbers.NAMES.get(self.phone.region, ""), icon="globe-symbolic",
                           on_activate=self.country),
                    km.Row("Voicemail number", value=self.phone.pretty(s.get("voicemail") or "") or "None", icon="call-start-symbolic",
                           on_activate=lambda: (VoicemailPage.ask_number(self.of), self.build())),
                    km.Row("SIM card", value=self.phone.Line.get("operator") or "", icon="auth-sim-symbolic",
                           on_activate=lambda: self.of.push(simui.SimPage(self.of)))),
            km.Label("Calls use the 2G network. Where there is none, this phone has texts and data but no calls.", use="second", lines=4))

    def mode(self, mode):
        self.phone.set("ring_mode", mode)
        GLib.idle_add(lambda: self.build() and False)
        if mode == "ring":
            self.phone.do("Try", "(s)", self.phone.Settings.get("ringtone", "breeze"))
        elif mode == "vibrate":
            km.haptic("long-press")

    def tone(self):
        ui.pick_tone(self.of, lambda value: (self.phone.set("ringtone", value), self.build()), self.phone.Settings.get("ringtone"))

    def text_tone(self):
        from . import sound, tonesui
        tonesui.choose(self.of, "Text sound", "text", tones.TEXTS, sound.text_tone, self.phone.Settings.get("text_tone"),
                       lambda value: (self.phone.set("text_tone", value), self.build()), volume=0.8)

    def country(self):
        names = sorted(ui.numbers.NAMES.items(), key=lambda c: c[1])

        def chosen(region):
            self.phone.set("region", region)
            GLib.timeout_add(200, lambda: self.build() and False)
        km.choose(self.of, "Country", [("", "As the SIM card says")] + names, self.phone.Settings.get("region") or "", chosen)


class RepliesPage(km.Page):
    def __init__(self, window):
        self.add_button = km.IconButton("list-add-symbolic", "Add an answer", lambda: self.edit(None))
        super().__init__("Answers by text", actions=[self.add_button])
        self.of, self.phone = window, window.phone
        self.build()

    def build(self):
        self.clear()
        replies = self.phone.Settings.get("replies") or []
        self.add_button.set_sensitive(len(replies) < 8)
        card = km.Card(*[km.Row(words, menu=lambda i=i: self.menu(i), on_activate=lambda i=i: self.edit(i), lines=3, chevron=False)
                         for i, words in enumerate(replies)])
        if replies:
            self.add(card)
        self.add(km.Label("Offered when somebody calls and you cannot answer. At most eight.", use="second", lines=3))

    def put(self, replies):
        self.phone.set("replies", replies)
        self.build()

    def edit(self, index):
        replies = list(self.phone.Settings.get("replies") or [])
        words = km.ask_text(self.of, "Answer by text", value=replies[index] if index is not None else "", ok="Save")
        if words and words.strip():
            if index is None:
                replies.append(words.strip())
            else:
                replies[index] = words.strip()
            self.put(replies[:8])

    def menu(self, index):
        replies = list(self.phone.Settings.get("replies") or [])

        def gone():
            self.put(replies[:index] + replies[index + 1:])
            self.of.snack("Deleted", undo=lambda: self.put(replies))
        km.ActionSheet(self.of, replies[index], [("document-edit-symbolic", "Change", lambda: self.edit(index)),
                                                 ("edit-delete-symbolic", "Delete", gone, "danger")]).open()


def main(argv):
    if "--help" in argv:
        print(__doc__.split("\n\n")[1].strip())
        return 0
    return ui.App("org.kiteos.Calls", PhoneApp, "kite-calls").run(argv)
