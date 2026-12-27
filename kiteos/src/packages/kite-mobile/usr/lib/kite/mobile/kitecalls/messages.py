"""Messages: the conversations, one of them, a new one, search.

    kite-messages [--thread ID | --to NUMBER [--text WORDS] | --new] [sms:NUMBER?body=WORDS]"""
import re
import urllib.parse

from . import texts, ui
from .contactsui import show_old_phone
from .ui import GAP, GLib, Gdk, Gtk, HAIR, MARGIN, PICTURE, SMALL, VAST, add_class, km

PAGE = 40
TOGETHER = 5 * 60 * 1000        # ms: texts closer than this stand together
STATES = {"waiting": "Waits for the network", "sending": "Sending", "sent": "Sent", "delivered": "Delivered"}
WHY = {"interrupted": "Perhaps not sent", "unsure": "Perhaps not sent"}


class MessagesApp(ui.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Messages")
        self.push(ThreadsPage(self))
        self.set_fab("chat-message-new-symbolic", "New message", lambda: self.new())
        self.connect("notify::is-active", lambda *_: self.look())
        self.connect("destroy", lambda *_: (self.keep_draft(), self.phone.do("Viewing", "(x)", 0)))
        self.phone.on_there.append(lambda: self.look())     # the service started anew does not know
        self.seen, self.carry = 0, ""

    def keep_draft(self):
        """The app is left: it may be ended before anybody comes back, and what was begun is kept."""
        page = self.stack.top_page()
        if isinstance(page, ThreadPage):
            page.save_draft()

    def look(self):
        """Tell the service which conversation is before somebody's eyes."""
        page = self.stack.top_page()
        if not self.is_active():
            self.keep_draft()
        thread = page.thread if self.is_active() and isinstance(page, ThreadPage) and page.thread else 0
        if thread != self.seen or thread:
            self.seen = thread
            self.phone.do("Viewing", "(x)", thread)

    def arrive(self, arguments):
        thread, number, words = ui.option(arguments, "--thread"), ui.option(arguments, "--to"), ui.option(arguments, "--text")
        for word in arguments:
            if word.lower().startswith(("sms:", "smsto:")):
                # "sms:0812?body=Hi", a page made for an iPhone: "sms:0812&body=Hi"; a QR code: "SMSTO:0812:Hi"
                target, mark, rest = re.fullmatch(r"([^?&:]*)([?&:]?)(.*)", word.split(":", 1)[1], re.S).groups()
                number = re.split("[,;]", urllib.parse.unquote(target).strip("/"))[0]
                words = urllib.parse.unquote(rest) if mark == ":" else urllib.parse.parse_qs(rest).get("body", [None])[0]
        if thread and thread.isdigit():
            self.open(int(thread))
        elif number:
            self.to(number, words or "")
        elif words or "--new" in arguments:     # (shared words have nobody yet: to whom?)
            self.new(words or "")

    def open_part(self, command):
        if command[0] == "kite-messages":
            self.arrive(command[1:])
            return True
        return False

    def open(self, thread, text=None):
        words, self.carry = self.carry, ""
        self.stack.pop(to=self.stack.pages[0])
        if self.phone.store().thread_row(thread) is not None:
            self.push(ThreadPage(self, thread, text, words=words))

    def to(self, number, words=""):
        """The conversation with NUMBER, there or not yet. WORDS wait in the field: a
        link never sends."""
        words, self.carry = words or self.carry, ""
        thread = self.phone.store().thread(number, make=False)
        self.stack.pop(to=self.stack.pages[0])
        self.push(ThreadPage(self, thread, number=number, words=words))

    def new(self, carry=""):
        """To whom? CARRY: the words of a text that is passed on."""
        self.carry = carry

        def show(page, words):
            page.clear()
            page.set_state("ready")
            people = self.phone.people()
            number = ui.numbers.dialable(words) if ui.numbers.is_number(words) else ""
            if len(number) >= 3:
                page.add(km.Card(ui.PersonRow(ui.Face("", PICTURE, known=False), "Text to %s" % self.phone.pretty(number),
                                              on_activate=lambda: self.to(number))))
            rows = people.search(words, 40, with_number=True) if words else []
            if not words:
                seen = [r for r in self.phone.store().threads(8) if ui.numbers.is_number(r["number"])]
                if seen:
                    page.add(km.Section("Recent"), km.Card(*[self.recent(r) for r in seen]))
                elif not people.count():
                    page.set_state("empty", "To whom?", "Type a name or a number.", icon="chat-message-new-symbolic")
                return
            if rows:
                page.add(km.Card(*[self.choice(r) for r in rows]))
            elif len(number) < 3:
                page.set_state("empty", "Nobody found", "Type a number to write to somebody new.", icon="edit-find-symbolic")
        ui.search_page(self, "New message", "Name or number", show)

    def recent(self, row):
        name, person = self.phone.who(row["number"])
        return ui.PersonRow(face(name, person), name, self.phone.pretty(row["number"]) if person else None,
                            on_activate=lambda: self.open(row["id"]))

    def choice(self, person):
        def chosen():
            phones = [p for p in self.phone.people().get(person["uid"]).phones if p[0] != "Fax"]
            if len(phones) < 2:
                self.to(person["number"])
            else:
                km.ActionSheet(self, person["name"], [("chat-message-new-symbolic", "%s, %s" % (label, self.phone.pretty(n)),
                                                       lambda n=n: self.to(n)) for label, n in phones]).open()
        return ui.PersonRow(ui.Face(person["name"], PICTURE, person["uid"], bool(person["photo"])), person["name"],
                            "%s, %s" % (person["label"], self.phone.pretty(person["number"])), on_activate=chosen)


def face(name, person, size=40):
    return ui.Face(name, size, person["uid"] if person else "", bool(person and person["photo"]),
                   known=bool(person) or any(c.isalpha() for c in name))


class ThreadsPage(km.Page):
    def __init__(self, window):
        super().__init__("Messages", actions=[km.IconButton("edit-find-symbolic", "Search in texts", self.search),
                                              km.IconButton("view-more-symbolic", "More", self.more)])
        self.of, self.phone, self.limit, self.blocked = window, window.phone, PAGE, False
        self.phone.follow(self.heard, self)
        self.scroller.get_vadjustment().connect("value-changed", self.near_end)
        self.build()

    def heard(self, what):
        if what.startswith("texts:") or what in ("people", "Line"):
            if what == "people":
                ui.forget_photos()
            self.build()

    def build(self):
        self.clear()
        self.set_state("ready")
        line = self.phone.Line
        if line.get("why") and not line.get("texts"):
            from .pad import line_card
            words = line_card(self.of)
            if words is not None:
                self.add(words)
        store = self.phone.store()
        if store.temporary:
            self.set_state("failed", "Texts cannot be read", "The phone's storage may be full. Free some space, then try again.",
                           button=("Try again", lambda: (store.recover(), self.build())))
            return
        rows = store.threads(1 << 30 if self.blocked else self.limit)       # the blocked ones may be the oldest
        self.more_there = len(rows) == self.limit and not self.blocked
        rows = [r for r in rows if store.is_blocked(r["number"]) == self.blocked]
        if not rows:
            self.set_state("empty", "Nothing from blocked numbers" if self.blocked else "No texts yet",
                           "Texts you send and get are listed here.", icon="chat-message-new-symbolic",
                           button=("New message", lambda: self.of.new()) if not self.blocked else ("Back to all", self.other))
            return
        if self.blocked:
            self.add(km.Section("From blocked numbers"))
        self.add(km.Card(*[self.row(r) for r in rows]))

    def row(self, row):
        name, person = self.phone.who(row["number"])
        second = "Draft: " + texts.one_line(row["draft"]) if row["draft"] else row["snippet"]
        last = next(iter(self.phone.store().texts(row["id"], 1)), None)
        failed = last is not None and last["state"] == "failed"
        content = ui.PersonRow(face(name, person), name, "Not sent: " + texts.one_line(last["text"]) if failed else second,
                               mark="dialog-warning-symbolic" if failed else None, end=ui.brief(row["last"]), badge=row["unread"],
                               bold=bool(row["unread"]))
        inner = content.get_child()
        content.remove(inner)
        lead = content.lead_size

        def gone():
            delete_thread(self.of, row["id"])
        swipe = km.SwipeRow(inner, left=("edit-delete-symbolic", "Delete", gone, True),
                            right=("mail-mark-read-symbolic", "Read", lambda: self.read(row["id"], swipe)) if row["unread"] else None, lead=lead)
        add_class(swipe, "km-two", "km-picture")
        swipe.on_activate = lambda: self.of.push(ThreadPage(self.of, row["id"]))
        swipe.set_activatable(True)
        swipe.set_can_focus(True)
        km.set_name(swipe, content.get_accessible().get_name())
        km.on_long_press(swipe.get_child(), lambda: self.menu(row, name, person))       # the row itself feels no finger
        swipe.connect("popup-menu", lambda *_: self.menu(row, name, person) or True)
        return swipe

    def read(self, thread, swipe=None):
        if swipe is not None:
            swipe.reset()
        self.phone.do("ReadThread", "(x)", thread)

    def menu(self, row, name, person):
        from .contactsui import add_number
        from .phoneapp import block
        number = row["number"]
        store, phone = self.phone.store(), self.phone
        blocked = store.is_blocked(number)
        actions = []
        if ui.numbers.dialable(number) and ui.numbers.is_number(number):
            actions.append(("call-start-symbolic", "Call", lambda: ui.call(self.of, number)))
            if person is None:
                actions.append(("contact-new-symbolic", "Add to contacts", lambda: add_number(self.of, number)))
        if row["unread"]:
            actions.append(("mail-mark-read-symbolic", "Mark as read", lambda: self.read(row["id"])))
        elif store.has_come(row["id"]):
            actions.append(("mail-mark-unread-symbolic", "Mark as unread", lambda: (store.mark_unread(row["id"]), phone.texts_changed(row["id"]))))
        actions += [("action-unavailable-symbolic", "Unblock" if blocked else "Block", lambda: block(self.of, number, not blocked)), None,
                    ("edit-delete-symbolic", "Delete the conversation", lambda: delete_thread(self.of, row["id"]), "danger")]
        km.ActionSheet(self.of, name, actions).open()

    def near_end(self, adj):
        if self.more_there and adj.get_value() > adj.get_upper() - 2 * adj.get_page_size():
            self.more_there = False
            self.limit += PAGE
            GLib.idle_add(lambda: self.build() and False)

    def other(self):
        self.blocked = not self.blocked
        self.build()

    def more(self):
        def all_read():
            for row in self.phone.store().threads(1 << 30):
                if row["unread"]:
                    self.read(row["id"])
        km.ActionSheet(self.of, "Messages", [
            ("mail-mark-read-symbolic", "Mark all as read", all_read, None if self.phone.Unseen.get("texts") else "off"),
            ("action-unavailable-symbolic", "All texts" if self.blocked else "From blocked numbers", self.other),
            ("document-import-symbolic", "Bring texts from an old phone", lambda: show_old_phone(self.of)),
            ("preferences-system-symbolic", "Settings for calls and texts", lambda: ui.start(["kite-calls", "--settings"]))],
            text="Pictures and groups (MMS) are not possible yet: only texts.").open()

    def search(self):
        def show(page, words):
            page.clear()
            page.set_state("ready")
            if len(words) < 2:
                page.set_state("empty", "Search in all texts", "Two letters are enough.", icon="edit-find-symbolic")
                return
            people = self.phone.people().search(words, 5, with_number=True)
            store = self.phone.store()
            threads = [(p, store.thread(p["number"], make=False)) for p in people]
            threads = [(p, t) for p, t in threads if t]
            found = store.search(words, 60)
            if threads:
                page.add(km.Section("Conversations"), km.Card(*[ui.PersonRow(
                    ui.Face(p["name"], PICTURE, p["uid"], bool(p["photo"])), p["name"], on_activate=lambda t=t: self.of.push(ThreadPage(self.of, t)))
                    for p, t in threads]))
            if found:
                page.add(km.Section("Texts"), km.Card(*[self.hit(r, words) for r in found]))
            elif not threads:
                page.set_state("empty", "Nothing found", "No text has these words.", icon="edit-find-symbolic")
        ui.search_page(self.of, "Search", "Words in a text", show)

    def hit(self, row, words):
        name, person = self.phone.who(row["number"])
        flat = " ".join(row["text"].split())
        at = flat.lower().find(words.split()[0].lower())
        start = max(0, at - 24)
        return ui.PersonRow(face(name, person), name, ("…" if start else "") + flat[start:start + 140], end=ui.brief(row["time"]),
                            on_activate=lambda: self.of.push(ThreadPage(self.of, row["thread"], row["id"])), second_lines=2)


def delete_thread(window, thread):
    phone = window.phone
    ids = phone.store().delete_thread(thread)
    phone.texts_changed(thread)
    window.snack("Conversation deleted", undo=lambda: (phone.store().put_back(ids), phone.texts_changed(thread)))


class ThreadPage(km.Page):
    """One conversation, the newest text at the foot. TEXT: show this one (from the
    search). NUMBER, WORDS: a new one, with something in the field already."""

    def __init__(self, window, thread, text=None, number=None, words=""):
        self.of, self.phone, self.thread = window, window.phone, thread
        store = self.phone.store()
        row = store.thread_row(thread) if thread else None
        self.number = row["number"] if row else number
        self.can_answer = ui.numbers.is_number(self.number) and bool(ui.numbers.dialable(self.number))
        actions = [km.IconButton("view-more-symbolic", "More", self.more)]
        if self.can_answer:
            actions.insert(0, km.IconButton("call-start-symbolic", "Call", lambda: ui.call(window, self.number)))
        self.composer = Composer(self) if self.can_answer else km.Label(
            "This sender takes no answers.", use="second", lines=2, xalign=0.5)
        super().__init__("", actions=actions, foot=self.composer)
        self.limit, self.aim, self.stay = PAGE, text, True
        self.asked = False
        self.name_it()
        self.column.set_valign(Gtk.Align.END)               # few texts stand at the foot, where one writes
        if text:
            newer = len(store.around(text, 1))
            self.limit = max(PAGE, newer + 10)
        adj = self.scroller.get_vadjustment()
        adj.connect("changed", self.grown)
        adj.connect("value-changed", self.moved)
        self.phone.follow(self.heard, self)
        self.build()
        if self.can_answer:
            self.composer.set(words or (row["draft"] if row else ""))
        # the keyboard comes by itself only where nothing but writing is meant
        self.on_shown = lambda: (window.look(), self.composer.view.grab_focus() if self.can_answer and (thread is None or words) else
                                 window.set_focus(None))
        self.on_left = self.left

    def left(self):
        self.save_draft()
        GLib.idle_add(lambda: self.of.look() and False)

    def save_draft(self):
        if self.can_answer:
            words = self.composer.text()
            if self.thread is None and words.strip():
                self.thread = self.phone.store().thread(self.number)
            if self.thread and self.phone.store().set_draft(self.thread, words.strip()):
                self.phone.texts_changed(self.thread)

    def name_it(self):
        name, self.person = self.phone.who(self.number)
        self.set_title(name)
        # a number is told by its end, a name by its beginning
        self.title_label.set_ellipsize(ui.Pango.EllipsizeMode.END if self.person or not ui.numbers.is_number(name) else ui.Pango.EllipsizeMode.MIDDLE)
        self.set_subtitle(self.phone.pretty(self.number) if self.person else "")

    def heard(self, what):
        if what == "people":
            self.name_it()
        if what in ("texts:0", "texts:%d" % (self.thread or -1)) or what == "people":
            self.build()
        elif self.thread is None and what.startswith("texts:"):
            self.thread = self.phone.store().thread(self.number, make=False)
            if self.thread:
                self.build()
                self.of.look()

    # -- the texts
    def build(self):
        self.clear()
        self.set_state("ready")
        rows = self.phone.store().texts(self.thread, self.limit) if self.thread else []
        self.more_there = len(rows) == self.limit
        self.first_unread = next((r["id"] for r in rows if not r["read"]), None)
        if not rows:
            if self.thread is None:
                self.set_state("empty", "A new conversation", "Texts cost what your operator asks for them.", icon="chat-message-new-symbolic")
            return
        if self.person is None and not self.asked and rows[0]["out"] == 0 and not any(r["out"] for r in rows):
            self.put(self.stranger())
        last, aim = None, None
        for i, row in enumerate(rows):
            if last is None or ui.day(row["time"]) != ui.day(last["time"]) or row["time"] - last["time"] > 60 * 60 * 1000:
                stamp = km.Label("%s %s" % (ui.day(row["time"]), ui.clock(row["time"])), "kc-day", use="hint", xalign=0.5)
                stamp.set_halign(Gtk.Align.CENTER)
                stamp.set_margin_top(MARGIN if self.column.get_children() else 0)
                stamp.set_margin_bottom(GAP)
                self.put(stamp)
                last = None
            near = last is not None and last["out"] == row["out"] and row["time"] - last["time"] < TOGETHER
            bubble = Bubble(self, row, last_out=i == max((n for n, r in enumerate(rows) if r["out"]), default=-1))
            bubble.set_margin_top(0 if last is None else HAIR if near else GAP)
            self.put(bubble)
            if row["id"] == self.aim:
                aim = bubble
                add_class(bubble.box, "kc-found")
            last = row
        if aim is not None:
            self.stay = False
            GLib.timeout_add(120, lambda: self.reveal(aim) and False)

    def put(self, widget):
        out = isinstance(widget, Bubble) and widget.out
        widget.set_margin_start(VAST if out else MARGIN)            # whose it is shows from afar
        widget.set_margin_end(VAST if isinstance(widget, Bubble) and not out else MARGIN)
        self.column.pack_start(widget, False, False, 0)
        widget.show_all()

    def reveal(self, bubble):
        from kitemobile.window import reveal
        self.aim = None
        if bubble.get_parent() is not None:
            reveal(bubble)

    def stranger(self):
        """Somebody nobody knows writes for the first time."""
        from .contactsui import add_number
        from .phoneapp import block
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=SMALL)
        number = ui.numbers.is_number(self.number)
        box.pack_start(km.Label("You do not know this sender. Be careful with links and never pass on a code.", use="second", lines=4), False, False, 0)
        line = Gtk.Box(spacing=GAP, homogeneous=True)

        def bar():
            block(self.of, self.number, True)
            self.of.pop()
        for words, callback in ((("Add", lambda: add_number(self.of, self.number)),) if number else ()) + (("Block", bar),):
            button = km.BigButton(words, callback, kind="plain")
            km.set_name(button, {"Add": "Add to contacts", "Block": "Block this sender"}[words])
            line.pack_start(button, True, True, 0)
        box.pack_start(line, False, False, 0)
        return km.Panel(box)

    def grown(self, adj):
        """At the foot it stays at the foot, whatever comes or changes size."""
        if self.stay:
            foot = adj.get_upper() - adj.get_page_size()
            if abs(adj.get_value() - foot) > 0.5:
                GLib.idle_add(lambda: self.stay and adj.set_value(adj.get_upper() - adj.get_page_size()) and False,
                              priority=GLib.PRIORITY_HIGH_IDLE)

    def moved(self, adj):
        self.stay = adj.get_value() >= adj.get_upper() - adj.get_page_size() - 48
        if self.more_there and adj.get_value() < adj.get_page_size() / 2 and not self.stay:
            self.more_there = False
            foot = adj.get_upper() - adj.get_value()

            def longer():
                self.limit += PAGE
                self.build()
                GLib.idle_add(lambda: adj.set_value(adj.get_upper() - foot) and False, priority=GLib.PRIORITY_HIGH_IDLE)
                return False
            GLib.idle_add(longer)

    # -- what can be done
    def send(self, words):
        def done(answer, trouble):
            if trouble is not None:
                self.composer.set(words)
                ui.problem(self.of, trouble, "Not sent")
        self.stay = True
        self.phone.do("SendText", "(ss)", self.number, words, done=done)

    def text_menu(self, row):
        phone, words = self.phone, row["text"]
        actions = []
        if row["state"] == "failed":
            actions.append(("view-refresh-symbolic", "Send again", lambda: phone.do("Retry", "(x)", row["id"])))
        code = texts.code(words) if not row["out"] else None
        if code:
            actions.append(("edit-copy-symbolic", "Copy the code %s" % code, lambda: ui.copy(self.of, code, "Code copied")))
        actions.append(("edit-copy-symbolic", "Copy the text", lambda: ui.copy(self.of, words, "Text copied")))
        for _s, _e, address in texts.links(words)[:3]:
            actions.append(("globe-symbolic", "Open %s" % texts.host(address), lambda a=address: self.link(a)))
        actions.append(("mail-forward-symbolic", "Send to somebody else", lambda: self.forward(words)))

        def gone():
            phone.store().delete_texts([row["id"]])
            phone.texts_changed(row["thread"])
            self.of.snack("Text deleted", undo=lambda: (phone.store().put_back([row["id"]]), phone.texts_changed(row["thread"])))
        actions += [None, ("edit-delete-symbolic", "Delete", gone, "danger")]
        when = "%s, %s" % (ui.day(row["time"]), ui.clock(row["time"]))
        parts = texts.parts(words)[0]
        km.ActionSheet(self.of, when, actions, text="Sent as %d texts" % parts if row["out"] and parts > 1 else None).open()

    def forward(self, words):
        self.of.new(words)

    def link(self, address):
        """Never by itself, and never without saying where it leads."""
        warn = "" if self.person is not None else "You do not know who sent this. Banks and offices never ask for a PIN or a code by a link."
        sheet = km.Sheet(self.of, "Open %s?" % texts.host(address), text=warn or None)
        sheet.add(km.Label(address, lines=6, use="value"))
        foot = Gtk.Box(spacing=GAP, homogeneous=True)
        foot.pack_start(km.BigButton("Copy", lambda: (sheet.close(), ui.copy(self.of, address, "Address copied")), kind="plain"), True, True, 0)
        foot.pack_start(km.BigButton("Open", lambda: (sheet.close(), ui.start(["xdg-open", address]))), True, True, 0)
        sheet.set_foot(foot)
        sheet.open()

    def more(self):
        from .contactsui import add_number
        from .phoneapp import block
        blocked = self.phone.store().is_blocked(self.number)
        actions = [("user-info-symbolic", "Contact", lambda: ui.open_person(self.of, self.person["uid"]))] if self.person else \
            [("contact-new-symbolic", "Add to contacts", lambda: add_number(self.of, self.number))] if ui.numbers.is_number(self.number) else []
        actions += [("action-unavailable-symbolic", "Unblock" if blocked else "Block", lambda: block(self.of, self.number, not blocked)), None,
                    ("edit-delete-symbolic", "Delete the conversation",
                     lambda: (self.composer.set("") if self.can_answer else None, self.of.pop(), delete_thread(self.of, self.thread)),
                     "danger" if self.thread else "off")]
        km.ActionSheet(self.of, self.title_label.get_text(), actions).open()


class Bubble(Gtk.Box):
    """A text: its words, a button for a code or a link in it, and under ours what
    became of it. A tap or a long press opens what can be done with it."""

    def __init__(self, page, row, last_out=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=HAIR)
        out = self.out = bool(row["out"])
        side = Gtk.Align.END if out else Gtk.Align.START
        self.box = Gtk.Button()
        words = Gtk.Label(label=row["text"], xalign=0.0)
        words.set_line_wrap(True)
        words.set_line_wrap_mode(ui.Pango.WrapMode.WORD_CHAR)
        words.set_max_width_chars(30)
        found = texts.links(row["text"])
        if found:
            attributes = ui.Pango.AttrList()
            for start, end, _a in found:
                line = ui.Pango.attr_underline_new(ui.Pango.Underline.SINGLE)
                line.start_index, line.end_index = len(row["text"][:start].encode()), len(row["text"][:end].encode())
                attributes.insert(line)
            words.set_attributes(attributes)
        self.box.add(words)
        add_class(self.box, "kc-bubble", "kc-out" if out else "kc-in", "kc-part" if row["state"] == "part" else None)
        self.box.set_halign(side)
        km.set_name(self.box, "%s, %s: %s" % ("You" if out else page.title_label.get_text(), ui.clock(row["time"]), row["text"]))
        self.box.connect("clicked", lambda *_: page.text_menu(row))
        km.on_long_press(self.box, lambda: page.text_menu(row))
        self.pack_start(self.box, False, False, 0)
        code = texts.code(row["text"]) if not out else None
        chips = [("edit-copy-symbolic", "Copy %s" % code, lambda: ui.copy(page.of, code, "Code copied"))] if code else []
        if not out:
            chips += [("globe-symbolic", texts.host(a), lambda a=a: page.link(a)) for _s, _e, a in found[:1]]
        for icon, text, callback in chips:
            chip = Gtk.Button()
            inner = Gtk.Box(spacing=SMALL)
            inner.pack_start(ui.kiteui.icon_image(icon, 16), False, False, 0)
            inner.pack_start(km.Label(text, use="tab"), True, True, 0)
            chip.add(inner)
            add_class(chip, "kc-chip")
            chip.set_halign(side)
            km.set_name(chip, text if icon != "globe-symbolic" else "Open %s" % text)
            chip.connect("clicked", lambda _b, c=callback: c())
            self.pack_start(chip, False, False, 0)
        if out and row["state"] == "failed":
            again = Gtk.Button()
            inner = Gtk.Box(spacing=SMALL)
            inner.pack_start(ui.kiteui.icon_image("dialog-warning-symbolic", 16), False, False, 0)
            inner.pack_start(km.Label("%s. Send again" % WHY.get(row["reason"], "Not sent"), use="tab"), True, True, 0)
            again.add(inner)
            add_class(again, "kc-chip", "kc-failed")
            again.set_halign(side)
            again.connect("clicked", lambda *_: page.phone.do("Retry", "(x)", row["id"]))
            self.pack_start(again, False, False, 0)
        elif out and (last_out or row["state"] in ("waiting", "sending")):
            state = km.Label("%s %s" % (STATES.get(row["state"], ""), ui.clock(row["time"]) if row["state"] in ("sent", "delivered") else ""),
                             xalign=1.0, use="hint")
            state.set_halign(side)
            self.pack_start(state, False, False, 0)


class Composer(Gtk.Box):
    """The field, growing to five lines, and Send. Enter makes a new line: a text that
    has gone cannot be taken back."""

    def __init__(self, page):
        super().__init__(spacing=SMALL)
        self.page = page
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.view.set_input_hints(Gtk.InputHints.UPPERCASE_SENTENCES | Gtk.InputHints.SPELLCHECK)
        for side, room in (("left", MARGIN), ("right", SMALL), ("top", 17), ("bottom", 17)):
            getattr(self.view, "set_%s_margin" % side)(room)
        km.set_name(self.view, "Message to %s" % page.phone.who(page.number)[0])
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_propagate_natural_height(True)
        self.scroll.set_max_content_height(132)
        self.scroll.add(self.view)
        over = Gtk.Overlay()
        over.add(self.scroll)
        self.hint = km.Label("Text message", "kc-hint")
        self.hint.set_valign(Gtk.Align.CENTER)
        self.hint.set_margin_start(MARGIN)
        over.add_overlay(self.hint)
        over.set_overlay_pass_through(self.hint, True)
        self.count = km.Label("", use="hint")
        self.count.set_halign(Gtk.Align.END)
        self.count.set_valign(Gtk.Align.END)
        self.count.set_margin_end(MARGIN)
        self.count.set_margin_bottom(HAIR)
        self.count.set_no_show_all(True)
        over.add_overlay(self.count)
        over.set_overlay_pass_through(self.count, True)
        self.field = Gtk.Box()
        add_class(self.field, "kc-composer")
        self.field.pack_start(over, True, True, 0)
        self.pack_start(self.field, True, True, 0)
        self.button = add_class(km.IconButton("document-send-symbolic", "Send", self.send), "kc-send")
        self.button.set_valign(Gtk.Align.END)
        self.button.set_focus_on_click(False)   # the words stay with the field, and the keyboard with them: one text follows another
        self.pack_end(self.button, False, False, 0)
        self.view.get_buffer().connect("changed", self.changed)
        for signal in ("focus-in-event", "focus-out-event"):
            self.view.connect(signal, self.focused)
        self.view.connect("key-press-event", self.key)
        self.changed()

    def focused(self, _view, event):
        ctx = self.field.get_style_context()
        (ctx.add_class if getattr(event, "in_", getattr(event, "in", 0)) else ctx.remove_class)("kc-focus")
        return False

    def key(self, _view, event):
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and event.state & Gdk.ModifierType.CONTROL_MASK:
            self.send()
            return True
        return False

    def text(self):
        buffer = self.view.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

    def set(self, words):
        self.view.get_buffer().set_text(words or "")

    def changed(self, *_):
        words = self.text()
        self.hint.set_visible(not words)
        self.button.set_sensitive(bool(words.strip()))
        parts, left = texts.parts(texts.plain_marks(words))
        show = parts > 1 or words and left <= 20
        self.count.set_visible(bool(show))
        self.count.set_text("%d · %d texts" % (left, parts) if parts > 1 else str(left))
        km.set_name(self.count, "%d characters left, %d text%s" % (left, parts, "" if parts == 1 else "s"))
        self.view.set_bottom_margin(24 if show else 17)

    def send(self):
        words = self.text().strip()
        if words:
            self.set("")
            self.page.send(words)


def main(argv):
    if "--help" in argv:
        print(__doc__.split("\n\n")[1].strip())
        return 0
    return ui.App("org.kiteos.Messages", MessagesApp, "kite-messages").run(argv)
