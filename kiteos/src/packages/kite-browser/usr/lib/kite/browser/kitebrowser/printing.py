"""Printing a page: to a printer the phone finds, or into a PDF in Downloads.

WebKit makes the pages as a PDF in the memory of this sign-in (no disk sees it unless it is asked for), the sheet shows
them, and `lp` hands them to CUPS, as the share sheet does. GTK's own dialogue is a laptop's, and waits for CUPS to answer
before it shows anything; here GTK only writes the file.

What was printed stays with CUPS for a day, for root's eyes, as with everything that is printed on the phone."""
import os
import subprocess
import tempfile

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import metrics  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402

from . import address, downloads  # noqa: E402

PDF = "pdf"
PAPERS = (("A4", "iso_a4"), ("A5", "iso_a5"), ("Letter", "na_letter"), ("Legal", "na_legal"))
EDGE = 12                       # mm at each side
SHOWN = 208                     # px, the height of the page that is shown


def around(text):
    """The names in `lpstat -l -e`: "NAME network|permanent|temporary URI URI"."""
    return [words[0] for words in (line.split() for line in (text or "").splitlines()) if len(words) > 1 and words[1] in ("network", "permanent", "temporary")]


def printers():
    """([(name, words)], the usual one, does the service run). Those that were set up, then those that say on the Wi-Fi that they
    are there: CUPS takes five seconds to look around."""
    import kitemedia  # noqa: F401              (says where the shell's modules are)
    from kitesettings import printers as known
    found, usual, running = known.read()
    out = [(p["name"], p["description"] or p["name"].replace("_", " ")) for p in found]
    try:
        seen = subprocess.run(["lpstat", "-l", "-e"], capture_output=True, text=True, timeout=25, check=False, env=dict(os.environ, LC_ALL="C"))
        out += [(name, name.replace("_", " ")) for name in around(seen.stdout) if name not in [n for n, _w in out]]
        running = running or seen.returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass
    return out, usual, running


def order(printer, path, title, copies=1, paper="A4", grey=False, both=False, across=False):
    """The command that prints."""
    options = ["media=" + paper]
    if grey:
        options.append("print-color-mode=monochrome")
    options.append("sides=" + (("two-sided-short-edge" if across else "two-sided-long-edge") if both else "one-sided"))
    return ["lp", "-d", printer, "-n", str(copies), "-t", title] + [w for o in options for w in ("-o", o)] + ["--", path]


def file_printer():
    """GTK's "printer" that writes files. Its name is in the person's language."""
    settings = Gtk.Settings.get_default()
    if settings.get_property("gtk-print-backends") != "file":
        settings.set_property("gtk-print-backends", "file")         # (else GTK stands still until CUPS has answered)
    found = []
    Gtk.enumerate_printers(lambda printer, *_: found.append(printer.get_name()) or True, None, True)
    return found[0] if found else None


def make(view, paper, across, done):
    """The page of VIEW as a PDF: DONE(path or None, why not)."""
    folder = os.path.join(GLib.get_user_runtime_dir(), "kite-browser")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="print-", suffix=".pdf", dir=folder)
    os.close(fd)
    settings, setup, wrong = Gtk.PrintSettings(), Gtk.PageSetup(), []
    settings.set_printer(file_printer() or "")
    settings.set(Gtk.PRINT_SETTINGS_OUTPUT_FILE_FORMAT, "pdf")
    settings.set(Gtk.PRINT_SETTINGS_OUTPUT_URI, GLib.filename_to_uri(path, None))
    setup.set_paper_size(Gtk.PaperSize.new(dict(PAPERS)[paper]))
    setup.set_orientation(Gtk.PageOrientation.LANDSCAPE if across else Gtk.PageOrientation.PORTRAIT)
    for side in ("top", "bottom", "left", "right"):
        getattr(setup, "set_%s_margin" % side)(EDGE, Gtk.Unit.MM)
    work = WebKit2.PrintOperation.new(view)
    work.set_print_settings(settings)
    work.set_page_setup(setup)

    def finished(*_):
        good = not wrong and os.path.getsize(path) > 0
        if not good:
            os.unlink(path)
        done(path if good else None, wrong[0] if wrong else "")
    work.connect("failed", lambda _w, why: wrong.append(why.message))
    work.connect("finished", finished)
    work.print_()
    return work


class Pages(Gtk.Box):
    """The pages as they will be on paper, one at a time, with a button at each side."""

    def __init__(self):
        super().__init__(spacing=metrics.GAP, halign=Gtk.Align.CENTER)
        self.document, self.at, self.count, self.picture = None, 0, 0, None
        self.before = km.IconButton("go-previous-symbolic", "Page before", lambda: self.turn(-1))
        self.after = km.IconButton("go-next-symbolic", "Next page", lambda: self.turn(1))
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(SHOWN, SHOWN)
        self.area.connect("draw", self._draw)
        self.words = km.Label("Making the pages\u2026", "km-t-second", xalign=0.5)
        middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.SMALL)
        middle.pack_start(self.area, False, False, 0)
        middle.pack_start(self.words, False, False, 0)
        for widget in (self.before, middle, self.after):
            self.pack_start(widget, False, False, 0)
            widget.set_valign(Gtk.Align.CENTER)
        self._say()

    def show_file(self, path):
        gi.require_version("Poppler", "0.18")
        from gi.repository import Poppler
        self.document = None
        try:
            self.document = Poppler.Document.new_from_file(GLib.filename_to_uri(path, None)) if path else None
        except GLib.Error:
            pass
        self.count = self.document.get_n_pages() if self.document is not None else 0
        self.at = min(self.at, max(0, self.count - 1))
        self._read()

    def turn(self, by):
        if 0 <= self.at + by < self.count:
            self.at += by
            self._read()

    def _read(self):
        import cairo
        self.picture = None
        if self.document is not None and self.count:
            page, scale = self.document.get_page(self.at), self.get_scale_factor()
            wide, high = page.get_size()
            k = SHOWN / max(wide, high)
            self.picture = cairo.ImageSurface(cairo.FORMAT_RGB24, max(1, round(wide * k * scale)), max(1, round(high * k * scale)))
            cr = cairo.Context(self.picture)
            cr.set_source_rgb(1, 1, 1)
            cr.paint()
            cr.scale(k * scale, k * scale)
            page.render(cr)
            self.picture.set_device_scale(scale, scale)
        self._say()

    def _say(self):
        if self.count:
            self.words.set_text("Page %d of %d" % (self.at + 1, self.count) if self.count > 1 else "One page")
        for button, on in ((self.before, self.at > 0), (self.after, self.at + 1 < self.count)):
            button.set_opacity(1.0 if on else 0.0)      # (the place stays: the page is in the middle)
            button.set_sensitive(on)
        km.set_name(self.area, self.words.get_text())
        self.area.queue_draw()

    def _draw(self, area, cr):
        if self.picture is None:
            return
        scale = self.get_scale_factor()
        wide, high = self.picture.get_width() / scale, self.picture.get_height() / scale
        x, y = round((area.get_allocated_width() - wide) / 2), round((area.get_allocated_height() - high) / 2)
        cr.set_source_surface(self.picture, x, y)
        cr.paint()
        found, line = area.get_style_context().lookup_color("km_line")
        Gdk.cairo_set_source_rgba(cr, line) if found else cr.set_source_rgba(0.5, 0.5, 0.5, 0.5)
        cr.set_line_width(1)
        cr.rectangle(x + 0.5, y + 0.5, wide - 1, high - 1)
        cr.stroke()


class Copies(Gtk.Box):
    def __init__(self):
        super().__init__()
        self.value = 1
        self.less = km.IconButton("list-remove-symbolic", "Fewer copies", lambda: self.step(-1))
        self.number = km.Label("1", xalign=0.5)
        self.number.set_size_request(metrics.TILE // 2, -1)
        self.more = km.IconButton("list-add-symbolic", "More copies", lambda: self.step(1), side="end")
        for widget in (self.less, self.number, self.more):
            self.pack_start(widget, False, False, 0)
        self.step(0)

    def step(self, by):
        self.value = max(1, min(99, self.value + by))
        self.number.set_text(str(self.value))
        self.less.set_sensitive(self.value > 1)
        km.set_name(self.number, "%d copies" % self.value if self.value > 1 else "One copy")


class Printing:
    """The sheet, from the menu or a page's own Print button."""

    def __init__(self, browse, tab):
        self.browse, self.tab, self.store = browse, tab, browse.app.store
        self.title = "Private tab" if tab.private else (address.safe_text(tab.title).strip() or address.shown_host(address.host_of(tab.there)) or "Page")[:120]
        self.path = self.work = None
        self.asked = 0                          # of several PDFs that were asked for only the last one counts
        self.wanted = self.store.get("print to", "")
        self.to, self.names, self.ticks = PDF, {}, {}
        self.paper = self.store.get("paper", "") or ("Letter" if Gtk.PaperSize.get_default() == "na_letter" else "A4")
        sheet = self.sheet = km.Sheet(browse.window_, "Print", on_closed=self._closed)
        self.pages = Pages()
        self.places = km.Card()
        self.looking = km.Row("Looking for printers\u2026", icon="printer-symbolic")
        self._place(PDF, "A PDF in Downloads", "folder-download-symbolic")
        self.places.add_row(self.looking)
        self.copies, self.grey, self.both = Copies(), km.Switch(False), km.Switch(False)
        self.across = km.Switch(False)
        self.across.connect("notify::active", lambda *_: self.make())
        self.paper_row = km.Row("Paper", value=self.paper, on_activate=self._paper)
        self.only_paper = [km.Row("Copies", control=self.copies), km.Row("Black and white", control=self.grey), km.Row("Both sides", control=self.both)]
        card = km.Card(self.paper_row, km.Row("Across", control=self.across), *self.only_paper)
        sheet.add(self.pages, self.places, card)
        self.button = km.BigButton("Save", self.go)
        sheet.set_foot(self.button)
        self._choose(PDF)
        sheet.open()
        self.make()
        kiteui.run_async(printers, self._found, lambda _e: self._found(([], "", False)))

    # --- the pages
    def make(self):
        self.asked += 1
        mine = self.asked
        self.button.set_sensitive(False)

        def done(path, why):
            if mine != self.asked or self.sheet.closed:
                if path:
                    os.unlink(path)
                return
            self._throw()
            self.path = path
            self.pages.show_file(path)
            if path is None:
                self.pages.words.set_text("The pages could not be made")
                print("kite-browser: printing:", why, flush=True)
            self.button.set_sensitive(path is not None)
        if self.tab.view is not None:
            self.work = make(self.tab.view, self.paper, self.across.get_active(), done)

    def _throw(self):
        if self.path:
            try:
                os.unlink(self.path)
            except OSError:
                pass
            self.path = None

    def _paper(self):
        """The next one: four sizes do not need a list."""
        names = [name for name, _gtk in PAPERS]
        self.paper = names[(names.index(self.paper) + 1) % len(names)] if self.paper in names else names[0]
        self.paper_row.set_value(self.paper)
        self.make()

    # --- where to
    def _place(self, ident, words, icon):
        tick = self.ticks[ident] = kiteui.icon_image("object-select-symbolic", metrics.ICON)
        kiteui.add_class(tick, "km-tick")
        self.names[ident] = words
        row = km.Row(words, icon=icon, control=tick, chevron=False, lines=1, on_activate=lambda: self._choose(ident, True))
        self.places.add_row(row)
        row.show_all()

    def _found(self, answer):
        found, usual, running = answer
        if self.sheet.closed:
            return
        self.looking.destroy()
        for name, words in found:
            self._place(name, words, "printer-symbolic")
        if not found:
            row = km.Row("No printer found", "It has to be on, and in the same Wi-Fi" if running else "The printing service does not answer. Restarting the phone starts it",
                         icon="printer-symbolic")
            self.places.add_row(row)
            row.show_all()
        if self.to == PDF and self.wanted != PDF:       # (the one used last time, else the usual one)
            self._choose(next((n for n in (self.wanted, usual) if n in self.names), PDF))
        self.sheet.fit()

    def _choose(self, ident, by_hand=False):
        self.to = ident
        if by_hand:
            self.wanted = ident
        for name, tick in self.ticks.items():
            tick.set_opacity(1.0 if name == ident else 0.0)
        for row in self.only_paper:
            row.set_no_show_all(ident == PDF)
            row.set_visible(ident != PDF)
        self.button.set_label("Save" if ident == PDF else "Print")
        self.sheet.fit()

    # --- on its way
    def go(self):
        path, self.path = self.path, None
        if path is None:
            return
        browse, window, app = self.browse, self.browse.window_, self.browse.app
        if not self.tab.private:
            if self.wanted:
                self.store.set("print to", self.wanted)
            self.store.set("paper", self.paper)
        to, name = self.to, self.names[self.to]
        command = order(to, path, self.title, self.copies.value, self.paper, self.grey.get_active(), self.both.get_active(), self.across.get_active())
        self.sheet.close()

        def save():
            folder = downloads.folder()
            os.makedirs(folder, exist_ok=True)
            out = downloads.free_path(folder, address.file_name(self.title + ".pdf"))
            with open(path, "rb") as data, open(os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600 if self.tab.private else 0o644), "wb") as f:
                try:
                    f.write(data.read())
                    f.flush()
                    os.fsync(f.fileno())
                except OSError:
                    os.unlink(out)
                    raise
            return out

        def work():
            try:
                if to == PDF:
                    return save()
                said = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)
                return said.returncode and (said.stderr.strip()[-200:] or "it did not take the pages")
            finally:
                os.unlink(path)

        def done(what):
            if to == PDF:
                app.downloads.made(what, self.tab.private, address.host_of(self.tab.there))
                window.snack("%s is in Downloads" % os.path.basename(what), action="Show", on_action=app.show_downloads)
            else:
                window.snack("Not printed: %s" % what if what else "Sent to %s" % name)
        kiteui.run_async(work, done, lambda e: window.snack("%s: %s" % ("Not saved" if to == PDF else "Not printed", getattr(e, "strerror", None) or e)))

    def _closed(self, _why):
        self._throw()
        self.browse.printing = None
