"""Emergency information on the screen: what a helper sees (HelpView, on the lock screen, at the sign-in and in Phone),
and the page where the owner writes it (WritePage, in Contacts). The data: helpinfo.py."""
from . import client, helpinfo, numbers, ui
from .ui import GLib, Gtk, PICTURE, km

SPELT = {"+": " (positive)", "−": " (negative)"}         # a minus is easily overlooked
WHERE = "On the lock screen: Emergency call, then Emergency information."


def way_in(info, go):
    """The row that leads there, and what waits behind it."""
    there = [words for key, words in (("blood", "blood group"), ("allergies", "allergies"), ("medicines", "medicines"), ("other", "illnesses"))
             if info[key]] + ["whom to call"] * bool(info["people"])
    words = ", ".join(there) or "who this is"
    return km.Row("Emergency information", words[0].upper() + words[1:], icon="user-identity-symbolic", on_activate=go)


class HelpView(Gtk.Box):
    """INFO for somebody who has never seen this phone. CALL(person): how a call is made; without it by the owner's
    calls service, which shows the call by itself. Only the numbers written down are called from here."""

    def __init__(self, info, call=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.call, self.rows = call or self.by_service, []
        column = km.Column(margin=0)
        self.pack_start(column, True, True, 0)
        if info["name"] or info["born"]:
            born = "Born " + info["born"] if info["born"] else None
            column.put(km.Card(km.Row(info["name"] or born, born if info["name"] else None, icon=ui.Face(info["name"] or "?", PICTURE), lines=3)))
        facts = [(info[key] + SPELT.get(info[key][-1:], "") if key == "blood" else info[key], words) for key, words, _most in helpinfo.FIELDS if key not in ("name", "born") and info[key]]
        if facts:
            column.put(km.Card(*(km.Row(value, words, lines=12) for value, words in facts)))
        if info["people"]:
            column.put(km.Section("Whom to call"))
            card = km.Card()
            for person in info["people"]:
                row = ui.PersonRow(ui.Face(person["name"], PICTURE), person["name"], shown_number(person), on_activate=lambda p=person: self.call(p),
                                   button=("call-start-symbolic", "Call " + person["name"], lambda p=person: self.call(p)))
                self.rows.append(card.add_row(row))
            column.put(card)
        self.trouble = km.Label("", "kc-danger", use="second", lines=4)
        self.trouble.set_no_show_all(True)
        column.put(self.trouble)

    def set_calling(self, busy):
        for row in self.rows:
            row.set_sensitive(not busy)

    def by_service(self, person):
        def done(_answer, trouble):
            self.trouble.set_text(trouble[1] if trouble else "")
            self.trouble.set_visible(bool(trouble))
        client.get().do("Dial", "(sa{sv})", person["number"], {}, done=done)


def shown_number(person):
    number = numbers.apart(numbers.pretty(person["number"]))
    return number if person["name"] != person["number"] else None


class HelpPage(km.Page):
    """The same as a page of an app."""

    def __init__(self, _window, info):
        super().__init__("Emergency information")
        self.add(HelpView(info))


class WritePage(km.Page):
    """Each line is asked for by itself and kept at once."""

    def __init__(self, window):
        super().__init__("Emergency information")
        self.of, self.info = window, helpinfo.load()
        self.build()

    def build(self):
        self.clear()
        info = self.info
        self.show_row = km.SwitchRow("Show it when locked", "Also after a restart, before the first PIN", info["show"], self.on_show)
        about = km.Card()
        for key, words, _most in helpinfo.FIELDS:
            about.add_row(km.Row(words, info[key] or "Not said", lines=2, on_activate=lambda k=key, w=words: self.ask(k, w)))
        people = km.Card()
        for person in info["people"]:
            people.add_row(ui.PersonRow(ui.Face(person["name"], PICTURE), person["name"], shown_number(person),
                                        on_activate=lambda p=person: self.person_menu(p)))
        if len(info["people"]) < helpinfo.PEOPLE:
            people.add_row(km.Row("Add a person", icon="contact-new-symbolic", on_activate=self.add_person))
        look = km.BigButton("See what a helper sees", lambda: self.of.push(HelpPage(self.of, self.info)), kind="plain")
        look.set_sensitive(helpinfo.anything(info))
        self.add(km.Label("Whoever holds this phone can read this page without your PIN. That is what it is for: a helper cannot ask you. For it a copy lies "
                          "outside your encrypted files. Write only what a helper should know.", use="body", lines=8),
                 km.Card(self.show_row), km.Section("About you"), about, km.Section("Whom to call"), people,
                 km.Label("From the locked phone these numbers can be called, and no others. They are not told that they stand here: tell them.",
                          use="second", lines=4),
                 look, km.Label(WHERE, use="second", lines=3))

    def keep(self):
        try:
            if not helpinfo.save(self.info):
                self.of.snack("Kept. It shows on the lock screen now, and after a restart from the next one on")
        except OSError:
            ui.tell(self.of, "Not saved", "The phone's storage may be full. Free some space, then try again.")
        self.info = helpinfo.load()
        self.build()

    def on_show(self, on):
        if on != self.info["show"]:
            self.info["show"] = on
            self.keep()

    def ask(self, key, words):
        if key == "blood":
            items = [("", "Not said")] + [(b, b) for b in helpinfo.BLOOD]
            km.choose(self.of, words, items, self.info[key], lambda value: self.put(key, value))
            return
        hint = {"born": "Any way you like to write it", "allergies": "For example penicillin, peanuts, latex", "medicines": "Name, how much, how often",
                "other": "For example diabetes, epilepsy, a pacemaker, pregnancy"}.get(key)
        value = km.ask_text(self.of, words, hint, self.info[key], ok="Save", multiline=key in ("allergies", "medicines", "other"),
                            purpose="name" if key == "name" else None)
        if value is not None:
            self.put(key, value)

    def put(self, key, value):
        self.info[key] = value
        self.keep()

    # -- people
    def add_person(self):
        from . import contactsui

        def chosen(row):
            person = self.of.phone.people().get(row["uid"])
            good = [(helpinfo.callable_number(n), label) for label, n in person.phones if helpinfo.callable_number(n)]
            self.of.pop()
            if not good:
                ui.tell(self.of, "No number to call", "%s has no telephone number in your contacts." % person.shown())
            elif len(good) == 1:
                self.put_person(person.shown(), good[0][0])
            else:
                GLib.timeout_add(300, lambda: km.choose(self.of, person.shown(), [(n, self.of.phone.pretty(n), label) for n, label in good], None,
                                                        lambda n: self.put_person(person.shown(), n)) and False)
        self.of.push(contactsui.PeoplePage(self.of, "Whom to call", choose=chosen))

    def put_person(self, name, number):
        # with its country: in another country's network the number of the home would be somebody else's
        number = numbers.canonical(number, self.of.phone.region)
        self.info["people"] = [p for p in self.info["people"] if p["number"] != number] + [{"name": name, "number": number}]
        self.keep()

    def person_menu(self, person):
        people = self.info["people"]
        at = people.index(person)

        def first():
            self.info["people"] = [person] + [p for p in people if p is not person]
            self.keep()

        def away():
            self.info["people"] = [p for p in people if p is not person]
            self.keep()
            self.of.snack("%s is taken off this page" % person["name"], undo=lambda: self.back_in(at, person))
        km.ActionSheet(self.of, person["name"], ([("go-top-symbolic", "Call first", first)] if at else []) +
                       [("list-remove-symbolic", "Take off this page", away)]).open()

    def back_in(self, at, person):
        self.info["people"].insert(at, person)
        self.keep()
