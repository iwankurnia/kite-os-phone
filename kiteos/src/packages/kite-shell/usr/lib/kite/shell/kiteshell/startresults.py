"""What KiteOS Start shows while there are words in its search box (owner's
picture, 2026-12-25; docs/audit/start.md): the best match with its actions,
more apps, commands and actions, pages of Settings, files, the web. With ">"
in front: a command, the programs that begin so and the last commands.

Drawn again at each change of the words. What takes longer comes later, each
from a thread, and fills a place of its own: the files (kiteshell/filesearch.py)
and whether the app found is running (kiteshell/startcommands.py).
"""
import threading

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk, Pango  # noqa: E402

from . import filesearch, startcommands, startdata, tips  # noqa: E402
from .startkit import Item, chip, clear, kiteui, label, mark, style, symbol  # noqa: E402

BEST_ICON = 38
LINE_ICON = 24          # as Windows 11: 24 px for search results, the list of all apps and the taskbar (its icon guide)
SIGN = 20               # px of a one-colour sign in that room: a size they are drawn for
MOST_APPS = 4           # under the best match, until "more" is asked for
MORE_APPS = 50          # and so many with each "more"
MOST_SETTINGS = 3
RECENT_FILES = 2        # "Open Recent" chips
MOST_ACTIONS = 4
NOT_BY_ENTER = {"run", "quiet", "start", "kill"}     # without ">" in front only a click, or the arrow keys and then Enter
ASLEEP = 0.45           # the last search's files, until this one's come


class Results(Gtk.Box):
    def __init__(self, start):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.start = start
        self.programs = startcommands.Programs()
        self.table = None               # known safe ways to start an app
        self.pages = None               # Settings' pages (startpages.Index)
        self.text = None                # what is drawn
        self.top = None                 # the best match's card (an app, a command)
        self.best = None                # what Enter opens
        self.more = 0                   # how many more of the apps that match
        self.lead = None                # the row Enter means before the best match (a power entry, ">kill")
        self.cards = []                 # (item, its card, "Enter"): the edge and the key belong to what Enter opens
        self.recents = None             # the files opened last (filesearch.recent_files)
        self.app = None                 # the app of the best match, for what runs
        self.asked = 0                  # the number of the last question about it
        self.found = None               # (pids, their processes) of that app
        self.files_found, self.files_text = None, ""
        self.files = None

    # -------------------------------------------------------------- the drawing --
    def warm(self):
        """Read once, on a thread, as Start opens: the programs on PATH, the
        pages of Settings and the files opened last."""
        def work():
            from . import startpages
            self.programs.read()
            pages = self.pages or startpages.Index()
            pages.load()
            self.pages = pages
            self.table = self.table or startcommands.load_table()
            self.recents = filesearch.recent_files()
            GLib.idle_add(ready)

        def ready():
            """Somebody typed faster than that: drawn again, with them."""
            if first and self.text is not None and self.start.is_open:
                self.show(self.text)
            return False
        first = self.recents is None
        threading.Thread(target=work, daemon=True, name="kite-start-warm").start()

    def forget(self):
        """Start is closed: nothing of the last search stays."""
        self.asked += 1
        clear(self)
        self.files = self.top = self.lead = self.best = self.app = self.found = self.text = None
        self.files_found, self.files_text, self.more, self.cards = None, "", 0, []

    def show(self, text):
        if text != self.text:
            self.more = 0
        self.text, self.top, self.lead, self.best, self.app, self.files, self.cards = text, None, None, None, None, None, []
        clear(self)
        command = startcommands.command_of(text)
        if command is not None:
            self.show_command(command)
        else:
            self.show_search(text)
        self.show_all()
        self.mark_best()

    def headings(self):
        return [w for w in self.walk() if isinstance(w, Gtk.Label) and w.get_style_context().has_class("heading")]

    def walk(self):
        for child in self.get_children():
            yield child
            if isinstance(child, Gtk.Box):
                yield from child.get_children()

    def section(self, box, title):
        lab = self.start.heading(title, any(isinstance(w, Item) or isinstance(w, Gtk.Box) for w in self.get_children()
                                            if w is not box) or bool(box.get_children()))
        box.pack_start(lab, False, False, 0)
        return lab

    def mark_best(self):
        """What Enter opens: the best match, else the first of the rows; none
        while that is a file of the last search, and never something that would
        run: that takes ">" in front, a click, or the arrow keys."""
        items = self.items()
        self.best = self.lead or self.top
        if self.best is None and startcommands.command_of(self.text) is None:       # ">" alone: not the last command again
            first = next((i for i in items if i.what[0] not in NOT_BY_ENTER), None)
            self.best = first if first is not None and first.get_sensitive() else None
        for item in items:
            mark(item, "best", item is self.best)
        for item, card, enter in self.cards:
            mark(card, "plain", item is not self.best)
            enter.set_visible(item is self.best and item.get_sensitive())

    def items(self):
        out = []

        def look(widget):
            if isinstance(widget, Item):
                out.append(widget)
            elif isinstance(widget, Gtk.Container):
                widget.foreach(look)
        look(self)
        return out

    def line(self, image, title, under, what, end=Pango.EllipsizeMode.END, right=None, badge=None):
        """A row: a picture, a title, a quiet line under it, facts at the RIGHT."""
        s = self.start
        item = Item(s, what, "result", title if not under else "%s, %s" % (title, under), "result")
        box = Gtk.Box(spacing=9)
        image.set_valign(Gtk.Align.CENTER)
        box.pack_start(image, False, False, 0)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
        item.title = label(title, "result-title", end=end)
        both.pack_start(item.title, False, False, 0)
        item.under = label(under or "", "result-where", end=Pango.EllipsizeMode.START if what[0] == "file" else end)
        if under:
            both.pack_start(item.under, False, False, 0)
        box.pack_start(both, True, True, 0)
        if right:
            box.pack_end(style(Gtk.Label(label=right), "result-facts"), False, False, 0)
        if badge:
            badge.set_valign(Gtk.Align.CENTER)
            box.pack_end(badge, False, False, 0)
        item.add(box)
        tips.when_cut(item, item.title)
        return item

    def card_of(self, item, line):
        """ITEM (its parts are in the box LINE) in a card of its own, with the
        accent's edge and "Enter" while Enter means it."""
        card = style(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), "best-card")
        enter = chip("Enter ↵")
        enter.show()
        enter.set_no_show_all(True)
        line.pack_end(enter, False, False, 0)
        card.pack_start(item, False, False, 0)
        self.cards.append((item, card, enter))
        return card

    def page_line(self, p):
        """A page (or a row of one) of Settings."""
        return self.line(self.sign(p["icon"]), p["title"], "Settings › %s" % p["under"] if p["under"] else "Settings",
                         ("page", p["page"], p["row"]))

    # --------------------------------------------------------------- a search --
    def show_search(self, text):
        s = self.start
        best, settings = startdata.search(s.shown, text, s.settings_ids)
        first = startdata.best_of(best, settings, {i: s.by_id[i]["name"] for i in best[:1] + settings[:1]}, text)
        power = [self.line(self.sign("system-shutdown-symbolic"), name if name != "Power" else "Power menu",
                           "Lock, sleep, restart, shut down, sign out" if name == "Power" else "Opens the Power menu", ("power", name))
                 for name in startcommands.power_entries(text)]
        if power and not (first and startdata.begins(s.by_id[first[0]]["name"], text)):
            # "lock" is no Clock: before an app that only has the word somewhere
            self.section(self, "Best Match")
            self.lead = power.pop(0)
            self.pack_start(self.card_of(self.lead, self.lead.get_child()), False, False, 0)
            for row in power:
                self.pack_start(row, False, False, 0)
            power, first = [], []
        words = text.strip().lower().replace("wi-fi", "wifi")
        pages = self.pages.search(words, MOST_SETTINGS) if self.pages is not None and len(words) > 1 else []
        page = startdata.page_before(pages, s.by_id[first[0]], words) if first else None
        if page is not None:
            # "bluetooth" is Settings' page, not the app that only has the word among its keywords
            pages.remove(page)
            self.section(self, "Best Match")
            self.lead = self.page_line(page)
            self.pack_start(self.card_of(self.lead, self.lead.get_child()), False, False, 0)
            first = []
        if first:
            app = s.by_id[first[0]]
            best = [i for i in best if i != app["id"]]
            settings = [i for i in settings if i != app["id"]]
            self.section(self, "Best Match")
            self.pack_start(self.best_card(app), False, False, 0)
        if best:
            self.section(self, "Apps")
            most = MOST_APPS + self.more
            for i in best[:most]:
                self.pack_start(self.app_line(i), False, False, 0)
            if len(best) > most:
                self.pack_start(self.line(self.sign("view-more-horizontal-symbolic"), "Show %d more" % min(MORE_APPS, len(best) - most),
                                          None, ("more-apps",)), False, False, 0)
        if power:
            self.section(self, "Power")
            for row in power:
                self.pack_start(row, False, False, 0)
        self.actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pack_start(self.actions, False, False, 0)
        self.fill_actions()
        rows = [self.app_line(i) for i in settings[:MOST_SETTINGS]]
        rows += [self.page_line(p) for p in pages]
        if rows:
            self.section(self, "Settings")
            for row in rows[:MOST_SETTINGS + 1]:
                self.pack_start(row, False, False, 0)
        self.files = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pack_start(self.files, False, False, 0)
        self.fill_files()
        if first:
            self.ask_running(app)

    def sign(self, name):
        image = symbol(name, SIGN)
        image.set_size_request(LINE_ICON, LINE_ICON)
        return image

    def app_line(self, aid):
        s = self.start
        app = s.by_id[aid]
        return self.line(s.icon(aid, LINE_ICON), app["name"], self.kind(app), ("app", aid), badge=s.badge([aid]))

    @staticmethod
    def kind(app):
        if app.get("phone"):
            return "App on %s" % (app.get("phone_name") or "your phone")
        return app["generic"] if app["generic"] and app["generic"] != app["name"] else "Application"

    def best_card(self, app):
        """The app Enter opens, and under a line what else it can do."""
        s = self.start
        path = GLib.find_program_in_path(app["exec"]) if app["exec"] else None
        what = "App on %s" % (app["phone_name"] or "your phone") if app.get("phone") else "Application"
        if app["id"].startswith("kite-webapp-"):        # its site says more than the program all of them share
            what, path = "Web app", (app["info"].get_description() or "").partition(": ")[2]
        top = Item(s, ("app", app["id"]), "result", "%s, %s, best match" % (app["name"], what), "best-top")
        line = Gtk.Box(spacing=12)
        line.pack_start(s.badged(s.icon(app["id"], BEST_ICON), [app["id"]]), False, False, 0)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        both.pack_start(label(app["name"], "best-title"), False, False, 0)
        both.pack_start(label(what + ("  •  " + path if path and not app.get("phone") else ""), "result-where",
                              end=Pango.EllipsizeMode.MIDDLE), False, False, 0)
        line.pack_start(both, True, True, 0)
        top.add(line)
        card = self.card_of(top, line)
        chips = [(("recent", app["id"], uri), "Open Recent: %s" % name) for uri, name in filesearch.recent_of(self.recents or [], app["name"], app["exec"], RECENT_FILES)]
        info = app["info"]
        chips += [(("action", app["id"], a), info.get_action_name(a)) for a in info.list_actions() or []]
        if chips:
            card.pack_start(style(Gtk.Separator(), "best-line"), False, False, 0)
            wrap = self.under_line(kiteui().Wrap(spacing=8, line_spacing=6))
            for what_, words in chips[:RECENT_FILES + MOST_ACTIONS]:
                item = Item(s, what_, "chip", words, "action-chip")
                line = Gtk.Box(spacing=7)
                line.pack_start(Gtk.Label(label="↳"), False, False, 0)
                cut = Gtk.Label(label=words, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=34)
                line.pack_start(cut, False, False, 0)
                item.add(line)
                tips.when_cut(item, cut)
                wrap.add(item)
            card.pack_start(wrap, False, False, 0)
        self.top = top
        return card

    @staticmethod
    def under_line(box):
        """The place under the best match's line."""
        box.set_margin_start(14)
        box.set_margin_end(12)
        box.set_margin_top(8)
        box.set_margin_bottom(9)
        return box

    # ------------------------------------------------------ commands and actions --
    def fill_actions(self):
        """Run it in Terminal, end it, start it another way."""
        s, text = self.start, self.text.strip()
        clear(self.actions)
        rows = []
        best = self.top.what[1] if self.top is not None and self.top.what[0] == "app" else None
        app = s.by_id[best] if best else None
        pids = self.found[0] if self.found is not None and self.app is app else []
        if len(text) > 1 and not any(c.isspace() for c in text):
            found = self.programs.beginning(text, 1)
            if found[:1] == [text] and not startcommands.risky(text):
                rows.append(self.line(s.named_icon("kite-terminal", LINE_ICON), ">" + found[0], "Run it in Terminal",
                                      ("run", found[0])))
        if pids:
            rows.append(self.kill_line(app))
        if app is not None and self.table:
            for command, words, argv, alone in startcommands.actions(self.table, app["exec"], GLib.find_program_in_path):
                if not (alone and pids):
                    rows.append(self.line(self.sign("media-playback-start-symbolic"), ">" + command, words,
                                          ("start", argv, app["id"])))
        if rows:
            self.section(self.actions, "Commands & Actions")
            for row in rows:
                self.actions.pack_start(row, False, False, 0)
        self.actions.show_all()

    def kill_line(self, app):
        n = self.found[1]
        name = startcommands.short_name(app)
        return self.line(self.start.named_icon("kite-terminal", LINE_ICON), ">kill " + name,
                         "End the running instance of %s" % app["name"] if n == 1
                         else "End %d running instances of %s" % (n, app["name"]), ("kill", app["id"]))

    def ask_running(self, app):
        """Is APP running? Answered from a thread; fill_actions then."""
        self.app, self.found = app, None
        self.asked += 1
        if not startcommands.can_end(app):
            return
        number = self.asked

        def work():
            from . import wf
            try:
                windows = [(v.get("pid"), v.get("app-id")) for v in wf.views()]
            except wf.Error:
                windows = []
            procs = startcommands.processes()
            GLib.idle_add(answer, startcommands.running(app, procs, windows), procs)

        def answer(running, procs):
            if number == self.asked and self.start.is_open:
                pids, instances = running
                if pids:
                    self.found = (pids, instances, procs)
                    if startcommands.command_of(self.text) is None:
                        self.fill_actions()
                    else:
                        self.fill_command_end()
            return False
        threading.Thread(target=work, daemon=True, name="kite-start-running").start()

    def kill(self, item):
        """Asked once more in the row; then ended, as Task Manager does it."""
        if not hasattr(item, "ask"):
            item.ask = startdata.Ask()
        if not item.ask.press() or self.found is None:
            mark(item, "sure", True)
            item.title.set_text("End %s now?" % self.app["name"])
            item.under.set_text("Press again to end it. What is not saved is lost")
            item.get_accessible().set_name("End %s now? Press again to end it. What is not saved is lost" % self.app["name"])
            return
        pids, _n, procs = self.found
        ended = startcommands.end(pids, procs, GLib.timeout_add)
        mark(item, "sure", False)
        item.set_sensitive(False)
        item.title.set_text("%s was asked to end" % self.app["name"] if ended else "%s could not be ended" % self.app["name"])
        item.under.set_text("What does not end by itself is ended in 3 seconds" if ended else "It has ended already, or is not yours")
        self.found = None
        self.mark_best()

    # ------------------------------------------------------------------ the files --
    def on_files(self, text, found):
        """The indexer's answer for TEXT (None: no indexer, or no text)."""
        self.files_found, self.files_text = found, text
        if self.files is not None and text == self.text:
            self.fill_files()
            self.files.show_all()
            self.mark_best()

    def fill_files(self):
        box = self.files
        clear(box)
        q = self.text
        state = filesearch.files_state(self.files_found, self.files_text, q)
        found = self.files_found or []
        if found:
            self.section(box, "Matching Files")
            rows = [self.file_line(f) for f in found]
            if state == "stale":
                # the last search's files until this one's come: greyed, no
                # click, no Enter, no arrow key (they are not an answer)
                for row in rows:
                    row.set_sensitive(False)
                    row.set_opacity(ASLEEP)
            for row in rows:
                box.pack_start(row, False, False, 0)
            if GLib.find_program_in_path("kite-files"):
                box.pack_start(self.line(self.sign("system-search-symbolic"), "Show more in Files", None, ("more", q)),
                               False, False, 0)
        if self.top is None and not found and state != "stale" and len(self.items()) == 0:
            what = "No apps, settings or files match" if self.files_found is not None else "No apps or settings match"
            box.pack_start(style(Gtk.Label(label=what), "empty"), False, False, 0)
        self.section(box, "Web")
        web = self.line(self.sign("globe-symbolic"), "Search the web for ‘%s’" % q.strip(), "Brave Search", ("web", q))
        box.pack_start(web, False, False, 0)
        box.show_all()

    def file_line(self, f):
        # the indexer's type; without one (contents not read), from the name
        folder = f["type"] == "inode/directory" or not f["type"] and f.get("is_folder", False)
        ctype = "inode/directory" if folder else f["type"] or Gio.content_type_guess(f["name"], None)[0]
        facts = [w for w in ("Folder" if folder else filesearch.size_text(f.get("size")), startdata.ago(f["mtime"])) if w]
        row = self.line(self.file_sign(ctype), f["name"], filesearch.folder_label(f["folder"]), ("file", f["path"]),
                        end=Pango.EllipsizeMode.MIDDLE, right="  •  ".join(facts))
        return row

    @staticmethod
    def file_sign(ctype):
        gicon = Gio.content_type_get_symbolic_icon(ctype) if ctype else None
        theme = Gtk.IconTheme.get_default()
        if gicon is None or theme.lookup_by_gicon(gicon, SIGN, Gtk.IconLookupFlags.FORCE_SIZE) is None:
            gicon = Gio.ThemedIcon.new("text-x-generic-symbolic")
        image = Gtk.Image.new_from_gicon(gicon, Gtk.IconSize.DND)
        image.set_pixel_size(SIGN)
        image.set_size_request(LINE_ICON, LINE_ICON)
        return image

    # ------------------------------------------------------------------ a command --
    def show_command(self, command):
        """">": what Enter runs, the programs that begin so, the last commands."""
        s = self.start
        kept = startcommands.history(s.cfg)
        typed = command.strip()
        first, past = startcommands.suggestions(command, self.programs, kept)
        self.found = None
        self.ending = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.pack_start(self.ending, False, False, 0)
        if typed:
            self.section(self, "Command")
            words = startcommands.one_line(command)
            top = Item(s, ("run", command), "result", "Run %s in Terminal" % words, "best-top")
            line = Gtk.Box(spacing=12)
            line.pack_start(s.named_icon("kite-terminal", BEST_ICON), False, False, 0)
            both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
            title = tips.long_words(label(words, "best-title"))     # a long one that was pasted: three lines of it
            title.set_lines(3)
            both.pack_start(title, False, False, 0)
            both.pack_start(label("Run it in Terminal, as it is typed", "result-where"), False, False, 0)
            line.pack_start(both, True, True, 0)
            top.add(line)
            tips.when_cut(top, title)
            card = self.card_of(top, line)
            card.pack_start(style(Gtk.Separator(), "best-line"), False, False, 0)
            quiet = Item(s, ("quiet", command), "chip", "Run without a window", "action-chip")
            words = Gtk.Box(spacing=7)
            for part in (Gtk.Label(label="↳"), Gtk.Label(label="Run without a window"), chip("Ctrl+Enter")):
                words.pack_start(part, False, False, 0)
            quiet.add(words)
            row = self.under_line(Gtk.Box())
            row.pack_start(quiet, False, False, 0)
            card.pack_start(row, False, False, 0)
            self.pack_start(card, False, False, 0)
            self.top = top
        self.completion = startcommands.completion(command, self.programs)
        first = [n for n in first if n != typed]
        rows = []
        if first:
            self.section(self, "Programs")
            for name in first:
                does = "Write it out: Enter runs it then" if startcommands.risky(name) else "Run it in Terminal"
                row = self.line(s.named_icon("kite-terminal", LINE_ICON), ">" + name,
                                does + ("  •  Tab writes it out" if name == self.completion else ""), self.command_does(name))
                rows.append(row)
        for row in rows:
            self.pack_start(row, False, False, 0)
        if past:
            lab = self.section(self, "Last commands")
            lab.set_tooltip_text("Kept on this computer only")
            lab.set_margin_bottom(2)
            self.pack_start(label("Begin with a space to keep a command out of this list", "list-note"), False, False, 0)
            for c in past:
                self.pack_start(self.line(self.sign("document-open-recent-symbolic"), ">" + startcommands.one_line(c), None,
                                          self.command_does(c)), False, False, 0)
            self.pack_start(self.line(self.sign("user-trash-symbolic"), "Clear the last commands", None, ("forget",)),
                            False, False, 0)
        if not typed and not past:
            self.pack_start(style(Gtk.Label(label="Type a command. Enter runs it in Terminal", wrap=True), "empty"), False, False, 0)
        app = startcommands.named_app(command, s.shown)
        if app is not None:
            self.ask_running(app)

    def fill_command_end(self):
        """">kill NAME" with the name of an app that runs: ending it stands
        first, as `kill` itself takes only numbers."""
        clear(self.ending)
        self.section(self.ending, "Best Match")
        self.lead = self.kill_line(self.app)
        self.ending.pack_start(self.card_of(self.lead, self.lead.get_child()), False, False, 0)
        self.ending.show_all()
        self.mark_best()

    @staticmethod
    def command_does(command):
        """A press on a command offered here runs it; one that would switch the
        computer off or delete something is only written out."""
        return ("write" if startcommands.risky(command) else "run", command)
