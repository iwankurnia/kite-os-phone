"""Settings > Troubleshoot: System log and Report a problem (the screen part;
the work is in journal.py and report.py, which need no screen).

    Problems(page)          the "Find out what went wrong" rows on the page,
                            the report it saves, and the System log view
    LogView(problems)       the System log, shown in place of the page's
                            other sections (a sub-page with a Back button)

Battery: nothing runs while the page only sits there. The log is read when
System log is opened, when a choice changes, on Refresh and on Show more;
there is no --follow and no timer. Leaving the page drops what was read.
The report is collected only when Save report is pressed. Both run in a
worker thread (kiteui.run_async), never on the window's loop.
"""
import datetime
import os

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import journal, report, widgets  # noqa: E402
from .formdialog import FormDialog  # noqa: E402

ANY_SOURCE = "*"
LEVEL_ICONS = {0: "dialog-error-symbolic", 1: "dialog-error-symbolic", 2: "dialog-error-symbolic",
               3: "dialog-error-symbolic", 4: "dialog-warning-symbolic"}


def show_in_files(path):
    """Files at PATH's folder with it selected (`kite-files FILE`); without
    Files, the folder with whatever opens folders."""
    if GLib.find_program_in_path("kite-files"):
        argv = ["kite-files", path]
    else:
        argv = ["gio", "open", os.path.dirname(path)]
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                         | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
    except GLib.Error as e:
        print("kite-settings: troubleshoot: %s" % e.message)


def open_file(path):
    try:
        Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), kiteui.launch_context())
    except GLib.Error as e:
        print("kite-settings: troubleshoot: %s" % e.message)


def show_entry(parent, entry):
    """The whole entry, every field, with Copy."""
    text = journal.details(entry)
    dialog = Gtk.Dialog(title="Message", transient_for=parent, modal=True)
    dialog.set_default_size(600, 460)
    copy = dialog.add_button("Copy", 1)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    dialog.set_default_response(Gtk.ResponseType.CLOSE)
    area = dialog.get_content_area()
    area.set_border_width(0)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.set_margin_top(20)
    box.set_margin_bottom(12)
    box.set_margin_start(24)
    box.set_margin_end(24)
    area.pack_start(box, True, True, 0)
    title = "%s from %s" % (journal.level_name(entry.priority), entry.source or "an unknown source")
    box.pack_start(kiteui.label(title, "kite-dialog-title", wrap=True), False, False, 0)
    box.pack_start(kiteui.label(journal.time_label(entry.time), "kite-muted"), False, False, 0)
    view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    kiteui.add_class(view, "kite-mono", "kite-small")
    view.get_buffer().set_text(text)
    view.set_left_margin(8)
    view.set_right_margin(8)
    view.set_top_margin(6)
    view.set_bottom_margin(6)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    kiteui.add_class(scroller, "kite-card", "kite-list-frame")
    scroller.add(view)
    kiteui.let_go(scroller)
    box.pack_start(scroller, True, True, 0)
    kiteui.dialog_look(dialog)
    dialog.show_all()
    while dialog.run() == 1:
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
        copy.set_label("Copied")
    dialog.destroy()


# ------------------------------------------------------------------ rows --
class EntryRow(Gtk.ListBoxRow):
    """One message: level, source and time on the first line, the message
    (one line, cut short) under it. Activating it shows the whole entry."""

    def __init__(self, entry, now):
        super().__init__()
        self.entry = entry
        self.set_activatable(True)
        self.set_selectable(False)
        box = Gtk.Box(spacing=12)
        kiteui.add_class(box, "kite-row")
        icon = LEVEL_ICONS.get(entry.priority)
        image = kiteui.icon_image(icon or "dialog-information-symbolic", 16)
        image.set_valign(Gtk.Align.START)
        image.set_opacity(1.0 if icon else 0.45)
        if entry.priority <= 3:
            kiteui.add_class(image, "kite-error-text")
        box.pack_start(image, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        head = Gtk.Box(spacing=8)
        head.pack_start(kiteui.label(entry.source or "unknown", "kite-row-title", ellipsize=True), True, True, 0)
        head.pack_end(kiteui.label(journal.time_label(entry.time, now), "kite-muted", "kite-small"), False, False, 0)
        text.pack_start(head, False, False, 0)
        first = entry.message.strip().split("\n", 1)[0] or "(no message)"
        body = kiteui.label(first[:400], "kite-row-subtitle", ellipsize=True)
        text.pack_start(body, False, False, 0)
        box.pack_start(text, True, True, 0)
        self.add(box)


# --------------------------------------------------------------- the view --
class LogView(Gtk.Box):
    """Settings > Troubleshoot > System log."""

    def __init__(self, problems):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.problems = problems
        self.page = problems.page
        self.boot = journal.DEFAULT_BOOT
        self.level = journal.DEFAULT_LEVEL
        self.source = ANY_SOURCE
        self.limit = journal.LIMIT
        self.system = False            # read through pkexec (the person asked, and it is needed)
        self.readable = None           # whether system messages are readable without a password
        self.entries = []
        self.matching = []
        self.full = False
        self.shown = 0
        self.generation = 0
        self.loading = False
        self.asking = False            # a read through pkexec is running (its password question may be up)

        back = kiteui.pill_button("Troubleshoot", icon="go-previous-symbolic", flat=True)
        back.set_halign(Gtk.Align.START)
        back.connect("clicked", lambda _b: self.page.close_log())
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        head.pack_start(back, False, False, 0)
        head.pack_start(widgets.note("The messages apps and the system write as they run, newest first. Look "
                                     "for errors near the time something went wrong."), False, False, 0)

        # (a drop-down of the same choices in a narrow window)
        boots = [(i, label) for i, label, _b in journal.BOOTS]
        levels = [(i, label) for i, label, _p in journal.LEVELS]
        self.boots = kiteui.pill_group(boots, self.on_boot, self.boot)
        self.levels = kiteui.pill_group(levels, self.on_level, self.level)
        for group in (self.boots, self.levels):
            group.set_halign(Gtk.Align.START)
        self.boots = kiteui.choice_or_list(self.boots, boots)
        self.levels = kiteui.choice_or_list(self.levels, levels)
        self.sources = widgets.dropdown([(ANY_SOURCE, "All apps and services")], ANY_SOURCE, self.on_source)
        choices = kiteui.Card()
        choices.add_row(kiteui.Row("Start", "Since the computer was last started, or the time before.",
                                   control=self.boots))
        choices.add_row(kiteui.Row("Show", None, control=self.levels))
        choices.add_row(kiteui.Row("App or service", None, control=self.sources))
        self.choices = choices

        self.search = kiteui.search_entry("Search the messages")
        self.search.connect("search-changed", lambda *_: self.refilter())
        self.refresh = kiteui.round_button("view-refresh-symbolic", "Read the messages again", flat=False)
        self.refresh.connect("clicked", lambda *_: self.load())
        self.spinner = Gtk.Spinner()
        self.spinner.set_no_show_all(True)
        bar = Gtk.Box(spacing=8)
        bar.pack_start(self.search, True, True, 0)
        bar.pack_start(self.spinner, False, False, 0)
        bar.pack_start(self.refresh, False, False, 0)

        self.message = Gtk.Box()
        self.message.set_no_show_all(True)
        self.count = widgets.note("")
        self.list = kiteui.Card()
        self.list.connect("row-activated", self.on_row)
        self.empty = Gtk.Box()
        self.empty.set_no_show_all(True)
        self.more = kiteui.pill_button("Show more")
        self.more.set_halign(Gtk.Align.CENTER)
        self.more.set_no_show_all(True)
        self.more.connect("clicked", lambda *_: self.show_more())

        self.logs = kiteui.Card()
        self.logs_section = widgets.section("KiteOS logs", self.logs,
                                            widgets.note("What the desktop session and the shell wrote. "
                                                         "\".old\" is from the start before."))
        self.logs_section.set_no_show_all(True)

        for child in (head, choices, bar, self.message, self.count, self.list,
                      self.empty, self.more, self.logs_section):
            self.pack_start(child, False, False, 0)

    # ------------------------------------------------------------- reading --
    def opened(self):
        self.fill_logs()
        self.load()

    def closed(self):
        """Forget what was read (and any read still running)."""
        self.generation += 1
        self.loading = False
        self.entries, self.matching, self.shown = [], [], 0
        self.list.clear()
        self.spinner.stop()
        self.spinner.hide()
        self.set_busy(False)

    def load(self, keep_shown=False, notice=""):
        root = self.system and self.readable is False
        if self.asking and root:
            return                                 # a password question is up: one at a time
        self.generation += 1
        generation = self.generation
        argv = journal.journal_argv(journal.boot_number(self.boot), journal.level_priority(self.level),
                                    self.limit, root=root)
        known = self.readable
        wanted = self.shown if keep_shown else 0

        def work():
            readable = journal.system_readable() if known is None else known
            if root and readable:                  # no password needed after all
                argv[:] = argv[1:]
            entries, error, full = journal.read(argv)
            return readable, entries, error, full

        def done(result):
            if root:
                self.asking = False
            if generation != self.generation or not self.page.on_screen:
                return
            self.loading = False
            self.set_busy(False)
            readable, entries, error, full = result
            self.readable = readable
            if root and error:
                self.system = False
                self.load(keep_shown, notice=error)    # this account's own messages after all
                return
            if root and readable is False:
                self.problems.unlocked = True
            if error:
                self.say(error, "error")
            else:
                self.say_access(notice)
            self.entries, self.full = entries, full
            self.fill_sources()
            self.refilter(max(wanted, journal.SHOWN))

        def failed(error):
            if root:
                self.asking = False
            if generation == self.generation:
                self.loading = False
                self.set_busy(False)
                self.say(str(error), "error")

        self.loading = True
        self.asking = self.asking or root
        self.set_busy(True)
        kiteui.run_async(work, done, failed)

    def set_busy(self, busy):
        (self.spinner.start if busy else self.spinner.stop)()
        self.spinner.set_visible(busy)
        for widget in (self.choices, self.refresh, self.more):
            widget.set_sensitive(not busy)

    # -------------------------------------------------------------- choices --
    def on_boot(self, boot):
        self.boot = boot
        self.limit = journal.LIMIT
        self.load()

    def on_level(self, level):
        self.level = level
        self.limit = journal.LIMIT
        self.load()

    def on_source(self, source):
        self.source = source
        self.refilter()

    def fill_sources(self):
        items = [(ANY_SOURCE, "All apps and services")]
        found = journal.sources(self.entries)
        items += [(name, "%s (%d)" % (name, count)) for name, count in found[:200]]
        if self.source != ANY_SOURCE and self.source not in dict(found):
            self.source = ANY_SOURCE
        self.sources.set_items(items, self.source)

    # ---------------------------------------------------------------- list --
    def refilter(self, count=None):
        source = None if self.source == ANY_SOURCE else self.source
        self.matching = journal.filter_entries(self.entries, self.search.get_text(), source)
        self.shown = 0
        self.list.clear()
        self.add_rows(count or journal.SHOWN)

    def show_more(self):
        if self.shown < len(self.matching):
            self.add_rows(journal.SHOWN)
        elif self.full:
            self.limit += journal.LIMIT
            self.load(keep_shown=True)

    def add_rows(self, count):
        now = datetime.datetime.now()
        upto = min(len(self.matching), self.shown + count)
        for entry in self.matching[self.shown:upto]:
            self.list.add(EntryRow(entry, now))
        self.shown = upto
        self.list.show_all()
        widgets.show(self.list, bool(self.matching))
        self.show_count()
        self.refit()

    def show_count(self):
        total = len(self.matching)
        if self.shown < total:
            text = "Showing the newest %s of %s messages." % (format(self.shown, ","), format(total, ","))
        elif total:
            text = "%s message%s." % (format(total, ","), "" if total == 1 else "s")
        else:
            text = ""
        if self.full and self.shown >= total:
            text += " Older messages are left out: Show more reads them."
        self.count.set_text(text.strip())
        widgets.show(self.count, bool(text))
        widgets.show(self.more, self.shown < total or self.full)
        for child in self.empty.get_children():
            self.empty.remove(child)
        if not total and not self.loading:
            if self.entries:
                state = kiteui.empty_state("edit-find-symbolic", "Nothing matches",
                                           "No message has those words or comes from that app or service.")
            else:
                state = kiteui.empty_state("object-select-symbolic", "No messages",
                                           "Nothing at this level was written in this start."
                                           if self.boot == "this" else "Nothing at this level was kept from "
                                           "the start before.")
            self.empty.pack_start(state, True, True, 0)
        widgets.show(self.empty, not total and not self.loading)

    def on_row(self, _list, row):
        if isinstance(row, EntryRow):
            show_entry(self.page.window, row.entry)

    def refit(self):
        refit = getattr(self.page.window, "refit", None)
        if refit is not None and self.page.on_screen:
            GLib.idle_add(refit, self.page.id)

    # -------------------------------------------------------------- banners --
    def say_access(self, notice=""):
        """The banner that says whose messages are shown. NOTICE: why the
        system's could not be read (the password question was cancelled)."""
        if self.readable is not False:
            self.say("")
        elif self.system:
            self.say("System messages are shown too. Each new read (a new choice, Refresh or Show more) asks "
                     "for your password again.", None, ("Only my apps", self.on_mine))
        else:
            text = "Only your own apps' messages are shown. The system's messages need your password."
            if notice:
                text = "%s %s" % (notice if notice.endswith(".") else notice + ".", text)
            self.say(text, "warning" if notice else None, ("Show system messages too", self.on_system))

    def say(self, text, kind=None, action=None):
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            button = None
            if action is not None:
                button = kiteui.pill_button(action[0])
                button.connect("clicked", lambda _b: action[1]())
            self.message.pack_start(kiteui.banner(text, kind, button), True, True, 0)
        widgets.show(self.message, bool(text))

    def on_system(self):
        self.system = True
        self.load()

    def on_mine(self):
        self.system = False
        self.load()

    # ------------------------------------------------------------ KiteOS logs --
    def fill_logs(self):
        self.logs.clear()
        found = journal.kite_logs()
        for name, path, what in found:
            try:
                st = os.stat(path)
                when = journal.time_label(st.st_mtime)
                about = "%s. %s, changed %s." % (what, kiteui.format_size(st.st_size), when)
            except OSError:
                about = what
            button = kiteui.pill_button("Open")
            button.connect("clicked", lambda _b, p=path: open_file(p))
            self.logs.add_row(kiteui.Row(name, about, icon="text-x-generic-symbolic", control=button))
        widgets.show(self.logs_section, bool(found))


# ------------------------------------------------------------ on the page --
class Problems:
    """The "Find out what went wrong" section of Troubleshoot."""

    def __init__(self, page):
        self.page = page
        self.view = None               # the LogView, made the first time it is opened
        self.unlocked = False          # system messages were read with a password in this run
        self.busy = False
        self.held = None

    def section(self):
        rows = kiteui.Card()
        rows.add_row(self.page.row("log", "The messages apps and the system write, to see what went wrong "
                                   "and when.", icon="text-x-generic-symbolic",
                                   on_activate=self.page.open_log))
        self.button = kiteui.pill_button("Create report…")
        self.button.connect("clicked", lambda _b: self.ask())
        self.spinner = Gtk.Spinner()
        self.spinner.set_no_show_all(True)
        row = self.page.row("report", "Saves what someone helping you needs to know in one zip file on your "
                            "desktop. Nothing is sent anywhere.", icon="document-save-symbolic",
                            control=widgets.buttons(self.spinner, self.button))
        self.status = kiteui.label("", "kite-muted", "kite-small", wrap=True)
        self.status.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.status.set_no_show_all(True)
        row.subtitle.get_parent().pack_start(self.status, False, False, 2)
        rows.add_row(row)
        self.message = Gtk.Box()
        self.message.set_no_show_all(True)
        return widgets.section("Find out what went wrong", rows, self.message)

    def log_view(self):
        if self.view is None:
            self.view = LogView(self)
            self.view.show_all()
        return self.view

    # --------------------------------------------------------------- report --
    def ask(self):
        if self.busy:
            return
        form = FormDialog(self.page.window, "Report a problem",
                          "Choose what goes into the report. It is saved on your desktop as one zip file.",
                          ok="Save report", width=480)
        for key, title, what in report.SECTIONS:
            if key == "journal":
                what += (" System messages are included: it asks for your password once more."
                         if self.unlocked else
                         " Only your own apps' messages: to add the system's, choose Show system messages too "
                         "in System log first.")
            form.tick(key, title, True, hint=what)
        form.note("privacy", "Nothing is sent anywhere: you decide whom to give the file to. Serial numbers, "
                  "MAC addresses, Wi-Fi network names, your name and your home folder's path are taken out.")
        form.check = lambda values: "" if any(values.get(k) for k in report.SECTION_KEYS) else \
            "Tick at least one part."
        values = form.ask()
        if values is None:
            return
        self.start([k for k in report.SECTION_KEYS if values.get(k)])

    def start(self, keys):
        self.busy = True
        self.button.set_sensitive(False)
        self.spinner.show()
        self.spinner.start()
        self.say_status("Collecting… This can take a minute.")
        self.say("")
        self.hold(True)
        system = self.unlocked
        kiteui.run_async(lambda: report.make_report(keys, system=system), self.saved, self.not_saved)

    def finish(self):
        self.busy = False
        self.button.set_sensitive(True)
        self.spinner.stop()
        self.spinner.hide()
        self.say_status("")
        self.hold(False)

    def saved(self, result):
        path, _notes = result
        self.finish()
        where = "your desktop" if os.path.dirname(path) != os.path.expanduser("~") else "your home folder"
        files = kiteui.pill_button("Show in Files")
        files.connect("clicked", lambda _b: show_in_files(path))
        self.say("Saved as “%s” on %s." % (os.path.basename(path), where), None, files)

    def not_saved(self, error):
        self.finish()
        self.say("The report could not be saved: %s" % error, "error")
        return False

    def say_status(self, text):
        self.status.set_text(text)
        self.status.set_visible(bool(text))

    def say(self, text, kind=None, button=None):
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            close = kiteui.round_button("window-close-symbolic", "Dismiss", compact=True)
            close.connect("clicked", lambda *_: self.say(""))
            box = Gtk.Box(spacing=8)
            if button is not None:
                box.pack_start(button, False, False, 0)
            box.pack_start(close, False, False, 0)
            self.message.pack_start(kiteui.banner(text, kind, box), True, True, 0)
        widgets.show(self.message, bool(text))
        refit = getattr(self.page.window, "refit", None)
        if refit is not None and self.page.on_screen:
            GLib.idle_add(refit, self.page.id)

    def hold(self, on):
        """Keep Settings running while the report is made, even with its
        window closed, so the zip is finished."""
        if on:
            app = self.page.window.get_application() if self.page.window is not None else None
            if app is not None:
                app.hold()
                self.held = app
        elif self.held is not None:
            self.held.release()
            self.held = None
