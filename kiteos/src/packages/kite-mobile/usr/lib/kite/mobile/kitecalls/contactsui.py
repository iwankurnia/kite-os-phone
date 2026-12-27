"""Contacts: everybody, groups, and looking after them (import, export, duplicates).

    kite-contacts [--uid UID] [--add NUMBER] [--emergency-info | --old-phone [FILE.xml]] [FILE.vcf]

The pages are used by Phone and Messages as well."""
import os
import re
import sqlite3
import urllib.parse

from . import contacts, simcard, tones, ui, vcard
from .ui import FAR, GAP, Gio, GLib, Gtk, MARGIN, PICTURE, SMALL, add_class, claim, km

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class ContactsApp(ui.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Contacts")
        self.set_tabs([("people", "Contacts"), ("groups", "Groups"), ("manage", "Manage")],
                      {"people": lambda: PeoplePage(self, "Contacts"), "groups": lambda: GroupsPage(self), "manage": lambda: ManagePage(self)})
        self.set_fab("list-add-symbolic", "Add a contact", lambda: self.push(EditPage(self)))

    def arrive(self, arguments):
        uid, number = ui.option(arguments, "--uid"), ui.option(arguments, "--add")
        if uid:
            open_person(self, uid)
        elif number:
            add_number(self, number)
        elif "--emergency-info" in arguments:
            show_help_info(self)
        elif "--old-phone" in arguments:
            show_old_phone(self, next((a for a in arguments if a.lower().endswith(".xml")), None))
        elif ui.option(arguments, "--tab"):
            self.show_tab(ui.option(arguments, "--tab"))
        for word in arguments:
            if word.startswith("kite-contact:"):
                open_person(self, word[13:])
            path = urllib.parse.unquote(word[7:]) if word.startswith("file://") else word
            if path.lower().endswith((".vcf", ".vcard")):
                GLib.idle_add(lambda p=path: ask_first(self, p) and False)


def person_row(window, person, choose=None, plain=False):
    """PLAIN: the letters of the index lie over the row's end."""
    return ui.PersonRow(ui.Face(person["name"], PICTURE, person["uid"], bool(person["photo"])), person["name"],
                        end=person["second"] or None if not plain else None,
                        on_activate=lambda: choose(person) if choose else open_person(window, person["uid"]))


class PeoplePage(km.Page):
    """Favourites, then everybody by letter, with the letters along the edge: tap one or
    slide along them. CHOOSE(person row): picking somebody instead of opening."""

    def __init__(self, window, title, choose=None, actions=()):
        self.of, self.phone, self.choose = window, window.phone, choose
        self.field = km.SearchField("Search contacts")
        super().__init__(title, top=self.field, actions=list(actions))
        self.field.connect("search-changed", lambda _e: self.build())
        self.lazy = None
        self.index = Letters(self.jump)
        self.add_overlay(self.index)
        self.index.set_halign(Gtk.Align.END)
        self.index.set_margin_end(MARGIN)
        self.phone.follow(self.heard, self)
        self.build()

    def heard(self, what):
        if what == "people":
            ui.forget_photos()
            self.build()

    def set_insets(self, *insets):
        super().set_insets(*insets)
        self.fit_index()

    def _head_sized(self, head, allocation):
        super()._head_sized(head, allocation)
        self.fit_index()

    def fit_index(self):
        if getattr(self, "index", None) is not None:
            self.index.set_margin_top(self.head_height)
            # clear of the round button in the corner
            self.index.set_margin_bottom(self._insets[1] + self._under + (km.EDGE + MARGIN if self._under else 0))

    def build(self):
        words = self.field.get_text().strip()
        people = self.phone.people()
        self.clear()
        self.lazy = None
        self.set_state("ready")
        count = people.count()
        self.field.set_placeholder_text("Search %d contact%s" % (count, "" if count == 1 else "s"))
        self.index.set_visible(False)
        if words:
            found = people.search(words, 100)
            if not found:
                number = ui.numbers.dialable(words) if len(ui.numbers.dialable(words)) > 4 else ""
                self.set_state("empty", "Nobody found", "Try another part of the name.", icon="edit-find-symbolic",
                               button=("Add %s" % self.phone.pretty(number), lambda: add_number(self.of, number)) if number else None)
                return
            self.add(km.Card(*[person_row(self.of, p, self.choose) for p in found]))
            return
        rows = people.rows()
        if not rows:
            self.set_state("empty", "No contacts yet", "Add somebody, or bring a .vcf file from your old phone.", icon="contact-new-symbolic",
                           button=("Bring contacts over", lambda: choose_file(self.of)))
            return
        parts, letters = [], []
        favourites = [r for r in rows if r["favourite"]]
        if favourites and self.choose is None:
            parts.append(("Favourites", favourites))
            letters.append("Favourites")
        for row in rows:
            letter = contacts.letter(row["name"])
            if not parts or parts[-1][0] != letter:
                parts.append((letter, []))
                letters.append(letter)
            parts[-1][1].append(row)
        self.lazy = ui.Lazy(self, lambda p: person_row(self.of, p, self.choose, plain=len(rows) > 12))
        self.add(self.lazy)
        self.lazy.fill(parts)
        self.index.show_letters(letters if len(rows) > 12 else [])

    def jump(self, letter):
        if self.lazy is not None:
            self.lazy.jump(letter)


class Letters(Gtk.DrawingArea):
    """The alphabet along the right edge, 16 in from the strip of the Back gesture. One
    control: a finger slides along it, the arrow keys step through it."""

    def __init__(self, jump):
        super().__init__()
        self.jump, self.letters, self.at = jump, [], None
        self.set_no_show_all(True)
        self.set_size_request(FAR, -1)
        self.set_can_focus(True)
        add_class(self, "kc-letters-index")
        km.set_name(self, "Jump to a letter")
        from kitemobile.widgets import _role
        self.get_accessible().set_role(_role("SLIDER"))
        self.add_events(ui.Gdk.EventMask.BUTTON_PRESS_MASK | ui.Gdk.EventMask.TOUCH_MASK | ui.Gdk.EventMask.BUTTON_MOTION_MASK)
        drag = self.drag = Gtk.GestureDrag.new(self)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect("drag-begin", lambda g, _x, y: self.touch(y, g))
        drag.connect("drag-update", lambda g, _dx, dy: self.touch(g.get_start_point()[2] + dy))
        drag.connect("drag-end", lambda *_: self.touch(None))
        self.kite_takes_drag = Gtk.Orientation.VERTICAL
        self.connect("draw", self.draw_letters)
        self.connect("key-press-event", self.key)

    def show_letters(self, letters):
        self.letters = letters
        self.set_visible(bool(letters))
        self.queue_draw()

    def step(self):
        return min(20.0, (self.get_allocated_height() - 2 * SMALL) / max(1, len(self.letters)))

    def top(self):
        return (self.get_allocated_height() - self.step() * len(self.letters)) / 2

    def touch(self, y, gesture=None):
        if gesture is not None:
            claim(gesture)
        at = None if y is None else max(0, min(len(self.letters) - 1, int((y - self.top()) / self.step())))
        if at != self.at:
            self.at = at
            if at is not None:
                km.haptic("tick")
                self.jump(self.letters[at])
            self.queue_draw()

    def key(self, _w, event):
        step = {ui.Gdk.KEY_Down: 1, ui.Gdk.KEY_Up: -1}.get(event.keyval)
        if step is None or not self.letters:
            return False
        self.at = max(0, min(len(self.letters) - 1, (self.at if self.at is not None else -1) + step))
        self.jump(self.letters[self.at])
        self.queue_draw()
        return True

    def draw_letters(self, _w, cr):
        from gi.repository import PangoCairo
        context = self.get_style_context()
        ink = context.get_color(context.get_state())
        step, y = self.step(), self.top()
        every = 1 if step >= 12 else 2                      # a low screen: every second letter
        for i, letter in enumerate(self.letters):
            if len(letter) > 1:                             # the favourites: a star
                found = Gtk.IconTheme.get_default().lookup_icon_for_scale("starred-symbolic", 12, self.get_scale_factor(), 0)
                picture = found.load_symbolic(ink, None, None, None)[0] if found is not None else None
                if picture is not None:
                    surface = ui.Gdk.cairo_surface_create_from_pixbuf(picture, self.get_scale_factor(), None)
                    cr.set_source_surface(surface, (self.get_allocated_width() - 12) / 2, y + (step - 12) / 2)
                    cr.paint()
            elif i % every == 0:
                layout = self.create_pango_layout(letter)
                font = ui.Pango.FontDescription("Inter")
                font.set_weight(ui.Pango.Weight.BOLD if i == self.at else ui.Pango.Weight.SEMIBOLD)
                font.set_absolute_size(12 * ui.Pango.SCALE)
                layout.set_font_description(font)
                width, height = layout.get_pixel_size()
                cr.set_source_rgba(ink.red, ink.green, ink.blue, ink.alpha)
                cr.move_to((self.get_allocated_width() - width) / 2, y + (step * every - height) / 2)
                PangoCairo.show_layout(cr, layout)
            y += step
        return False


class GroupsPage(km.Page):
    def __init__(self, window):
        super().__init__("Groups")
        self.of, self.phone = window, window.phone
        self.phone.follow(lambda what: what == "people" and self.build(), self)
        self.build()

    def build(self):
        self.clear()
        self.set_state("ready")
        groups = self.phone.people().groups()
        if not groups:
            self.set_state("empty", "No groups yet", "Write a group's name into a contact, such as Family or Work, and it is listed here.",
                           icon="system-users-symbolic")
            return
        self.add(km.Card(*[km.Row(name, value=str(count), icon="system-users-symbolic", on_activate=lambda n=name: self.open(n))
                           for name, count in groups]))

    def open(self, name):
        page = km.Page(name)

        def fill(what="people"):
            if what == "people":
                page.clear()
                page.add(km.Card(*[person_row(self.of, p) for p in self.phone.people().in_group(name)]))
        fill()
        self.phone.follow(fill, page)
        self.of.push(page)


class ManagePage(km.Page):
    def __init__(self, window):
        super().__init__("Manage")
        self.of, self.phone = window, window.phone
        self.phone.follow(lambda what: what == "people" and self.build(), self)
        self.build()

    def build(self):
        self.clear()
        people = self.phone.people()
        doubles, count = people.duplicates(), people.count()
        merge = km.Row("Duplicates", "The same number or name twice", icon="edit-copy-symbolic", value=str(len(doubles)) if doubles else "None",
                       on_activate=(lambda: self.of.push(DoublesPage(self.of))) if doubles else None)
        out = km.Row("Save a copy", "All %d contacts as one .vcf file in Documents" % count, icon="document-export-symbolic",
                     on_activate=self.export)
        out.set_sensitive(bool(count))
        self.add(km.Card(km.Row("Bring contacts over", "From a .vcf file: every phone can write one", icon="document-import-symbolic",
                                on_activate=lambda: choose_file(self.of)),
                         km.Row("Move from an Android phone", "Contacts, texts, calls and photos, step by step", icon="phone-symbolic",
                                on_activate=lambda: show_old_phone(self.of)), out, merge),
                 km.Section("SIM card"),
                 km.Card(km.Row("Copy from the SIM card", "The card stays as it is", icon="auth-sim-symbolic", on_activate=self.from_card)),
                 km.Section("If something happens to you"),
                 km.Card(km.Row("Emergency information", "What a helper sees without your PIN: blood group, allergies, whom to call",
                                icon="user-identity-symbolic", on_activate=lambda: show_help_info(self.of))),
                 km.Label("Contacts stay on this phone. Nothing is sent anywhere.", use="second", lines=2))

    def from_card(self):
        if getattr(self, "reader", None) is not None:
            return
        self.of.snack("Reading the SIM card…")

        def done(people):
            self.reader = None
            if people is None:
                ui.tell(self.of, "The SIM card was not read", "It may be missing or locked, or keep its contacts in a way this phone does not know. "
                                 "Copy them to another phone's own contacts there, then save a .vcf file.")
            elif not people:
                ui.tell(self.of, "No contacts on the SIM card", "Most phones keep them in the phone itself, or in an account.")
            else:
                ask_first(self.of, data="".join(vcard.write(p) for p in people).encode(), text="From the SIM card, where they stay as well.")
        self.reader = simcard.Reader(done)

    def export(self):
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or os.path.expanduser("~")
        path = os.path.join(folder, "Contacts %s.vcf" % GLib.DateTime.new_now_local().format("%Y-%m-%d"))

        def work():
            os.makedirs(folder, exist_ok=True)
            book = contacts.Contacts(self.phone.people().file, self.phone.region)      # a connection of this thread's own
            try:
                fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                    f.write(book.export())
                os.replace(path + ".new", path)
            finally:
                book.close()
        ui.kiteui.run_async(work, lambda _r: self.of.snack("Saved in Documents: %s" % os.path.basename(path)),
                            lambda e: ui.tell(self.of, "Not saved", "There may be no room left on the phone."))


def show_old_phone(window, path=None):
    from . import moveui
    moveui.show(window)
    if path:                                    # nothing of it is added before somebody says so
        GLib.idle_add(lambda: moveui.Taking(window, path) and False)


def show_help_info(window):
    from . import helpui
    if not isinstance(window.stack.top_page(), helpui.WritePage):
        window.push(helpui.WritePage(window))


def ask_file(window, title, kind, patterns=(), mime=None):
    """A file's path from the kit's chooser, or None."""
    dialog = km.FileChooser(title=title, parent=window, action=Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.ACCEPT)
    kinds = Gtk.FileFilter()
    kinds.set_name(kind)
    for pattern in patterns:
        kinds.add_pattern(pattern)
    if mime:
        kinds.add_mime_type(mime)
    dialog.add_filter(kinds)
    path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
    dialog.destroy()
    return path


def choose_file(window):
    path = ask_file(window, "Contacts file", "Contacts (.vcf)", ("*.vcf", "*.VCF", "*.vcard"))
    if path:
        GLib.idle_add(lambda: take_in(window, path) and False)


def cards(path, data):
    if data is not None:
        return data
    if os.path.getsize(path) > vcard.LIMIT:
        raise ValueError("too large")
    with open(path, "rb") as f:
        return f.read()


def ask_first(window, path=None, data=None, text="Their calls and texts will show these names. Add only a file you expected."):
    """A file somebody sent, or that a page put here: who is in it is shown before anybody
    of them has a name on this phone. A name decides whose call it seems to be. DATA: the
    vCards themselves, not in a file."""
    def work():
        return [(p.shown(), p.phones[0][1] if p.phones else p.emails[0][1] if p.emails else "") for p in vcard.read(cards(path, data))]

    def done(people):
        if not people:
            ui.tell(window, "Nobody in this file", "It should be a contacts file whose name ends in .vcf.")
            return
        count = "%d contact%s" % (len(people), "" if len(people) == 1 else "s")
        sheet = km.Sheet(window, "Add %s?" % count, text=text)
        sheet.add(km.Card(*[ui.PersonRow(ui.Face(name, PICTURE), name, window.phone.pretty(number) if ui.numbers.is_number(number) else number or
                                         "No number") for name, number in people[:20]]))
        if len(people) > 20:
            sheet.add(km.Label("And %d more" % (len(people) - 20), use="second"))
        foot = Gtk.Box(spacing=GAP, homogeneous=True)
        foot.pack_start(km.BigButton("Not now", sheet.close, kind="plain"), True, True, 0)
        foot.pack_start(km.BigButton("Add", lambda: (sheet.close(), take_in(window, path, data))), True, True, 0)
        sheet.set_foot(foot)
        sheet.open()
    ui.kiteui.run_async(work, done, lambda _e: ui.tell(window, "That file cannot be read", "It should be a contacts file whose name ends in .vcf."))


def take_in(window, path=None, data=None):
    """The people of the file PATH, or of DATA, off the main loop; says how many came."""
    phone = window.phone

    def work():
        book = contacts.Contacts(phone.people().file, phone.region)
        try:
            return book.take_in(cards(path, data))
        finally:
            book.close()

    def done(found):
        new, completed = found
        phone.people_changed()
        words = "%d new" % new + (", %d completed" % completed if completed else "")
        if new or completed:
            window.snack("Contacts brought over: " + words)
        else:
            ui.tell(window, "Nothing new", "They are all here already.")
    ui.kiteui.run_async(work, done, lambda e: ui.tell(window, *(
        ("Not saved", "There may be no room left on the phone.") if isinstance(e, sqlite3.Error) else
        ("That file cannot be read", "It should be a contacts file whose name ends in .vcf."))))


class DoublesPage(km.Page):
    """People who are probably one."""

    def __init__(self, window):
        super().__init__("Duplicates")
        self.of, self.phone = window, window.phone
        self.build()

    def build(self):
        self.clear()
        self.set_state("ready")
        people = self.phone.people()
        groups = people.duplicates()
        if not groups:
            self.set_state("empty", "Nobody is here twice", icon="object-select-symbolic", button=("Done", self.of.pop))
            return
        for group in groups[:30]:
            card = km.Card()
            for uid in group:
                person = people.get(uid)
                card.add_row(ui.PersonRow(ui.Face(person.shown(), PICTURE, uid, bool(person.photo)), person.shown(),
                                          ", ".join([self.phone.pretty(n) for _l, n in person.phones] + [m for _l, m in person.emails]) or "No number",
                                          on_activate=lambda u=uid: open_person(self.of, u), second_lines=2))
            self.add(card, km.BigButton("Merge into one", lambda g=group: self.merge(g), kind="plain"))

    def merge(self, group):
        people = self.phone.people()
        before = [people.get(u) for u in group]
        keep, _gone = people.merge(group)

        def undo():
            people.save_all(before)
            self.phone.people_changed()
            self.build()
        self.phone.people_changed()
        self.build()
        self.of.snack("%s is one contact now" % keep.shown(), undo=undo)


# ------------------------------------------------------------- one person --
def open_person(window, uid=None, number=None):
    window.push(PersonPage(window, uid, number))


def call_person(window, uid):
    """Call somebody: their only number at once, else which one."""
    person = window.phone.people().get(uid)
    if person is None or not person.phones:
        ui.tell(window, "No number", "There is no number in this contact yet.", ("Add one", lambda: window.push(EditPage(window, person))) if person else None)
    elif len(person.phones) == 1:
        ui.call(window, person.phones[0][1])
    else:
        km.ActionSheet(window, "Call %s" % person.shown(), [("call-start-symbolic", "%s, %s" % (label, window.phone.pretty(n)),
                                                             lambda n=n: ui.call(window, n)) for label, n in person.phones]).open()


def write_person(window, person):
    phones = [(label, n) for label, n in person.phones if label != "Fax"]
    if len(phones) == 1:
        ui.write_to(window, phones[0][1])
    else:
        km.ActionSheet(window, "Text to %s" % person.shown(), [("chat-message-new-symbolic", "%s, %s" % (label, window.phone.pretty(n)),
                                                                lambda n=n: ui.write_to(window, n)) for label, n in phones]).open()


class PersonPage(km.Page):
    """Somebody one knows, or a number one does not: how to reach them, and the calls
    between us."""

    def __init__(self, window, uid=None, number=None):
        self.star = km.IconButton("non-starred-symbolic", "Favourite", self.favourite)
        self.star.show_all()
        self.star.set_no_show_all(True)                     # a number nobody has a name for is no favourite
        self.pencil = km.IconButton("document-edit-symbolic", "Edit", self.edit)
        self.dots = km.IconButton("view-more-symbolic", "More", self.more)
        super().__init__("", actions=[self.star, self.dots])
        self.of, self.phone, self.uid, self.number = window, window.phone, uid, number
        self.phone.follow(self.heard, self)
        self.build()

    def heard(self, what):
        if what in ("people", "log"):
            self.build()

    def build(self):
        people = self.phone.people()
        self.person = person = people.get(self.uid) if self.uid else None
        if person is None and self.number:
            row = people.who(self.number)
            if row is not None:                             # added meanwhile
                self.uid = row["uid"]
                self.person = person = people.get(self.uid)
        self.clear()
        if person is None and not self.number:
            self.star.hide()
            self.set_state("empty", "This contact is gone", button=("Back", self.of.pop))
            return
        self.set_state("ready")
        name = person.shown() if person else self.phone.pretty(self.number)
        for button in (self.star,):
            button.set_visible(person is not None)
        if person:
            self.star.image.set_from_icon_name("starred-symbolic" if person.favourite else "non-starred-symbolic", Gtk.IconSize.BUTTON)
            km.set_name(self.star, "No favourite any more" if person.favourite else "Make a favourite")
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        head.pack_start(ui.Face(name, 104, self.uid or "", bool(person and person.photo), known=person is not None), False, False, 0)
        title = km.Label(name, lines=3, xalign=0.5, use="title")
        title.set_justify(Gtk.Justification.CENTER)
        head.pack_start(title, False, False, 0)
        under = ", ".join(w for w in (person.title, person.org) if w and w != name) if person else ui.abroad(self.number)
        if under:
            second = km.Label(under, use="second", lines=2, xalign=0.5)
            second.set_justify(Gtk.Justification.CENTER)
            head.pack_start(second, False, False, 0)
        self.add(head)
        phones = person.phones if person else [["", self.number]]
        dial = [n for _l, n in phones if ui.numbers.dialable(n)]
        if dial:
            big = Gtk.Box(spacing=GAP, homogeneous=True)
            big.pack_start(km.BigButton("Call", lambda: call_person(self.of, self.uid) if person else ui.call(self.of, self.number),
                                        icon="call-start-symbolic"), True, True, 0)
            big.pack_start(km.BigButton("Text", lambda: write_person(self.of, person) if person else ui.write_to(self.of, self.number),
                                        icon="chat-message-new-symbolic", kind="plain"), True, True, 0)
            self.add(big)
        if person is None:
            self.add(km.Card(km.Row("Add to contacts", icon="contact-new-symbolic", on_activate=lambda: self.of.push(
                                 EditPage(self.of, vcard.Person("", [["Mobile", self.number]])))),
                             km.Row("Add to a contact", icon="system-users-symbolic", lines=3,
                                    on_activate=lambda: add_to(self.of, self.number))))
        else:
            card = km.Card()
            for label, number in person.phones:
                card.add_row(ui.PersonRow(None, self.phone.pretty(number), label, on_activate=lambda n=number: ui.call(self.of, n),
                                          button=("chat-message-new-symbolic", "Text to %s" % self.phone.pretty(number), lambda n=number:
                                                  ui.write_to(self.of, n)), menu=lambda n=number: self.number_menu(n)))
            for label, mail in person.emails:
                card.add_row(ui.PersonRow(None, mail, "Email, %s" % label.lower(), on_activate=lambda m=mail: self.write_mail(m)))
            if card.get_children():
                self.add(card)
            card = km.Card()
            for icon, words, what in (("x-office-calendar-symbolic", birthday(person.birthday), "Birthday"), ("mark-location-symbolic", person.address, "Address"),
                                      ("system-users-symbolic", ", ".join(person.groups), "Groups"), ("document-edit-symbolic", person.note, "Note")):
                if words:
                    card.add_row(km.Row(words, what, icon=icon, lines=12))
            if person.phones:
                own = (self.phone.Settings.get("tones") or {}).get(person.uid)
                card.add_row(km.Row("Ringtone", value=tones.title(own, tones.RINGTONES) if own else "As for everybody", icon="audio-x-generic-symbolic",
                                    on_activate=self.tone))
            if card.get_children():
                self.add(card)
        self.log([n for _l, n in phones])
        self.column.show_all()

    def tone(self):
        """How it rings when they call."""
        uid = self.person.uid

        def chosen(value):
            others = {k: v for k, v in (self.phone.Settings.get("tones") or {}).items() if k != uid}
            self.phone.set("tones", dict(others, **({uid: value} if value else {})))
            self.build()
        ui.pick_tone(self.of, chosen, (self.phone.Settings.get("tones") or {}).get(uid, ""), usual="As for everybody")

    def write_mail(self, address):
        if Gio.AppInfo.get_default_for_type("x-scheme-handler/mailto", False) is not None:
            ui.start(["xdg-open", "mailto:" + address])
        else:
            ui.copy(self.of, address, "No app for mail here. The address is copied")

    def number_menu(self, number):
        km.ActionSheet(self.of, self.phone.pretty(number), [
            ("edit-copy-symbolic", "Copy", lambda: ui.copy(self.of, self.phone.pretty(number), "Number copied")),
            ("chat-message-new-symbolic", "Send a text", lambda: ui.write_to(self.of, number))]).open()

    def log(self, phones):
        store = self.phone.store()
        rows = sorted((r for n in phones for r in store.calls(20, key=store.key(n))), key=lambda r: -r["start"])[:20]
        if not rows:
            return
        card = km.Card()
        for row in rows:
            words = {"missed": "Missed call", "blocked": "Blocked call", "declined": "Declined call", "failed": "Not connected",
                     "noanswer": "No answer"}.get(row["result"]) or ("Incoming call" if row["incoming"] else "Outgoing call")
            long = ", " + ui.spell((row["ended"] - row["answered"]) / 1000) if row["answered"] and row["ended"] else ""
            card.add_row(ui.PersonRow(None, words, "%s, %s%s" % (ui.day(row["start"]), ui.clock(row["start"]), long), danger=row["result"] == "missed",
                                      mark="call-missed-symbolic" if row["result"] in ("missed", "declined") else
                                      "call-incoming-symbolic" if row["incoming"] else "call-outgoing-symbolic"))
        self.add(km.Section("Calls"), card)

    def favourite(self):
        self.phone.people().set_favourite(self.uid, not self.person.favourite)
        self.phone.people_changed()
        self.build()

    def edit(self):
        self.of.push(EditPage(self.of, self.person))

    def more(self):
        from .phoneapp import block
        person, phones = self.person, [n for _l, n in self.person.phones] if self.person else [self.number]
        blocked = any(self.phone.store().is_blocked(n) for n in phones)

        def bar():
            for number in phones:
                self.phone.do("Block", "(sb)", number, not blocked)
            self.of.snack("Blocked: calls are refused, texts come quietly" if not blocked else "Can reach you again")

        def gone():
            people = self.phone.people()
            people.delete([person.uid])
            self.phone.people_changed()
            self.of.pop()
            self.of.snack("%s deleted" % person.shown(), undo=lambda: (people.put_back([person.uid]), self.phone.people_changed()))
        actions = [("document-edit-symbolic", "Edit", self.edit), ("document-send-symbolic", "Save as a .vcf file", self.export),
                   ("qr-code-symbolic", "Show as a QR code", self.as_code)] if person else [
            ("edit-copy-symbolic", "Copy the number", lambda: ui.copy(self.of, self.phone.pretty(self.number), "Number copied"))]
        if phones:
            actions.append(("action-unavailable-symbolic", "Unblock" if blocked else "Block", bar))
        if person:
            actions += [None, ("edit-delete-symbolic", "Delete", gone, "danger")]
        km.ActionSheet(self.of, person.shown() if person else self.phone.pretty(self.number), actions).open()

    def as_code(self):
        from kiteqr import draw, words
        draw.show(self.of, self.person.shown(), words.person_words(self.person), "For another phone's camera: name, numbers and mail, no note.")

    def export(self):
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS) or os.path.expanduser("~")
        name = re.sub(r"[/\x00-\x1f]", "_", self.person.shown()).strip(". ")[:80] or "Contact"
        try:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, name + ".vcf"), "w", encoding="utf-8", newline="") as f:
                f.write(vcard.write(self.person))
        except OSError:
            ui.tell(self.of, "Not saved", "There may be no room left on the phone.")
            return
        self.of.snack("Saved in Documents: %s.vcf" % name)


def birthday(text):
    m = re.fullmatch(r"(\d{4}|-)-(\d\d)-(\d\d)", text or "")
    if not m or not 1 <= int(m.group(2)) <= 12:
        return ""
    month = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
             "December")[int(m.group(2)) - 1]
    return "%d %s%s" % (int(m.group(3)), month, " " + m.group(1) if m.group(1) != "-" else "")


def add_number(window, number):
    """A number that is nobody's yet: somebody new, or one more for somebody here."""
    person = window.phone.people().who(number)
    if person is not None:
        open_person(window, person["uid"])
        return
    km.ActionSheet(window, window.phone.pretty(number), [
        ("contact-new-symbolic", "New contact", lambda: window.push(EditPage(window, vcard.Person("", [["Mobile", number]])))),
        ("system-users-symbolic", "Add to a contact", lambda: add_to(window, number))]).open()


def add_to(window, number):
    def chosen(row):
        person = window.phone.people().get(row["uid"])
        person.phones.append(["Mobile" if not person.phones else "Other", number])
        window.pop()
        window.push(EditPage(window, person))
    window.push(PeoplePage(window, "Add to", choose=chosen))


class EditPage(km.Page):
    """New, or changed. Leaving without saving keeps what was typed for an Undo."""

    def __init__(self, window, person=None):
        self.of, self.phone = window, window.phone
        self.person = person or vcard.Person("")
        self.new = self.phone.people().get(self.person.uid) is None
        self.photo = self.person.photo
        self.first = None
        super().__init__("New contact" if self.new else "Edit", foot=km.BigButton("Save", self.save))
        self.quiet_back = True
        self.on_back = self.leave
        self.build()
        self.before = self.read()
        if not self.person.name:
            self.on_shown = lambda: self.name.entry.grab_focus()

    def build(self):
        person = self.person
        self.face = Gtk.Button()
        self.face.set_halign(Gtk.Align.CENTER)
        add_class(self.face, "kc-face")
        self.face.connect("clicked", lambda *_: self.photo_menu())
        self.draw_face()
        self.name = km.Field("Name", person.name, purpose="name", on_change=lambda _t: self.name.set_problem(""))
        self.org = km.Field("Company", person.org)
        self.add(self.face, self.name, self.org)
        self.phones = Lines(self, "Phone", "phone", person.phones, vcard.LABELS)
        self.mails = Lines(self, "Email", "email", person.emails, ("Home", "Work", "Other"))
        self.birthday = km.Field("Birthday", birthday(person.birthday), placeholder="17 May 1990")
        self.address = km.Field("Address", person.address)
        self.groups = km.Field("Groups", ", ".join(person.groups), placeholder="Family, Work")
        self.note = km.Field("Note", person.note)
        self.add(self.phones, self.mails, self.birthday, self.address, self.groups, self.note)

    def draw_face(self):
        child = self.face.get_child()
        if child is not None:
            child.destroy()
        if self.photo:
            try:
                loader = ui.GdkPixbuf.PixbufLoader()
                loader.set_size(104 * self.get_scale_factor(), 104 * self.get_scale_factor())
                loader.write(self.photo)
                loader.close()
                ui._photos[("edit", 104, self.get_scale_factor())] = loader.get_pixbuf()
            except GLib.Error:
                self.photo = b""
        self.face.add(ui.Face(self.person.name or "", 104, "edit", bool(self.photo), known=bool(self.photo or self.person.name)))
        km.set_name(self.face, "Change the photo" if self.photo else "Add a photo")
        self.face.show_all()

    def photo_menu(self):
        actions = [("insert-image-symbolic", "Choose a photo", self.choose_photo)]
        if self.photo:
            actions += [None, ("edit-delete-symbolic", "No photo", lambda: self.set_photo(b""), "danger")]
        km.ActionSheet(self.of, "Photo", actions).open()

    def choose_photo(self):
        path = ask_file(self.of, "Photo", "Photos", mime="image/*")
        if path:
            def work():
                with open(path, "rb") as f:
                    return contacts.small_photo(f.read(64 << 20))

            def taken(data):
                if data:
                    self.set_photo(data)
                else:
                    ui.tell(self.of, "That is no photo", "Choose a picture in one of the usual kinds, such as JPEG or PNG.")
            ui.kiteui.run_async(work, taken, lambda _e: taken(b""))

    def set_photo(self, data):
        self.photo = data
        self.draw_face()

    def read(self):
        return (self.name.get_text().strip(), self.org.get_text().strip(), self.phones.read(), self.mails.read(),
                self.birthday.get_text().strip(), self.address.get_text().strip(), self.groups.get_text().strip(),
                self.note.get_text().strip(), self.photo)

    def leave(self):
        """Back: what was typed is not lost without a word."""
        typed = self.read()
        if typed == self.before:
            return False
        person, new = self.fill(), self.new
        page, window = self, self.of

        def again():
            again_page = EditPage(window, person)
            again_page.new = new
            again_page.before = page.before
            window.push(again_page)
        window.stack.pop()
        window.snack("Not saved", action="Go on editing", on_action=again)
        return True

    def fill(self):
        """The person as the fields say."""
        name, org, phones, mails, born, address, groups, note, photo = self.read()
        person = vcard.read(vcard.write(self.person))[0] if self.person.shown() != "No name" else vcard.Person("", uid=self.person.uid)
        if name != person.name:
            person.parts = None
        person.name, person.org, person.phones, person.emails, person.address = name, org, phones, mails, address
        person.groups = [g.strip() for g in groups.split(",") if g.strip()]
        person.note, person.photo, person.birthday = note, photo, day_of(born)
        person.favourite = self.person.favourite
        return person

    def save(self):
        name, org, phones, mails, born = self.read()[:5]
        if not (name or org or phones or mails):
            self.name.set_problem("A contact needs a name or a number")
            self.name.entry.grab_focus()
            return
        if born and not day_of(born):
            self.birthday.set_problem("Write it like 17 May 1990, or 17 May")
            self.birthday.entry.grab_focus()
            return
        person = self.fill()
        if not person.name and not person.org:
            person.name = ""
        self.phone.people().save(person)
        self.phone.people_changed()
        self.of.pop()
        self.of.snack("Saved")


def day_of(text):
    """"17 May 1990", "17.5.1990", "1990-05-17", "17 May" -> a vCard's date, "" when it is none."""
    text = text.strip().lower()
    if not text:
        return ""
    months = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
    also = {"mei": 5, "agu": 8, "okt": 10, "des": 12}
    m = re.fullmatch(r"(\d{4})-(\d\d?)-(\d\d?)", text)
    if m:
        year, month, date = m.groups()
    else:
        m = re.fullmatch(r"(\d\d?)[. /]+([a-z]+|\d\d?)[. /,]*(\d{4})?", text)
        if not m:
            return ""
        date, month, year = m.groups()
        if month.isalpha():
            month = months.index(month[:3]) + 1 if month[:3] in months else also.get(month[:3], 0)
    if not (1 <= int(month) <= 12 and 1 <= int(date) <= 31):
        return ""
    return "%s-%02d-%02d" % (year if year else "-", int(month), int(date))


class Lines(Gtk.Box):
    """Numbers or addresses, each with what it is, and always one empty line to add
    another."""

    def __init__(self, page, name, purpose, values, labels):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        self.page, self.name, self.purpose, self.labels = page, name, purpose, labels
        self.lines = []
        for label, value in values:
            self.line(label, value)
        self.line(labels[0], "")

    def line(self, label, value):
        field = km.Field(self.name, value, purpose=self.purpose)
        kind = Gtk.Button()
        words = km.Label(label, use="tab", xalign=0.5)
        kind.add(words)
        add_class(kind, "kc-kind-button")
        kind.set_valign(Gtk.Align.START)
        field.name_label.show()
        large = km.text_scale() > 1.31                  # then a whole number needs the whole line
        kind.set_margin_top(0 if large else field.name_label.get_preferred_height()[1] + SMALL)     # beside the field, under its name
        km.set_name(kind, "%s: %s. Change" % (self.name, label))
        line = [words, field]

        def chosen(new):
            words.set_text(new)
            km.set_name(kind, "%s: %s. Change" % (self.name, new))
        kind.connect("clicked", lambda *_: km.choose(self.page.of, self.name, [(n, n) for n in self.labels], words.get_text(), chosen))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if large else Gtk.Orientation.HORIZONTAL, spacing=SMALL)
        box.pack_start(field, True, True, 0)
        box.pack_end(kind, False, False, 0)
        self.pack_start(box, False, False, 0)
        self.lines.append(line)
        field.entry.connect("changed", lambda e: e.get_text() and line is self.lines[-1] and len(self.lines) < 12 and
                            self.line(self.labels[min(len(self.lines), len(self.labels) - 1)], ""))
        box.show_all()

    def read(self):
        return [[words.get_text(), field.get_text().strip()] for words, field in self.lines if field.get_text().strip()]


def main(argv):
    if "--help" in argv:
        print(__doc__.split("\n\n")[1].strip())
        return 0
    return ui.App("org.kiteos.Contacts", ContactsApp, "kite-contacts").run(argv)
